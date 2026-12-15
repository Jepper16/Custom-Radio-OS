"""Sonos: speakers op het thuisnetwerk vinden en er de radio op afspelen.

Rechtstreeks via UPnP (hetzelfde protocol dat de Sonos-app op het netwerk gebruikt),
zonder Sonos-account en zonder extra Python-pakketten. De Sonos-speaker haalt de
stream zelf op; deze computer is dan alleen de afstandsbediening.
"""

import logging
import queue
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from . import player as P

log = logging.getLogger("radio.sonos")

SSDP_ADDR = ("239.255.255.250", 1900)
SEARCH_TARGET = "urn:schemas-upnp-org:device:ZonePlayer:1"
PORT = 1400
AVT = ("/MediaRenderer/AVTransport/Control", "AVTransport")
GROUP_RC = ("/MediaRenderer/GroupRenderingControl/Control", "GroupRenderingControl")
TOPOLOGY = ("/ZoneGroupTopology/Control", "ZoneGroupTopology")
POLL_S = 4


# ------------------------------------------------------------------ vinden
def discover(timeout=2.0):
    """IP-adressen van Sonos-speakers (SSDP-multicast op het lokale netwerk)."""
    msg = ("M-SEARCH * HTTP/1.1\r\n"
           f"HOST: {SSDP_ADDR[0]}:{SSDP_ADDR[1]}\r\n"
           'MAN: "ssdp:discover"\r\n'
           "MX: 1\r\n"
           f"ST: {SEARCH_TARGET}\r\n\r\n").encode()
    found = []
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.settimeout(0.3)
        for _ in range(3):
            sock.sendto(msg, SSDP_ADDR)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            text = data.decode("utf-8", "replace")
            if "sonos" in text.lower() or "ZonePlayer" in text:
                if addr[0] not in found:
                    found.append(addr[0])
    except OSError as exc:
        log.info("sonos zoeken: %s", exc)
    finally:
        sock.close()
    return found


def _soap(ip, service, action, args=(), timeout=5):
    path, name = service
    urn = f"urn:schemas-upnp-org:service:{name}:1"
    body = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in args)
    envelope = ('<?xml version="1.0" encoding="utf-8"?>'
                '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                f'<s:Body><u:{action} xmlns:u="{urn}">{body}</u:{action}></s:Body></s:Envelope>')
    req = urllib.request.Request(f"http://{ip}:{PORT}{path}", data=envelope.encode("utf-8"), method="POST",
                                 headers={"Content-Type": 'text/xml; charset="utf-8"',
                                          "SOAPACTION": f'"{urn}#{action}"'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        root = ET.fromstring(resp.read())
    out = {}
    for el in root.iter():
        if el.tag.endswith(action + "Response"):
            for child in el:
                out[child.tag.split("}")[-1]] = child.text or ""
    return out


def _ip_of(location):
    return urllib.parse.urlparse(location or "").hostname


def groups(ip):
    """Speakergroepen zoals de Sonos-app ze toont: [{'id', 'name', 'ip', 'rooms'}]."""
    state = _soap(ip, TOPOLOGY, "GetZoneGroupState").get("ZoneGroupState", "")
    root = ET.fromstring(state)
    out = []
    for zg in root.iter("ZoneGroup"):
        coord = zg.get("Coordinator")
        rooms, coord_ip = [], None
        for m in zg.findall("ZoneGroupMember"):
            if m.get("Invisible") == "1":   # losse subwoofer/surround van een set
                continue
            name = m.get("ZoneName") or "Sonos"
            if m.get("UUID") == coord:
                coord_ip = _ip_of(m.get("Location"))
                rooms.insert(0, name)
            elif name not in rooms:
                rooms.append(name)
        if coord and coord_ip and rooms:
            out.append({"id": coord, "name": " + ".join(rooms), "ip": coord_ip, "rooms": rooms})
    out.sort(key=lambda g: g["name"].lower())
    return out


def find_groups(timeout=2.0):
    for ip in discover(timeout):
        try:
            return groups(ip)
        except Exception as exc:  # deze speaker antwoordt niet goed: de volgende proberen
            log.info("sonos %s: %s", ip, exc)
    return []


# --------------------------------------------------------------- afspelen
def stream_uri(url):
    """Sonos speelt een http-stream als radio met het x-rincon-mp3radio-schema; https rechtstreeks."""
    if url.startswith("http://"):
        return "x-rincon-mp3radio://" + url[len("http://"):]
    return url


def didl(name):
    return ('<DIDL-Lite xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
            'xmlns:r="urn:schemas-rinconnetworks-com:metadata-1-0/" '
            'xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/">'
            '<item id="R:0/0/0" parentID="R:0/0" restricted="true">'
            f"<dc:title>{escape(name)}</dc:title>"
            "<upnp:class>object.item.audioItem.audioBroadcast</upnp:class>"
            '<desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:metadata-1-0/">'
            "SA_RINCON65031_</desc></item></DIDL-Lite>")


def play(ip, url, name):
    _soap(ip, AVT, "SetAVTransportURI", [("InstanceID", 0), ("CurrentURI", stream_uri(url)),
                                         ("CurrentURIMetaData", didl(name or "Radio"))])
    _soap(ip, AVT, "Play", [("InstanceID", 0), ("Speed", 1)])


def stop(ip):
    _soap(ip, AVT, "Stop", [("InstanceID", 0)])


def get_volume(ip):
    return int(_soap(ip, GROUP_RC, "GetGroupVolume", [("InstanceID", 0)]).get("CurrentVolume") or 0)


def set_volume(ip, vol):
    _soap(ip, GROUP_RC, "SetGroupVolume", [("InstanceID", 0), ("DesiredVolume", int(vol))])


def status(ip):
    """(toestand, nu-speelt-tekst) van de groep."""
    state = _soap(ip, AVT, "GetTransportInfo", [("InstanceID", 0)]).get("CurrentTransportState", "")
    title = ""
    meta = _soap(ip, AVT, "GetPositionInfo", [("InstanceID", 0)]).get("TrackMetaData", "")
    if meta and meta != "NOT_IMPLEMENTED":
        m = re.search(r"<r:streamContent>(.*?)</r:streamContent>", meta, re.S)
        if m:
            title = ET.fromstring(f"<x>{m.group(1)}</x>").text or ""
    return state, title.strip()


# -------------------------------------------------- speler voor de app
class SonosPlayer:
    """Zelfde vorm als player.Player, maar de muziek komt uit een Sonos-groep.
    Alle netwerkverkeer gebeurt in een eigen thread; de app blijft vloeiend."""

    available = True

    def __init__(self, group, volume=None):
        self.group = group
        self.name = group["name"]
        self.volume = 30 if volume is None else int(volume)
        self.state = P.STOPPED
        self.title = ""
        self.error = ""
        self.want_url = None
        self.paused = False        # pauzeren kan niet op een Sonos (stoppen wel)
        self.behind = 0.0
        self._jobs = queue.Queue()
        self._results = queue.Queue()
        self._next_poll = 0.0
        self._quiet_until = 0.0   # na een opdracht even niet de oude toestand overnemen
        threading.Thread(target=self._worker, daemon=True).start()
        self._job("volume?", lambda ip: get_volume(ip))

    # opdrachten van de app (zelfde namen als Player)
    def play(self, url, name=None):
        self.want_url = url
        self.title, self.error = "", ""
        self.state = P.CONNECTING
        self._quiet_until = time.monotonic() + 6
        self._job("play", lambda ip: play(ip, url, name or "Radio"))

    def stop(self):
        self.want_url = None
        self.title = ""
        self.state = P.STOPPED
        self._quiet_until = time.monotonic() + 4
        self._job("stop", stop)

    def set_volume(self, vol):
        self.volume = max(0, min(100, int(vol)))
        v = self.volume
        self._job("volume", lambda ip: set_volume(ip, v))

    def shutdown(self):
        """Stopt de achtergrondthread, maar pas nadat eerdere opdrachten (zoals 'stop') verstuurd zijn."""
        self._jobs.put(None)

    def update(self):
        now = time.monotonic()
        if now >= self._next_poll:
            self._next_poll = now + POLL_S
            if self._jobs.qsize() < 3:
                self._job("status", status)
        while True:
            try:
                kind, res, err = self._results.get_nowait()
            except queue.Empty:
                break
            if err:
                self.error = f"{self.name} reageert niet"
                if kind in ("play", "status") and self.want_url:
                    self.state = P.ERROR
                continue
            if kind == "volume?":
                self.volume = res
            elif kind == "status" and time.monotonic() >= self._quiet_until:
                state, title = res
                self.error = ""
                if state == "PLAYING":
                    self.state, self.title = P.PLAYING, title
                elif state == "TRANSITIONING":
                    self.state = P.CONNECTING
                else:
                    self.state, self.title = P.STOPPED, ""
                    if state in ("STOPPED", "PAUSED_PLAYBACK") and self.want_url:
                        self.want_url = None   # via de Sonos-app of een knop op de speaker gestopt

    # achtergrond
    def _job(self, kind, fn):
        self._jobs.put((kind, fn))

    def _worker(self):
        while True:
            job = self._jobs.get()
            if job is None:
                return
            kind, fn = job
            try:
                res, err = fn(self.group["ip"]), None
            except Exception as exc:
                log.info("sonos %s %s: %s", self.name, kind, exc)
                res, err = None, exc
            self._results.put((kind, res, err))

"""Tests voor logo's, accu, geluid, bijwerken en de opstart-/flash-scripts."""

import importlib.machinery
import importlib.util
import os
import struct
import subprocess
import time

import pygame
import pytest

from test_app import S, SYS, make_app, tap, ui
from radio_os import logos as L
from radio_os import version as V

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "live", "includes.chroot", "usr", "lib", "radio-os")


def load_storage():
    loader = importlib.machinery.SourceFileLoader("radio_storage", os.path.join(LIB, "radio-storage"))
    spec = importlib.util.spec_from_loader("radio_storage", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_version():
    assert V.parse("v1.10") > V.parse("v1.9") > V.parse("1.2")
    assert V.parse("v2.0") > V.parse("1.2")
    assert V.VERSION == open(os.path.join(ROOT, "VERSION")).read().strip()


def _supply(base, name, **files):
    d = base / name
    d.mkdir()
    for k, v in files.items():
        (d / k).write_text(v + "\n")


def test_battery(tmp_path):
    assert SYS.battery(str(tmp_path)) is None  # desktop: geen accu
    _supply(tmp_path, "AC", type="Mains", online="0")
    _supply(tmp_path, "BAT0", type="Battery", capacity="57", status="Discharging")
    _supply(tmp_path, "hid-mouse", type="Battery", scope="Device", capacity="5", status="Discharging")
    assert SYS.battery(str(tmp_path)) == {"percent": 57, "charging": False, "plugged": False}
    (tmp_path / "AC" / "online").write_text("1\n")
    (tmp_path / "BAT0" / "status").write_text("Charging\n")
    assert SYS.battery(str(tmp_path)) == {"percent": 57, "charging": True, "plugged": True}


SINKS = [
    {"name": "alsa_output.pci-0000_00_1f.3.analog-stereo", "description": "Ingebouwde audio",
     "active_port": "analog-output-speaker",
     "ports": [{"name": "analog-output-speaker", "description": "Speakers", "type": "Speaker",
                "availability": "unknown"},
               {"name": "analog-output-headphones", "description": "Headphones", "type": "Headphones",
                "availability": "available"},
               {"name": "analog-output-lineout", "description": "Line Out", "availability": "not available"}]},
    {"name": "bluez_output.AA_BB_CC_DD_EE_FF.1", "description": "JBL Flip", "ports": []},
]
CARDS = [{"name": "alsa_card.pci-0000_00_1f.3", "active_profile": "output:analog-stereo+input:analog-stereo",
          "properties": {"device.description": "Ingebouwde audio"},
          "profiles": {"output:analog-stereo": {"description": "Analoog", "sinks": 1, "available": True},
                       "output:hdmi-stereo": {"description": "Digital Stereo (HDMI)", "sinks": 1,
                                              "available": True},
                       "output:hdmi-stereo-extra1": {"description": "HDMI 2", "sinks": 1, "available": False},
                       "off": {"description": "Uit", "sinks": 0}}}]


def test_audio_outputs(monkeypatch):
    import json

    def fake_run(cmd, timeout=40):
        if cmd[:2] == ["pactl", "get-default-sink"]:
            return 0, SINKS[0]["name"] + "\n", ""
        if cmd[-1] == "sinks":
            return 0, json.dumps(SINKS), ""
        if cmd[-1] == "cards":
            return 0, json.dumps(CARDS), ""
        return 1, "", ""

    monkeypatch.setattr(SYS, "_run", fake_run)
    opts = SYS.audio_outputs()
    labels = [o["label"] for o in opts]
    assert labels[0] == "Luidsprekers" and labels[1] == "Koptelefoon"
    assert opts[0]["active"] and not opts[1]["active"]
    assert any(o["kind"] == "sink" and o["sink"].startswith("bluez") for o in opts)
    hdmi = [o for o in opts if o["kind"] == "profile"]
    assert len(hdmi) == 1 and hdmi[0]["profile"] == "output:hdmi-stereo"
    assert "Line Out" not in " ".join(labels)


def test_sound_and_bluetooth_screens_render(monkeypatch):
    monkeypatch.setattr(SYS, "audio_outputs", lambda: [
        {"kind": "port", "sink": "s", "port": "p", "label": "Luidsprekers", "sub": "x", "active": True}])
    monkeypatch.setattr(SYS, "bt_available", lambda: True)
    monkeypatch.setattr(SYS, "bt_devices", lambda: [])
    monkeypatch.setattr(SYS, "bt_scan", lambda seconds=12: None)
    app = make_app()
    app.push(ui.SoundScreen(app))
    for _ in range(5):
        app.step()
    app.push(ui.BluetoothScreen(app))
    for _ in range(5):
        app.step()


def test_logo_cache(monkeypatch, tmp_path):
    img = pygame.Surface((64, 32))
    img.fill((200, 10, 10))
    pygame.image.save(img, str(tmp_path / "logo.png"))
    data = (tmp_path / "logo.png").read_bytes()
    calls = []
    monkeypatch.setattr(L, "_download", lambda url: calls.append(url) or data)
    monkeypatch.setattr(S, "lookup_favicon", lambda st: "https://example.org/logo.png")
    saved = []
    cache = L.LogoCache(on_favicon=lambda url, fav: saved.append((url, fav)))
    cache.dir = str(tmp_path)
    st = {"name": "Test FM", "url": "http://stream.example/test"}
    got = None
    for _ in range(200):
        got = cache.get(st, 40)
        cache.poll()
        if got:
            break
        time.sleep(0.01)
    assert got is not None and max(got.get_size()) == 40
    assert saved == [(st["url"], "https://example.org/logo.png")] and calls == ["https://example.org/logo.png"]
    # tweede keer uit de schijfcache, zonder te downloaden
    again = L.LogoCache()
    again.dir = str(tmp_path)
    st2 = dict(st, favicon="https://example.org/logo.png")
    for _ in range(200):
        if again.get(st2, 40):
            break
        again.poll()
        time.sleep(0.01)
    assert len(calls) == 1
    assert L.initials("Radio 538") == "R5" and L.initials("NPO Radio 1")[:1] == "N"


def test_update_screen(monkeypatch):
    class FakeProc:
        def __init__(self, lines, code):
            self.stdout = iter(lines)
            self.code = code

        def wait(self):
            return self.code

    monkeypatch.setattr(SYS, "can_update", lambda: True)
    monkeypatch.setattr(SYS, "check_update", lambda cur: {"tag": "v99.0", "newer": True, "notes": ""})
    started = []
    monkeypatch.setattr(SYS, "start_update", lambda tag: started.append(tag) or FakeProc(
        ["STEP Downloaden…\n", "PROGRESS 50\n", "PROGRESS 100\n", "DONE\n"], 0))
    app = make_app()
    scr = ui.UpdateScreen(app)
    app.push(scr)
    for _ in range(50):
        app.step()
        if scr.phase == "list":
            break
    rows = scr.rows()
    assert "v99.0" in rows[0]["label"] and rows[1]["label"] == "Bijwerken naar v99.0"
    scr.start("v99.0")
    for _ in range(50):
        app.step()
        if scr.phase == "ready":
            break
    assert started == ["v99.0"] and scr.phase == "ready" and scr.progress == 1.0
    # mislukt
    monkeypatch.setattr(SYS, "start_update", lambda tag: FakeProc(["ERROR Te weinig ruimte\n"], 2))
    scr.start("v99.0")
    for _ in range(50):
        app.step()
        if scr.phase == "error":
            break
    assert scr.phase == "error" and scr.detail == "Te weinig ruimte"


def test_settings_has_update_and_sound():
    app = make_app()
    tap(app, app.screen.nav[-1].rect.center)
    labels = [r.get("label") for r in app.screen.rows()]
    assert "Geluid" in labels and "Bijwerken" in labels


def test_patch_boot_options(tmp_path):
    rs = load_storage()
    assert rs.TAG_RE.match("v2.0") and not rs.TAG_RE.match("v2.0; rm -rf /")
    img = tmp_path / "img"
    chunk = 8 * 1024 * 1024
    data = bytearray(chunk * 2)
    line = b"linux /live/vmlinuz boot=live usbcore.autosuspend=-1 toram splash"
    data[100:100 + len(line)] = line
    at = chunk - 10  # over de grens van twee blokken
    data[at:at + len(rs.TORAM_FROM)] = rs.TORAM_FROM
    img.write_bytes(bytes(data))
    assert rs.patch_boot_options(str(img)) == 2
    out = img.read_bytes()
    assert len(out) == len(data) and b"toram" not in out
    assert b"usbcore.autosuspend=-1       splash" in out
    assert rs.patch_boot_options(str(img)) == 0


def _iso(nsect, seed):
    data = bytearray((seed * 512) * nsect)
    data[32808:32816] = b"RADIO-OS"
    data[0:512] = bytes(512)
    data[446:462] = struct.pack("<B3sB3sII", 0x80, b"\0\0\0", 0x00, b"\0\0\0", 0, nsect)  # type 0, wel grootte
    data[462:478] = struct.pack("<B3sB3sII", 0, b"\0\0\0", 0xEF, b"\0\0\0", 64, 128)
    data[510:512] = b"\x55\xaa"
    return bytes(data)


def _has(prog):  # test_app vervangt shutil.which, dus zelf zoeken
    return any(os.access(os.path.join(d, prog), os.X_OK) for d in os.environ.get("PATH", "").split(os.pathsep))


@pytest.mark.skipif(not _has("busybox"), reason="busybox ontbreekt")
def test_flash_keeps_persistence(tmp_path):
    flash = os.path.join(LIB, "radio-os-flash")
    old, new = _iso(4000, b"o"), _iso(6000, b"n")
    start = 8192
    disk = tmp_path / "disk.img"
    with open(disk, "wb") as f:
        f.write(old)
        f.truncate(16384 * 512)
        f.seek(start * 512)
        f.write(b"PERSISTENCE-DATA" * 100)
        f.seek(478)
        f.write(struct.pack("<B3sB3sII", 0, b"\0\0\0", 0x83, b"\0\0\0", start, 8192))
    (tmp_path / "new.iso").write_bytes(new)
    r = subprocess.run(["busybox", "sh", flash, str(tmp_path / "new.iso"), str(disk), str(start)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    d = disk.read_bytes()
    assert len(d) == 16384 * 512 and d[512:6000 * 512] == new[512:]
    assert d[start * 512:start * 512 + 16] == b"PERSISTENCE-DATA"
    slots = [(d[446 + 16 * i + 4], *struct.unpack("<II", d[454 + 16 * i:462 + 16 * i])) for i in range(4)]
    assert (0x83, start, 8192) in slots and (0xEF, 64, 128) in slots
    # te groot voor de ruimte vóór de persistence-partitie: niets doen
    before = disk.read_bytes()
    r = subprocess.run(["busybox", "sh", flash, str(tmp_path / "new.iso"), str(disk), "4000"],
                       capture_output=True, text=True)
    assert r.returncode != 0 and disk.read_bytes() == before
    # nieuw image zonder vrij slot: ook niets doen
    full = bytearray(new)
    for i in (2, 3):
        full[446 + 16 * i:462 + 16 * i] = struct.pack("<B3sB3sII", 0, b"\0\0\0", 0x83, b"\0\0\0", 1, 1)
    (tmp_path / "full.iso").write_bytes(bytes(full))
    r = subprocess.run(["busybox", "sh", flash, str(tmp_path / "full.iso"), str(disk), str(start)],
                       capture_output=True, text=True)
    assert r.returncode != 0 and disk.read_bytes() == before


def test_wifi_wrong_password_asks_again(monkeypatch):
    calls = []

    def fake_run(cmd, timeout=40):
        calls.append(cmd)
        if cmd[:4] == ["nmcli", "--wait", "30", "device"]:
            if cmd[-1] == "goed":
                return 0, "", ""
            return 4, "", "Error: Connection activation failed: (7) Secrets were required, but not provided.\n"
        if cmd[:3] == ["nmcli", "-t", "-f"]:
            return 0, "", ""  # geen bewaarde netwerken
        return 0, "", ""

    monkeypatch.setattr(SYS, "_run", fake_run)
    ok, msg, need = SYS.wifi_connect("Thuis", "fout")
    assert (ok, msg, need) == (False, "Verkeerd wachtwoord", True)
    assert calls[-1] == ["nmcli", "connection", "delete", "id", "Thuis"]  # fout wachtwoord niet bewaard
    assert SYS.wifi_connect("Thuis", "goed") == (True, "Verbonden met Thuis", False)

    # in de app: na een fout wachtwoord komt het invulscherm terug, met de vorige poging ingevuld
    app = make_app()
    scr = ui.WifiScreen(app)
    app.push(scr)
    scr.connect("Thuis", "fout")
    for _ in range(100):
        app.step()
        if isinstance(app.screen, ui.TextInputScreen):
            break
        time.sleep(0.01)
    inp = app.screen
    assert isinstance(inp, ui.TextInputScreen) and inp.value == "fout" and "Verkeerd" in inp.note
    app.step()
    inp.value = "goed"
    inp.submit()
    for _ in range(100):
        app.step()
        if not app.busy:
            break
        time.sleep(0.01)
    assert isinstance(app.screen, ui.WifiScreen)


def test_history_records_titles():
    app = make_app()
    app.history.clear()
    app.play_station(app.lib.stations[0])
    for title in ("Artiest - Nummer", "Artiest - Nummer", "Ander - Lied", app.current_name, "https://x"):
        app.player.title = title
        app.step()
    assert [h["title"] for h in app.history] == ["Artiest - Nummer", "Ander - Lied"]
    assert S.load_history()[-1]["station"] == app.current_name
    scr = ui.HistoryScreen(app)
    app.push(scr)
    app.step()
    assert scr.rows()[0]["label"] == "Ander - Lied"


def test_brightness_percent(monkeypatch, tmp_path):
    (tmp_path / "max_brightness").write_text("1000\n")
    (tmp_path / "brightness").write_text("500\n")
    monkeypatch.setattr(SYS, "_backlight", lambda: str(tmp_path))
    monkeypatch.setattr(SYS, "get_brightness", lambda: int((tmp_path / "brightness").read_text()))
    seen = []
    monkeypatch.setattr(SYS, "set_brightness", lambda v: seen.append(v) or True)
    assert SYS.brightness_percent() == 50
    SYS.set_brightness_percent(0)
    SYS.set_brightness_percent(80)
    assert seen == [50, 800]  # nooit lager dan 5%
    app = make_app()
    scr = ui.SettingsScreen(app)
    app.push(scr)
    row = next(r for r in scr.rows() if r["label"] == "Helderheid")
    row["step"][1]()
    assert scr.bright == 60


def test_scroll_direction():
    app = make_app()
    ev = lambda y, py: pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=y, precise_x=0.0, precise_y=py,
                                          flipped=False, touch=False)
    assert app.wheel_scroll(ev(1, 1.0)) > 0          # muiswiel omhoog: naar boven in de lijst
    app.touchpad_until = 0
    assert app.wheel_scroll(ev(0, 0.4)) < 0          # touchpad: inhoud volgt de vingers
    assert app.wheel_scroll(ev(1, 1.0)) < 0          # rest van dezelfde touchpadbeweging
    app.touchpad_until = 0
    app.lib.state["scroll_invert"] = True
    assert app.wheel_scroll(ev(1, 1.0)) < 0
    app.lib.state["scroll_invert"] = False


def test_weather(monkeypatch):
    import datetime as dt
    from radio_os import weather as WE
    assert WE.date_text(dt.date(2026, 12, 15)) == "di 15 dec"
    assert WE.describe(0, True) == ("Zonnig", "sun") and WE.describe(0, False)[1] == "moon"
    assert WE.describe(63)[1] == "rain" and WE.describe(95)[1] == "storm" and WE.describe(999)[1] == "cloud"
    assert WE.temp_text(8.6) == "9°" and WE.temp_text(None) == "–"

    places = [{"name": "Utrecht", "detail": "Utrecht, Nederland", "lat": 52.09, "lon": 5.12},
              {"name": "Utrecht", "detail": "KwaZoeloe-Natal, Zuid-Afrika", "lat": -27.6, "lon": 30.3}]
    monkeypatch.setattr(WE, "geocode", lambda name: places)
    asked = []
    monkeypatch.setattr(WE, "forecast", lambda lat, lon: asked.append((lat, lon)) or {
        "temp": 8.6, "code": 61, "is_day": True, "wind": 12.0,
        "days": [{"date": "2026-12-14", "code": 61, "max": 10.9, "min": 7.5, "rain": 73}]})
    app = make_app()
    app.net = ("wifi", "Thuis")
    app.open_weather()                       # nog geen plaats: eerst vragen
    assert isinstance(app.screen, ui.TextInputScreen)
    app.screen.value = "Utrecht"
    app.screen.submit()
    for _ in range(100):
        app.step()
        if isinstance(app.screen, ui.PlacePickScreen):
            break
        time.sleep(0.01)
    app.screen.tap_row(0, app.screen.rows()[0], (0, 0), pygame.Rect(0, 0, 10, 10))
    assert app.lib.state["weather"]["lat"] == 52.09 and isinstance(app.screen, ui.WeatherScreen)
    for _ in range(100):
        app.step()
        if app.weather:
            break
        time.sleep(0.01)
    assert asked == [(52.09, 5.12)] and app.weather["temp"] == 8.6
    rows = app.screen.rows()
    assert rows[0]["label"] == "Nu 9° · Regen" and rows[1]["label"].startswith("Vandaag: 11°")
    for _ in range(3):
        app.step()
    assert asked == [(52.09, 5.12)]        # niet bij elk beeld opnieuw ophalen


class FakeSonos:
    """Een nep-Sonos op localhost die de UPnP-opdrachten beantwoordt zoals een echte speaker."""

    def __init__(self):
        import http.server
        import threading
        from xml.sax.saxutils import escape
        self.calls = []
        self.volume = 25
        self.state = "STOPPED"
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                action = self.headers["SOAPACTION"].strip('"').split("#")[1]
                fake.calls.append((self.path, action, body))
                out = ""
                if action == "GetZoneGroupState":
                    port = fake.port
                    zgs = ('<ZoneGroupState><ZoneGroups>'
                           f'<ZoneGroup Coordinator="RINCON_A" ID="g1">'
                           f'<ZoneGroupMember UUID="RINCON_A" ZoneName="Woonkamer" Location="http://127.0.0.1:{port}/x.xml"/>'
                           f'<ZoneGroupMember UUID="RINCON_S" ZoneName="Woonkamer" Invisible="1" Location="http://127.0.0.9:{port}/x.xml"/>'
                           f'<ZoneGroupMember UUID="RINCON_B" ZoneName="Keuken" Location="http://127.0.0.2:{port}/x.xml"/>'
                           '</ZoneGroup>'
                           f'<ZoneGroup Coordinator="RINCON_C" ID="g2">'
                           f'<ZoneGroupMember UUID="RINCON_C" ZoneName="Badkamer" Location="http://127.0.0.1:{port}/x.xml"/>'
                           '</ZoneGroup></ZoneGroups></ZoneGroupState>')
                    out = f"<ZoneGroupState>{escape(zgs)}</ZoneGroupState>"
                elif action == "GetGroupVolume":
                    out = f"<CurrentVolume>{fake.volume}</CurrentVolume>"
                elif action == "SetGroupVolume":
                    fake.volume = int(body.split("<DesiredVolume>")[1].split("<")[0])
                elif action == "Play":
                    fake.state = "PLAYING"
                elif action == "Stop":
                    fake.state = "STOPPED"
                elif action == "GetTransportInfo":
                    out = f"<CurrentTransportState>{fake.state}</CurrentTransportState>"
                elif action == "GetPositionInfo":
                    meta = ('<DIDL-Lite><item><r:streamContent>Artiest - Nummer &amp; zo</r:streamContent>'
                            '</item></DIDL-Lite>')
                    out = f"<TrackMetaData>{escape(meta)}</TrackMetaData>"
                xml = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
                       f'<s:Body><u:{action}Response xmlns:u="urn:x">{out}</u:{action}Response></s:Body></s:Envelope>')
                data = xml.encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def actions(self):
        return [c[1] for c in self.calls]


def _wait(app, cond, n=200):
    for _ in range(n):
        app.step()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_sonos(monkeypatch):
    from radio_os import sonos as SO
    from radio_os import player as PL
    fake = FakeSonos()
    monkeypatch.setattr(SO, "PORT", fake.port)
    groups = SO.groups("127.0.0.1")
    assert [g["name"] for g in groups] == ["Badkamer", "Woonkamer + Keuken"]   # sub/surround niet dubbel
    assert groups[1]["ip"] == "127.0.0.1" and groups[1]["id"] == "RINCON_A"
    assert SO.stream_uri("http://icecast.omroep.nl/radio1") == "x-rincon-mp3radio://icecast.omroep.nl/radio1"
    assert SO.stream_uri("https://x/y") == "https://x/y"

    monkeypatch.setattr(SO, "find_groups", lambda timeout=2.0: groups)
    app = make_app()
    app.net = ("wifi", "Thuis")
    app._next_sonos = 0
    assert _wait(app, lambda: app.sonos_groups)
    app.play_station(app.lib.stations[0])
    app.push(ui.SoundScreen(app))
    app.step()
    row = next(r for r in app.screen.rows() if r.get("sonos") and r["label"] == "Woonkamer + Keuken")
    assert "Sonos-groep · 2 ruimtes" in row["sub"]
    app.screen.tap_row(0, row, (0, 0), pygame.Rect(0, 0, 10, 10))
    assert app.player is not app.local_player and app.output_name() == "Woonkamer + Keuken"
    assert app.local_player.want_url is None                       # niet tegelijk op beide
    assert _wait(app, lambda: "Play" in fake.actions() and app.player.volume == 25)
    set_uri = next(c[2] for c in fake.calls if c[1] == "SetAVTransportURI")
    assert app.lib.stations[0]["name"] in set_uri.replace("&amp;", "&") or "dc:title" in set_uri
    app.player._quiet_until = 0
    app.player._next_poll = 0
    assert _wait(app, lambda: app.player.title == "Artiest - Nummer & zo" and app.player.state == PL.PLAYING)
    vol_before = app.lib.state["volume"]
    app.change_volume(5)
    assert _wait(app, lambda: fake.volume == 30)
    assert app.lib.state["volume"] == vol_before                   # eigen volume blijft bewaard
    assert app.lib.state["output"]["sonos"] == "RINCON_A"
    # terug naar deze radio
    local = next(r for r in app.screen.rows() if r.get("label") == "Sonos-speakers zoeken")
    assert local
    app.select_output(None)
    assert app.player is app.local_player and app.lib.state["output"] is None
    assert _wait(app, lambda: fake.state == "STOPPED")
    # na een herstart wordt de bewaarde Sonos weer gekozen
    app.lib.state["output"] = {"sonos": "RINCON_C", "name": "Badkamer"}
    app._next_sonos = 0
    assert _wait(app, lambda: app.player is not app.local_player)
    assert app.output_name() == "Badkamer"


RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>NOS</title>
<item><title>Eerste &amp; bericht</title><description>&lt;p&gt;Met &lt;b&gt;opmaak&lt;/b&gt;&lt;/p&gt;</description></item>
<item><title>Tweede bericht</title><description>Tekst</description></item></channel></rss>"""
ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>VRT</title>
<entry><title type="text">Atom-kop</title><summary>Kort</summary></entry></feed>"""


def test_news_parse():
    from radio_os import news as NE
    assert NE.parse(RSS) == [{"title": "Eerste & bericht", "summary": "Met opmaak"},
                             {"title": "Tweede bericht", "summary": "Tekst"}]
    assert NE.parse(ATOM) == [{"title": "Atom-kop", "summary": "Kort"}]
    assert NE.source_name("vrt") == "VRT NWS" and NE.source_name("off") == "Uit"


def test_rain_text():
    from radio_os import weather as WE
    dry = [("14:00", 0.0)] * 9
    assert WE.rain_text(dry) == "Droog de komende 2 uur"
    assert WE.rain_text(dry[:3] + [("14:45", 0.4)] + dry[4:]) == "Regen vanaf 14:45"
    assert WE.rain_text([("14:00", 0.5), ("14:15", 0.0)]) == "Regen, droog vanaf 14:15"
    assert WE.rain_text([]) == ""


def test_home_screen_and_news(monkeypatch):
    from radio_os import news as NE
    monkeypatch.setattr(NE, "fetch", lambda key: NE.parse(RSS))
    for size in ((1024, 600), (600, 1024), (800, 480)):
        app = make_app(size)
        app.net = ("wifi", "Thuis")
        tap(app, app.screen.nav[0].rect.center)               # Thuis
        assert isinstance(app.screen, ui.HomeScreen)
        assert _wait(app, lambda: app.news)
        app.step()
        rect, item = app.screen.news_rows[0]
        tap(app, rect.center)                                  # kop openen
        assert app.dialog and app.dialog.title == "Eerste & bericht"
        app.dialog.buttons[0].action()
        before = (app.player.want_url, app.player.paused)
        tap(app, app.screen.btn_play.rect.center)              # minispeler: afspelen/pauzeren
        assert (app.player.want_url, app.player.paused) != before
        tap(app, app.screen.btn_radio.rect.center)             # terug naar de radio
        assert isinstance(app.screen, ui.MainScreen)
    # nieuwsbron wisselen en uitzetten
    settings = ui.SettingsScreen(app)
    for _ in NE.ORDER[1:]:
        settings.next_news()
    assert app.lib.state["news"] == "off"
    app.step()
    assert app.news == []
    settings.next_news()
    assert app.lib.state["news"] == "nos"


def test_idle_clock_and_start_screen():
    app = make_app()
    app.lib.state["idle_clock"] = 2
    app.last_input = time.monotonic() - 121
    app.step()
    assert isinstance(app.screen, ui.ClockScreen)
    app.step()
    tap(app, (10, 10))                                         # tik: terug
    assert isinstance(app.screen, ui.MainScreen)
    app.lib.state["idle_clock"] = 0
    app.last_input = time.monotonic() - 3600
    app.step()
    assert isinstance(app.screen, ui.MainScreen)
    # startscherm 'Thuis' wordt onthouden
    settings = ui.SettingsScreen(app)
    settings.toggle_start()
    assert app.lib.state["start"] == "home"
    app2 = make_app()
    assert isinstance(app2.screen, ui.HomeScreen)
    settings.toggle_start()
    assert not isinstance(make_app().screen, ui.HomeScreen)


def test_settings_survive_restart():
    """Alle instellingen moeten na een herstart terugkomen (niet alleen de oude sleutels)."""
    app = make_app()
    st = app.lib.state
    st.update({"night": 23, "theme": "groen",
               "weather": {"name": "Gent", "detail": "Vlaanderen, België", "lat": 51.05, "lon": 3.72},
               "output": {"sonos": "RINCON_X", "name": "Keuken"}, "news": "vrt", "idle_clock": 15,
               "scroll_invert": True})
    app.lib.save_state()
    again = S.Library().state
    for key in ("night", "theme", "weather", "output", "news", "idle_clock", "scroll_invert"):
        assert again[key] == st[key], key
    again.update({"night": 0, "theme": "oranje", "weather": None, "output": None, "news": "nos", "idle_clock": 5,
                  "scroll_invert": False})
    lib = S.Library()
    lib.state = again
    lib.save_state()


def test_sleep_timer_fades_out():
    app = make_app()
    app.play_station(app.lib.stations[0])
    app.set_volume(60)
    app.cycle_sleep()                                 # 15 minuten
    app.sleep_until = time.monotonic() + 30           # halverwege de laatste minuut
    app.step()
    assert app.sleep_fade_from == 60 and 25 <= app.player.volume <= 31
    app.sleep_until = time.monotonic() - 1
    app.step()
    assert app.player.want_url is None and app.player.volume == 60 and app.sleep_until is None
    assert app.lib.state["volume"] == 60


def test_night_mode(monkeypatch):
    import datetime as dt

    class Night(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 18, 23, 30)

    app = make_app()
    app.set_volume(70)
    app.lib.state["night"] = 22
    monkeypatch.setattr(ui.datetime, "datetime", Night)
    app.step()
    assert app.night and app.player.volume == ui.NIGHT_MAX_VOLUME
    app.set_volume(90)
    assert app.player.volume == ui.NIGHT_MAX_VOLUME
    # het scherm wordt warmer en donkerder
    px = app.canvas.get_at((app.w // 2, app.h - 5))
    assert px[0] >= px[2]
    settings = ui.SettingsScreen(app)
    settings.next_night()                              # 23:00
    assert app.night
    settings.next_night()                              # 00:00 -> om 23:30 nog geen nacht
    assert not app.night
    settings.next_night()                              # uit
    assert app.lib.state["night"] == 0 and not app.night


def test_touchscreen_fingers():
    app = make_app()
    dw, dh = app.display.get_size()
    b = app.screen.nav[-1].rect                        # Instellingen
    x, y = b.centerx / dw, b.centery / dh
    pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=3, touch_id=1, x=x, y=y, dx=0, dy=0))
    pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=4, touch_id=1, x=0.1, y=0.1, dx=0, dy=0))
    # een nep-muisklik die SDL van dezelfde aanraking maakt, mag niet nog eens tellen
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(5, 5), button=1, touch=True))
    pygame.event.post(pygame.event.Event(pygame.FINGERUP, finger_id=4, touch_id=1, x=0.1, y=0.1, dx=0, dy=0))
    pygame.event.post(pygame.event.Event(pygame.FINGERUP, finger_id=3, touch_id=1, x=x, y=y, dx=0, dy=0))
    app.step()
    assert isinstance(app.screen, ui.SettingsScreen) and app.touch_count == 1 and app.finger is None
    # vegen met een vinger scrollt de lijst
    lst = app.screen.list
    lx, ly = lst.rect.centerx / dw, lst.rect.centery / dh
    pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=7, touch_id=1, x=lx, y=ly, dx=0, dy=0))
    for i in range(1, 6):
        pygame.event.post(pygame.event.Event(pygame.FINGERMOTION, finger_id=7, touch_id=1, x=lx,
                                             y=ly - i * 0.05, dx=0, dy=-0.05))
    pygame.event.post(pygame.event.Event(pygame.FINGERUP, finger_id=7, touch_id=1, x=lx, y=ly - 0.25, dx=0, dy=0))
    app.step()
    assert isinstance(app.screen, ui.SettingsScreen) and lst.offset > 0
    inp = ui.InputScreen(app)
    app.push(inp)
    app.step()
    assert "werkt" in inp.rows()[0]["sub"]
    # een gemist 'loslaten' mag het aanraakscherm niet blokkeren
    app.pop()
    app.pop()
    pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=8, touch_id=1, x=0.5, y=0.5, dx=0, dy=0))
    app.step()
    app.finger_at -= 5
    b = app.screen.nav[1].rect                         # Zoeken
    x, y = b.centerx / dw, b.centery / dh
    pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=9, touch_id=1, x=x, y=y, dx=0, dy=0))
    pygame.event.post(pygame.event.Event(pygame.FINGERUP, finger_id=9, touch_id=1, x=0, y=0, dx=0, dy=0))
    app.step()
    assert isinstance(app.screen, ui.SearchScreen)


def test_input_devices(tmp_path):
    f = tmp_path / "devices"
    f.write_text("""I: Bus=0019 Vendor=0000 Product=0001 Version=0000
N: Name="Power Button"
H: Handlers=kbd event0
B: PROP=0
B: EV=3
B: KEY=10000000000000 0

I: Bus=0018 Vendor=04f3 Product=2a1c Version=0100
N: Name="ELAN2514:00 04F3:2A1C"
H: Handlers=mouse1 event5
B: PROP=2
B: EV=1b
B: KEY=400 0 0 0 0 0
B: ABS=3273800000000003

I: Bus=0018 Vendor=06cb Product=ce26 Version=0100
N: Name="DELL0A21:00 06CB:CE26 Touchpad"
H: Handlers=mouse2 event7
B: PROP=5
B: EV=1b
B: KEY=e520 10000 0 0 0 0
B: ABS=2e0800000000003

I: Bus=0011 Vendor=0001 Product=0001 Version=ab83
N: Name="AT Translated Set 2 keyboard"
H: Handlers=sysrq kbd leds event3
B: PROP=0
B: EV=120013
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe
""")
    devs = SYS.input_devices(str(f))
    assert [d["kind"] for d in devs] == ["touchscreen", "touchpad", "toetsenbord"]
    assert devs[0]["name"].startswith("ELAN")
    assert SYS.input_devices(str(tmp_path / "nope")) == []


def test_home_favorites():
    app = make_app()
    home = ui.HomeScreen(app)
    app.push(home)
    app.step()
    assert len(home.fav_tiles) == min(ui.FAVORITES, len(app.lib.stations))
    rect, st = home.fav_tiles[1]
    tap(app, rect.center)
    assert app.current_url == st["url"] and isinstance(app.screen, ui.HomeScreen)
    tap(app, rect.center)                              # nog een keer: stoppen
    assert app.player.want_url is None
    for rect, _ in home.fav_tiles:
        assert not rect.colliderect(home.mini) and not rect.colliderect(home.news_rect)


def test_touch_tracker_multitouch():
    from radio_os import touch as T
    tr = T.Tracker({T.ABS_MT_POSITION_X: (0, 32767), T.ABS_MT_POSITION_Y: (0, 32767)})
    out = []

    def feed(*evs):
        for e in evs:
            r = tr.feed(*e)
            if r:
                out.append(r)
    syn = (T.EV_SYN, T.SYN_REPORT, 0)
    # zoals QEMU's virtuele aanraakscherm: slot, tracking-id, plek, BTN_TOUCH, SYN
    feed((T.EV_ABS, T.ABS_MT_SLOT, 0), (T.EV_ABS, T.ABS_MT_TRACKING_ID, 1),
         (T.EV_ABS, T.ABS_MT_POSITION_X, 32767), (T.EV_ABS, T.ABS_MT_POSITION_Y, 0),
         (T.EV_KEY, T.BTN_TOUCH, 1), syn)
    feed((T.EV_ABS, T.ABS_MT_POSITION_Y, 16383), syn)
    feed((T.EV_ABS, T.ABS_MT_TRACKING_ID, -1), (T.EV_KEY, T.BTN_TOUCH, 0), syn)
    assert [o[0] for o in out] == ["down", "move", "up"]
    assert out[0][1:] == (1.0, 0.0) and abs(out[2][2] - 0.5) < 0.01
    # een nieuwe tik op dezelfde plek: de kernel stuurt de plek dan niet opnieuw
    out.clear()
    feed((T.EV_ABS, T.ABS_MT_TRACKING_ID, 2), syn, (T.EV_ABS, T.ABS_MT_TRACKING_ID, -1), syn)
    assert [o[0] for o in out] == ["down", "up"]


def test_touch_tracker_single_touch_and_calibration():
    from radio_os import touch as T
    # assen omgedraaid volgens een kalibratiematrix (zoals libinput die toepast)
    tr = T.Tracker({T.ABS_X: (0, 1000), T.ABS_Y: (0, 500)}, matrix=[-1, 0, 1, 0, 1, 0])
    evs = [(T.EV_ABS, T.ABS_X, 250), (T.EV_ABS, T.ABS_Y, 100), (T.EV_KEY, T.BTN_TOUCH, 1),
           (T.EV_SYN, T.SYN_REPORT, 0), (T.EV_KEY, T.BTN_TOUCH, 0), (T.EV_SYN, T.SYN_REPORT, 0)]
    out = [r for r in (tr.feed(*e) for e in evs) if r]
    assert out[0] == ("down", 0.75, 0.2) and out[1][0] == "up"


def test_touch_reader_from_device(tmp_path, monkeypatch):
    """Een echt (nep)apparaatbestand wordt gelezen en levert aanrakingen."""
    from radio_os import touch as T
    dev = tmp_path / "event9"
    ev = T.EVENT.pack
    dev.write_bytes(b"".join([ev(0, 0, T.EV_ABS, T.ABS_MT_TRACKING_ID, 5), ev(0, 0, T.EV_ABS, T.ABS_MT_POSITION_X, 50),
                              ev(0, 0, T.EV_ABS, T.ABS_MT_POSITION_Y, 50), ev(0, 0, T.EV_SYN, 0, 0),
                              ev(0, 0, T.EV_ABS, T.ABS_MT_TRACKING_ID, -1), ev(0, 0, T.EV_SYN, 0, 0)]))

    def fake_ioctl(fd, req, buf):
        axis = (req & 0xFF) - 0x40
        if axis in (T.ABS_MT_POSITION_X, T.ABS_MT_POSITION_Y):
            return T.ABSINFO.pack(0, 0, 100, 0, 0, 0)
        raise OSError("geen as")
    monkeypatch.setattr(T.fcntl, "ioctl", fake_ioctl)
    ti = T.TouchInput([{"name": "Nep", "kind": "touchscreen", "event": "event9"},
                       {"name": "Muis", "kind": "muis", "event": "event1"}], dev_dir=str(tmp_path))
    assert ti.active == ["Nep"]
    got = [ti.events.get(timeout=2), ti.events.get(timeout=2)]
    assert got == [("down", 0.5, 0.5), ("up", 0.5, 0.5)]


def test_app_uses_direct_touch():
    import queue as Q
    app = make_app()

    class Fake:
        active = ["Nep"]
        events = Q.Queue()
    app.touch_input = Fake()
    dw, dh = app.display.get_size()
    b = app.screen.nav[-1].rect                        # Instellingen
    x, y = b.centerx / dw, b.centery / dh
    # SDL meldt dezelfde aanraking ook (zonder loslaten): die wordt genegeerd
    pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=0, touch_id=1, x=x, y=y, dx=0, dy=0))
    Fake.events.put(("down", x, y))
    Fake.events.put(("up", x, y))
    app.step()
    assert isinstance(app.screen, ui.SettingsScreen) and app.touch_released == 1
    app.touch_input = None


def test_themes():
    app = make_app()
    settings = ui.SettingsScreen(app)
    app.push(settings)
    assert app.theme == "oranje" and ui.ACCENT == (255, 138, 61)
    row = [r for r in settings.rows() if r["label"] == "Thema"][0]
    assert row["sub"] == "Oranje"
    seen = []
    for _ in range(len(ui.THEME_ORDER)):
        settings.next_theme()
        app.step()
        seen.append((app.theme, ui.ACCENT, ui.BG))
    assert [t for t, _, _ in seen] == ["blauw", "groen", "licht", "oranje"]
    assert seen[0][1] != seen[1][1] and sum(seen[2][2]) > 600          # licht: lichte achtergrond
    assert app.canvas.get_at((2, app.h - 2))[:3] == ui.BG
    settings.next_theme()                                             # blauw, bewaard
    assert S.Library().state["theme"] == "blauw"
    assert make_app().theme == "blauw" and ui.ACCENT == ui.THEMES["blauw"][1]["ACCENT"]
    app.set_theme("oranje")
    assert ui.apply_theme("bestaat-niet") == "oranje"


def test_logo_from_station_website(monkeypatch):
    """Geen logo op radio-browser: dan het (grootste) icoon van de website van de zender."""
    import http.server
    import threading
    png = open(os.path.join(ROOT, "docs", "home.png"), "rb").read()[:4000]
    pages = {
        "/": b'<html><head><link rel="icon" href="/fav-16.png" sizes="16x16">'
             b'<link rel="apple-touch-icon" href="/touch.png" sizes="180x180">'
             b'<meta property="og:image" content="/banner.jpg"></head></html>',
        "/touch.png": png,
        "/kapot/": b'<html><head><link rel="apple-touch-icon" href="/bestaat-niet.png"></head></html>',
        "/favicon.ico": b"\x00\x00\x01\x00" + b"\x00" * 200,
    }

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path)
            self.send_response(200 if body else 404)
            self.end_headers()
            self.wfile.write(body or b"<html>niet gevonden</html>")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert S.site_logo(base + "/") == base + "/touch.png"
        assert S.site_logo(base + "/kapot/") == base + "/favicon.ico"     # kapot icoon: favicon.ico
        # radio-browser kent de zender wel, maar zonder logo: dan de website
        calls = []

        def fake_api(path, params):
            calls.append(path)
            return [{"favicon": "", "homepage": base + "/", "countrycode": "NL"}]
        monkeypatch.setattr(S, "_api", fake_api)
        assert S.real_lookup_favicon({"url": "http://x/stream", "name": "Zender"}) == base + "/touch.png"
        monkeypatch.setattr(S, "_api", lambda path, params: [])
        assert S.real_lookup_favicon({"url": "http://x/s", "name": "Z", "homepage": base + "/"}) == base + "/touch.png"
        assert S.real_lookup_favicon({"url": "http://x/s", "name": "Z"}) == ""
    finally:
        srv.shutdown()


def test_old_stations_without_logo_are_looked_up_again():
    clean = S._clean
    assert "favicon" not in clean({"name": "A", "url": "http://a", "favicon": ""})          # van vóór 3.7
    assert clean({"name": "A", "url": "http://a", "favicon": "", "logo_v": 2})["favicon"] == ""
    assert clean({"name": "A", "url": "http://a", "homepage": "https://a.nl"})["homepage"] == "https://a.nl"
    conv = S._convert([{"name": "B", "url": "http://b", "favicon": "", "homepage": "https://b.nl"}])[0]
    assert "favicon" not in conv and conv["homepage"] == "https://b.nl"


FAKE_LIBRESPOT = r"""#!/usr/bin/env python3
# nep-librespot voor de test: meldt een telefoon die een nummer laat spelen, en wacht dan
import os, subprocess, sys, time
args = sys.argv[1:]
onevent = args[args.index("--onevent") + 1].split()
assert args[args.index("--name") + 1] == "Radio OS"

def event(**kw):
    env = dict(os.environ, **{k.upper(): v for k, v in kw.items()})
    subprocess.run(onevent, env=env, check=True)

event(player_event="session_connected", user_name="iemand")
event(player_event="session_client_changed", client_name="Telefoon van Sam")
event(player_event="track_changed", name="Bohemian Rhapsody", artists="Queen\nFreddie", album="A Night at the Opera",
      covers="https://i.scdn.co/image/groot\nhttps://i.scdn.co/image/klein")
event(player_event="playing")
event(player_event="volume_changed", volume="32767")
time.sleep(60)
"""


def _fake_spotify(tmp_path):
    from radio_os import spotify as SP
    fake = tmp_path / "librespot"
    fake.write_text(FAKE_LIBRESPOT)
    fake.chmod(0o755)
    event = os.path.join(LIB, "spotify-event")
    return SP.Spotify(str(tmp_path / "events.jsonl"), str(tmp_path / "cache"), log_path=str(tmp_path / "sp.log"),
                      binary=str(fake), event_cmd=f"python3 {event}")


def _until(cond, step=None, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if step:
            step()
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_spotify_events(tmp_path):
    sp = _fake_spotify(tmp_path)
    assert sp.available and not sp.active
    sp.start()
    try:
        started = []
        assert _until(lambda: sp.volume is not None, lambda: started.append(sp.poll()))
        assert any(started) and sp.active and sp.playing
        assert (sp.title, sp.artists, sp.client) == ("Bohemian Rhapsody", "Queen, Freddie", "Telefoon van Sam")
        assert sp.cover == "https://i.scdn.co/image/groot" and sp.volume == 50
        sp.handle({"player_event": "paused"})
        assert sp.active and not sp.playing
        sp.handle({"player_event": "session_disconnected"})
        assert not sp.active
    finally:
        sp.stop()
    assert not sp.running()


def test_spotify_in_app(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(SYS, "set_stream_volume", lambda binary, pct: calls.append((binary, pct)) or True)
    app = make_app()
    app.play_station(app.lib.stations[0])
    app.spotify = _fake_spotify(tmp_path)
    app.spotify.start()
    try:
        assert _until(lambda: app.spotify.active and app.spotify.volume is not None, app.step)
        # de radio maakt plaats; het scherm toont het nummer van Spotify
        assert app.player.want_url is None
        np = app.now_playing()
        assert np["spotify"] and np["name"] == "Bohemian Rhapsody" and np["title"] == "Queen, Freddie"
        assert "via Telefoon van Sam" in np["status"][0]
        assert _until(lambda: ("librespot", 70) in calls, app.step)
        app.change_volume(-10)
        assert app.lib.state["spotify_volume"] == 60 and app.volume() == 60
        assert _until(lambda: ("librespot", 60) in calls, app.step)
        home = ui.HomeScreen(app)
        app.push(home)
        app.step()
        app.pop()
        row = [r for r in ui.SettingsScreen(app).rows() if r["label"] == "Spotify"][0]
        assert row["sub"].startswith("Speelt: Bohemian Rhapsody")
        # een zender kiezen stopt Spotify (librespot start opnieuw, klaar voor de volgende keer)
        old = app.spotify.proc.pid
        app.play_station(app.lib.stations[1])
        assert not app.spotify.active and app.player.want_url and app.spotify.proc.pid != old
        # uitzetten via de instellingen
        app.toggle_spotify()
        assert not app.spotify.running() and app.lib.state["spotify"] is False
        app.toggle_spotify()
        assert app.spotify.running()
    finally:
        app.spotify.stop()
        app.lib.state["spotify"] = True
        app.lib.save_state()


def test_spotify_refused_tracks(tmp_path):
    """Spotify weigert de nummers (librespot #1649): niet door de wachtrij laten springen."""
    sp = _fake_spotify(tmp_path)
    sp.handle({"player_event": "session_connected"})
    for i in range(3):
        sp.handle({"player_event": "unavailable"}, now=100 + i)
    assert sp.take_problem() is None
    sp.handle({"player_event": "unavailable"}, now=103)
    assert "Wacht een paar minuten" in sp.take_problem() and sp.take_problem() is None
    sp.handle({"player_event": "playing"})
    assert sp.problem is None
    sp.handle({"player_event": "audio_key_unavailable"})
    assert sp.take_problem() and not sp.playing


def test_spotify_refused_in_app(tmp_path):
    import json
    app = make_app()
    app.spotify = _fake_spotify(tmp_path)
    app.spotify.start()
    try:
        assert _until(lambda: app.spotify.active, app.step)
        old = app.spotify.proc.pid
        with open(app.spotify.events_path, "a") as f:
            f.write(json.dumps({"player_event": "audio_key_unavailable"}) + "\n")
        assert _until(lambda: app.dialog is not None, app.step)
        assert app.dialog.title == "Spotify speelt niet" and app.spotify.proc.pid != old
        app.dialog = None
        scr = ui.SpotifyScreen(app)
        app.push(scr)
        app.step()
        labels = [r["label"] for r in scr.rows()]
        assert labels[0] == "Spotify aan" and "Probleem" in labels
    finally:
        app.spotify.stop()


def _http(app, method, path, body=None, cookie=None, radio_header=True):
    """Verzoek aan de webpagina van de radio; de hoofdlus draait ondertussen door (zoals echt)."""
    import http.client
    import json
    import threading
    out = {}

    def go():
        c = http.client.HTTPConnection("127.0.0.1", app.remote.port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if radio_header:
            headers["X-Radio"] = "1"
        if cookie:
            headers["Cookie"] = cookie
        c.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        data = r.read()
        out["status"], out["cookie"] = r.status, r.getheader("Set-Cookie")
        try:
            out["json"] = json.loads(data)
        except ValueError:
            out["text"] = data.decode("utf-8", "replace")
    t = threading.Thread(target=go)
    t.start()
    while t.is_alive():
        app.step()
        t.join(0.02)
    return out


def test_remote_control(monkeypatch):
    monkeypatch.delenv("RADIO_NO_REMOTE")
    app = make_app()
    assert app.remote and app.remote.port
    try:
        page = _http(app, "GET", "/")
        assert page["status"] == 200 and "Radio OS" in page["text"]
        assert _http(app, "GET", "/api/state")["status"] == 401                 # nog niet gekoppeld
        code = app.remote.new_code()
        assert _http(app, "POST", "/api/pair", {"code": code}, radio_header=False)["status"] == 403
        assert _http(app, "POST", "/api/pair", {"code": "000000" if code != "000000" else "111111"})["status"] == 403
        r = _http(app, "POST", "/api/pair", {"code": code})
        assert r["status"] == 200 and "HttpOnly" in r["cookie"]
        cookie = r["cookie"].split(";")[0]
        st = _http(app, "GET", "/api/state", cookie=cookie)["json"]
        assert st["version"] == ui.VERSION and len(st["stations"]) == len(app.lib.stations)
        assert st["accent"].startswith("#") and st["outputs"][0]["name"] == "Deze radio"

        def cmd(**kw):
            return _http(app, "POST", "/api/cmd", kw, cookie=cookie)["json"]
        cmd(cmd="play", index=1)
        assert app.current_url == app.lib.stations[1]["url"]
        cmd(cmd="volume", value=35)
        assert app.player.volume == 35
        cmd(cmd="sleep", minutes=30)
        assert app.sleep_until and _http(app, "GET", "/api/state", cookie=cookie)["json"]["sleep_step"] == 30
        cmd(cmd="toggle")
        assert app.player.paused
        cmd(cmd="preset", key="nacht")
        assert app.sound_preset() == "nacht"
        assert not cmd(cmd="custom", name="X", url="geen adres")["ok"]
        r = cmd(cmd="custom", name="Mijn zender", url="https://stream.example/live.mp3")
        assert r["ok"] and app.lib.stations[-1]["name"] == "Mijn zender"
        cmd(cmd="remove", index=len(app.lib.stations) - 1)
        assert app.lib.stations[-1]["name"] != "Mijn zender"
        assert cmd(cmd="bestaat-niet")["ok"] is False
        # gekoppelde telefoon blijft gekoppeld na een herstart van de radio
        assert len(S.Library().state["remote_tokens"]) == 1
        app.remote.unpair_all()
        assert _http(app, "GET", "/api/state", cookie=cookie)["status"] == 401
        # het scherm op de radio toont een QR-code met het adres en de code
        app.ip = "192.168.1.5"
        scr = ui.RemoteScreen(app)
        app.push(scr)
        app.step()
        assert scr.qr and scr._qr_for == f"http://192.168.1.5:{app.remote.port}/?code={scr.code}"
        row = [r for r in ui.SettingsScreen(app).rows() if r["label"] == "Bediening via telefoon"][0]
        assert "192.168.1.5" in row["sub"]
        app.toggle_remote()
        assert app.remote is None and app.lib.state["remote"] is False
    finally:
        if app.remote:
            app.remote.close()
        app.lib.state.update(remote=True, remote_tokens=[], sound="normaal")
        app.lib.save_state()


def test_remote_wrong_codes_lock():
    from radio_os import remote as RM

    class Api:
        pass
    r = RM.Remote(Api(), ports=(0,))
    try:
        code = r.new_code()
        for _ in range(RM.MAX_TRIES):
            assert r.pair("x") is None
        assert r.pair(code) is None          # te vaak fout: eerst een nieuwe code nodig
        assert r.pair(r.new_code())
    finally:
        r.close()


def test_pause_like_preset():
    app = make_app()
    app.play_station(app.lib.stations[0])
    assert app.play_icon() == "pause"
    app.toggle_play()
    assert app.player.paused and app.player.want_url and app.play_icon() == "play"
    assert app.now_playing()["status"][0].startswith("Gepauzeerd")
    app.toggle_play()
    assert not app.player.paused
    app.player.behind = 95
    assert app.can_go_live() and "1:35 achter live" in app.now_playing()["status"][0]
    # nummer bewaren
    app.player.title = "Doe Maar - De Bom"
    assert app.song_title() == "Doe Maar - De Bom" and not app.is_liked(app.song_title())
    app.like_current()
    assert app.is_liked("Doe Maar - De Bom") and S.load_liked()[-1]["station"] == app.lib.stations[0]["name"]
    app.like_current()
    assert len(app.liked) == 1                                   # niet dubbel
    scr = ui.LikedScreen(app)
    assert scr.rows()[0]["label"] == "Doe Maar - De Bom"
    app.unlike(scr.rows()[0]["index"])
    assert app.liked == [] and S.load_liked() == []
    # klankstanden
    app.next_preset()
    assert app.sound_preset() == "bas" and app.local_player.af == ui.P.PRESETS["bas"][1]
    assert make_app().local_player.af == ui.P.PRESETS["bas"][1]  # blijft na een herstart
    app.set_preset("normaal")
    assert app.local_player.af == ""
    app.player.stop()


def test_custom_station_and_genres(monkeypatch):
    assert S.custom_station("A", "ftp://x") is None and S.custom_station("", "https://radio.nl/s.mp3")["name"] == "radio.nl"
    app = make_app()
    manage = ui.ManageScreen(app)
    app.push(manage)
    manage.tap_row(0, manage.rows()[0], (5, 5), pygame.Rect(0, 0, 500, 50))
    assert isinstance(app.screen, ui.TextInputScreen)

    def enter(text):
        app.screen.value = text
        app.screen.submit()
    enter("geen adres")                                         # fout: opnieuw vragen met uitleg
    assert isinstance(app.screen, ui.TextInputScreen) and app.screen.note
    enter("https://stream.example/eigen.mp3")
    assert app.screen.title == "Naam van de zender"
    enter("Eigen Zender")
    assert app.screen is manage
    assert app.lib.stations[-1] == {"name": "Eigen Zender", "url": "https://stream.example/eigen.mp3",
                                    "info": "Eigen zender"}
    app.lib.remove(len(app.lib.stations) - 1)
    # genres
    monkeypatch.setattr(S, "by_tag", lambda tag: [{"name": f"{tag} FM", "url": f"http://{tag}", "info": ""}])
    while len(app.stack) > 1:
        app.pop()
    search = ui.SearchScreen(app)
    app.push(search)
    search.btn_genres.action()
    genres = app.screen
    assert isinstance(genres, ui.GenreScreen) and genres.rows()[3]["label"] == "Jazz"
    genres.tap_row(3, genres.rows()[3], (5, 5), pygame.Rect(0, 0, 500, 50))
    assert app.screen is search
    assert _until(lambda: search.results, app.step) and search.results[0]["name"] == "jazz FM"


def test_ai_radio_texts():
    import datetime as dt
    import random
    from radio_os import airadio as AI
    from radio_os import weather as W
    t = dt.datetime(2026, 12, 15, 14, 21)
    assert AI.spoken_time(t) == "tien voor half drie" and AI.greeting(t) == "Goedemiddag"
    assert AI.spoken_time(dt.datetime(2026, 1, 1, 23, 58)) == "twaalf uur"
    assert AI.greeting(dt.datetime(2026, 1, 1, 7, 0)) == "Goedemorgen"
    assert AI.song_words("Queen - Bohemian Rhapsody") == "Bohemian Rhapsody van Queen"
    assert AI.degrees(-1.2) == "min 1 graad" and AI.degrees(8.4) == "8 graden"
    rain = [("15:00", 0.0), ("15:15", 0.4), ("15:30", 1.1)]
    assert "rond 15:15 begint het te regenen" in AI.rain_words(rain)
    assert AI.rain_words([("15:00", 0.5), ("15:15", 0.0)]) == "Het regent nu, rond 15:15 wordt het droog."
    cfg = AI.config({})
    sc = AI.Script(cfg, random.Random(1))
    news = [{"title": "Kabinet presenteert woonplannen", "summary": "Er komen 100.000 huizen bij. Meer volgt."},
            {"title": "Storm op komst", "summary": ""}]
    text = sc.news(dt.datetime(2026, 12, 15, 15, 1), news, "de NOS", "Het weer nu: regen, 6 graden.")
    assert text.startswith("Het is drie uur. Het nieuws, van de NOS.")
    assert "Er komen 100.000 huizen bij." in text and "Meer volgt" not in text and "Het weer." in text
    link = sc.link(t, "Queen - Bohemian Rhapsody", "Doe Maar - De Bom", {}, W.describe, False)
    assert "Bohemian Rhapsody van Queen" in link and "De Bom van Doe Maar" in link
    assert "Radio OS FM" in sc.intro(t, "")


def test_ai_radio_schedule():
    import datetime as dt
    import random
    import tempfile
    from radio_os import airadio as AI
    ai = AI.AIRadio(AI.config({}), tempfile.mkdtemp(), voice=object(), rng=random.Random(2))
    t = dt.datetime(2026, 12, 15, 14, 12)
    assert ai.due(t) == "intro"
    ai.done("intro", t)
    assert ai.due(t + dt.timedelta(minutes=1)) is None
    for title in ("A - 1", "B - 2", "C - 3", "D - 4"):
        ai.song_changed(title)
    assert ai.songs == 3 and ai.prev_title == "C - 3" and ai.title == "D - 4"
    assert ai.due(t + dt.timedelta(minutes=5)) is None             # te kort na de vorige keer
    assert ai.due(t + dt.timedelta(minutes=11)) == "link"
    ai.done("link", t + dt.timedelta(minutes=11))
    assert ai.due(dt.datetime(2026, 12, 15, 14, 31)) == "headlines"
    ai.done("headlines", dt.datetime(2026, 12, 15, 14, 31))
    assert ai.due(dt.datetime(2026, 12, 15, 14, 33)) is None
    assert ai.due(dt.datetime(2026, 12, 15, 15, 0)) == "news"
    ai.done("news", dt.datetime(2026, 12, 15, 15, 0))
    assert ai.due(dt.datetime(2026, 12, 15, 15, 3)) is None
    # zender zonder titels: na een tijdje toch iets zeggen
    assert ai.due(dt.datetime(2026, 12, 15, 15, 26)) == "link"
    ai.cfg["news"] = False
    assert ai.due(dt.datetime(2026, 12, 15, 16, 0)) == "link"


def test_ai_radio_sound(tmp_path):
    import wave
    from radio_os import airadio as AI

    class FakeVoice:
        def synth(self, text, out):
            with wave.open(out, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(AI.RATE)
                w.writeframes(b"\x00\x00" * AI.RATE)
            return out
    ai = AI.AIRadio(AI.config({}), str(tmp_path), voice=FakeVoice())
    wav = ai.make("news", "Het nieuws.")
    with wave.open(wav) as w:
        assert w.getnframes() > AI.RATE * 1.5                     # jingle + tekst


def test_ai_radio_in_app(tmp_path, monkeypatch):
    import wave
    from radio_os import airadio as AI

    class FakeVoice:
        def __init__(self, key="ronnie"):
            self.key = key
            self.texts = []

        def synth(self, text, out):
            self.texts.append(text)
            with wave.open(out, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(AI.RATE)
                w.writeframes(b"\x00\x00" * 2000)
            return out
    monkeypatch.setattr(AI, "Voice", FakeVoice)
    monkeypatch.setattr(ui.NEWS, "fetch", lambda key: [{"title": "Testnieuws", "summary": "Iets gebeurd."}])
    app = make_app()
    i = app.lib.index_of(AI.URL)
    assert i >= 0 and app.lib.stations[i]["name"] == "Radio OS FM"         # één keer in de zenders gezet
    app.lib.state["ai"] = {"news": False, "half": False}   # anders hangt de test af van de klok (nieuws om :00)
    app.play_station(app.lib.stations[i])
    assert app.ai and app.player.want_url == app.ai.music["url"] and not AI.is_ai(app.player.want_url)
    app.ai.speech_cmd = lambda wav, vol: ["python3", "-c", "import time; time.sleep(0.4)"]
    # opening: muziek pauzeert, presentator praat, daarna gaat de muziek verder
    assert _until(lambda: app.ai_talking == "intro", app.step)
    assert app.player.paused and "aan het woord" in app.now_playing()["status"][0]
    assert "Radio OS FM" in app.ai.voice.texts[0]
    assert _until(lambda: app.ai_talking is None and not app.player.paused, app.step)
    assert app.now_playing()["name"] == "Radio OS FM" and "muziek van" in app.now_playing()["status"][0]
    # instellingen: naam en praten
    scr = ui.AIRadioScreen(app)
    scr.change(name="Jespers FM", talk="veel")
    assert app.lib.stations[i]["name"] == "Jespers FM" and app.ai.cfg["talk"] == "veel"
    assert app.now_playing()["name"] == "Jespers FM"
    # tussen de nummers
    app.player.title = "Queen - Bohemian Rhapsody"
    app.step()
    app.player.title = "Doe Maar - De Bom"
    app.step()
    app.player.title = "Golden Earring - Radar Love"
    app.ai.last_talk -= __import__("datetime").timedelta(minutes=10)
    assert _until(lambda: app.ai_talking == "link", app.step)
    assert "Radar Love van Golden Earring" in app.ai.voice.texts[-1]
    # onderbreken met de pauzeknop, daarna weer verder
    app.toggle_play()
    assert app.ai_talking is None and app.player.paused
    app.toggle_play()
    assert not app.player.paused
    # een andere zender: de AI-radio stopt
    other = app.lib.stations[(i + 2) % len(app.lib.stations)]
    app.play_station(other)
    assert app.ai is None and app.current_url == other["url"]
    # weer terug, en uit via de slaaptimer
    app.play_station(app.lib.stations[i])
    app.sleep_until = 1
    app.step()
    assert app.ai is None and app.player.want_url is None
    app.lib.state["ai"] = None
    app.lib.save_state()
    app.lib.stations[i]["name"] = "Radio OS FM"
    app.lib.save_stations()


def test_ai_radio_mix_schedule():
    import datetime as dt
    import random
    import tempfile
    from radio_os import airadio as AI
    cfg = AI.config({"ai": {"mix": [{"type": "station", "url": "http://a", "name": "Zender A"},
                                    {"type": "genre", "tag": "jazz", "name": "Jazz"},
                                    {"type": "station", "url": "http://weg", "name": "Bestaat niet meer"}],
                            "switch": 2}})
    sources = AI.mix_sources(cfg, [{"name": "Zender A", "url": "http://a"}])
    assert [s["name"] for s in sources] == ["Zender A", "Jazz"]          # verdwenen zender valt weg
    assert AI.mix_sources(AI.config({}), [], {"name": "B", "url": "http://b"})[0]["name"] == "B"
    ai = AI.AIRadio(cfg, tempfile.mkdtemp(), voice=object(), rng=random.Random(3))
    ai.sources = sources
    t = dt.datetime(2026, 12, 15, 14, 10)
    ai.done("intro", t)
    for title in ("A - 1", "B - 2", "C - 3"):
        ai.song_changed(title)
    assert ai.on_source == 2
    assert ai.due(t + dt.timedelta(minutes=2)) == "link" and ai.switching
    text = ai.text("link", t + dt.timedelta(minutes=2))
    assert "Jazz" in text and "2 van B" in text
    ai.on_switched(t + dt.timedelta(minutes=2), "http://jazz1")
    assert ai.source_index == 1 and ai.on_source == 0 and ai.title is None and ai.recent_urls == ["http://jazz1"]
    assert ai.next_source()["name"] == "Zender A"
    # genre: een populaire zender kiezen, liefst niet net gehoord
    res = [{"name": "J1", "url": "http://jazz1"}, {"name": "J2", "url": "http://jazz2"}]
    assert AI.pick_station(res, ["http://jazz1"])["name"] == "J2"
    assert AI.pick_station([], []) is None


def test_ai_radio_mix_in_app(monkeypatch):
    import wave
    from radio_os import airadio as AI

    class FakeVoice:
        def __init__(self, key="ronnie"):
            self.texts = []

        def synth(self, text, out):
            self.texts.append(text)
            with wave.open(out, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(AI.RATE)
                w.writeframes(b"\x00\x00" * 1000)
            return out
    monkeypatch.setattr(AI, "Voice", FakeVoice)
    monkeypatch.setattr(ui.NEWS, "fetch", lambda key: [])
    monkeypatch.setattr(S, "by_tag", lambda tag: [{"name": "Jazz FM", "url": "http://jazzfm", "info": ""}])
    app = make_app()
    first = app.lib.stations[2]
    scr = ui.AIRadioScreen(app)
    app.push(scr)
    mix = ui.MixScreen(app, scr)
    app.push(mix)
    assert mix.rows()[1]["label"] == "Nog geen mix"
    mix.set_mix([{"type": "station", "url": first["url"], "name": first["name"]},
                 {"type": "genre", "tag": "jazz", "name": "Jazz"}])
    labels = [r["label"] for r in mix.rows()]
    assert first["name"] in labels and "Jazz" in labels
    mix.rows()[0]["action"]()                                             # wisselen na 5 nummers
    assert AI.config(app.lib.state)["switch"] == 5
    scr.change(switch=2, news=False, half=False)
    app.play_station(app.lib.stations[app.lib.index_of(AI.URL)])
    assert app.player.want_url == first["url"] and app.ai.music["name"] == first["name"]
    app.ai.speech_cmd = lambda wav, vol: ["python3", "-c", "import time; time.sleep(0.2)"]
    assert _until(lambda: app.ai.started and not app.ai_talking and not app.player.paused, app.step)
    for title in ("A - Een", "B - Twee", "C - Drie"):
        app.player.title = title
        app.step()
    app.ai.last_talk -= __import__("datetime").timedelta(minutes=2)
    assert _until(lambda: app.ai_talking == "link", app.step)
    assert "Jazz" in app.ai.voice.texts[-1]
    # na het praatje komt de muziek van een jazzzender
    assert _until(lambda: app.player.want_url == "http://jazzfm", app.step)
    assert app.ai.music["name"] == "Jazz · Jazz FM" and "Jazz · Jazz FM" in app.now_playing()["status"][0]
    app.stop_ai()
    app.player.stop()
    app.lib.state["ai"] = None
    app.lib.save_state()


def test_composer(tmp_path):
    import random
    import wave
    from radio_os import composer as C
    assert C.available()
    info = C.write(str(tmp_path / "stuk.wav"), seed=3, style="lofi", seconds=20)
    assert info["style"] == "lofi" and info["title"] and 18 <= info["seconds"] <= 30
    with wave.open(info["path"]) as w:
        assert w.getnchannels() == 2 and w.getframerate() == C.SR
        data = w.readframes(w.getnframes())
    assert max(abs(int.from_bytes(data[i:i + 2], "little", signed=True)) for i in range(0, len(data), 2002)) > 3000
    a = C.write(str(tmp_path / "a.wav"), seed=1, style="mix", seconds=12)
    b = C.write(str(tmp_path / "b.wav"), seed=2, style="mix", seconds=12)
    assert open(a["path"], "rb").read() != open(b["path"], "rb").read()      # elk stuk is nieuw
    titles = {C.title(random.Random(i)) for i in range(30)}
    assert len(titles) > 20


def test_all_ai_radio(monkeypatch):
    import wave
    from radio_os import airadio as AI
    from radio_os import composer as C

    class FakeVoice:
        def __init__(self, key="ronnie"):
            self.texts = []

        def synth(self, text, out):
            self.texts.append(text)
            with wave.open(out, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(AI.RATE)
                w.writeframes(b"\x00\x00" * 1000)
            return out
    monkeypatch.setattr(AI, "Voice", FakeVoice)
    monkeypatch.setattr(ui.NEWS, "fetch", lambda key: [])
    real_write = C.write
    monkeypatch.setattr(C, "write", lambda path, seed=None, style="lofi", seconds=150:
                        real_write(path, seed, style, 10))                     # korte stukken in de test
    assert AI.song_words("AI-componist - Regen op het raam") == "Regen op het raam, van onze AI-componist"
    app = make_app()
    scr = ui.AIRadioScreen(app)
    row = [r for r in scr.rows() if r["label"].startswith("Alles AI")][0]
    assert row["label"].endswith("uit")
    row["action"]()
    scr.change(news=False, half=False)
    cfg = AI.config(app.lib.state)
    assert AI.all_ai(cfg) and cfg["mix"] == [{"type": "composer", "style": "mix"}]
    app.play_station(app.lib.stations[app.lib.index_of(AI.URL)])
    app.ai.speech_cmd = lambda wav, vol: ["python3", "-c", "import time; time.sleep(0.2)"]
    # het eerste stuk wordt gemaakt en gespeeld, met een titel
    assert _until(lambda: app.player.want_url and app.player.want_url.endswith(".wav"), app.step)
    first = app.player.want_url
    assert app.player.title.startswith("AI-componist - ") and app.ai.music["name"] == "AI-componist"
    assert _until(lambda: app.ai.started and not app.ai_talking, app.step)
    assert _until(lambda: getattr(app.ai, "next_track", None), app.step)   # volgende stuk staat al klaar
    # stuk afgelopen: het volgende begint meteen
    app.player.ended = True
    app.step()
    assert app.player.want_url != first and app.player.want_url.endswith(".wav")
    # na een paar stukken kondigt de presentator aan
    for _ in range(3):
        app.player.ended = True
        assert _until(lambda: not app.player.ended and app.ai.title == app.player.title, app.step)
    app.ai.last_talk -= __import__("datetime").timedelta(minutes=12)
    app.player.ended = True
    assert _until(lambda: app.ai_talking == "link", app.step)
    assert "van onze AI-componist" in app.ai.voice.texts[-1]
    app.stop_ai()
    app.player.stop()
    app.lib.state["ai"] = None
    app.lib.save_state()

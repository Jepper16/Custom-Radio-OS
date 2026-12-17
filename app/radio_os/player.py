"""Audiospeler: een langlopend mpv-proces dat via de JSON-IPC-socket bestuurd wordt."""

import json
import logging
import os
import queue
import shutil
import socket
import subprocess
import threading
import time

log = logging.getLogger("radio.player")

# Toestanden die de UI toont
STOPPED = "stopped"
CONNECTING = "connecting"
PLAYING = "playing"
PAUSED = "paused"
BUFFERING = "buffering"
ERROR = "error"

# Wachttijden (seconden) tussen herverbindpogingen als een stream wegvalt
RETRY_DELAYS = [2, 3, 5, 10, 20, 30]

# Klankstanden: mpv-geluidsfilters (ffmpeg)
PRESETS = {
    "normaal": ("Normaal", ""),
    "bas": ("Meer bas", "lavfi=[bass=g=7:f=110]"),
    "spraak": ("Spraak", "lavfi=[highpass=f=150,lowpass=f=6500,equalizer=f=2500:t=q:w=1:g=4]"),
    "nacht": ("Nacht · harde stukken zachter",
              "lavfi=[acompressor=threshold=0.125:ratio=6:attack=20:release=250:makeup=2]"),
}
PRESET_ORDER = ["normaal", "bas", "spraak", "nacht"]
BEHIND_LIVE = 8      # zoveel seconden of meer achter: 'Live'-knop tonen


class Player:
    def __init__(self, socket_path, volume=60):
        self.socket_path = socket_path
        self.volume = int(volume)
        self.state = STOPPED
        self.title = ""          # 'Nu speelt'-tekst uit de stream (ICY-metadata)
        self.error = ""
        self.want_url = None     # de stream die we willen horen (None = stil)
        self.paused = False      # gepauzeerd: mpv blijft de stream bufferen (verder luisteren/terugspoelen)
        self.behind = 0.0        # seconden achter live (door pauzeren of terugspoelen)
        self.af = ""             # geluidsfilter van de klankstand
        self.ended = False       # een bestand (stuk van de AI-componist) is afgelopen
        self.can_pause = True
        self._proc = None
        self._sock = None
        self._lock = threading.Lock()
        self._events = queue.Queue()
        self._retry_index = 0
        self._retry_at = None
        self._req_id = 0
        self.available = shutil.which("mpv") is not None
        if not self.available:
            self.error = "mpv is niet geïnstalleerd"

    # ------------------------------------------------------------ mpv beheer
    def _start_mpv(self):
        if not self.available:
            return False
        try:
            os.unlink(self.socket_path)
        except FileNotFoundError:
            pass
        cmd = [
            "mpv",
            "--idle=yes",
            "--no-video",
            "--no-terminal",
            "--no-config",
            "--audio-display=no",
            f"--input-ipc-server={self.socket_path}",
            f"--volume={self.volume}",
            "--volume-max=100",
            "--cache=yes",
            # ruime buffer: bij pauzeren loopt de stream door, terugspoelen kan tot ~10 minuten
            "--cache-secs=1200",
            "--demuxer-max-bytes=48MiB",
            "--demuxer-max-back-bytes=24MiB",
            "--network-timeout=15",
            "--stream-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
            "--user-agent=RadioOS/1.0",
        ]
        # extra mpv-opties, bijv. RADIO_MPV_EXTRA="--audio-device=alsa/hdmi"
        if self.af:
            cmd.append(f"--af={self.af}")
        cmd += os.environ.get("RADIO_MPV_EXTRA", "").split()
        log.info("mpv starten")
        self._proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
        for _ in range(100):
            if os.path.exists(self.socket_path):
                try:
                    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    s.connect(self.socket_path)
                    self._sock = s
                    break
                except OSError:
                    pass
            time.sleep(0.05)
        if self._sock is None:
            log.error("kan niet verbinden met mpv")
            return False
        threading.Thread(target=self._reader, args=(self._sock,), daemon=True).start()
        self._command("observe_property", 1, "metadata")
        self._command("observe_property", 2, "paused-for-cache")
        self._command("observe_property", 3, "media-title")
        self._command("observe_property", 4, "demuxer-cache-duration")
        return True

    def _ensure_running(self):
        if self._proc is not None and self._proc.poll() is None and self._sock:
            return True
        self._close_socket()
        return self._start_mpv()

    def _close_socket(self):
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None

    def _command(self, *args):
        if not self._sock:
            return
        with self._lock:
            self._req_id += 1
            msg = json.dumps({"command": list(args), "request_id": self._req_id}) + "\n"
            try:
                self._sock.sendall(msg.encode("utf-8"))
            except OSError as exc:
                log.warning("mpv-commando mislukt: %s", exc)
                self._close_socket()

    def _reader(self, sock):
        buf = b""
        while True:
            try:
                data = sock.recv(65536)
            except OSError:
                break
            if not data:
                break
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    self._events.put(json.loads(line))
                except ValueError:
                    pass
        self._events.put({"event": "_disconnected"})

    # --------------------------------------------------------------- publiek
    def play(self, url, name=None):  # name: alleen gebruikt door de Sonos-speler
        self.want_url = url
        self.title = ""
        self.error = ""
        self._retry_index = 0
        self._retry_at = None
        self.paused, self.behind = False, 0.0
        self.ended = False
        if not self._ensure_running():
            self.state = ERROR
            self.error = self.error or "Speler kon niet starten"
            return
        self.state = CONNECTING
        self.paused, self.behind = False, 0.0
        self._command("loadfile", url, "replace")
        self._command("set_property", "pause", False)

    def stop(self):
        self.want_url = None
        self._retry_at = None
        self.state = STOPPED
        self.title = ""
        self.paused, self.behind = False, 0.0
        self._command("stop")

    @property
    def is_file(self):
        return bool(self.want_url) and not self.want_url.startswith(("http://", "https://"))

    def pause(self):
        """Pauzeren; de stream wordt doorgebufferd, zodat je daarna verder luistert waar je was."""
        if self.want_url and not self.paused:
            self.paused = True
            self.state = PAUSED
            self._command("set_property", "pause", True)

    def resume(self):
        if self.want_url and self.paused:
            self.paused = False
            self.state = PLAYING
            self._command("set_property", "pause", False)

    def rewind(self, seconds=30):
        """Terugspoelen in wat al binnen is (blijft binnen de buffer)."""
        if self.want_url:
            self._command("seek", -abs(seconds), "relative")
            self.behind += abs(seconds)

    def go_live(self):
        """Terug naar live: de stream opnieuw openen."""
        if self.want_url:
            self.play(self.want_url)

    def set_filter(self, af):
        self.af = af or ""
        self._command("set_property", "af", self.af)

    def set_volume(self, vol):
        self.volume = max(0, min(100, int(vol)))
        self._command("set_property", "volume", self.volume)

    def shutdown(self):
        self._command("quit")
        if self._proc:
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    def update(self):
        """Elke frame aanroepen vanuit de UI-thread: verwerkt mpv-gebeurtenissen."""
        while True:
            try:
                ev = self._events.get_nowait()
            except queue.Empty:
                break
            self._handle(ev)
        if self.want_url and self._retry_at and time.monotonic() >= self._retry_at:
            self._retry_at = None
            url = self.want_url
            idx = self._retry_index
            self.play(url)
            self._retry_index = idx
        if self.want_url and self._proc is not None and self._proc.poll() is not None:
            log.warning("mpv is gestopt, opnieuw starten")
            self._proc = None
            self._schedule_retry("Speler opnieuw gestart")

    def _schedule_retry(self, reason):
        delay = RETRY_DELAYS[min(self._retry_index, len(RETRY_DELAYS) - 1)]
        self._retry_index += 1
        self._retry_at = time.monotonic() + delay
        self.state = ERROR
        self.error = f"{reason} – opnieuw proberen over {delay} s"

    def _handle(self, ev):
        name = ev.get("event")
        if name == "property-change":
            prop, data = ev.get("name"), ev.get("data")
            if prop == "metadata" and isinstance(data, dict):
                lower = {k.lower(): v for k, v in data.items()}
                t = lower.get("icy-title") or lower.get("title") or ""
                if t.strip() and t.strip() not in ("-", " - "):
                    self.title = t.strip()
            elif prop == "demuxer-cache-duration" and isinstance(data, (int, float)):
                # wat er al binnen is maar nog niet gespeeld: zo ver zit je achter live
                # (niet bij een bestand: dat is in één keer binnen)
                self.behind = float(data) if data > BEHIND_LIVE and not self.is_file else 0.0
            elif prop == "paused-for-cache" and self.want_url:
                if data is True:
                    self.state = BUFFERING
                elif data is False and self.state == BUFFERING:
                    self.state = PAUSED if self.paused else PLAYING
        elif name == "playback-restart" and self.want_url:
            self.state = PAUSED if self.paused else PLAYING
            self.error = ""
            self._retry_index = 0
        elif name == "end-file":
            reason = ev.get("reason")
            if self.want_url and self.is_file and reason == "eof":
                self.ended = True          # de app kiest het volgende stuk
                self.state = STOPPED
            elif self.want_url and reason in ("error", "eof"):
                msg = "Stream onderbroken" if reason == "eof" else "Kan stream niet openen"
                self._schedule_retry(msg)
        elif name == "_disconnected":
            self._close_socket()

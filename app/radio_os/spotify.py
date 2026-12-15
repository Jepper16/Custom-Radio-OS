"""Spotify Connect: de radio verschijnt als luidspreker in de Spotify-app (Premium nodig).

Het afspelen doet librespot (een open-source Spotify Connect-ontvanger). Inloggen gebeurt via de
telefoon die de radio kiest; op de radio zelf is geen account nodig. librespot meldt elk bericht
(nummer, spelen, pauze, volume) via het script 'spotify-event', dat er een JSON-regel van maakt in
een bestand dat de app bijhoudt.
"""

import json
import logging
import os
import shutil
import signal
import subprocess
import time

log = logging.getLogger("radio.spotify")

LIB = "/usr/lib/radio-os"
DEVICE_NAME = "Radio OS"
RESTART_AFTER = (5, 15, 60, 300)   # seconden wachten na een crash (steeds langer)
SKIP_LIMIT = (4, 20)               # zoveel onspeelbare nummers binnen zoveel seconden: stoppen
LOG_MAX = 256 * 1024
REFUSED = ("Spotify geeft de nummers nu niet vrij voor deze luidspreker. Wacht een paar minuten "
           "en probeer het dan opnieuw.")


def find_binary():
    for path in (os.path.join(LIB, "librespot"), shutil.which("librespot")):
        if path and os.access(path, os.X_OK):
            return path
    return None


def kill_stale(comm, proc="/proc"):
    """Een achtergebleven librespot van een vorige app-start (zelfde gebruiker) stoppen; die zou de
    naam en poort bezet houden."""
    uid = os.getuid()
    for pid in os.listdir(proc):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            with open(os.path.join(proc, pid, "comm")) as f:
                if f.read().strip() != comm[:15]:
                    continue
            if os.stat(os.path.join(proc, pid)).st_uid != uid:
                continue
            os.kill(int(pid), signal.SIGTERM)
            log.info("oude %s (pid %s) gestopt", comm, pid)
        except (OSError, ValueError):
            pass


class Spotify:
    def __init__(self, events_path, cache_dir, log_path=None, binary=None, event_cmd=None, name=DEVICE_NAME):
        self.binary = binary if binary is not None else find_binary()
        self.event_cmd = event_cmd or os.path.join(LIB, "spotify-event")
        self.events_path = events_path
        self.cache_dir = cache_dir
        self.log_path = log_path
        self.name = name
        self.proc = None
        self.crashes = 0
        self.restart_at = None
        self._offset = 0
        self.problem = None          # melding voor het scherm (bijv. nummers geweigerd)
        self.problem_new = False
        self._unavailable = []
        self.reset()

    @property
    def available(self):
        return bool(self.binary)

    def reset(self):
        self.connected = False
        self.playing = False
        self.paused = False
        self.title = ""
        self.artists = ""
        self.album = ""
        self.cover = ""
        self.client = ""
        self.volume = None

    @property
    def active(self):
        """Er is een nummer van Spotify (aan het spelen of gepauzeerd)."""
        return self.connected and bool(self.title) and (self.playing or self.paused)

    # ------------------------------------------------------------ proces
    def command(self):
        return [self.binary, "--name", self.name, "--device-type", "speaker", "--backend", "pulseaudio",
                "--bitrate", "320", "--initial-volume", "100", "--cache", self.cache_dir,
                "--disable-audio-cache", "--onevent", self.event_cmd, "--quiet"]

    def start(self):
        if not self.available or self.running():
            return
        kill_stale(os.path.basename(self.binary))
        os.makedirs(self.cache_dir, exist_ok=True)
        with open(self.events_path, "w"):
            pass
        self._offset = 0
        self.reset()
        env = dict(os.environ, RADIO_SPOTIFY_EVENTS=self.events_path)
        if self.log_path:
            try:
                if os.path.getsize(self.log_path) > LOG_MAX:
                    os.truncate(self.log_path, 0)
            except OSError:
                pass
        out = open(self.log_path, "ab") if self.log_path else subprocess.DEVNULL
        try:
            self.proc = subprocess.Popen(self.command(), env=env, stdout=out, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, start_new_session=True)
            log.info("Spotify Connect gestart als '%s'", self.name)
        except OSError as exc:
            log.warning("librespot starten mislukt: %s", exc)
            self.proc = None
        finally:
            if out is not subprocess.DEVNULL:
                out.close()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        self.restart_at = None
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    os.killpg(self.proc.pid, signal.SIGTERM)
                    self.proc.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    try:
                        os.killpg(self.proc.pid, signal.SIGKILL)
                    except OSError:
                        pass
            self.proc = None
        self.reset()

    def stop_playback(self):
        """Spotify laten stoppen (de radio neemt het over): librespot opnieuw starten verbreekt de
        verbinding met de telefoon; daarna staat de radio weer klaar in de Spotify-app."""
        if self.running():
            self.stop()
            self.start()

    # ------------------------------------------------------------ berichten
    def poll(self, now=None):
        """Nieuwe berichten verwerken. Geeft True als Spotify net is gaan spelen."""
        now = time.monotonic() if now is None else now
        if self.proc is not None and self.proc.poll() is not None:
            log.warning("librespot gestopt (code %s)", self.proc.returncode)
            self.proc = None
            self.reset()
            self.restart_at = now + RESTART_AFTER[min(self.crashes, len(RESTART_AFTER) - 1)]
            self.crashes += 1
        if self.restart_at and now >= self.restart_at:
            self.restart_at = None
            self.start()
        started = False
        for ev in self._read():
            if self.handle(ev):
                started = True
        return started

    def _read(self):
        try:
            with open(self.events_path, encoding="utf-8") as f:
                f.seek(self._offset)
                data = f.read()
                if not data.endswith("\n"):
                    data = data[:data.rfind("\n") + 1]
                self._offset += len(data.encode("utf-8"))
        except OSError:
            return []
        out = []
        for line in data.splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    def report(self, text):
        self.problem, self.problem_new = text, True
        log.warning("Spotify: %s", text)

    def take_problem(self):
        """Nieuwe melding (één keer), of None."""
        if self.problem_new:
            self.problem_new = False
            return self.problem
        return None

    def log_tail(self, lines=8):
        """De laatste regels uit het logboek van librespot (waarschuwingen en fouten)."""
        try:
            with open(self.log_path, "rb") as f:
                f.seek(max(0, os.path.getsize(self.log_path) - 8192))
                text = f.read().decode("utf-8", "replace")
        except (OSError, TypeError):
            return []
        out = [ln.strip() for ln in text.splitlines() if ln.strip()]
        return out[-lines:]

    def handle(self, ev, now=None):
        now = time.monotonic() if now is None else now
        kind = ev.get("player_event", "")
        was = self.playing
        if kind == "session_connected":
            self.connected = True
            self.crashes = 0
        elif kind == "session_client_changed":
            self.client = ev.get("client_name", "") or self.client
        elif kind == "session_disconnected":
            self.reset()
        elif kind == "track_changed":
            self.connected = True
            self.title = ev.get("name", "")
            self.artists = ", ".join(a for a in (ev.get("artists") or ev.get("show_name") or "").splitlines() if a)
            self.album = ev.get("album", "")
            covers = [c for c in (ev.get("covers") or "").splitlines() if c.startswith("http")]
            self.cover = covers[0] if covers else ""
        elif kind == "playing":
            self.connected = True
            self.playing, self.paused = True, False
            self.problem = None
            self._unavailable.clear()
        elif kind == "audio_key_unavailable":
            # Spotify weigert de sleutel van dit nummer (librespot stopt dan zelf)
            self.playing, self.paused = False, False
            self.report(REFUSED)
        elif kind == "paused":
            self.playing, self.paused = False, True
        elif kind in ("stopped", "unavailable"):
            self.playing, self.paused = False, False
            if kind == "unavailable":
                self._unavailable = [t for t in self._unavailable if now - t < SKIP_LIMIT[1]] + [now]
                if len(self._unavailable) >= SKIP_LIMIT[0]:
                    self._unavailable.clear()
                    self.report(REFUSED)
        elif kind == "volume_changed":
            try:
                self.volume = round(int(ev.get("volume", "0")) * 100 / 65535)
            except ValueError:
                pass
        return self.playing and not was

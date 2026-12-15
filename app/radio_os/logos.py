"""Zenderlogo's: opzoeken via radio-browser, downloaden in de achtergrond en bewaren op schijf."""

import hashlib
import io
import logging
import os
import queue
import threading
import time
import urllib.request

import pygame

from . import stations as S

log = logging.getLogger("radio.logos")

MAX_BYTES = 512 * 1024
RETRY_AFTER = 24 * 3600  # logo niet gevonden: na een dag opnieuw proberen


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    path = os.path.join(base, "radio-os", "logos")
    os.makedirs(path, exist_ok=True)
    return path


def _key(url):
    return hashlib.sha1(url.encode("utf-8")).hexdigest()


def _download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "RadioOS/1.0"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("logo te groot")
    return data


def _load(data, hint):
    img = pygame.image.load(io.BytesIO(data), hint)
    if img.get_width() < 8 or img.get_height() < 8:
        raise ValueError("logo te klein")
    return img


class LogoCache:
    """get(station, size) geeft een pygame-Surface of None (dan wordt het logo opgehaald)."""

    def __init__(self, on_favicon=None):
        self.on_favicon = on_favicon      # callback(url, favicon) om een gevonden logo-adres te bewaren
        self.dir = cache_dir()
        self.raw = {}                      # favicon-url -> Surface | None (mislukt)
        self.scaled = {}                   # (favicon-url, size) -> Surface
        self.pending = set()
        self.failed_at = {}                # mislukte opdracht -> tijdstip (niet meteen opnieuw proberen)
        self.favicons = {}                 # stream-url -> favicon-url ('' = geen)
        self.jobs = queue.Queue()
        self.results = queue.Queue()
        self.thread = None

    # ------------------------------------------------------------- hoofd-thread
    def favicon_for(self, st):
        fav = st.get("favicon")
        if fav is None:
            fav = self.favicons.get(st["url"])
        return fav

    def get(self, st, size):
        fav = self.favicon_for(st)
        if fav is None:
            self._request(("lookup", st["url"], st.get("name", ""), st.get("homepage", "")))
            return None
        if not fav:
            return None
        if fav in self.raw:
            img = self.raw[fav]
            if img is None:
                return None
            key = (fav, size)
            out = self.scaled.get(key)
            if out is None:
                out = self._fit(img, size)
                self.scaled[key] = out
            return out
        self._request(("fetch", fav))
        return None

    def poll(self):
        """Resultaten van de achtergrond verwerken (aanroepen vanuit de hoofdlus)."""
        changed = False
        while True:
            try:
                kind, a, b = self.results.get_nowait()
            except queue.Empty:
                return changed
            changed = True
            if kind == "favicon":
                self.favicons[a] = b
                self.pending.discard(("lookup", a))
                if self.on_favicon:
                    self.on_favicon(a, b)
            elif kind == "image":
                self.raw[a] = b
                self.pending.discard(("fetch", a))
            elif kind == "failed":
                self.pending.discard(a)
                self.failed_at[a] = time.monotonic()

    @staticmethod
    def _fit(img, size):
        w, h = img.get_size()
        scale = min(size / w, size / h)
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        try:
            src = img.convert_alpha() if pygame.display.get_init() and pygame.display.get_surface() else img
            return pygame.transform.smoothscale(src, (nw, nh))
        except (pygame.error, ValueError):
            return pygame.transform.scale(img, (nw, nh))

    def _request(self, job):
        key = job[:2]
        if key in self.pending or time.monotonic() - self.failed_at.get(key, -1e9) < 120:
            return
        self.pending.add(key)
        self.jobs.put(job)
        if self.thread is None:
            self.thread = threading.Thread(target=self._worker, daemon=True)
            self.thread.start()

    # ------------------------------------------------------------------ worker
    def _worker(self):
        while True:
            job = self.jobs.get()
            try:
                if job[0] == "lookup":
                    _, url, name, home = job
                    fav = S.lookup_favicon({"url": url, "name": name, "homepage": home})
                    self.results.put(("favicon", url, fav))
                else:
                    fav = job[1]
                    self.results.put(("image", fav, self._fetch_image(fav)))
            except Exception as exc:  # geen internet e.d.: later opnieuw
                log.info("logo %s: %s", job[1], exc)
                self.results.put(("failed", job[:2], None))

    def _fetch_image(self, fav):
        path = os.path.join(self.dir, _key(fav))
        miss = path + ".none"
        hint = os.path.basename(fav.split("?")[0]) or "logo.png"
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    return _load(f.read(), hint)
            except Exception:
                os.unlink(path)
        if os.path.exists(miss) and time.time() - os.path.getmtime(miss) < RETRY_AFTER:
            return None
        if not fav.startswith(("http://", "https://")):
            return None
        try:
            data = _download(fav)
            img = _load(data, hint)
        except Exception as exc:
            log.info("logo %s niet bruikbaar: %s", fav, exc)
            open(miss, "w").close()
            return None
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)
        return img


def initials(name):
    words = [w for w in name.replace("-", " ").split() if w[:1].isalnum()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()

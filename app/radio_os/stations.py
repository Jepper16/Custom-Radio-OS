"""Zenderlijst (favorieten), instellingen en zoeken via radio-browser.info."""

import html.parser
import json
import logging
import os
import random
import urllib.parse
import urllib.request

log = logging.getLogger("radio.stations")

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_STATIONS = os.path.join(HERE, "default_stations.json")

DEFAULT_STATE = {
    "volume": 60,
    "last_url": None,
    "last_name": None,
    "rotation": 0,
    "autoplay": True,
    "scroll_invert": False,
    # Let op: alleen sleutels die hier staan worden na een herstart weer ingelezen.
    "ai": None,             # AI-radio (zie airadio.py)
    "ai_added": False,
    "sound": "normaal",     # klankstand (player.PRESETS)
    "remote": True,         # bediening via telefoon (webpagina op het thuisnetwerk)
    "remote_tokens": [],    # gekoppelde telefoons
    "theme": "oranje",      # kleuren: oranje, blauw, groen of licht
    "spotify": True,        # Spotify Connect aan (de radio verschijnt in de Spotify-app)
    "spotify_volume": 70,
    "night": 0,             # nachtmodus: 0 = uit, anders het beginuur (tot 7:00)
    "weather": None,        # plaats voor het weer: {'name', 'detail', 'lat', 'lon'}
    "output": None,         # gekozen Sonos-groep: {'sonos', 'name'}
    "start": "radio",       # startscherm: 'radio' of 'home'
    "news": "nos",          # nieuwsbron op het thuisscherm (news.ORDER)
    "idle_clock": 5,        # minuten tot het klokscherm (0 = nooit)
}


HISTORY_MAX = 100
LOGO_VERSION = 2   # 2: ook logo's van de website van de zender


LIKED_MAX = 500


def load_liked():
    """Bewaarde nummers ('nummers die ik leuk vond')."""
    try:
        with open(os.path.join(config_dir(), "liked.json"), encoding="utf-8") as f:
            items = json.load(f)
        return [i for i in items if isinstance(i, dict) and i.get("title")][-LIKED_MAX:]
    except (OSError, ValueError):
        return []


def save_liked(items):
    path = os.path.join(config_dir(), "liked.json")
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(items[-LIKED_MAX:], f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError as exc:
        log.warning("bewaarde nummers niet opgeslagen: %s", exc)


def load_history():
    try:
        with open(os.path.join(config_dir(), "history.json"), encoding="utf-8") as f:
            items = json.load(f)
        return [i for i in items if isinstance(i, dict) and i.get("title")][-HISTORY_MAX:]
    except (OSError, ValueError):
        return []


def save_history(items):
    path = os.path.join(config_dir(), "history.json")
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(items[-HISTORY_MAX:], f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError as exc:
        log.warning("geschiedenis niet bewaard: %s", exc)


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    path = os.path.join(base, "radio-os")
    os.makedirs(path, exist_ok=True)
    return path


def _read_json(path, fallback):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return fallback


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _clean(st):
    name = str(st.get("name", "")).strip()
    url = str(st.get("url", "")).strip()
    if not name or not url:
        return None
    out = {"name": name, "url": url, "info": str(st.get("info", "")).strip()}
    # favicon: None = nog niet opgezocht, "" = geen logo bekend
    fav = st.get("favicon")
    if isinstance(fav, str):
        out["favicon"] = fav.strip()
        # 'geen logo' van vóór 3.7: nog één keer zoeken, nu ook op de website van de zender
        if not out["favicon"] and st.get("logo_v", 1) < LOGO_VERSION:
            del out["favicon"]
    home = st.get("homepage")
    if isinstance(home, str) and home.strip().startswith(("http://", "https://")):
        out["homepage"] = home.strip()
    if isinstance(st.get("logo_v"), int):
        out["logo_v"] = st["logo_v"]
    return out


class Library:
    def __init__(self):
        self.dir = config_dir()
        self.stations_path = os.path.join(self.dir, "stations.json")
        self.state_path = os.path.join(self.dir, "state.json")
        data = _read_json(self.stations_path, None)
        if not isinstance(data, list):
            data = _read_json(DEFAULT_STATIONS, [])
        self.stations = [s for s in (_clean(x) for x in data if isinstance(x, dict)) if s]
        state = _read_json(self.state_path, {})
        self.state = dict(DEFAULT_STATE)
        if isinstance(state, dict):
            self.state.update({k: v for k, v in state.items() if k in DEFAULT_STATE})

    def save_stations(self):
        try:
            _write_json(self.stations_path, self.stations)
        except OSError as exc:
            log.warning("zenders opslaan mislukt: %s", exc)

    def save_state(self):
        try:
            _write_json(self.state_path, self.state)
        except OSError as exc:
            log.warning("status opslaan mislukt: %s", exc)

    def index_of(self, url):
        for i, s in enumerate(self.stations):
            if s["url"] == url:
                return i
        return -1

    def add(self, station):
        st = _clean(station)
        if st and self.index_of(st["url"]) < 0:
            self.stations.append(st)
            self.save_stations()
            return True
        return False

    def remove(self, index):
        if 0 <= index < len(self.stations):
            del self.stations[index]
            self.save_stations()

    def move(self, index, delta):
        j = index + delta
        if 0 <= index < len(self.stations) and 0 <= j < len(self.stations):
            self.stations[index], self.stations[j] = self.stations[j], self.stations[index]
            self.save_stations()
            return j
        return index

    def set_favicon(self, url, favicon):
        """Logo-adres van een bewaarde zender vastleggen (ook '' = geen logo)."""
        changed = False
        for s in self.stations:
            if s["url"] == url and (s.get("favicon") != favicon or s.get("logo_v") != LOGO_VERSION):
                s["favicon"] = favicon
                s["logo_v"] = LOGO_VERSION
                changed = True
        if changed:
            self.save_stations()

    def reset_defaults(self):
        self.stations = [s for s in (_clean(x) for x in _read_json(DEFAULT_STATIONS, [])) if s]
        self.save_stations()


# ----------------------------------------------------------- radio-browser.info
API_HOSTS = [
    "all.api.radio-browser.info",
    "de1.api.radio-browser.info",
    "de2.api.radio-browser.info",
    "nl1.api.radio-browser.info",
    "fi1.api.radio-browser.info",
]


def _api(path, params):
    query = urllib.parse.urlencode(params)
    hosts = API_HOSTS[:1] + random.sample(API_HOSTS[1:], len(API_HOSTS) - 1)
    last = None
    for host in hosts:
        url = f"https://{host}{path}?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "RadioOS/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # netwerkfout: volgende server proberen
            last = exc
            log.info("radio-browser %s faalde: %s", host, exc)
    raise RuntimeError(f"Zoeken mislukt: {last}")


def _convert(items):
    out = []
    seen = set()
    for it in items:
        url = (it.get("url_resolved") or it.get("url") or "").strip()
        name = (it.get("name") or "").strip()
        if not url or not name or url in seen:
            continue
        seen.add(url)
        bits = [it.get("countrycode") or "", (it.get("codec") or "").lower()]
        if it.get("bitrate"):
            bits.append(f"{it['bitrate']} kbps")
        st = {"name": name, "url": url, "info": " · ".join(b for b in bits if b)}
        fav = (it.get("favicon") or "").strip()
        if fav:
            st["favicon"] = fav   # zonder logo: later opzoeken, ook op de website
        home = (it.get("homepage") or "").strip()
        if home.startswith(("http://", "https://")):
            st["homepage"] = home
        out.append(st)
    return out


def search(text, limit=40):
    params = {"name": text, "limit": limit, "hidebroken": "true",
              "order": "clickcount", "reverse": "true"}
    return _convert(_api("/json/stations/search", params))


def popular(countrycode="NL", limit=40):
    params = {"limit": limit, "hidebroken": "true", "order": "clickcount", "reverse": "true"}
    return _convert(_api(f"/json/stations/bycountrycodeexact/{countrycode}", params))


def lookup_favicon(station):
    """Zoek het logo van een zender: eerst op radio-browser (stream-adres, dan naam), en als
    die geen logo heeft op de website van de zender zelf."""
    homepages = [station["homepage"]] if station.get("homepage") else []
    try:
        items = _api("/json/stations/byurl", {"url": station["url"]})
    except RuntimeError:
        items = []
    for it in items:
        if (it.get("favicon") or "").strip():
            return it["favicon"].strip()
        homepages.append((it.get("homepage") or "").strip())
    name = station.get("name", "").strip()
    if name:
        try:
            items = _api("/json/stations/search", {"name": name, "nameExact": "true", "limit": 20,
                                                   "hidebroken": "true", "order": "clickcount", "reverse": "true"})
        except RuntimeError:
            items = []
        items.sort(key=lambda it: it.get("countrycode") not in ("NL", "BE"))
        with_logo = [it for it in items if (it.get("favicon") or "").strip()]
        if with_logo:
            return with_logo[0]["favicon"].strip()
        homepages += [(it.get("homepage") or "").strip() for it in items]
    seen = set()
    for home in homepages:
        if not home.startswith(("http://", "https://")) or home in seen:
            continue
        seen.add(home)
        if len(seen) > 2:
            break
        try:
            logo = site_logo(home)
        except Exception as exc:  # website niet bereikbaar e.d.
            log.info("logo op %s niet gevonden: %s", home, exc)
            continue
        if logo:
            return logo
    return ""


# ------------------------------------------------------------ logo van de website
MAX_PAGE = 512 * 1024
IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"\x00\x00\x01\x00", b"RIFF", b"<svg", b"<?xml")


class _IconParser(html.parser.HTMLParser):
    """Verzamelt logo-kandidaten uit <link rel=...icon...> en <meta property=og:image>."""

    def __init__(self):
        super().__init__()
        self.found = []          # (score, href)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "link" and a.get("href"):
            rel = a.get("rel", "").lower().split()
            size = 0
            for part in a.get("sizes", "").lower().split():
                w = part.split("x")[0]
                if w.isdigit():
                    size = max(size, int(w))
            if "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel:
                self.found.append((300 + min(size or 180, 512), a["href"]))
            elif "icon" in rel:
                self.found.append(((200 if size >= 64 else 50) + min(size, 512), a["href"]))
        elif tag == "meta" and a.get("content"):
            if a.get("property", a.get("name", "")).lower() in ("og:image", "twitter:image"):
                self.found.append((100, a["content"]))


def _fetch(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (RadioOS)"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        return resp.geturl(), resp.read(limit + 1)


def site_logo(homepage):
    """Logo-adres van de website van een zender (groot icoon > og:image > favicon.ico), of ''."""
    final, page = _fetch(homepage, MAX_PAGE)
    parser = _IconParser()
    try:
        parser.feed(page[:MAX_PAGE].decode("utf-8", "replace"))
    except Exception:
        pass
    found = sorted(parser.found, key=lambda f: -f[0])
    candidates = [urllib.parse.urljoin(final, href.strip()) for _, href in found]
    candidates.append(urllib.parse.urljoin(final, "/favicon.ico"))
    for url in candidates[:5]:
        if not url.startswith(("http://", "https://")):
            continue
        try:
            _, data = _fetch(url, 512 * 1024)
        except Exception:
            continue
        head = data[:64].lstrip()
        if any(head.startswith(m) for m in IMAGE_MAGIC) and len(data) > 100:
            return url
    return ""


# Genres: (naam op het scherm, tag op radio-browser)
GENRES = [
    ("Pop", "pop"), ("Rock", "rock"), ("Dance", "dance"), ("Jazz", "jazz"), ("Klassiek", "classical"),
    ("Nieuws & praat", "news"), ("Jaren 80", "80s"), ("Jaren 90", "90s"), ("Hiphop", "hip hop"),
    ("Soul & R&B", "soul"), ("Chill & lounge", "chillout"), ("Country", "country"), ("Blues", "blues"),
    ("Metal", "metal"), ("Nederlandstalig", "dutch"), ("Kinderen", "kids"),
]


def by_tag(tag, limit=40):
    params = {"limit": limit, "hidebroken": "true", "order": "clickcount", "reverse": "true"}
    return _convert(_api(f"/json/stations/bytagexact/{urllib.parse.quote(tag)}", params))


def custom_station(name, url):
    """Eigen zender uit een ingetypt adres, of None als het geen stream-adres is."""
    url = (url or "").strip()
    name = (name or "").strip()
    parts = urllib.parse.urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or " " in url:
        return None
    return {"name": name or parts.netloc, "url": url, "info": "Eigen zender"}

"""Zenderlijst (favorieten), instellingen en zoeken via radio-browser.info."""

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
    "alarm": None,          # wekker van vóór 3.2 (wordt de eerste uit 'alarms')
    "alarms": None,         # wekkers (zie alarm.py)
    "night": 0,             # nachtmodus: 0 = uit, anders het beginuur (tot 7:00)
    "weather": None,        # plaats voor het weer: {'name', 'detail', 'lat', 'lon'}
    "output": None,         # gekozen Sonos-groep: {'sonos', 'name'}
    "start": "radio",       # startscherm: 'radio' of 'home'
    "news": "nos",          # nieuwsbron op het thuisscherm (news.ORDER)
    "idle_clock": 5,        # minuten tot het klokscherm (0 = nooit)
}


HISTORY_MAX = 100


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
            if s["url"] == url and s.get("favicon") != favicon:
                s["favicon"] = favicon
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
        out.append({"name": name, "url": url, "info": " · ".join(b for b in bits if b),
                    "favicon": (it.get("favicon") or "").strip()})
    return out


def search(text, limit=40):
    params = {"name": text, "limit": limit, "hidebroken": "true",
              "order": "clickcount", "reverse": "true"}
    return _convert(_api("/json/stations/search", params))


def popular(countrycode="NL", limit=40):
    params = {"limit": limit, "hidebroken": "true", "order": "clickcount", "reverse": "true"}
    return _convert(_api(f"/json/stations/bycountrycodeexact/{countrycode}", params))


def lookup_favicon(station):
    """Zoek het logo van een zender op radio-browser (eerst op stream-adres, dan op naam)."""
    try:
        items = _api("/json/stations/byurl", {"url": station["url"]})
    except RuntimeError:
        items = []
    for it in items:
        if (it.get("favicon") or "").strip():
            return it["favicon"].strip()
    name = station.get("name", "").strip()
    if not name:
        return ""
    items = _api("/json/stations/search", {"name": name, "nameExact": "true", "limit": 20,
                                           "hidebroken": "true", "order": "clickcount", "reverse": "true"})
    items = [it for it in items if (it.get("favicon") or "").strip()]
    items.sort(key=lambda it: it.get("countrycode") not in ("NL", "BE"))
    return items[0]["favicon"].strip() if items else ""

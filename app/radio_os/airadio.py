"""AI-radio: een eigen zender met een presentator met een AI-stem.

Zoals een echte zender: een opening, elk heel uur het nieuws en het weer, om half de headlines, tussen de
nummers aan- en afkondigen, de tijd, het weer, een regenwaarschuwing en de naam van de zender, met een
jingle ervoor. De muziek komt van een gewone zender naar keuze (bij voorkeur een met vooral muziek).

De teksten worden hier samengesteld uit het nieuws (RSS), het weer (Open-Meteo) en de titels van de
nummers. De stem is Piper: een neurale tekst-naar-spraak die op de radio zelf draait (geen internet, geen
account). Zonder Piper valt hij terug op eSpeak (robotstem).

Tijdens het praten wordt de muziek gepauzeerd; omdat de stream doorloopt in de buffer, mis je niets:
daarna gaat de muziek verder waar hij was, net als bij een echte zender.
"""

import logging
import math
import os
import random
import shutil
import struct
import subprocess
import wave

log = logging.getLogger("radio.airadio")

URL = "airadio://"
LIB = "/usr/lib/radio-os"
PIPER = os.path.join(LIB, "piper", "piper")
VOICE_DIR = os.path.join(LIB, "voices")
VOICES = {
    "ronnie": ("Ronnie", "nl_NL-ronnie-medium.onnx"),
    "nathalie": ("Nathalie (Vlaams)", "nl_BE-nathalie-medium.onnx"),
    "espeak": ("Robotstem (eSpeak)", None),
}
VOICE_ORDER = ["ronnie", "nathalie", "espeak"]
DEFAULT = {"name": "Radio OS FM", "voice": "ronnie", "music": None, "talk": "normaal",
           "news": True, "half": True, "mix": [], "switch": 3}
# muziekmix: na zoveel nummers naar de volgende bron (zender of genre)
SWITCH_STEPS = [2, 3, 5, 8]
MINUTES_PER_SONG = 4    # zender zonder titels: zo lang telt als één nummer
# praten: (na zoveel nummers, minstens zoveel minuten na de vorige keer)
TALK = {"weinig": ("Weinig", 5, 18), "normaal": ("Normaal", 3, 10), "veel": ("Veel", 2, 5)}
TALK_ORDER = ["weinig", "normaal", "veel"]
NEWS_ITEMS = 4
RATE = 22050

NUM = ["nul", "één", "twee", "drie", "vier", "vijf", "zes", "zeven", "acht", "negen", "tien", "elf", "twaalf"]
DAYPART = [(0, "nacht"), (6, "morgen"), (12, "middag"), (18, "avond")]


def station(cfg):
    return {"name": cfg["name"], "url": URL, "info": "Nieuws, weer en muziek met een AI-presentator",
            "favicon": ""}


def config(state):
    cfg = dict(DEFAULT)
    cfg.update(state.get("ai") or {})
    if cfg["talk"] not in TALK:
        cfg["talk"] = "normaal"
    if cfg["voice"] not in VOICES:
        cfg["voice"] = "ronnie"
    if cfg["switch"] not in SWITCH_STEPS:
        cfg["switch"] = 3
    cfg["mix"] = [m for m in (cfg.get("mix") or []) if isinstance(m, dict)
                  and m.get("type") in ("station", "genre", "composer")]
    return cfg


COMPOSER_ARTIST = "AI-componist"


def composer_source(style="mix"):
    from . import composer
    return {"type": "composer", "style": style if style in composer.STYLES else "mix",
            "name": f"AI-componist ({composer.STYLES.get(style, 'mix').split(' ')[0].lower()})"
            if style != "mix" else "AI-componist"}


def all_ai(cfg):
    mix = cfg.get("mix") or []
    return bool(mix) and all(m.get("type") == "composer" for m in mix)


def source_label(src):
    if src.get("type") == "composer":
        return composer_source(src.get("style", "mix"))["name"]
    return src.get("name") or src.get("tag") or src.get("url") or "muziek"


def mix_sources(cfg, stations, fallback=None):
    """De muziekbronnen van de AI-radio: de mix, of anders één zender (oude instelling of de eerste
    muziekzender). Zenders die niet meer in de lijst staan, vallen weg."""
    from . import composer
    urls = {s["url"]: s for s in stations}
    out = []
    for m in cfg.get("mix") or []:
        if m["type"] == "composer":
            if composer.available():
                out.append(composer_source(m.get("style", "mix")))
        elif m["type"] == "genre" and m.get("tag"):
            out.append({"type": "genre", "tag": m["tag"], "name": m.get("name") or m["tag"]})
        elif m["type"] == "station" and m.get("url") in urls:
            st = urls[m["url"]]
            out.append({"type": "station", "url": st["url"], "name": st["name"]})
    if not out and fallback:
        out.append({"type": "station", "url": fallback["url"], "name": fallback["name"]})
    return out


def pick_station(results, recent=(), rng=None):
    """Uit zoekresultaten voor een genre een zender kiezen: een van de populairste, liefst niet net gehoord."""
    rng = rng or random.Random()
    good = [r for r in results if r.get("url") and r["url"] not in recent][:10] or [r for r in results if r.get("url")][:10]
    return rng.choice(good) if good else None


def is_ai(url):
    return bool(url) and url.startswith(URL)


# ------------------------------------------------------------------ taal
def spoken_time(t):
    """14:20 -> 'tien voor half drie' (afgerond op vijf minuten)."""
    m = int(round((t.hour * 60 + t.minute) / 5.0) * 5) % (24 * 60)
    h, m = divmod(m, 60)
    h12 = h % 12 or 12
    nxt = (h + 1) % 12 or 12
    words = {
        0: f"{NUM[h12]} uur", 5: f"vijf over {NUM[h12]}", 10: f"tien over {NUM[h12]}",
        15: f"kwart over {NUM[h12]}", 20: f"tien voor half {NUM[nxt]}", 25: f"vijf voor half {NUM[nxt]}",
        30: f"half {NUM[nxt]}", 35: f"vijf over half {NUM[nxt]}", 40: f"tien over half {NUM[nxt]}",
        45: f"kwart voor {NUM[nxt]}", 50: f"tien voor {NUM[nxt]}", 55: f"vijf voor {NUM[nxt]}",
    }
    return words[m]


def daypart(t):
    return [name for start, name in DAYPART if t.hour >= start][-1]


def greeting(t):
    return {"nacht": "Goedenacht", "morgen": "Goedemorgen", "middag": "Goedemiddag",
            "avond": "Goedenavond"}[daypart(t)]


def song_words(title):
    """'Queen - Bohemian Rhapsody' -> 'Bohemian Rhapsody van Queen'."""
    title = (title or "").strip()
    if " - " in title:
        artist, song = title.split(" - ", 1)
        if artist.strip() == COMPOSER_ARTIST:
            return f"{song.strip()}, van onze AI-componist"
        if artist.strip() and song.strip():
            return f"{song.strip()} van {artist.strip()}"
    return title


def first_sentence(text, limit=220):
    text = (text or "").strip()
    for end in (". ", "! ", "? "):
        i = text.find(end)
        if 0 < i < limit:
            return text[:i + 1]
    return text[:limit].rsplit(" ", 1)[0] + "." if len(text) > limit else text


def degrees(t):
    n = round(t)
    unit = "graad" if abs(n) == 1 else "graden"
    return f"min {abs(n)} {unit}" if n < 0 else f"{n} {unit}"


def weather_words(wx, describe, now=None):
    """Weerbericht in een paar zinnen, of '' zonder weer."""
    if not wx:
        return ""
    desc = describe(wx["code"], wx.get("is_day", True))[0].lower()
    parts = [f"Het weer nu: {desc}, {degrees(wx['temp'])}."]
    days = wx.get("days") or []
    if days:
        d = days[0]
        parts.append(f"Vandaag wordt het maximaal {degrees(d['max'])}, vannacht {degrees(d['min'])}.")
    rain = rain_words(wx.get("rain"))
    if rain:
        parts.append(rain)
    return " ".join(parts)


def rain_words(rain, wet=0.1):
    """Regen in de komende twee uur, als zin, of ''."""
    if not rain:
        return ""
    wet_at = [t for t, mm in rain if mm >= wet]
    if not wet_at:
        return ""
    if rain[0][1] >= wet:
        dry = next((t for t, mm in rain if mm < wet), None)
        return f"Het regent nu{', rond ' + dry + ' wordt het droog' if dry else ''}."
    return f"Let op: rond {wet_at[0]} begint het te regenen. Neem een paraplu mee als je weg gaat!"


# ------------------------------------------------------------------ teksten
class Script:
    """Stelt de teksten samen. rng maakt het afwisselend (en in tests voorspelbaar)."""

    def __init__(self, cfg, rng=None):
        self.cfg = cfg
        self.rng = rng or random.Random()

    def pick(self, *options):
        return self.rng.choice(options)

    def intro(self, t, wx_text):
        name = self.cfg["name"]
        dj = VOICES[self.cfg["voice"]][0].split(" ")[0]
        lines = [f"{greeting(t)}! Je luistert naar {name}, met mij, {dj}.",
                 f"Het is {spoken_time(t)}."]
        if wx_text:
            lines.append(wx_text)
        lines.append(self.pick("We beginnen met muziek.", "Daar gaan we!", "Lekker luisteren!"))
        return " ".join(lines)

    def news(self, t, items, source, wx_text):
        hour = t.hour % 12 or 12
        lines = [f"Het is {NUM[hour]} uur. Het nieuws, van {source}."]
        for it in items[:NEWS_ITEMS]:
            title = it["title"].rstrip(".")
            more = first_sentence(it.get("summary", ""))
            lines.append(f"{title}." + (f" {more}" if more and more.rstrip('.') != title else ""))
        if wx_text:
            lines.append("Het weer. " + wx_text)
        lines.append(self.pick(f"Dat was het nieuws. Je luistert naar {self.cfg['name']}.",
                               f"Tot zover het nieuws. Hier is {self.cfg['name']}, met meer muziek."))
        return " ".join(lines)

    def headlines(self, t, items, source):
        lines = [f"Het is {spoken_time(t)}. De belangrijkste koppen van {source}."]
        lines += [it["title"].rstrip(".") + "." for it in items[:3]]
        return " ".join(lines)

    def switch(self, t, prev, target, current):
        """Afkondigen en overstappen naar de volgende bron in de mix."""
        lines = []
        if prev:
            lines.append(self.pick(f"Dat was {song_words(prev)}.", f"Je hoorde {song_words(prev)}."))
        is_genre = current.get("type") == "genre"
        lines.append(self.pick(
            f"Tijd voor iets anders. We gaan verder met {target}.",
            f"En nu een ander geluid: {target}.",
            f"Je luistert naar {self.cfg['name']}, en we schakelen over naar {target}.",
            f"Genoeg {current.get('name', 'hiervan')}, nu {target}!" if is_genre else f"Op naar {target}."))
        return " ".join(lines)

    def link(self, t, prev, new, wx, describe, rain_due):
        """Tussen twee nummers: afkondigen, iets extra's, aankondigen."""
        lines = []
        if prev:
            lines.append(self.pick(f"Dat was {song_words(prev)}.", f"Je hoorde {song_words(prev)}.",
                                   f"{song_words(prev)}, dat was hem."))
        rain = rain_words(wx.get("rain")) if (wx and rain_due) else ""
        if rain:
            lines.append(rain)
        else:
            extra = self.rng.choice(["time", "time", "weather", "id", "daypart"])
            if extra == "weather" and wx:
                desc = describe(wx["code"], wx.get("is_day", True))[0].lower()
                lines.append(f"Buiten is het nu {degrees(wx['temp'])}, {desc}.")
            elif extra == "id":
                lines.append(f"Je luistert naar {self.cfg['name']}.")
            elif extra == "daypart":
                lines.append(f"Nog een fijne {daypart(t)}, waar je ook bent.")
            else:
                lines.append(f"Het is {spoken_time(t)}.")
        if new:
            lines.append(self.pick(f"En nu: {song_words(new)}.", f"Hier is {song_words(new)}.",
                                   f"We gaan verder met {song_words(new)}."))
        elif not prev:
            lines.append(f"Je luistert naar {self.cfg['name']}.")
        return " ".join(lines)


# ------------------------------------------------------------------ geluid
def jingle_frames(rate=RATE):
    """Korte jingle: drie oplopende tonen (C-E-G) met een zachte uitklank, 16-bit mono."""
    out = bytearray()
    for freq, length in ((523.25, 0.16), (659.25, 0.16), (783.99, 0.42)):
        n = int(rate * length)
        for i in range(n):
            env = min(1.0, i / (rate * 0.01)) * math.exp(-3.2 * i / n)
            v = 0.32 * env * (math.sin(2 * math.pi * freq * i / rate) + 0.3 * math.sin(4 * math.pi * freq * i / rate))
            out += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32000))
    out += b"\x00\x00" * int(rate * 0.25)
    return bytes(out)


def with_jingle(speech_wav, out_wav):
    """Jingle voor de tekst plakken (als het geluid dezelfde vorm heeft)."""
    with wave.open(speech_wav, "rb") as w:
        params = w.getparams()
        frames = w.readframes(w.getnframes())
    if params.nchannels != 1 or params.sampwidth != 2:
        shutil.copyfile(speech_wav, out_wav)
        return out_wav
    with wave.open(out_wav, "wb") as o:
        o.setnchannels(1)
        o.setsampwidth(2)
        o.setframerate(params.framerate)
        o.writeframes(jingle_frames(params.framerate) + frames)
    return out_wav


class Voice:
    """Tekst -> wav met Piper (of eSpeak als terugval)."""

    def __init__(self, key, piper=PIPER, voice_dir=VOICE_DIR):
        self.key = key if key in VOICES else "ronnie"
        self.piper = piper
        self.voice_dir = voice_dir

    @staticmethod
    def available(piper=PIPER, voice_dir=VOICE_DIR):
        keys = [k for k in VOICE_ORDER if VOICES[k][1] and os.access(piper, os.X_OK)
                and os.path.exists(os.path.join(voice_dir, VOICES[k][1]))]
        if shutil.which("espeak-ng"):
            keys.append("espeak")
        return keys

    def synth(self, text, out_wav):
        model = VOICES[self.key][1]
        path = os.path.join(self.voice_dir, model) if model else None
        if path and os.access(self.piper, os.X_OK) and os.path.exists(path):
            r = subprocess.run([self.piper, "--model", path, "--output_file", out_wav, "--sentence_silence", "0.35"],
                               input=text.encode("utf-8"), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               timeout=120)
            if r.returncode == 0 and os.path.exists(out_wav):
                return out_wav
            log.warning("piper mislukt: %s", r.stderr.decode("utf-8", "replace")[-300:])
        if shutil.which("espeak-ng"):
            subprocess.run(["espeak-ng", "-v", "nl", "-s", "150", "-w", out_wav, text], check=True, timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return out_wav
        raise RuntimeError("geen stem beschikbaar")


# ------------------------------------------------------------------ de zender
class AIRadio:
    """Houdt bij wanneer de presentator iets zegt. De app roept due() aan, laat make() in de achtergrond
    het geluid maken, en speelt het af met speak()."""

    def __init__(self, cfg, cache_dir, voice=None, rng=None, speech_cmd=None):
        self.cfg = cfg
        self.rng = rng or random.Random()
        self.script = Script(cfg, self.rng)
        self.voice = voice or Voice(cfg["voice"])
        self.cache_dir = cache_dir
        self.speech_cmd = speech_cmd or (lambda wav, vol: ["mpv", "--no-config", "--no-video", "--really-quiet",
                                                           f"--volume={vol}", wav])
        os.makedirs(cache_dir, exist_ok=True)
        self.started = False
        self.preparing = False
        self.proc = None
        self.last_talk = None          # datetime
        self.last_news = None          # (datum, uur)
        self.last_half = None
        self.last_rain = None
        self.songs = 0                 # nummers sinds de laatste keer praten
        self.prev_title = None         # nummer dat net afgelopen is
        self.title = None
        self.pending = False           # er is net een nieuw nummer begonnen
        self._n = 0
        self.sources = []              # muziekmix (zie mix_sources)
        self.source_index = 0
        self.on_source = 0             # nummers op de huidige bron
        self.source_since = None       # datetime: sinds wanneer op deze bron
        self.switching = False         # het volgende praatje sluit af met een wissel
        self.recent_urls = []          # zenders die net gespeeld hebben (genres niet steeds dezelfde)

    # ------------------------------------------------------------ wanneer
    def song_changed(self, title):
        title = (title or "").strip()
        if not title or title == self.title:
            return
        if self.title:
            self.prev_title = self.title
            self.songs += 1
            self.on_source += 1
            self.pending = True
        self.title = title

    def next_source(self):
        return self.sources[(self.source_index + 1) % len(self.sources)] if len(self.sources) > 1 else None

    def switch_due(self, now):
        """Tijd om naar de volgende bron in de mix te gaan?"""
        if len(self.sources) < 2:
            return False
        every = self.cfg.get("switch", 3)
        if self.pending and self.on_source >= every:
            return True
        mins = (now - self.source_since).total_seconds() / 60 if self.source_since else 0
        return mins >= every * MINUTES_PER_SONG * 1.5      # zender zonder titels

    def on_switched(self, now, url=None):
        """De muziek komt nu van de volgende bron."""
        self.source_index = (self.source_index + 1) % max(1, len(self.sources))
        self.on_source = 0
        self.source_since = now
        self.title = None
        self.prev_title = None
        if url:
            self.recent_urls = (self.recent_urls + [url])[-6:]

    def due(self, now):
        """Wat er nu gezegd moet worden: 'intro', 'news', 'headlines', 'link' of None."""
        if self.preparing or self.speaking:
            return None
        if not self.started:
            return "intro"
        if self.cfg.get("news", True) and now.minute < 5 and self.last_news != (now.date(), now.hour):
            return "news"
        if self.cfg.get("half", True) and 30 <= now.minute < 34 and self.last_half != (now.date(), now.hour):
            return "headlines"
        _, every, gap = TALK[self.cfg["talk"]]
        since = (now - self.last_talk).total_seconds() / 60 if self.last_talk else 999
        if self.switch_due(now) and since >= 1:
            self.switching = True
            return "link"
        if self.pending and self.songs >= every and since >= gap:
            return "link"
        if since >= gap * 2.5:           # zender zonder titels: af en toe toch iets zeggen
            return "link"
        return None

    def done(self, kind, now):
        """Na het praten: bijhouden wat er gezegd is."""
        self.started = True
        self.last_talk = now
        self.pending = False
        self.songs = 0
        if self.source_since is None:
            self.source_since = now
        if kind == "news":
            self.last_news = (now.date(), now.hour)
        elif kind == "headlines":
            self.last_half = (now.date(), now.hour)

    # ------------------------------------------------------------ wat
    def text(self, kind, now, wx=None, describe=None, news=(), source="de NOS"):
        wx_text = weather_words(wx, describe) if (wx and describe) else ""
        if kind == "intro":
            return self.script.intro(now, wx_text)
        if kind == "news":
            if not news:
                return f"Het is {spoken_time(now)}. Je luistert naar {self.cfg['name']}. " + wx_text
            return self.script.news(now, list(news), source, wx_text)
        if kind == "headlines":
            if not news:
                return f"Het is {spoken_time(now)}. Je luistert naar {self.cfg['name']}."
            return self.script.headlines(now, list(news), source)
        rain_due = bool(wx and rain_words(wx.get("rain"))) and (
            not self.last_rain or (now - self.last_rain).total_seconds() > 3600)
        if rain_due:
            self.last_rain = now
        if self.switching and self.next_source():
            return self.script.switch(now, self.prev_title if self.pending else None,
                                      source_label(self.next_source()), self.sources[self.source_index])
        return self.script.link(now, self.prev_title if self.pending else None,
                                self.title if self.pending else None, wx or {}, describe, rain_due)

    def make(self, kind, text):
        """Geluid maken (in de achtergrond): wav met jingle (bij nieuws, headlines en opening)."""
        self._n = (self._n + 1) % 4
        raw = os.path.join(self.cache_dir, f"tekst-{self._n}.wav")
        out = os.path.join(self.cache_dir, f"spraak-{self._n}.wav")
        self.voice.synth(text, raw)
        if kind in ("intro", "news", "headlines") or self.rng.random() < 0.3:
            return with_jingle(raw, out)
        return raw

    # ------------------------------------------------------------ afspelen
    @property
    def speaking(self):
        return self.proc is not None and self.proc.poll() is None

    def speak(self, wav, volume):
        self.stop_speech()
        try:
            self.proc = subprocess.Popen(self.speech_cmd(wav, volume), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            log.warning("spraak afspelen mislukt: %s", exc)
            self.proc = None

    def stop_speech(self):
        if self.speaking:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def close(self):
        self.stop_speech()


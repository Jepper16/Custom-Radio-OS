"""Wekkers: wakker worden met de radio. De instellingen staan in state['alarms'] (een lijst).

Oudere versies hadden één wekker in state['alarm']; die wordt vanzelf de eerste uit de lijst.
"""

import datetime as dt

DAYS = {
    "all": ("Elke dag", (0, 1, 2, 3, 4, 5, 6)),
    "weekdays": ("Werkdagen (ma–vr)", (0, 1, 2, 3, 4)),
    "weekend": ("Weekend (za–zo)", (5, 6)),
}
DAY_ORDER = ["all", "weekdays", "weekend"]
DEFAULT = {"on": False, "hour": 7, "minute": 0, "days": "all", "url": None, "name": None, "volume": 40,
           "skip": None}
MAX_ALARMS = 6
SNOOZE_MIN = 9
FADE_S = 60          # volume loopt in een minuut op
START_VOLUME = 5
DAY_SHORT = ["ma", "di", "wo", "do", "vr", "za", "zo"]


def normalize(raw):
    cfg = dict(DEFAULT)
    cfg.update(raw or {})
    if cfg["days"] not in DAYS:
        cfg["days"] = "all"
    return cfg


def alarms(state):
    """Alle wekkers. Een losse wekker van vóór versie 3.2 (state['alarm']) wordt de eerste."""
    items = state.get("alarms")
    if items is None:
        old = state.get("alarm")
        items = [old] if old else []
    return [normalize(a) for a in items if isinstance(a, dict)]


def save(state, items):
    state["alarms"] = [normalize(a) for a in items]
    state["alarm"] = None


def config(state):
    """Eerste wekker (of een nieuwe, uitgeschakelde)."""
    items = alarms(state)
    return items[0] if items else normalize(None)


def time_text(cfg):
    return f"{cfg['hour']:02d}:{cfg['minute']:02d}"


def summary(cfg):
    if not cfg["on"]:
        return "Uit"
    return f"{time_text(cfg)} · {DAYS[cfg['days']][0]}"


def _skip_date(cfg):
    try:
        return dt.date.fromisoformat(cfg["skip"]) if cfg.get("skip") else None
    except (TypeError, ValueError):
        return None


def next_time(cfg, now, skipping=True):
    """Eerstvolgende wektijd ná 'now' (datetime), of None als de wekker uit staat.
    Een dag die 'eenmalig overslaan' heeft, telt niet mee (tenzij skipping=False)."""
    if not cfg["on"]:
        return None
    days = DAYS[cfg["days"]][1]
    skip = _skip_date(cfg) if skipping else None
    for d in range(9):
        day = now.date() + dt.timedelta(days=d)
        t = dt.datetime.combine(day, dt.time(cfg["hour"], cfg["minute"]))
        if t > now and day.weekday() in days and day != skip:
            return t
    return None


def next_alarm(state, now):
    """(tijd, index) van de eerstvolgende wekker over alle wekkers, of (None, None)."""
    best = (None, None)
    for i, cfg in enumerate(alarms(state)):
        t = next_time(cfg, now)
        if t and (best[0] is None or t < best[0]):
            best = (t, i)
    return best


def skipped(cfg, now):
    """De datum die eenmalig wordt overgeslagen, als die nog moet komen."""
    d = _skip_date(cfg)
    if d and cfg["on"] and dt.datetime.combine(d, dt.time(cfg["hour"], cfg["minute"])) > now:
        return d
    return None


def skip_next(cfg, now):
    """Zet 'eenmalig overslaan' op de eerstvolgende keer dat deze wekker zou afgaan."""
    t = next_time(dict(cfg, skip=None), now)
    cfg["skip"] = t.date().isoformat() if t else None
    return cfg


def day_text(d, now):
    if d == now.date():
        return "vandaag"
    if d == now.date() + dt.timedelta(days=1):
        return "morgen"
    return f"{DAY_SHORT[d.weekday()]} {d.day}-{d.month}"


def overview(state, now):
    """Korte tekst voor in het instellingenmenu."""
    on = [a for a in alarms(state) if a["on"]]
    if not on:
        return "Uit"
    t, i = next_alarm(state, now)
    if len(on) == 1:
        text = summary(on[0])
    else:
        text = f"{len(on)} wekkers aan"
        if t:
            text += f" · eerstvolgende {day_text(t.date(), now)} {t:%H:%M}"
    if any(skipped(a, now) for a in on):
        text += " · eenmalig overgeslagen"
    return text


def until_text(t, now):
    """'over 7 uur en 5 minuten' (afgerond naar boven op hele minuten)."""
    mins = max(1, int(((t - now).total_seconds() + 59) // 60))
    h, m = divmod(mins, 60)
    if h >= 24:
        return f"{day_text(t.date(), now)} om {t:%H:%M}"
    if h and m:
        return f"over {h} uur en {m} min"
    if h:
        return f"over {h} uur"
    return f"over {m} min"

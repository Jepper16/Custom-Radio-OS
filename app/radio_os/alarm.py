"""Wekker: wakker worden met de radio. De instellingen staan in state['alarm']."""

import datetime as dt

DAYS = {
    "all": ("Elke dag", (0, 1, 2, 3, 4, 5, 6)),
    "weekdays": ("Werkdagen (ma–vr)", (0, 1, 2, 3, 4)),
    "weekend": ("Weekend (za–zo)", (5, 6)),
}
DAY_ORDER = ["all", "weekdays", "weekend"]
DEFAULT = {"on": False, "hour": 7, "minute": 0, "days": "all", "url": None, "name": None, "volume": 40}
SNOOZE_MIN = 9
FADE_S = 60          # volume loopt in een minuut op
START_VOLUME = 5


def config(state):
    cfg = dict(DEFAULT)
    cfg.update(state.get("alarm") or {})
    if cfg["days"] not in DAYS:
        cfg["days"] = "all"
    return cfg


def time_text(cfg):
    return f"{cfg['hour']:02d}:{cfg['minute']:02d}"


def summary(cfg):
    if not cfg["on"]:
        return "Uit"
    return f"{time_text(cfg)} · {DAYS[cfg['days']][0]}"


def next_time(cfg, now):
    """Eerstvolgende wektijd ná 'now' (datetime), of None als de wekker uit staat."""
    if not cfg["on"]:
        return None
    days = DAYS[cfg["days"]][1]
    for d in range(8):
        day = now.date() + dt.timedelta(days=d)
        t = dt.datetime.combine(day, dt.time(cfg["hour"], cfg["minute"]))
        if t > now and day.weekday() in days:
            return t
    return None


def until_text(t, now):
    """'over 7 uur en 5 minuten' (afgerond naar boven op hele minuten)."""
    mins = max(1, int(((t - now).total_seconds() + 59) // 60))
    h, m = divmod(mins, 60)
    if h and m:
        return f"over {h} uur en {m} min"
    if h:
        return f"over {h} uur"
    return f"over {m} min"

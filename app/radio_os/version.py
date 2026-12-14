"""Versienummer van Radio OS (uit het bestand VERSION)."""

import os

HERE = os.path.dirname(os.path.abspath(__file__))


def _read():
    # in de image legt build.sh VERSION naast deze module; in de repo staat hij twee mappen hoger
    for path in (os.path.join(HERE, "VERSION"), os.path.join(HERE, "..", "..", "VERSION")):
        try:
            with open(path, encoding="utf-8") as f:
                v = f.read().strip()
            if v:
                return v
        except OSError:
            pass
    return "?"


VERSION = _read()


def parse(v):
    """'v1.10' -> (1, 10), zodat versies goed te vergelijken zijn."""
    out = []
    for part in str(v).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)

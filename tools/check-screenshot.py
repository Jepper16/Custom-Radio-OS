#!/usr/bin/env python3
"""Controleert of een schermafdruk de radio-app laat zien (gebruikt door CI).

Zoekt naar de oranje accentkleur van de app en de donkere achtergrond, en
print een kleine ASCII-weergave van het scherm in de log.
"""

import sys

from PIL import Image

ACCENT = (255, 138, 61)


def close(c, ref, tol=30):
    return all(abs(a - b) <= tol for a, b in zip(c[:3], ref))


def main(path):
    img = Image.open(path).convert("RGB")
    w, h = img.size
    small = img.resize((min(w, 320), int(h * min(w, 320) / w)))
    px = [small.getpixel((x, y)) for y in range(small.height) for x in range(small.width)]
    accent = sum(1 for c in px if close(c, ACCENT))
    bg = sum(1 for c in px if sum(c) / 3 < 60)  # donkere app-achtergrond en panelen
    print(f"scherm {w}x{h}: accent={accent / len(px):.1%} donker={bg / len(px):.1%}")
    cols = 100
    rows = int(h / w * cols / 2)
    prev = img.resize((cols, rows))
    for y in range(rows):
        line = ""
        for x in range(cols):
            c = prev.getpixel((x, y))
            if close(c, ACCENT, 60):
                line += "#"
            else:
                lum = sum(c) / 3
                line += " .:-=+*%@"[min(8, int(lum / 29))]
        print(line)
    ok = accent / len(px) > 0.003 and bg / len(px) > 0.5
    print("RESULTAAT:", "radio-app zichtbaar" if ok else "radio-app NIET gevonden")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

#!/usr/bin/env python3
"""Maakt de afbeeldingen voor het opstartscherm (plymouth-thema 'radio-os').

Gebruik:  python3 tools/make-splash.py   (nodig: pygame en het lettertype DejaVu Sans)
De afbeeldingen staan in de repo, dus dit hoeft alleen opnieuw als het ontwerp verandert.
"""

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "live/includes.chroot/usr/share/plymouth/themes/radio-os")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

BG = (14, 17, 22)
PANEL = (38, 45, 56)
TEXT = (238, 240, 244)
MUTED = (150, 158, 170)
ACCENT = (255, 138, 61)


def radio_icon(size):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    w, h = size, int(size * 0.66)
    body = pygame.Rect(0, size - h, w, h)
    # antenne
    pygame.draw.line(s, ACCENT, (int(w * 0.3), body.y + 4), (int(w * 0.72), int(size * 0.08)), max(4, size // 28))
    pygame.draw.circle(s, ACCENT, (int(w * 0.72), int(size * 0.08)), max(5, size // 22))
    pygame.draw.rect(s, ACCENT, body, border_radius=size // 9)
    # luidspreker
    c = (body.x + int(w * 0.3), body.centery)
    pygame.draw.circle(s, BG, c, int(h * 0.32))
    pygame.draw.circle(s, ACCENT, c, int(h * 0.14))
    # schaal en knop
    x0, x1 = body.x + int(w * 0.58), body.right - int(w * 0.1)
    for i in range(4):
        y = body.y + int(h * (0.24 + i * 0.12))
        pygame.draw.line(s, BG, (x0, y), (x1, y), max(2, size // 50))
    pygame.draw.circle(s, BG, ((x0 + x1) // 2, body.y + int(h * 0.78)), int(h * 0.1))
    return s


def main():
    pygame.init()
    os.makedirs(OUT, exist_ok=True)
    icon = radio_icon(150)
    title = pygame.font.Font(FONT, 46).render("Radio OS", True, TEXT)
    w = max(icon.get_width(), title.get_width()) + 20
    logo = pygame.Surface((w, icon.get_height() + 24 + title.get_height()), pygame.SRCALPHA)
    logo.blit(icon, ((w - icon.get_width()) // 2, 0))
    logo.blit(title, ((w - title.get_width()) // 2, icon.get_height() + 24))
    pygame.image.save(logo, os.path.join(OUT, "logo.png"))

    bw, bh = 320, 8
    for name, col in (("progress-bg.png", PANEL), ("progress.png", ACCENT)):
        bar = pygame.Surface((bw, bh), pygame.SRCALPHA)
        pygame.draw.rect(bar, col, bar.get_rect(), border_radius=bh // 2)
        pygame.image.save(bar, os.path.join(OUT, name))

    font = pygame.font.Font(FONT_REG, 22)
    lines = [font.render("Radio OS wordt bijgewerkt", True, TEXT),
             font.render("Niet uitzetten – dit duurt ongeveer een minuut", True, MUTED)]
    msg = pygame.Surface((max(l.get_width() for l in lines), sum(l.get_height() for l in lines) + 8),
                         pygame.SRCALPHA)
    y = 0
    for l in lines:
        msg.blit(l, ((msg.get_width() - l.get_width()) // 2, y))
        y += l.get_height() + 8
    pygame.image.save(msg, os.path.join(OUT, "update.png"))
    print("afbeeldingen geschreven naar", OUT)


if __name__ == "__main__":
    sys.exit(main())

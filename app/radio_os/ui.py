"""Volledig-scherm radio-interface (pygame). Werkt met aanraakscherm, muis en toetsenbord."""

import datetime
import logging
import math
import os
import queue
import threading
import time

import pygame

from . import alarm as A
from . import touch as TOUCH
from . import logos as L
from . import news as NEWS
from . import player as P
from . import sonos as SONOS
from . import stations as S
from . import system as SYS
from . import weather as W
from .version import VERSION

log = logging.getLogger("radio.ui")

# ------------------------------------------------------------------- kleuren
BG = (14, 17, 22)
PANEL = (26, 31, 39)
PANEL_HI = (38, 45, 56)
LINE = (52, 60, 72)
TEXT = (238, 240, 244)
MUTED = (150, 158, 170)
ACCENT = (255, 138, 61)
ACCENT_DIM = (120, 70, 38)
GOOD = (94, 200, 120)
BAD = (235, 87, 87)

SLEEP_STEPS = [0, 15, 30, 60, 90]
IDLE_STEPS = [0, 2, 5, 15]   # minuten tot het klokscherm verschijnt (0 = nooit)
NIGHT_STEPS = [0, 22, 23, 24]  # nachtmodus: beginuur (24 = middernacht), 0 = uit
NIGHT_END = 7
NIGHT_MAX_VOLUME = 30
NIGHT_TINT = (175, 140, 105)  # scherm donkerder en warmer (vermenigvuldigd met elke kleur)
SLEEP_FADE_S = 60             # slaaptimer: in de laatste minuut wordt het geluid langzaam zachter
FAVORITES = 4                 # zoveel zenders als grote knoppen op het thuisscherm
INPUT_KINDS = {"touchscreen": "Aanraakscherm", "pen": "Pen", "touchpad": "Touchpad", "muis": "Muis",
               "toetsenbord": "Toetsenbord"}


def night_text(start):
    if not start:
        return "Uit"
    return f"{start % 24:02d}:00–{NIGHT_END:02d}:00 · scherm gedimd en warmer, volume max {NIGHT_MAX_VOLUME}%"


def idle_text(mins):
    return "Uit" if not mins else f"Na {mins} minuten"

FONT_DIRS = ["/usr/share/fonts/truetype/dejavu"]


# =================================================================== helpers
class Fonts:
    def __init__(self):
        self.regular = self.bold = None
        for d in FONT_DIRS:
            r, b = os.path.join(d, "DejaVuSans.ttf"), os.path.join(d, "DejaVuSans-Bold.ttf")
            if os.path.exists(r):
                self.regular = r
                self.bold = b if os.path.exists(b) else r
                break
        self._cache = {}
        self._text_cache = {}

    def get(self, size, bold=False):
        key = (int(size), bold)
        if key not in self._cache:
            path = self.bold if bold else self.regular
            self._cache[key] = pygame.font.Font(path, max(8, int(size)))
        return self._cache[key]

    def render(self, text, size, color, bold=False):
        key = (text, int(size), color, bold)
        surf = self._text_cache.get(key)
        if surf is None:
            if len(self._text_cache) > 600:
                self._text_cache.clear()
            surf = self.get(size, bold).render(text, True, color)
            self._text_cache[key] = surf
        return surf


def ellipsize(font, text, max_w):
    if font.size(text)[0] <= max_w:
        return text
    while text and font.size(text + "…")[0] > max_w:
        text = text[:-1]
    return text + "…"


def wrap(font, text, max_w, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.size(t)[0] <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) == max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and " ".join(lines) != " ".join(words):
        lines[-1] = ellipsize(font, lines[-1] + " …", max_w)
    return [ellipsize(font, l, max_w) for l in lines[:max_lines]]


def blit_text(surf, fonts, text, size, color, pos, anchor="topleft", bold=False, max_w=None):
    if max_w:
        text = ellipsize(fonts.get(size, bold), text, max_w)
    img = fonts.render(text, size, color, bold)
    r = img.get_rect(**{anchor: pos})
    surf.blit(img, r)
    return r


def draw_icon(surf, kind, rect, color):
    cx, cy = rect.center
    s = min(rect.w, rect.h) * 0.32
    if kind == "play":
        pts = [(cx - s * 0.7, cy - s), (cx - s * 0.7, cy + s), (cx + s, cy)]
        pygame.draw.polygon(surf, color, pts)
    elif kind == "stop":
        pygame.draw.rect(surf, color, pygame.Rect(cx - s * 0.8, cy - s * 0.8, s * 1.6, s * 1.6),
                         border_radius=int(s * 0.2))
    elif kind in ("next", "prev"):
        d = 1 if kind == "next" else -1
        a = s * 0.9
        for off in (-a * 0.55, a * 0.55):
            x0 = cx + off * d - d * a * 0.55
            pts = [(x0, cy - a * 0.8), (x0, cy + a * 0.8), (x0 + d * a * 1.1, cy)]
            pygame.draw.polygon(surf, color, pts)
    elif kind == "back":
        w = max(3, int(s * 0.28))
        pygame.draw.lines(surf, color, False,
                          [(cx + s * 0.35, cy - s * 0.8), (cx - s * 0.45, cy), (cx + s * 0.35, cy + s * 0.8)], w)
    elif kind == "plus" or kind == "minus":
        w = max(3, int(s * 0.25))
        pygame.draw.line(surf, color, (cx - s * 0.75, cy), (cx + s * 0.75, cy), w)
        if kind == "plus":
            pygame.draw.line(surf, color, (cx, cy - s * 0.75), (cx, cy + s * 0.75), w)
    elif kind == "check":
        w = max(3, int(s * 0.25))
        pygame.draw.lines(surf, color, False,
                          [(cx - s * 0.7, cy), (cx - s * 0.15, cy + s * 0.6), (cx + s * 0.8, cy - s * 0.6)], w)
    elif kind == "cross":
        w = max(3, int(s * 0.25))
        pygame.draw.line(surf, color, (cx - s * 0.6, cy - s * 0.6), (cx + s * 0.6, cy + s * 0.6), w)
        pygame.draw.line(surf, color, (cx - s * 0.6, cy + s * 0.6), (cx + s * 0.6, cy - s * 0.6), w)
    elif kind in ("up", "down"):
        d = -1 if kind == "up" else 1
        pts = [(cx - s * 0.7, cy - d * s * 0.35), (cx + s * 0.7, cy - d * s * 0.35), (cx, cy + d * s * 0.5)]
        pygame.draw.polygon(surf, color, pts)
    elif kind == "speaker":
        body = [(cx - s * 0.9, cy - s * 0.35), (cx - s * 0.45, cy - s * 0.35), (cx + s * 0.1, cy - s * 0.85),
                (cx + s * 0.1, cy + s * 0.85), (cx - s * 0.45, cy + s * 0.35), (cx - s * 0.9, cy + s * 0.35)]
        pygame.draw.polygon(surf, color, body)
        w = max(2, int(s * 0.14))
        for r in (0.55, 0.95):
            pygame.draw.arc(surf, color, pygame.Rect(cx - s * r + s * 0.2, cy - s * r, s * r * 2, s * r * 2),
                            -0.8, 0.8, w)
    elif kind == "lock":
        bw, bh = s * 1.1, s * 0.85
        body = pygame.Rect(cx - bw / 2, cy - bh / 2 + s * 0.25, bw, bh)
        pygame.draw.arc(surf, color, pygame.Rect(cx - bw * 0.35, cy - s * 0.75, bw * 0.7, s * 1.1),
                        0, math.pi, max(2, int(s * 0.15)))
        pygame.draw.rect(surf, color, body, border_radius=max(1, int(s * 0.12)))


def draw_logo(surf, app, st, rect):
    """Zenderlogo in een afgerond vierkant; zonder logo de beginletters van de naam."""
    radius = int(rect.w * 0.18)
    img = app.logos.get(st, int(rect.w * 0.84)) if st else None
    if img:
        pygame.draw.rect(surf, (244, 244, 246), rect, border_radius=radius)
        surf.blit(img, img.get_rect(center=rect.center))
    else:
        pygame.draw.rect(surf, PANEL_HI, rect, border_radius=radius)
        blit_text(surf, app.fonts, L.initials(st["name"] if st else ""), max(8, int(rect.h * 0.36)), ACCENT,
                  rect.center, "center", bold=True)


def draw_battery(surf, app, bat, right, cy):
    """Accu-symbool met percentage; geeft de linkerkant terug."""
    u = app.u
    body = pygame.Rect(0, 0, int(u * 5.6), int(u * 2.8))
    body.midright = (right - int(u * 0.7), cy)
    pct = max(0, min(100, bat["percent"]))
    low = pct <= 15 and not bat["plugged"]
    col = BAD if low else (GOOD if bat["plugged"] else TEXT)
    pygame.draw.rect(surf, MUTED, body, max(1, u // 3), border_radius=max(2, u // 2))
    pygame.draw.rect(surf, MUTED, (body.right, cy - u * 0.6, u * 0.6, u * 1.2), border_radius=1)
    inner = body.inflate(-u, -u)
    inner.w = max(1, int(inner.w * pct / 100))
    pygame.draw.rect(surf, col, inner, border_radius=max(1, u // 4))
    if bat["charging"]:
        cx, h = body.centerx, body.h * 0.42
        pts = [(cx + h * 0.15, cy - h), (cx - h * 0.45, cy + h * 0.1), (cx - h * 0.02, cy + h * 0.1),
               (cx - h * 0.15, cy + h), (cx + h * 0.45, cy - h * 0.1), (cx + h * 0.02, cy - h * 0.1)]
        pygame.draw.polygon(surf, BG, [(x + 1, y + 1) for x, y in pts])
        pygame.draw.polygon(surf, TEXT, pts)
    r = blit_text(surf, app.fonts, f"{pct}%", app.fs_small, BAD if low else MUTED,
                  (body.x - u, cy), "midright")
    return r.x


def draw_signal(surf, rect, level, color, dim):
    """Signaalsterkte als vier balkjes (level 0..4)."""
    n = 4
    gap = max(1, rect.w // 14)
    bw = (rect.w - gap * (n - 1)) // n
    for i in range(n):
        h = rect.h * (i + 1) / n
        r = pygame.Rect(rect.x + i * (bw + gap), rect.bottom - h, bw, h)
        pygame.draw.rect(surf, color if i < level else dim, r, border_radius=max(1, bw // 4))


class Button:
    def __init__(self, rect, label="", action=None, icon=None, style="normal", enabled=True):
        self.rect = pygame.Rect(rect)
        self.label, self.action, self.icon, self.style, self.enabled = label, action, icon, style, enabled

    def draw(self, surf, app, pressed=False):
        bg = {"normal": PANEL_HI, "accent": ACCENT, "danger": BAD, "flat": None,
              "ghost": PANEL}.get(self.style, PANEL_HI)
        fg = BG if self.style in ("accent",) else TEXT
        if not self.enabled:
            fg = MUTED
        if pressed and bg is not None:
            bg = tuple(min(255, c + 30) for c in bg)
        elif pressed:
            bg = PANEL_HI
        if bg is not None:
            radius = self.rect.h // 2 if self.style == "accent" and self.rect.w == self.rect.h else app.u * 1.6
            pygame.draw.rect(surf, bg, self.rect, border_radius=int(radius))
        if self.icon and self.label:
            ir = pygame.Rect(self.rect.x + app.u, self.rect.y, self.rect.h, self.rect.h)
            draw_icon(surf, self.icon, ir, fg)
            blit_text(surf, app.fonts, self.label, app.fs_normal, fg, (ir.right, self.rect.centery),
                      "midleft", max_w=self.rect.right - ir.right - app.u)
        elif self.icon:
            draw_icon(surf, self.icon, self.rect, fg)
        elif self.label:
            blit_text(surf, app.fonts, self.label, app.fs_normal, fg, self.rect.center, "center",
                      bold=self.style == "accent", max_w=self.rect.w - app.u)

    def hit(self, pos):
        return self.enabled and self.rect.collidepoint(pos)


class ListView:
    """Verticaal scrollende lijst. Rijen tekent de eigenaar via draw_row(surf, rect, item, i)."""

    def __init__(self, rect, row_h, draw_row, on_tap):
        self.rect = pygame.Rect(rect)
        self.row_h = int(row_h)
        self.draw_row, self.on_tap = draw_row, on_tap
        self.items = []
        self.offset = 0.0

    def set_items(self, items):
        self.items = list(items)
        self.clamp()

    def max_offset(self):
        return max(0, len(self.items) * self.row_h - self.rect.h)

    def clamp(self):
        self.offset = max(0.0, min(self.offset, self.max_offset()))

    def scroll(self, dy):
        self.offset -= dy
        self.clamp()

    def ensure_visible(self, i):
        top = i * self.row_h
        if top < self.offset:
            self.offset = top
        elif top + self.row_h > self.offset + self.rect.h:
            self.offset = top + self.row_h - self.rect.h
        self.clamp()

    def draw(self, surf):
        old = surf.get_clip()
        surf.set_clip(self.rect.clip(old) if old else self.rect)
        first = int(self.offset // self.row_h)
        y = self.rect.y - (self.offset - first * self.row_h)
        i = first
        while i < len(self.items) and y < self.rect.bottom:
            self.draw_row(surf, pygame.Rect(self.rect.x, int(y), self.rect.w, self.row_h), self.items[i], i)
            y += self.row_h
            i += 1
        surf.set_clip(old)
        if self.max_offset() > 0:  # schuifbalkje
            frac = self.rect.h / (len(self.items) * self.row_h)
            bh = max(20, int(self.rect.h * frac))
            by = self.rect.y + int((self.rect.h - bh) * (self.offset / self.max_offset()))
            pygame.draw.rect(surf, LINE, (self.rect.right - 4, by, 3, bh), border_radius=2)

    def tap(self, pos):
        if not self.rect.collidepoint(pos):
            return False
        i = int((pos[1] - self.rect.y + self.offset) // self.row_h)
        if 0 <= i < len(self.items):
            row = pygame.Rect(self.rect.x, self.rect.y + i * self.row_h - int(self.offset), self.rect.w, self.row_h)
            self.on_tap(i, self.items[i], pos, row)
        return True


class Keyboard:
    LETTERS = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"]
    SYMBOLS = ["1234567890", "!@#$%^&*()", "-_=+;:'\"/", ".,?<>[]{}"]

    def __init__(self, rect, on_key):
        self.rect = pygame.Rect(rect)
        self.on_key = on_key
        self.shift = False
        self.symbols = False
        self.keys = []
        self.layout()

    def layout(self):
        rows = self.SYMBOLS if self.symbols else self.LETTERS
        nrows = len(rows) + 1
        gap = max(3, self.rect.h // 60)
        kh = (self.rect.h - gap * (nrows + 1)) / nrows
        kw = (self.rect.w - gap * 11) / 10
        self.keys = []
        y = self.rect.y + gap
        for ri, row in enumerate(rows):
            keys = []  # (label, waarde, breedte-factor)
            for c in row:
                label = c.upper() if (self.shift and not self.symbols) else c
                keys.append((label, label, 1.0))
            if ri == len(rows) - 1:
                if not self.symbols:
                    keys.insert(0, ("⇧", "SHIFT", 1.5))
                keys.append(("⌫", "BKSP", 1.5))
            total = sum(k[2] for k in keys) * kw + (len(keys) - 1) * gap
            x = self.rect.x + (self.rect.w - total) / 2
            for label, val, mult in keys:
                w = kw * mult
                self.keys.append((pygame.Rect(x, y, w, kh), label, val))
                x += w + gap
            y += kh + gap
        bottom = [("?123" if not self.symbols else "ABC", "MODE", 2.0), ("spatie", " ", 5.0),
                  ("OK", "ENTER", 2.0)]
        total = sum(b[2] for b in bottom) * kw + (len(bottom) - 1) * gap
        x = self.rect.x + (self.rect.w - total) / 2
        for label, val, mult in bottom:
            w = kw * mult
            self.keys.append((pygame.Rect(x, y, w, kh), label, val))
            x += w + gap

    def draw(self, surf, app, pressed_pos=None):
        pygame.draw.rect(surf, PANEL, self.rect)
        for r, label, val in self.keys:
            special = val in ("SHIFT", "BKSP", "MODE", "ENTER")
            col = ACCENT if val == "ENTER" else (PANEL_HI if not special else LINE)
            if val == "SHIFT" and self.shift:
                col = ACCENT_DIM
            if pressed_pos and r.collidepoint(pressed_pos):
                col = tuple(min(255, c + 40) for c in col)
            pygame.draw.rect(surf, col, r, border_radius=int(app.u))
            fg = BG if val == "ENTER" else TEXT
            size = app.fs_normal if len(label) == 1 else app.fs_small
            blit_text(surf, app.fonts, label, size, fg, r.center, "center", bold=val == "ENTER")

    def tap(self, pos):
        for r, label, val in self.keys:
            if r.collidepoint(pos):
                if val == "SHIFT":
                    self.shift = not self.shift
                    self.layout()
                elif val == "MODE":
                    self.symbols = not self.symbols
                    self.layout()
                else:
                    self.on_key(val)
                    if self.shift and len(val) == 1:
                        self.shift = False
                        self.layout()
                return True
        return self.rect.collidepoint(pos)


# =================================================================== schermen
class Screen:
    def __init__(self, app):
        self.app = app
        self.buttons = []

    def layout(self, w, h):
        pass

    def draw(self, surf):
        pass

    def tap(self, pos):
        for b in self.buttons:
            if b.hit(pos):
                if b.action:
                    b.action()
                return True
        return False

    def drag(self, pos, dy):
        pass

    def key(self, ev):
        return False

    def text(self, t):
        pass

    def tick(self):
        pass

    def header(self, surf, title):
        app = self.app
        pygame.draw.rect(surf, PANEL, (0, 0, app.w, app.bar_h))
        blit_text(surf, app.fonts, title, app.fs_large, TEXT, (app.bar_h + app.u, app.bar_h // 2),
                  "midleft", bold=True, max_w=app.w - app.bar_h * 2)

    def header_button(self, label, action):
        """Knop rechts in de kopbalk, zo breed als de tekst."""
        app = self.app
        bw = app.fonts.get(app.fs_normal).size(label)[0] + app.u * 6
        return Button((app.w - bw - app.u, app.u, bw, app.bar_h - app.u * 2), label, action)

    def back_button(self):
        app = self.app
        return Button((app.u * 0.5, app.u * 0.5, app.bar_h - app.u, app.bar_h - app.u), icon="back",
                      action=app.pop, style="flat")


class MainScreen(Screen):
    def layout(self, w, h):
        app = self.app
        u, bar = app.u, app.bar_h
        self.landscape = w >= h * 1.1
        nav_h = int(bar * 1.1)
        body = pygame.Rect(0, bar, w, h - bar - nav_h)
        if self.landscape:
            self.np_rect = pygame.Rect(body.x + u * 2, body.y + u * 2, int(body.w * 0.56) - u * 3, body.h - u * 4)
            list_rect = pygame.Rect(self.np_rect.right + u * 2, body.y + u * 2,
                                    body.right - self.np_rect.right - u * 4, body.h - u * 4)
        else:
            self.np_rect = pygame.Rect(body.x + u * 2, body.y + u * 2, body.w - u * 4, int(body.h * 0.55))
            list_rect = pygame.Rect(body.x + u * 2, self.np_rect.bottom + u * 2, body.w - u * 4,
                                    body.bottom - self.np_rect.bottom - u * 4)
        self.list = ListView(list_rect, max(app.fs_normal * 2.6, u * 9), self.draw_station, self.tap_station)
        self.list.set_items(app.lib.stations)
        r = self.np_rect
        # bediening
        big = int(min(r.w * 0.24, r.h * 0.26))
        small = int(big * 0.72)
        cy = r.y + int(r.h * 0.62)
        self.btn_play = Button((r.centerx - big // 2, cy - big // 2, big, big), icon="play",
                               action=app.toggle_play, style="accent")
        self.btn_prev = Button((r.centerx - big // 2 - u * 3 - small, cy - small // 2, small, small),
                               icon="prev", action=lambda: app.step_station(-1), style="ghost")
        self.btn_next = Button((r.centerx + big // 2 + u * 3, cy - small // 2, small, small),
                               icon="next", action=lambda: app.step_station(1), style="ghost")
        vb = int(small * 0.8)
        vy = r.bottom - vb - u
        self.btn_vdown = Button((r.x + u * 2, vy, vb, vb), icon="minus", action=lambda: app.change_volume(-5))
        self.btn_vup = Button((r.right - u * 2 - vb, vy, vb, vb), icon="plus", action=lambda: app.change_volume(5))
        self.vol_rect = pygame.Rect(self.btn_vdown.rect.right + u * 2, vy + vb // 2 - u,
                                    self.btn_vup.rect.x - self.btn_vdown.rect.right - u * 4, u * 2)
        # navigatie onderaan
        labels = [("Thuis", lambda: app.push(HomeScreen(app))),
                  ("Zoeken", lambda: app.push(SearchScreen(app))),
                  ("Slaaptimer", app.cycle_sleep),
                  ("Instellingen", lambda: app.push(SettingsScreen(app)))]
        bw = (w - u * 2 * (len(labels) + 1)) / len(labels)
        ny = h - nav_h + u
        self.nav = [Button((u * 2 + i * (bw + u * 2), ny, bw, nav_h - u * 2), lbl, act)
                    for i, (lbl, act) in enumerate(labels)]
        self.btn_sleep = self.nav[2]
        self.btn_out = Button((0, 0, 1, 1), "", lambda: app.push(SoundScreen(app)), icon="speaker")
        self.buttons = [self.btn_play, self.btn_prev, self.btn_next, self.btn_vdown, self.btn_vup] + self.nav

    def show_output(self):
        return bool(self.app.sonos_groups) or self.app.player is not self.app.local_player

    def tap(self, pos):
        if self.show_output() and self.btn_out.hit(pos):
            self.btn_out.action()
            return True
        return self._tap(pos)

    def draw_station(self, surf, rect, st, i):
        app = self.app
        playing = app.current_url == st["url"]
        inner = rect.inflate(-app.u * 0.6, -app.u * 0.6)
        pygame.draw.rect(surf, PANEL_HI if playing else PANEL, inner, border_radius=int(app.u * 1.2))
        if playing:
            pygame.draw.rect(surf, ACCENT, (inner.x, inner.y + app.u, app.u * 0.6, inner.h - app.u * 2),
                             border_radius=3)
        lr = pygame.Rect(inner.x + app.u * 1.4, inner.y + app.u * 0.8, inner.h - app.u * 1.6, inner.h - app.u * 1.6)
        draw_logo(surf, app, st, lr)
        x = lr.right + app.u * 1.6
        maxw = inner.right - x - app.u
        if st.get("info"):
            blit_text(surf, app.fonts, st["name"], app.fs_normal, ACCENT if playing else TEXT,
                      (x, inner.centery + 1), "bottomleft", bold=True, max_w=maxw)
            blit_text(surf, app.fonts, st["info"], app.fs_small, MUTED, (x, inner.centery + 2),
                      "topleft", max_w=maxw)
        else:
            blit_text(surf, app.fonts, st["name"], app.fs_normal, ACCENT if playing else TEXT,
                      (x, inner.centery), "midleft", bold=True, max_w=maxw)

    def tap_station(self, i, st, pos, row):
        self.app.play_station(st)

    def _tap(self, pos):
        if getattr(self, "weather_rect", None) and self.weather_rect.collidepoint(pos):
            self.app.open_weather()
            return True
        if self.vol_rect.inflate(0, self.app.u * 4).collidepoint(pos):
            frac = (pos[0] - self.vol_rect.x) / max(1, self.vol_rect.w)
            self.app.set_volume(round(frac * 20) * 5)
            return True
        if super().tap(pos):
            return True
        return self.list.tap(pos)

    def drag(self, pos, dy):
        if self.list.rect.collidepoint(pos):
            self.list.scroll(dy)

    def tick(self):
        if self.list.items != self.app.lib.stations:
            self.list.set_items(self.app.lib.stations)

    def draw(self, surf):
        app = self.app
        u = app.u
        # bovenbalk
        pygame.draw.rect(surf, PANEL, (0, 0, app.w, app.bar_h))
        # links: datum, weer en alleen bij problemen het netwerk
        cy = app.bar_h // 2
        x = blit_text(surf, app.fonts, W.date_text(datetime.date.today()), app.fs_normal, TEXT,
                      (u * 2, cy), "midleft", bold=True).right
        if app.net[0] not in ("wifi", "ethernet"):
            blit_text(surf, app.fonts, "Geen netwerk", app.fs_small, BAD, (x + u * 2.5, cy), "midleft")
        elif app.weather:
            wx = app.weather
            isz = int(app.bar_h * 0.72)
            draw_weather_icon(surf, W.describe(wx["code"], wx["is_day"])[1],
                              pygame.Rect(x + u * 2, cy - isz // 2, isz, isz))
            x = blit_text(surf, app.fonts, W.temp_text(wx["temp"]), app.fs_normal, TEXT,
                          (x + u * 2.5 + isz, cy), "midleft").right
        self.weather_rect = pygame.Rect(0, 0, x + u * 2, app.bar_h)
        clock = blit_text(surf, app.fonts, time.strftime("%H:%M"), app.fs_large, TEXT,
                          (app.w - u * 2, app.bar_h // 2), "midright", bold=True)
        left = clock.x
        if app.battery:
            left = draw_battery(surf, app, app.battery, clock.x - u * 2, app.bar_h // 2)
        show_out = self.show_output()
        alarm = app.alarm_label()
        if alarm:
            aw = app.fonts.get(app.fs_small).size(alarm)[0]
            # in een smal (staand) scherm gaat de luidsprekerknop voor
            if not show_out or (left - u * 3 - aw) - self.weather_rect.right > u * 30:
                left = blit_text(surf, app.fonts, alarm, app.fs_small, MUTED, (left - u * 3, cy), "midright").x
        if show_out:
            free = pygame.Rect(self.weather_rect.right + u, u, left - self.weather_rect.right - u * 3, app.bar_h - u * 2)
            label = app.output_name()
            pw = min(free.w, app.fonts.get(app.fs_normal).size(label)[0] + app.bar_h + u * 3)
            self.btn_out.rect = pygame.Rect(0, 0, max(pw, app.bar_h), free.h)
            self.btn_out.rect.center = free.center
            self.btn_out.label = label
            self.btn_out.draw(surf, app, app.pressed(self.btn_out.rect))
            if app.player is not app.local_player:
                pygame.draw.rect(surf, ACCENT, self.btn_out.rect, max(2, u // 3), border_radius=int(u * 1.6))
        # slaaptimer: resterende tijd op de eigen knop
        if app.sleep_until:
            mins = max(0, int((app.sleep_until - time.monotonic() + 59) // 60))
            self.btn_sleep.label = f"Slaaptimer · {mins} min"
            self.btn_sleep.style = "accent"
        else:
            self.btn_sleep.label, self.btn_sleep.style = "Slaaptimer", "normal"

        # 'nu speelt'-paneel
        r = self.np_rect
        pygame.draw.rect(surf, PANEL, r, border_radius=int(u * 2))
        tx, tw = r.x + u * 3, r.w - u * 6
        y = r.y + u * 2.5
        if app.current_station:
            size = int(min(r.h * 0.3, r.w * 0.22))
            draw_logo(surf, app, app.current_station, pygame.Rect(tx, y, size, size))
            tx, tw = tx + size + u * 2.5, tw - size - u * 2.5
        name = app.current_name or "Kies een zender"
        title_size = app.fs_huge if app.fonts.get(app.fs_huge, True).size(name)[0] <= tw else app.fs_large
        rr = blit_text(surf, app.fonts, name, title_size, TEXT, (tx, y), bold=True, max_w=tw)
        y = rr.bottom + u
        state = app.player.state
        if state == P.PLAYING:
            status, scol = "Speelt", GOOD
        elif state in (P.CONNECTING, P.BUFFERING):
            status, scol = "Verbinden…" if state == P.CONNECTING else "Bufferen…", ACCENT
        elif state == P.ERROR:
            status, scol = app.player.error or "Fout", BAD
        else:
            status, scol = ("Gestopt" if app.current_name else "Tik op een zender om te luisteren"), MUTED
        rr = blit_text(surf, app.fonts, status, app.fs_small, scol, (tx, y), max_w=tw)
        y = rr.bottom + u
        if app.player.title:
            font = app.fonts.get(app.fs_normal)
            for line in wrap(font, app.player.title, tw, 2):
                rr = blit_text(surf, app.fonts, line, app.fs_normal, TEXT, (tx, y))
                y = rr.bottom
        # knoppen
        playing = app.player.want_url is not None
        self.btn_play.icon = "stop" if playing else "play"
        for b in (self.btn_prev, self.btn_play, self.btn_next, self.btn_vdown, self.btn_vup):
            b.draw(surf, app, app.pressed(b.rect))
        # volume
        vr = self.vol_rect
        pygame.draw.rect(surf, LINE, vr, border_radius=u)
        fill = vr.copy()
        fill.w = int(vr.w * app.player.volume / 100)
        pygame.draw.rect(surf, ACCENT, fill, border_radius=u)
        pygame.draw.circle(surf, TEXT, (fill.right, vr.centery), int(u * 1.6))
        blit_text(surf, app.fonts, f"Volume {app.player.volume}%", app.fs_small, MUTED,
                  (vr.centerx, vr.y - u * 0.8), "midbottom")

        # zenderlijst
        self.list.draw(surf)
        if not self.list.items:
            blit_text(surf, app.fonts, "Nog geen zenders – gebruik Zoeken", app.fs_small, MUTED,
                      self.list.rect.center, "center")
        for b in self.nav:
            b.draw(surf, app, app.pressed(b.rect))


class HomeScreen(Screen):
    """Thuisscherm: klok, weer met buienradar, nieuws en onderaan een kleine radiobediening."""

    def layout(self, w, h):
        app = self.app
        u = app.u
        self.landscape = w >= h * 1.1
        mini_h = int(app.bar_h * 1.35)
        self.mini = pygame.Rect(u * 2, h - mini_h - u * 2, w - u * 4, mini_h)
        # favorieten: de eerste zenders uit de lijst als grote knoppen boven de minispeler
        self.favorites = list(app.lib.stations[:FAVORITES])
        fav_h = int(app.bar_h * 1.05) if self.favorites else 0
        self.fav_rect = pygame.Rect(u * 2, self.mini.y - fav_h - u * 1.5, w - u * 4, fav_h)
        bottom = self.fav_rect.y if self.favorites else self.mini.y
        n = len(self.favorites)
        tw = (self.fav_rect.w - u * 1.5 * (n - 1)) / n if n else 0
        self.fav_tiles = [(pygame.Rect(int(self.fav_rect.x + i * (tw + u * 1.5)), self.fav_rect.y, int(tw), fav_h), st)
                          for i, st in enumerate(self.favorites)]
        top = u * 2
        if self.landscape:
            lw = int(w * 0.56)
            self.clock_rect = pygame.Rect(u * 3, top, lw - u * 4, int(h * 0.36))
            self.news_rect = pygame.Rect(u * 2, self.clock_rect.bottom, lw - u * 3, bottom - self.clock_rect.bottom - u * 2)
            self.wx_rect = pygame.Rect(lw + u, top, w - lw - u * 3, bottom - top - u * 2)
        else:
            self.clock_rect = pygame.Rect(u * 3, top, w - u * 6, int(h * 0.23))
            self.wx_rect = pygame.Rect(u * 2, self.clock_rect.bottom, w - u * 4, int(h * 0.34))
            self.news_rect = pygame.Rect(u * 2, self.wx_rect.bottom + u * 2, w - u * 4,
                                         bottom - self.wx_rect.bottom - u * 4)
        m = self.mini
        b = m.h - u * 2
        rw = int(b * (2.6 if self.landscape else 1.8))
        self.btn_radio = Button((m.right - u - rw, m.y + u, rw, b), "Radio", app.pop)
        self.btn_next = Button((self.btn_radio.rect.x - u * 2 - b, m.y + u, b, b), icon="next",
                               action=lambda: app.step_station(1), style="ghost")
        self.btn_play = Button((self.btn_next.rect.x - u - b, m.y + u, b, b), icon="play",
                               action=app.toggle_play, style="accent")
        self.buttons = [self.btn_radio, self.btn_next, self.btn_play]
        self.news_rows = []

    def tap(self, pos):
        if super().tap(pos):
            return True
        app = self.app
        if self.wx_rect.collidepoint(pos):
            app.open_weather()
            return True
        for rect, item in self.news_rows:
            if rect.collidepoint(pos):
                app.dialog = Dialog(app, item["title"], item["summary"] or "Geen samenvatting.",
                                    [("Sluiten", None, "accent")])
                return True
        for rect, st in self.fav_tiles:
            if rect.collidepoint(pos):
                if app.current_url == st["url"] and app.player.want_url:
                    app.player.stop()
                else:
                    app.play_station(st)
                return True
        if self.mini.collidepoint(pos):
            app.pop()
            return True
        return False

    def key(self, ev):
        if ev.key == pygame.K_ESCAPE:
            self.app.pop()
            return True
        return False

    def draw(self, surf):
        app = self.app
        u = app.u
        # klok en datum
        c = self.clock_rect
        size = int(min(c.h * 0.55, c.w * 0.36))
        r = blit_text(surf, app.fonts, time.strftime("%H:%M"), size, TEXT, (c.x, c.y), bold=True)
        today = datetime.date.today()
        date = f"{W.DAYS_LONG[today.weekday()]} {today.day} {W.MONTHS_LONG[today.month - 1]}"
        r = blit_text(surf, app.fonts, date, app.fs_large, MUTED, (c.x + u * 0.5, r.bottom))
        info = []
        if app.alarm_label():
            info.append(app.alarm_label())
        if app.battery:
            info.append(f"Accu {app.battery['percent']}%")
        if app.net[0] not in ("wifi", "ethernet"):
            info.append("Geen netwerk")
        if info and r.bottom + app.fs_small < c.bottom + u * 4:
            blit_text(surf, app.fonts, " · ".join(info), app.fs_small,
                      BAD if "Geen netwerk" in info else MUTED, (c.x + u * 0.5, r.bottom + u))
        self.draw_weather(surf)
        self.draw_news(surf)
        self.draw_favorites(surf)
        self.draw_mini(surf)

    def tick(self):
        if self.app.lib.stations[:FAVORITES] != self.favorites:
            self.layout(self.app.w, self.app.h)

    def draw_favorites(self, surf):
        app = self.app
        u = app.u
        for rect, st in self.fav_tiles:
            playing = app.current_url == st["url"] and app.player.want_url
            down = app.pressed(rect) and not app.dragging
            pygame.draw.rect(surf, PANEL_HI if (down or playing) else PANEL, rect, border_radius=int(u * 1.6))
            if playing:
                pygame.draw.rect(surf, ACCENT, rect, max(2, u // 3), border_radius=int(u * 1.6))
            col = ACCENT if playing else TEXT
            lr = pygame.Rect(rect.x + u, rect.y + u, rect.h - u * 2, rect.h - u * 2)
            if rect.w >= lr.w * 3.2:
                draw_logo(surf, app, st, lr)
                x = lr.right + u * 1.5
            else:
                x = rect.x + u * 1.5  # smalle knop (staand scherm): alleen de naam
            maxw = rect.right - x - u * 1.5
            if app.fonts.get(app.fs_normal, True).size(st["name"])[0] <= maxw:
                blit_text(surf, app.fonts, st["name"], app.fs_normal, col, (x, rect.centery), "midleft", bold=True)
            else:
                lines = wrap(app.fonts.get(app.fs_small, True), st["name"], maxw, 2)
                lh = app.fs_small * 1.2
                y = rect.centery - lh * len(lines) / 2
                for i, line in enumerate(lines):
                    blit_text(surf, app.fonts, line, app.fs_small, col, (x, y + i * lh), bold=True, max_w=maxw)

    def draw_weather(self, surf):
        app = self.app
        u = app.u
        r = self.wx_rect
        pygame.draw.rect(surf, PANEL, r, border_radius=int(u * 2))
        wx = app.weather
        if not app.weather_place():
            blit_text(surf, app.fonts, "Weer", app.fs_large, TEXT, (r.x + u * 3, r.y + u * 3), bold=True)
            for i, line in enumerate(wrap(app.fonts.get(app.fs_small), "Tik hier en vul je woonplaats in om "
                                          "het weer en de buienradar te zien.", r.w - u * 6, 3)):
                blit_text(surf, app.fonts, line, app.fs_small, MUTED, (r.x + u * 3, r.y + u * 10 + i * app.fs_small * 1.4))
            return
        if not wx:
            blit_text(surf, app.fonts, "Weer ophalen…", app.fs_normal, MUTED, (r.x + u * 3, r.y + u * 3))
            return
        desc, icon = W.describe(wx["code"], wx["is_day"])
        isz = int(min(r.h * 0.26, r.w * 0.3))
        draw_weather_icon(surf, icon, pygame.Rect(r.x + u * 2, r.y + u * 2, isz, isz))
        tr = blit_text(surf, app.fonts, W.temp_text(wx["temp"]), int(app.fs_huge * 1.3), TEXT,
                       (r.x + u * 4 + isz, r.y + u * 2), bold=True)
        place = (app.weather_place() or {}).get("name", "")
        dr = blit_text(surf, app.fonts, desc, app.fs_normal, TEXT, (r.x + u * 4 + isz, tr.bottom),
                       max_w=r.right - tr.x - u * 2)
        pr = blit_text(surf, app.fonts, place, app.fs_small, MUTED, (r.x + u * 4 + isz, dr.bottom),
                       max_w=r.right - tr.x - u * 2)
        y = max(r.y + u * 3 + isz, pr.bottom + u)
        # buienradar: neerslag per kwartier, twee uur vooruit
        rain = wx.get("rain") or []
        if rain:
            blit_text(surf, app.fonts, W.rain_text(rain), app.fs_small, TEXT, (r.x + u * 3, y))
            y += app.fs_small * 1.5
            gh = int(r.h * 0.17)
            g = pygame.Rect(r.x + u * 3, y, r.w - u * 6, gh)
            pygame.draw.line(surf, LINE, (g.x, g.bottom), (g.right, g.bottom), 2)
            n = len(rain)
            bw = g.w / n
            for i, (_, mm) in enumerate(rain):
                hgt = 0 if mm < W.WET_MM else max(u, min(1.0, mm / 2.0) * g.h)
                if hgt:
                    pygame.draw.rect(surf, (90, 160, 255), (g.x + i * bw + 2, g.bottom - hgt, bw - 4, hgt),
                                     border_radius=max(1, u // 2))
            for i in (0, n // 2, n - 1):
                label = "Nu" if i == 0 else rain[i][0]
                anchor = "topleft" if i == 0 else ("topright" if i == n - 1 else "midtop")
                x = g.x if i == 0 else (g.right if i == n - 1 else g.x + (i + 0.5) * bw)
                blit_text(surf, app.fonts, label, app.fs_small, MUTED, (x, g.bottom + u * 0.5), anchor)
            y = g.bottom + app.fs_small * 1.8
        # komende dagen
        names = ["Vandaag", "Morgen"]
        rh = max(app.fs_normal * 1.6, u * 6)
        for i, d in enumerate(wx.get("days") or []):
            if y + rh > r.bottom - u:
                break
            try:
                day = datetime.date.fromisoformat(d["date"])
                name = names[i] if i < 2 else W.DAYS_LONG[day.weekday()].capitalize()
            except ValueError:
                name = d["date"]
            draw_weather_icon(surf, W.describe(d["code"])[1], pygame.Rect(r.x + u * 2, y, rh, rh))
            blit_text(surf, app.fonts, name, app.fs_normal, TEXT, (r.x + u * 3 + rh, y + rh / 2), "midleft")
            blit_text(surf, app.fonts, f"{W.temp_text(d['max'])} / {W.temp_text(d['min'])}", app.fs_normal,
                      MUTED, (r.right - u * 3, y + rh / 2), "midright")
            y += rh

    def draw_news(self, surf):
        app = self.app
        u = app.u
        r = self.news_rect
        self.news_rows = []
        key = app.lib.state.get("news", "nos")
        if key == "off" or r.h < app.fs_normal * 3:
            return
        y = r.y + u
        blit_text(surf, app.fonts, f"Nieuws · {NEWS.source_name(key)}", app.fs_small, ACCENT, (r.x + u, y), bold=True)
        y += app.fs_small * 1.6
        if not app.news:
            msg = "Nieuws ophalen…" if app.net[0] in ("wifi", "ethernet") else "Geen internet"
            blit_text(surf, app.fonts, msg, app.fs_normal, MUTED, (r.x + u, y))
            return
        rh = int(app.fs_normal * 1.9)
        for item in app.news:
            if y + rh > r.bottom:
                break
            row = pygame.Rect(r.x, y, r.w, rh)
            if app.pressed(row) and not app.dragging:
                pygame.draw.rect(surf, PANEL, row, border_radius=int(u * 1.2))
            pygame.draw.circle(surf, MUTED, (r.x + u * 1.6, row.centery), max(2, u * 0.4))
            blit_text(surf, app.fonts, item["title"], app.fs_normal, TEXT, (r.x + u * 3.5, row.centery), "midleft",
                      max_w=r.w - u * 4.5)
            self.news_rows.append((row, item))
            y += rh

    def draw_mini(self, surf):
        app = self.app
        u = app.u
        m = self.mini
        pygame.draw.rect(surf, PANEL, m, border_radius=int(u * 2))
        lr = pygame.Rect(m.x + u, m.y + u, m.h - u * 2, m.h - u * 2)
        if app.current_station:
            draw_logo(surf, app, app.current_station, lr)
        x = (lr.right if app.current_station else m.x) + u * 2
        maxw = self.btn_play.rect.x - x - u * 2
        name = app.current_name or "Geen zender gekozen"
        blit_text(surf, app.fonts, name, app.fs_normal, TEXT, (x, m.centery + 1), "bottomleft", bold=True, max_w=maxw)
        sub = app.player.title or (f"Op {app.output_name()}" if app.player is not app.local_player else
                                   ("Speelt" if app.player.state == P.PLAYING else "Tik op Radio voor alle zenders"))
        blit_text(surf, app.fonts, sub, app.fs_small, MUTED, (x, m.centery + 2), "topleft", max_w=maxw)
        self.btn_play.icon = "stop" if app.player.want_url else "play"
        for b in self.buttons:
            b.draw(surf, app, app.pressed(b.rect))


class ClockScreen(Screen):
    """Rustig klokscherm als er een tijdje niets aangeraakt is. Een tik brengt je terug."""

    def draw(self, surf):
        app = self.app
        u = app.u
        surf.fill((0, 0, 0))
        night = not 7 <= datetime.datetime.now().hour < 22
        col = (110, 110, 118) if night else (200, 204, 212)
        dim = (70, 70, 78) if night else MUTED
        size = int(min(app.h * 0.38, app.w * 0.3))
        r = blit_text(surf, app.fonts, time.strftime("%H:%M"), size, col, (app.w // 2, app.h * 0.42), "center",
                      bold=True)
        today = datetime.date.today()
        line = f"{W.DAYS_LONG[today.weekday()]} {today.day} {W.MONTHS_LONG[today.month - 1]}"
        if app.weather:
            line += f"  ·  {W.temp_text(app.weather['temp'])} {W.describe(app.weather['code'], app.weather['is_day'])[0].lower()}"
        r = blit_text(surf, app.fonts, line, app.fs_large, dim, (app.w // 2, r.bottom + u * 2), "midtop")
        if app.player.want_url and app.current_name:
            now = app.current_name + (f" – {app.player.title}" if app.player.title else "")
            blit_text(surf, app.fonts, now, app.fs_normal, dim, (app.w // 2, r.bottom + u * 3), "midtop",
                      max_w=app.w - u * 8)
        if app.alarm_label():
            blit_text(surf, app.fonts, app.alarm_label(), app.fs_small, dim,
                      (app.w // 2, app.h - u * 4), "midbottom")

    def tap(self, pos):
        self.app.pop()
        return True

    def key(self, ev):
        self.app.pop()
        return True


class SearchScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.query = ""
        self.results = []
        self.message = "Typ een naam of kies ‘Populair in Nederland’"
        self.show_kb = True

    def layout(self, w, h):
        app = self.app
        u, bar = app.u, app.bar_h
        self.back = self.back_button()
        go_w = app.fonts.get(app.fs_normal, True).size("Zoek")[0] + u * 6
        self.field = pygame.Rect(bar, u, w - bar - go_w - u * 3, bar - u * 2)
        self.btn_go = Button((self.field.right + u * 2, u, go_w, bar - u * 2), "Zoek", self.do_search,
                             style="accent")
        self.btn_pop = Button((u * 2, bar + u, u * 30, bar - u * 2), "Populair in Nederland",
                              lambda: self.run(lambda: S.popular("NL"), "Populair in Nederland"))
        self.btn_pop.rect.w = min(int(w * 0.48), self.btn_pop.rect.w * 2)
        self.btn_pop_be = Button((self.btn_pop.rect.right + u * 2, bar + u, self.btn_pop.rect.w, bar - u * 2),
                                 "Populair in België",
                                 lambda: self.run(lambda: S.popular("BE"), "Populair in België"))
        top = bar * 2 + u
        kb_h = int(h * 0.45)
        self.kb = Keyboard((0, h - kb_h, w, kb_h), self.on_kb)
        bottom = h - kb_h if self.show_kb else h
        self.msg_y = top + u
        self.list = ListView((u * 2, top + app.fs_small + u * 3, w - u * 4, bottom - top - app.fs_small - u * 4),
                             max(app.fs_normal * 2.6, u * 9), self.draw_row, self.tap_row)
        self.list.set_items(self.results)
        self.buttons = [self.back, self.btn_go, self.btn_pop, self.btn_pop_be]

    def draw_row(self, surf, rect, st, i):
        app = self.app
        inner = rect.inflate(-app.u * 0.6, -app.u * 0.6)
        playing = app.current_url == st["url"]
        pygame.draw.rect(surf, PANEL_HI if playing else PANEL, inner, border_radius=int(app.u * 1.2))
        add = pygame.Rect(inner.right - inner.h, inner.y, inner.h, inner.h)
        fav = app.lib.index_of(st["url"]) >= 0
        draw_icon(surf, "check" if fav else "plus", add.inflate(-app.u, -app.u), GOOD if fav else ACCENT)
        lr = pygame.Rect(inner.x + app.u * 0.8, inner.y + app.u * 0.8, inner.h - app.u * 1.6, inner.h - app.u * 1.6)
        draw_logo(surf, app, st, lr)
        x = lr.right + app.u * 1.6
        maxw = add.x - x - app.u
        blit_text(surf, app.fonts, st["name"], app.fs_normal, ACCENT if playing else TEXT,
                  (x, inner.centery + 1), "bottomleft", bold=True, max_w=maxw)
        blit_text(surf, app.fonts, st.get("info", ""), app.fs_small, MUTED, (x, inner.centery + 2),
                  "topleft", max_w=maxw)

    def tap_row(self, i, st, pos, row):
        app = self.app
        if pos[0] > row.right - row.h:
            if app.lib.add(st):
                app.toast(f"{st['name']} toegevoegd aan je zenders")
            else:
                app.toast("Staat al in je zenders")
        else:
            app.play_station(st)

    def on_kb(self, val):
        if val == "BKSP":
            self.query = self.query[:-1]
        elif val == "ENTER":
            self.do_search()
        else:
            self.query += val

    def set_kb(self, show):
        if show != self.show_kb:
            self.show_kb = show
            self.layout(self.app.w, self.app.h)

    def do_search(self):
        q = self.query.strip()
        if q:
            self.run(lambda: S.search(q), f"Resultaten voor ‘{q}’")

    def run(self, fn, label):
        self.set_kb(False)
        self.message = "Zoeken…"

        def done(res, err):
            if err:
                self.message = "Zoeken mislukt – is er internet?"
                self.results = []
            else:
                self.results = res
                self.message = f"{label}: {len(res)} zenders  (tik = luisteren, + = bewaren)"
            self.list.offset = 0
            self.list.set_items(self.results)

        self.app.run_bg(fn, done, busy="Zoeken…")

    def tap(self, pos):
        if self.field.collidepoint(pos):
            self.set_kb(True)
            return True
        if super().tap(pos):
            return True
        if self.show_kb and self.kb.tap(pos):
            return True
        return self.list.tap(pos)

    def drag(self, pos, dy):
        self.list.scroll(dy)

    def key(self, ev):
        if ev.key == pygame.K_BACKSPACE:
            self.query = self.query[:-1]
            return True
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.do_search()
            return True
        return False

    def text(self, t):
        self.query += t

    def draw(self, surf):
        app = self.app
        pygame.draw.rect(surf, PANEL, (0, 0, app.w, app.bar_h))
        self.back.draw(surf, app, app.pressed(self.back.rect))
        pygame.draw.rect(surf, PANEL_HI, self.field, border_radius=int(app.u * 1.2))
        shown = self.query + ("|" if self.show_kb and int(time.time() * 2) % 2 else "")
        blit_text(surf, app.fonts, shown or "Zendernaam…", app.fs_normal, TEXT if self.query else MUTED,
                  (self.field.x + app.u * 2, self.field.centery), "midleft", max_w=self.field.w - app.u * 4)
        for b in self.buttons[1:]:
            b.draw(surf, app, app.pressed(b.rect))
        blit_text(surf, app.fonts, self.message, app.fs_small, MUTED, (app.u * 2, self.msg_y),
                  max_w=app.w - app.u * 4)
        self.list.draw(surf)
        if self.show_kb:
            self.kb.draw(surf, app, app.press_pos)


class MenuScreen(Screen):
    """Basis voor schermen die uit een lijst grote menu-rijen bestaan."""
    title = ""

    def rows(self):
        return []  # lijst van dicts: label, sub, action, style

    def layout(self, w, h):
        app = self.app
        self.back = self.back_button()
        self.buttons = [self.back]
        self.list = ListView((app.u * 2, app.bar_h + app.u * 2, w - app.u * 4, h - app.bar_h - app.u * 3),
                             max(app.fs_normal * 2.8, app.u * 10), self.draw_row, self.tap_row)
        self.list.set_items(self.rows())

    def tick(self):
        rows = self.rows()
        if [r.get("label") for r in rows] != [r.get("label") for r in self.list.items] or \
                [r.get("sub") for r in rows] != [r.get("sub") for r in self.list.items]:
            self.list.set_items(rows)

    def step_rects(self, inner):
        """Min- en plusknop rechts in een rij met 'step': (min, plus)."""
        u = self.app.u
        size = inner.h - u * 1.6
        plus = pygame.Rect(inner.right - u * 1.2 - size, inner.y + u * 0.8, size, size)
        minus = plus.move(-(size + u * 1.5), 0)
        return minus, plus

    def draw_row(self, surf, rect, row, i):
        app = self.app
        inner = rect.inflate(-app.u * 0.6, -app.u * 0.6)
        step = row.get("step")
        pressed = app.pressed(inner) and not app.dragging and not step
        pygame.draw.rect(surf, PANEL_HI if pressed else PANEL, inner, border_radius=int(app.u * 1.2))
        col = {"danger": BAD, "accent": ACCENT}.get(row.get("style"), TEXT)
        x, maxw = inner.x + app.u * 2.5, inner.w - app.u * 5
        if step:
            minus, plus = self.step_rects(inner)
            maxw = minus.x - x - app.u
            for r, icon in ((minus, "minus"), (plus, "plus")):
                down = app.pressed(r) and not app.dragging
                pygame.draw.rect(surf, LINE if down else PANEL_HI, r, border_radius=int(app.u * 1.2))
                draw_icon(surf, icon, r, TEXT)
        if row.get("sub"):
            blit_text(surf, app.fonts, row["label"], app.fs_normal, col, (x, inner.centery + 1),
                      "bottomleft", bold=True, max_w=maxw)
            blit_text(surf, app.fonts, row["sub"], app.fs_small, MUTED, (x, inner.centery + 2),
                      "topleft", max_w=maxw)
        else:
            blit_text(surf, app.fonts, row["label"], app.fs_normal, col, (x, inner.centery), "midleft",
                      bold=True, max_w=maxw)

    def tap_row(self, i, row, pos, rect):
        step = row.get("step")
        if step:
            minus, plus = self.step_rects(rect.inflate(-self.app.u * 0.6, -self.app.u * 0.6))
            if minus.inflate(self.app.u, self.app.u).collidepoint(pos):
                step[0]()
                return
            if plus.inflate(self.app.u, self.app.u).collidepoint(pos):
                step[1]()
                return
        if row.get("action"):
            row["action"]()

    def tap(self, pos):
        return super().tap(pos) or self.list.tap(pos)

    def drag(self, pos, dy):
        self.list.scroll(dy)

    def draw(self, surf):
        self.header(surf, self.title)
        self.back.draw(surf, self.app, self.app.pressed(self.back.rect))
        self.list.draw(surf)


class SettingsScreen(MenuScreen):
    title = "Instellingen"

    def __init__(self, app):
        super().__init__(app)
        self.install_ok = False
        app.run_bg(SYS.can_install, lambda res, err: setattr(self, "install_ok", bool(res)))
        self.bright = SYS.brightness_percent()
        self.devices = SYS.input_devices()

    def change_brightness(self, d):
        if self.bright is None:
            return
        self.bright = max(5, min(100, int(round((self.bright + d) / 10.0)) * 10))
        level = self.bright
        self.app.run_bg(lambda: SYS.set_brightness_percent(level))

    def rows(self):
        app = self.app
        kind, name = app.net
        ip = app.ip
        if kind == "wifi":
            net = f"Verbonden met {name}" + (f" · {ip}" if ip else "")
        elif kind == "ethernet":
            net = "Kabel verbonden" + (f" · {ip}" if ip else "")
        else:
            net = "Niet verbonden"
        rot = app.lib.state.get("rotation", 0)
        rows = [
            {"label": "Wifi", "sub": net, "action": lambda: app.push(WifiScreen(app))},
            {"label": "Geluid", "sub": "Luidsprekers, koptelefoon, HDMI of Bluetooth",
             "action": lambda: app.push(SoundScreen(app))},
        ]
        if self.bright is not None:
            rows.append({"label": "Helderheid", "sub": f"{self.bright}%",
                         "step": (lambda: self.change_brightness(-10), lambda: self.change_brightness(10))})
        rows += [
            {"label": "Weer", "sub": app.weather_place()["name"] if app.weather_place()
             else "Plaats instellen voor het weer bovenin", "action": app.open_weather},
            {"label": "Startscherm", "sub": "Thuisscherm" if app.lib.state.get("start") == "home" else "Radio",
             "action": self.toggle_start},
            {"label": "Nieuws op het thuisscherm", "sub": NEWS.source_name(app.lib.state.get("news", "nos")),
             "action": self.next_news},
            {"label": "Klokscherm bij niets doen", "sub": idle_text(app.lib.state.get("idle_clock", 5)),
             "action": self.next_idle},
            {"label": "Nachtmodus", "sub": night_text(app.lib.state.get("night", 0)), "action": self.next_night},
            {"label": "Wekkers", "sub": A.overview(app.lib.state, datetime.datetime.now()),
             "action": lambda: app.push(AlarmListScreen(app))},
            {"label": "Eerder gespeeld", "sub": f"De laatste {len(app.history)} nummers" if app.history
             else "Nummers die je hebt gehoord", "action": lambda: app.push(HistoryScreen(app))},
            {"label": "Zenders beheren", "sub": f"{len(app.lib.stations)} zenders · volgorde en verwijderen",
             "action": lambda: app.push(ManageScreen(app))},
            {"label": "Scherm uit", "sub": "De radio speelt door · tik op het scherm om het weer aan te zetten",
             "action": app.screen_off},
            {"label": "Scherm draaien", "sub": f"Nu {rot}°", "action": app.rotate},
            {"label": "Automatisch afspelen bij aanzetten",
             "sub": "Aan" if app.lib.state.get("autoplay", True) else "Uit", "action": self.toggle_autoplay},
            {"label": "Scrollrichting",
             "sub": "Omgedraaid" if app.lib.state.get("scroll_invert") else "Normaal · touchpad zoals op Windows",
             "action": self.toggle_scroll},
            {"label": "Aanraakscherm en invoer", "sub": self.touch_text(), "action": lambda: app.push(InputScreen(app))},
        ]
        rows.append({"label": "Bijwerken", "sub": f"Radio OS {VERSION} · zoeken naar een nieuwe versie",
                     "action": lambda: app.push(UpdateScreen(app))})
        if self.install_ok:
            rows.append({"label": "Installeren op deze computer",
                         "sub": "Radio OS vast op de interne schijf zetten", "style": "accent",
                         "action": lambda: app.push(InstallScreen(app))})
        rows += [
            {"label": "Herstarten", "action": lambda: app.confirm(
                "Herstarten?", "De radio start opnieuw op.", "Herstarten", SYS.reboot)},
            {"label": "Uitzetten", "style": "danger", "action": lambda: app.confirm(
                "Uitzetten?", "De computer wordt uitgeschakeld.", "Uitzetten", app.shutdown_power)},
            {"label": f"Radio OS {VERSION}", "sub": "Alleen radio – verder niets."},
        ]
        return rows

    def toggle_start(self):
        st = self.app.lib.state
        st["start"] = "radio" if st.get("start") == "home" else "home"
        self.app.lib.save_state()

    def next_news(self):
        st = self.app.lib.state
        cur = st.get("news", "nos")
        st["news"] = NEWS.ORDER[(NEWS.ORDER.index(cur) + 1) % len(NEWS.ORDER)] if cur in NEWS.ORDER else "nos"
        self.app.lib.save_state()
        self.app.refresh_news()

    def touch_text(self):
        touch = [d for d in self.devices if d["kind"] == "touchscreen"]
        if not touch:
            return "Geen aanraakscherm gevonden · tik voor details"
        if self.app.touch_released:
            return f"{touch[0]['name']} · werkt"
        return f"Gevonden: {touch[0]['name']}"

    def next_night(self):
        st = self.app.lib.state
        cur = st.get("night", 0)
        st["night"] = NIGHT_STEPS[(NIGHT_STEPS.index(cur) + 1) % len(NIGHT_STEPS)] if cur in NIGHT_STEPS else 0
        self.app.lib.save_state()
        self.app.night_tick(force=True)

    def next_idle(self):
        st = self.app.lib.state
        cur = st.get("idle_clock", 5)
        st["idle_clock"] = IDLE_STEPS[(IDLE_STEPS.index(cur) + 1) % len(IDLE_STEPS)] if cur in IDLE_STEPS else 5
        self.app.lib.save_state()

    def toggle_scroll(self):
        st = self.app.lib.state
        st["scroll_invert"] = not st.get("scroll_invert", False)
        self.app.lib.save_state()

    def toggle_autoplay(self):
        st = self.app.lib.state
        st["autoplay"] = not st.get("autoplay", True)
        self.app.lib.save_state()


class AlarmListScreen(MenuScreen):
    """Alle wekkers, met 'volgende overslaan' (vrije dag) en 'wekker toevoegen'."""
    title = "Wekkers"

    def rows(self):
        app = self.app
        now = datetime.datetime.now()
        items = A.alarms(app.lib.state)
        rows = []
        t, idx = A.next_alarm(app.lib.state, now)
        skipped = [(i, a) for i, a in enumerate(items) if A.skipped(a, now)]
        if skipped:
            i, a = skipped[0]
            rows.append({"label": "Toch wekken", "style": "accent",
                         "sub": f"{A.time_text(a)} {A.day_text(A.skipped(a, now), now)} wordt overgeslagen"
                                " · tik om dat terug te draaien", "action": self.unskip_all})
        elif t:
            rows.append({"label": "Volgende wekker overslaan",
                         "sub": f"Vrij? Dan gaat {A.day_text(t.date(), now)} {t:%H:%M} niet af",
                         "action": lambda: self.skip(idx)})
        for i, a in enumerate(items):
            nxt = A.next_time(a, now)
            if not a["on"]:
                sub = "Uit"
            elif A.skipped(a, now):
                sub = f"{A.DAYS[a['days']][0]} · {A.day_text(A.skipped(a, now), now)} overgeslagen"
            else:
                sub = f"{A.DAYS[a['days']][0]} · " + (A.until_text(nxt, now) if nxt else "")
            rows.append({"label": f"Wekker {A.time_text(a)}", "sub": sub, "style": "accent" if a["on"] else None,
                         "action": lambda i=i: app.push(AlarmScreen(app, i))})
        if len(items) < A.MAX_ALARMS:
            rows.append({"label": "Wekker toevoegen", "sub": "Bijvoorbeeld een latere tijd voor het weekend",
                         "action": self.add})
        return rows

    def skip(self, i):
        app = self.app
        items = A.alarms(app.lib.state)
        if i is None or i >= len(items):
            return
        A.skip_next(items[i], datetime.datetime.now())
        A.save(app.lib.state, items)
        app.lib.save_state()
        app.alarm_changed()

    def unskip_all(self):
        app = self.app
        items = A.alarms(app.lib.state)
        for a in items:
            a["skip"] = None
        A.save(app.lib.state, items)
        app.lib.save_state()
        app.alarm_changed()

    def add(self):
        app = self.app
        items = A.alarms(app.lib.state)
        new = A.normalize({"on": True})
        if items:
            last = items[-1]
            new.update(hour=(last["hour"] + 2) % 24, minute=last["minute"], url=last["url"],
                       name=last["name"], volume=last["volume"])
            if last["days"] == "weekdays":
                new["days"] = "weekend"
        items.append(new)
        A.save(app.lib.state, items)
        app.lib.save_state()
        app.alarm_changed()
        app.push(AlarmScreen(app, len(items) - 1))


class AlarmScreen(MenuScreen):
    title = "Wekker"

    def __init__(self, app, index=0):
        self.index = index
        super().__init__(app)

    def cfg(self):
        items = A.alarms(self.app.lib.state)
        return items[self.index] if self.index < len(items) else A.normalize(None)

    def change(self, **kw):
        items = A.alarms(self.app.lib.state)
        while len(items) <= self.index:
            items.append(A.normalize(None))
        items[self.index].update(kw)
        if set(kw) & {"hour", "minute", "days", "on"}:
            items[self.index]["skip"] = None  # andere tijd of dag: eenmalig overslaan vervalt
        A.save(self.app.lib.state, items)
        self.app.lib.save_state()
        self.app.alarm_changed()

    def shift(self, minutes):
        cfg = self.cfg()
        total = (cfg["hour"] * 60 + cfg["minute"] + minutes) % (24 * 60)
        self.change(hour=total // 60, minute=total % 60)

    def next_days(self):
        cfg = self.cfg()
        self.change(days=A.DAY_ORDER[(A.DAY_ORDER.index(cfg["days"]) + 1) % len(A.DAY_ORDER)])

    def station(self, cfg):
        if cfg["url"]:
            return {"url": cfg["url"], "name": cfg["name"] or "Radio"}
        return self.app.alarm_default_station()

    def toggle_skip(self):
        now = datetime.datetime.now()
        cfg = self.cfg()
        if A.skipped(cfg, now):
            self.change(skip=None)
        else:
            self.change(skip=A.skip_next(dict(cfg), now)["skip"])

    def delete(self):
        app = self.app
        items = A.alarms(app.lib.state)
        if self.index < len(items):
            del items[self.index]
        A.save(app.lib.state, items)
        app.lib.save_state()
        app.alarm_changed()
        app.pop()

    def rows(self):
        app = self.app
        cfg = self.cfg()
        st = self.station(cfg)
        on = cfg["on"]
        now = datetime.datetime.now()
        nxt = A.next_time(cfg, now)
        status = f"Gaat {A.until_text(nxt, now)}" if nxt else "Tik om de wekker aan te zetten"
        rows = [
            {"label": "Wekker aan" if on else "Wekker uit", "sub": status, "style": "accent" if on else None,
             "action": lambda: self.change(on=not on)},
            {"label": f"Tijd: {A.time_text(cfg)}", "sub": "Uur", "step": (lambda: self.shift(-60),
                                                                       lambda: self.shift(60))},
            {"label": f"Tijd: {A.time_text(cfg)}", "sub": "Minuten (per 5)",
             "step": (lambda: self.shift(-5), lambda: self.shift(5))},
            {"label": "Dagen", "sub": A.DAYS[cfg["days"]][0], "action": self.next_days},
            {"label": "Zender", "sub": st["name"] if st else "Geen zenders",
             "action": lambda: app.push(StationPickScreen(app, lambda s: self.change(url=s["url"], name=s["name"])))},
            {"label": "Volume", "sub": f"{cfg['volume']}% · loopt in een minuut rustig op",
             "step": (lambda: self.change(volume=max(10, cfg["volume"] - 10)),
                      lambda: self.change(volume=min(100, cfg["volume"] + 10)))},
        ]
        if on:
            skip = A.skipped(cfg, now)
            plain = A.next_time(cfg, now, skipping=False)
            if skip:
                rows.append({"label": "Eenmalig overgeslagen", "style": "accent",
                             "sub": f"{A.day_text(skip, now).capitalize()} gaat hij niet af · tik om toch te wekken",
                             "action": self.toggle_skip})
            elif plain:
                rows.append({"label": "Eenmalig overslaan",
                             "sub": f"Vrij? Dan gaat hij {A.day_text(plain.date(), now)} niet af",
                             "action": self.toggle_skip})
        rows += [
            {"label": "Nu testen", "sub": "Laat de wekker meteen afgaan",
             "action": lambda: app.fire_alarm(self.index)},
            {"label": "Wekker verwijderen", "style": "danger", "action": lambda: app.confirm(
                "Wekker verwijderen?", f"De wekker van {A.time_text(cfg)} wordt verwijderd.", "Verwijderen",
                self.delete)},
        ]
        return rows


class WeatherScreen(MenuScreen):
    def __init__(self, app):
        super().__init__(app)
        app.refresh_weather()

    @property
    def title(self):
        place = self.app.weather_place()
        return f"Weer in {place['name']}" if place else "Weer"

    def layout(self, w, h):
        super().layout(w, h)
        self.btn_place = self.header_button("Andere plaats", self.app.ask_weather_place)
        self.buttons.append(self.btn_place)

    def rows(self):
        wx = self.app.weather
        if not wx:
            return [{"label": "Weer ophalen…" if self.app.net[0] in ("wifi", "ethernet")
                     else "Geen internet – het weer volgt als er verbinding is", "info": True}]
        desc = W.describe(wx["code"], wx["is_day"])[0]
        wind = f" · wind {round(wx['wind'])} km/u" if wx.get("wind") is not None else ""
        rows = [{"label": f"Nu {W.temp_text(wx['temp'])} · {desc}", "sub": f"Bijgewerkt om {wx['at']}{wind}",
                 "icon": W.describe(wx["code"], wx["is_day"])[1]}]
        names = ["Vandaag", "Morgen"]
        for i, d in enumerate(wx["days"]):
            try:
                day = datetime.date.fromisoformat(d["date"])
                name = names[i] if i < len(names) else W.DAYS_LONG[day.weekday()].capitalize()
            except ValueError:
                name = d["date"]
            rain = f" · {d['rain']}% kans op regen" if d.get("rain") is not None else ""
            rows.append({"label": f"{name}: {W.temp_text(d['max'])} / {W.temp_text(d['min'])}",
                         "sub": W.describe(d["code"])[0] + rain, "icon": W.describe(d["code"])[1]})
        rows.append({"label": "Weergegevens: Open-Meteo.com", "info": True})
        return rows

    def draw_row(self, surf, rect, row, i):
        if row.get("info"):
            draw_info_row(surf, self.app, rect, row)
            return
        super().draw_row(surf, rect, row, i)
        if row.get("icon"):
            inner = rect.inflate(-self.app.u * 0.6, -self.app.u * 0.6)
            draw_weather_icon(surf, row["icon"], pygame.Rect(inner.right - inner.h - self.app.u * 2, inner.y,
                                                             inner.h, inner.h))

    def draw(self, surf):
        super().draw(surf)
        self.btn_place.draw(surf, self.app, self.app.pressed(self.btn_place.rect))


class PlacePickScreen(MenuScreen):
    title = "Welke plaats?"

    def __init__(self, app, places):
        super().__init__(app)
        self.places = places

    def rows(self):
        return [{"label": p["name"], "sub": p["detail"], "place": p} for p in self.places]

    def tap_row(self, i, row, pos, rect):
        self.app.pop()
        self.app.set_weather_place(row["place"])


class StationPickScreen(MenuScreen):
    title = "Kies een zender"

    def __init__(self, app, on_pick):
        super().__init__(app)
        self.on_pick = on_pick

    def rows(self):
        return [{"label": st["name"], "sub": st.get("info", ""), "station": st} for st in self.app.lib.stations]

    def tap_row(self, i, row, pos, rect):
        self.app.pop()
        self.on_pick(row["station"])


class InputScreen(MenuScreen):
    """Welke invoer ziet het systeem, en komen aanrakingen bij de app aan? Handig bij problemen."""
    title = "Aanraakscherm en invoer"

    def __init__(self, app):
        self.devices = SYS.input_devices()
        super().__init__(app)

    def rows(self):
        app = self.app
        if app.touch_released:
            test = f"{app.touch_released} keer aangeraakt · het aanraakscherm werkt"
        elif app.touch_count:
            test = "Aanraking ontvangen, maar het loslaten niet · meld dit alsjeblieft"
        else:
            test = "Nog geen aanraking ontvangen · tik met je vinger op dit scherm"
        rows = [{"label": "Aanraaktest", "sub": test, "style": "accent" if app.touch_released else None}]
        if not any(d["kind"] == "touchscreen" for d in self.devices):
            rows.append({"label": "Geen aanraakscherm gevonden",
                         "sub": "Het systeem ziet geen aanraakscherm. Werkt het wel onder Windows? Meld dan het "
                                "type computer, dan kan de juiste ondersteuning worden toegevoegd."})
        for d in self.devices:
            rows.append({"label": INPUT_KINDS.get(d["kind"], d["kind"]), "sub": d["name"]})
        return rows


class HistoryScreen(MenuScreen):
    title = "Eerder gespeeld"

    def rows(self):
        items = list(reversed(self.app.history))
        if not items:
            return [{"label": "Nog niets gehoord. Zenders die titels meesturen verschijnen hier.", "info": True}]
        return [{"label": it["title"], "sub": f"{it.get('time', '')} · {it.get('station', '')}", "item": it}
                for it in items]

    def draw_row(self, surf, rect, row, i):
        if row.get("info"):
            draw_info_row(surf, self.app, rect, row)
            return
        super().draw_row(surf, rect, row, i)

    def tap_row(self, i, row, pos, rect):
        it = row.get("item")
        if it and it.get("url"):
            app = self.app
            j = app.lib.index_of(it["url"])
            app.play_station(app.lib.stations[j] if j >= 0 else {"url": it["url"], "name": it.get("station") or "Radio"})
            app.toast(f"{it.get('station') or 'Zender'} speelt")


class ManageScreen(MenuScreen):
    title = "Zenders beheren"

    def layout(self, w, h):
        super().layout(w, h)
        self.btn_reset = self.header_button("Standaardlijst", self.reset)
        self.buttons.append(self.btn_reset)

    def rows(self):
        return [{"label": s["name"], "sub": s.get("info", ""), "url": s["url"]} for s in self.app.lib.stations]

    def reset(self):
        self.app.confirm("Standaardlijst terugzetten?", "Je eigen zenders worden vervangen door de standaardlijst.",
                         "Terugzetten", self.app.lib.reset_defaults)

    def draw_row(self, surf, rect, row, i):
        super().draw_row(surf, rect, row, i)
        app = self.app
        inner = rect.inflate(-app.u * 0.6, -app.u * 0.6)
        for j, icon in enumerate(("up", "down", "cross")):
            b = pygame.Rect(inner.right - inner.h * (3 - j), inner.y, inner.h, inner.h).inflate(-app.u, -app.u)
            pygame.draw.rect(surf, PANEL_HI, b, border_radius=int(app.u))
            draw_icon(surf, icon, b, BAD if icon == "cross" else TEXT)

    def tap_row(self, i, row, pos, rect):
        app = self.app
        rel = rect.right - pos[0]
        if rel < rect.h * 3:
            which = 2 - int(rel // rect.h)
            if which == 0:
                app.lib.move(i, -1)
            elif which == 1:
                app.lib.move(i, 1)
            else:
                app.confirm("Zender verwijderen?", row["label"], "Verwijderen", lambda: app.lib.remove(i))

    def draw(self, surf):
        super().draw(surf)
        self.btn_reset.draw(surf, self.app, self.app.pressed(self.btn_reset.rect))


class WifiScreen(MenuScreen):
    title = "Wifi"

    def __init__(self, app):
        super().__init__(app)
        self.nets = []
        self.status = "Netwerken zoeken…"
        self.scan()

    def layout(self, w, h):
        super().layout(w, h)
        self.btn_scan = self.header_button("Opnieuw zoeken", self.scan)
        self.buttons.append(self.btn_scan)

    def scan(self):
        self.status = "Netwerken zoeken…"

        def done(res, err):
            if err:
                self.status = f"Zoeken mislukt: {err}"
                self.nets = []
            else:
                self.nets = res
                self.status = "Tik op een netwerk om te verbinden" if res else "Geen netwerken gevonden"

        self.app.run_bg(SYS.wifi_scan, done)

    def rows(self):
        rows = [{"label": self.status, "info": True}]
        for n in self.nets:
            sub = ("Verbonden · " if n["active"] else "") + ("Beveiligd" if n["secure"] else "Open netwerk")
            rows.append({"label": n["ssid"], "sub": sub, "net": n,
                         "style": "accent" if n["active"] else None})
        return rows

    def draw_row(self, surf, rect, row, i):
        app = self.app
        if row.get("info"):
            blit_text(surf, app.fonts, row["label"], app.fs_small, MUTED, (rect.x + app.u, rect.centery),
                      "midleft", max_w=rect.w - app.u * 2)
            return
        super().draw_row(surf, rect, row, i)
        inner = rect.inflate(-app.u * 0.6, -app.u * 0.6)
        n = row["net"]
        sig = pygame.Rect(0, 0, app.u * 4, app.u * 3.2)
        sig.midright = (inner.right - app.u * 2, inner.centery)
        draw_signal(surf, sig, min(4, 1 + n["signal"] // 25), TEXT, LINE)
        if n["secure"]:
            draw_icon(surf, "lock", pygame.Rect(sig.x - app.u * 9, inner.centery - app.u * 4, app.u * 8, app.u * 8),
                      MUTED)

    def tap_row(self, i, row, pos, rect):
        app = self.app
        n = row.get("net")
        if not n:
            return
        ssid = n["ssid"]
        if n["active"]:
            app.confirm("Netwerk vergeten?", f"De verbinding met {ssid} wordt verbroken en het wachtwoord gewist.",
                        "Vergeten", lambda: app.run_bg(lambda: SYS.wifi_forget(ssid), lambda r, e: self.scan(),
                                                       busy="Bezig…"))
            return
        if n["secure"]:
            def check(known, err):
                if known:
                    self.connect(ssid, None)
                else:
                    self.ask_password(ssid)
            app.run_bg(lambda: SYS.wifi_known(ssid), check)
        else:
            self.connect(ssid, None)

    def ask_password(self, ssid, previous="", note=None):
        self.app.push(TextInputScreen(self.app, f"Wachtwoord voor {ssid}", secret=True, value=previous, note=note,
                                      on_ok=lambda pw: self.connect(ssid, pw)))

    def connect(self, ssid, password):
        app = self.app

        def done(res, err):
            ok, msg, need_password = res if res else (False, str(err), False)
            if need_password:
                # meteen opnieuw proberen, met de vorige poging al ingevuld (typfout verbeteren)
                self.ask_password(ssid, password or "", "Verkeerd wachtwoord – probeer het nog een keer")
            else:
                app.toast(msg, bad=not ok)
            if ok:
                app.refresh_net()
            self.scan()

        app.run_bg(lambda: SYS.wifi_connect(ssid, password), done, busy=f"Verbinden met {ssid}…")

    def draw(self, surf):
        super().draw(surf)
        self.btn_scan.draw(surf, self.app, self.app.pressed(self.btn_scan.rect))


def draw_info_row(surf, app, rect, row):
    font = app.fonts.get(app.fs_small)
    lines = wrap(font, row["label"], rect.w - app.u * 2, 2)
    y = rect.centery - len(lines) * font.get_linesize() // 2
    for line in lines:
        y = blit_text(surf, app.fonts, line, app.fs_small, MUTED, (rect.x + app.u, y)).bottom


class SoundScreen(MenuScreen):
    title = "Geluid"

    def __init__(self, app):
        super().__init__(app)
        self.outputs = []
        self.status = "Geluidsuitgangen zoeken…"
        self.bt_ok = False
        self._next = 0
        app.run_bg(SYS.bt_available, lambda res, err: setattr(self, "bt_ok", bool(res)))

    def got(self, res, err):
        self.outputs = res or []
        self.status = "Tik op de uitgang waar het geluid uit moet komen" if self.outputs \
            else "Geen geluidsuitgang gevonden"

    def tick(self):
        if time.monotonic() >= self._next:
            self._next = time.monotonic() + 3
            self.app.run_bg(SYS.audio_outputs, self.got)
        super().tick()

    def rows(self):
        app = self.app
        local = app.player is app.local_player
        rows = [{"label": self.status, "info": True}]
        for o in self.outputs:
            active = o["active"] and local
            rows.append({"label": o["label"], "sub": ("In gebruik · " if active else "") + o["sub"],
                         "out": o, "active": active, "style": "accent" if active else None})
        if self.bt_ok:
            rows.append({"label": "Bluetooth-luidspreker of -koptelefoon",
                         "sub": "Koppelen en verbinden", "action": lambda: app.push(BluetoothScreen(app))})
        if app.sonos_groups or not local:
            rows.append({"label": "Sonos – de speaker haalt de zender zelf op", "info": True})
            for g in app.sonos_groups:
                active = not local and app.player.group["id"] == g["id"]
                rooms = len(g["rooms"])
                sub = ("In gebruik · " if active else "") + ("Sonos" if rooms == 1 else f"Sonos-groep · {rooms} ruimtes")
                rows.append({"label": g["name"], "sub": sub, "sonos": g, "active": active,
                             "style": "accent" if active else None})
        rows.append({"label": "Sonos-speakers zoeken", "sub": "Speakers op hetzelfde wifi-netwerk",
                     "action": self.scan_sonos})
        return rows

    def scan_sonos(self):
        self.app.rescan_sonos()
        self.app.toast("Zoeken naar Sonos-speakers…")

    def draw_row(self, surf, rect, row, i):
        if row.get("info"):
            draw_info_row(surf, self.app, rect, row)
            return
        super().draw_row(surf, rect, row, i)
        if row.get("active"):
            app = self.app
            inner = rect.inflate(-app.u * 0.6, -app.u * 0.6)
            draw_icon(surf, "check", pygame.Rect(inner.right - inner.h, inner.y, inner.h, inner.h), GOOD)

    def tap_row(self, i, row, pos, rect):
        app = self.app
        if row.get("action"):
            row["action"]()
            return
        if row.get("sonos"):
            app.select_output(row["sonos"])
            return
        o = row.get("out")
        if not o:
            return
        if app.player is not app.local_player:
            app.select_output(None)       # terug naar deze radio
        if o["active"]:
            return

        def done(res, err):
            ok, msg = res if res else (False, str(err))
            app.toast(msg, bad=not ok)
            self._next = 0

        app.run_bg(lambda: SYS.set_audio_output(o), done, busy="Overschakelen…")


class BluetoothScreen(MenuScreen):
    title = "Bluetooth"

    def __init__(self, app):
        super().__init__(app)
        self.devs = []
        self.status = ""
        self.scan()

    def layout(self, w, h):
        super().layout(w, h)
        self.btn_scan = self.header_button("Opnieuw zoeken", self.scan)
        self.buttons.append(self.btn_scan)

    def got(self, res, err):
        if err:
            self.status = f"Bluetooth werkt niet: {err}"
            return
        self.devs = res or []
        self.status = ("Tik op een apparaat om te verbinden" if self.devs else
                       "Niets gevonden. Zet je luidspreker in koppelmodus en tik op ‘Opnieuw zoeken’.")

    def scan(self):
        self.status = "Zoeken… zet je luidspreker of koptelefoon in koppelmodus"
        self.app.run_bg(SYS.bt_scan, self.got)

    def rows(self):
        rows = [{"label": self.status, "info": True}]
        for d in self.devs:
            sub = "Verbonden · tik om te vergeten" if d["connected"] else (
                "Gekoppeld · tik om te verbinden" if d["paired"] else "Tik om te koppelen")
            rows.append({"label": d["name"], "sub": sub, "dev": d, "style": "accent" if d["connected"] else None})
        return rows

    def draw_row(self, surf, rect, row, i):
        if row.get("info"):
            draw_info_row(surf, self.app, rect, row)
            return
        super().draw_row(surf, rect, row, i)

    def tap_row(self, i, row, pos, rect):
        d = row.get("dev")
        if not d:
            return
        app = self.app
        refresh = lambda *a: app.run_bg(SYS.bt_devices, self.got)  # noqa: E731
        if d["connected"]:
            app.confirm("Apparaat vergeten?", f"{d['name']} wordt ontkoppeld. Daarna kun je het opnieuw koppelen.",
                        "Vergeten", lambda: app.run_bg(lambda: SYS.bt_forget(d["mac"]), refresh, busy="Bezig…"))
            return

        def done(res, err):
            ok, msg = res if res else (False, str(err))
            app.toast(msg, bad=not ok)
            refresh()

        app.run_bg(lambda: SYS.bt_connect(d["mac"]), done, busy=f"Verbinden met {d['name']}…")

    def draw(self, surf):
        super().draw(surf)
        self.btn_scan.draw(surf, self.app, self.app.pressed(self.btn_scan.rect))


class TextInputScreen(Screen):
    def __init__(self, app, title, secret=False, on_ok=None, value="", note=None):
        super().__init__(app)
        self.title, self.secret, self.on_ok = title, secret, on_ok
        self.value = value
        self.note = note
        self.reveal = False

    def layout(self, w, h):
        app = self.app
        self.back = self.back_button()
        kb_h = int(h * 0.5)
        self.kb = Keyboard((0, h - kb_h, w, kb_h), self.on_kb)
        fy = app.bar_h + (h - kb_h - app.bar_h) // 2 - app.bar_h // 2
        self.field = pygame.Rect(app.u * 3, fy, w - app.u * 34, app.bar_h)
        self.btn_eye = Button((self.field.right + app.u * 2, fy, app.u * 28, app.bar_h), "Toon", self.toggle)
        self.buttons = [self.back, self.btn_eye]

    def toggle(self):
        self.reveal = not self.reveal

    def on_kb(self, val):
        if val == "BKSP":
            self.value = self.value[:-1]
        elif val == "ENTER":
            self.submit()
        else:
            self.value += val

    def submit(self):
        self.app.pop()
        if self.on_ok:
            self.on_ok(self.value)

    def tap(self, pos):
        return super().tap(pos) or self.kb.tap(pos)

    def key(self, ev):
        if ev.key == pygame.K_BACKSPACE:
            self.value = self.value[:-1]
            return True
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.submit()
            return True
        return False

    def text(self, t):
        self.value += t

    def draw(self, surf):
        app = self.app
        self.header(surf, self.title)
        self.back.draw(surf, app, app.pressed(self.back.rect))
        pygame.draw.rect(surf, PANEL_HI, self.field, border_radius=int(app.u * 1.2))
        shown = self.value if (self.reveal or not self.secret) else "•" * len(self.value)
        cursor = "|" if int(time.time() * 2) % 2 else ""
        blit_text(surf, app.fonts, shown + cursor, app.fs_large, TEXT,
                  (self.field.x + app.u * 2, self.field.centery), "midleft", max_w=self.field.w - app.u * 4)
        if self.note:
            blit_text(surf, app.fonts, self.note, app.fs_normal, BAD,
                      (self.field.x, self.field.y - app.u * 2), "bottomleft", max_w=self.field.w)
        self.btn_eye.label = "Verberg" if self.reveal else "Toon"
        self.btn_eye.draw(surf, app, app.pressed(self.btn_eye.rect))
        self.kb.draw(surf, app, app.press_pos)


class HelperRun:
    """Leest de voortgang van een root-hulpprogramma: regels 'STEP …', 'PROGRESS nn', 'ERROR …', 'DONE'."""

    def init_helper(self):
        self.progress = 0.0
        self.proc = None
        self.lines = queue.Queue()
        self.last_other = ""
        self.got_error = False

    def start_helper(self, proc):
        self.proc = proc

        def reader(p):
            for line in p.stdout:
                self.lines.put(line.strip())
            self.lines.put(("EXIT", p.wait()))

        threading.Thread(target=reader, args=(proc,), daemon=True).start()

    def poll_helper(self):
        """Verwerkt nieuwe regels; geeft 'done', 'error' of None terug."""
        result = None
        while True:
            try:
                line = self.lines.get_nowait()
            except queue.Empty:
                return result
            if isinstance(line, tuple):
                if line[1] == 0:
                    result = result or "done"
                else:
                    if not self.got_error:
                        extra = f": {self.last_other}" if self.last_other else ""
                        self.detail = f"Mislukt (code {line[1]}){extra}"
                    result = "error"
            elif line.startswith("PROGRESS "):
                try:
                    self.progress = float(line.split()[1]) / 100.0
                except ValueError:
                    pass
            elif line.startswith("STEP "):
                self.detail = line[5:]
            elif line.startswith("ERROR "):
                self.detail = line[6:]
                self.got_error = True
            elif line == "DONE":
                result = "done"
            elif line.strip():
                self.last_other = line.strip()[:200]  # bijv. een foutmelding van pkexec
                log.warning("hulpprogramma: %s", self.last_other)


def draw_progress(surf, app, detail, progress, note):
    cx, cy = app.w // 2, app.h // 2
    blit_text(surf, app.fonts, detail, app.fs_normal, TEXT, (cx, cy - app.u * 6), "center",
              max_w=app.w - app.u * 4)
    bar = pygame.Rect(app.u * 6, cy, app.w - app.u * 12, app.u * 3)
    pygame.draw.rect(surf, LINE, bar, border_radius=app.u)
    fill = bar.copy()
    fill.w = int(bar.w * max(0.0, min(1.0, progress)))
    pygame.draw.rect(surf, ACCENT, fill, border_radius=app.u)
    blit_text(surf, app.fonts, f"{int(progress * 100)}%  –  {note}", app.fs_small, MUTED,
              (cx, bar.bottom + app.u * 3), "center")


class UpdateScreen(HelperRun, MenuScreen):
    title = "Bijwerken"

    def __init__(self, app):
        super().__init__(app)
        self.init_helper()
        self.phase = "checking"   # checking / list / running / ready / error
        self.detail = "Zoeken naar een nieuwe versie…"
        self.release = None
        self.allowed = False
        self.done_btn = None
        self.check()

    def check(self):
        self.phase, self.detail, self.release = "checking", "Zoeken naar een nieuwe versie…", None

        def work():
            return SYS.can_update(), SYS.check_update(VERSION)

        def done(res, err):
            if err or not res:
                self.phase, self.detail = "list", "Kan niet zoeken naar updates – is er internet?"
                return
            self.allowed, self.release = res
            self.phase = "list"
            if self.release["newer"]:
                self.detail = f"Nieuwe versie beschikbaar: {self.release['tag']} (je hebt {VERSION})"
            else:
                self.detail = f"Je hebt de nieuwste versie ({VERSION})."

        self.app.run_bg(work, done)

    def rows(self):
        if self.phase not in ("checking", "list"):
            return []
        rows = [{"label": self.detail, "info": True}]
        if self.phase == "list" and self.release and self.release["newer"]:
            if self.allowed:
                rows.append({"label": f"Bijwerken naar {self.release['tag']}",
                             "sub": "Downloaden en installeren · je zenders en wifi blijven bewaard",
                             "style": "accent", "action": self.confirm_update})
            else:
                rows.append({"label": "Bijwerken kan alleen op een geïnstalleerde radio",
                             "sub": "Vanaf de USB-stick: zet de nieuwe versie op de stick en installeer opnieuw"})
        if self.phase == "list":
            rows.append({"label": "Opnieuw zoeken", "action": self.check})
        return rows

    def draw_row(self, surf, rect, row, i):
        if row.get("info"):
            draw_info_row(surf, self.app, rect, row)
            return
        super().draw_row(surf, rect, row, i)

    def confirm_update(self):
        tag = self.release["tag"]
        self.app.confirm(f"Bijwerken naar {tag}?",
                         "De nieuwe versie wordt gedownload (ongeveer 1 GB). Daarna herstart de radio en wordt "
                         "hij geïnstalleerd. Je zenders en wifi blijven bewaard.", "Bijwerken",
                         lambda: self.start(tag))

    def start(self, tag):
        self.phase, self.detail, self.progress = "running", "Bezig…", 0.0
        self.got_error, self.last_other = False, ""
        try:
            self.start_helper(SYS.start_update(tag))
        except OSError as exc:
            self.phase, self.detail = "error", str(exc)

    def tick(self):
        super().tick()
        res = self.poll_helper()
        if self.phase == "running" and res == "done":
            self.phase = "ready"
        elif self.phase == "running" and res == "error":
            self.phase = "error"

    def key(self, ev):
        return self.phase == "running" and ev.key == pygame.K_ESCAPE

    def tap(self, pos):
        if self.phase == "running":
            return True
        if self.phase == "ready" and self.done_btn and self.done_btn.hit(pos):
            self.done_btn.action()
            return True
        return super().tap(pos)

    def draw(self, surf):
        super().draw(surf)
        app = self.app
        cx, cy = app.w // 2, app.h // 2
        if self.phase == "running":
            draw_progress(surf, app, self.detail, self.progress, "de radio blijft gewoon spelen")
        elif self.phase == "ready":
            blit_text(surf, app.fonts, "Klaar om bij te werken", app.fs_large, GOOD, (cx, cy - app.u * 10),
                      "center", bold=True)
            font = app.fonts.get(app.fs_small)
            y = cy - app.u * 5
            for line in wrap(font, "Bij het herstarten wordt de nieuwe versie geïnstalleerd (ongeveer een minuut). "
                             "Niet uitzetten tijdens het bijwerken.", app.w - app.u * 8, 3):
                y = blit_text(surf, app.fonts, line, app.fs_small, TEXT, (cx, y), "midtop").bottom
            self.done_btn = Button((cx - app.u * 20, y + app.u * 4, app.u * 40, app.bar_h), "Nu herstarten",
                                   lambda: app.run_bg(SYS.reboot), style="accent")
            self.done_btn.draw(surf, app, app.pressed(self.done_btn.rect))
        elif self.phase == "error":
            blit_text(surf, app.fonts, "Bijwerken mislukt", app.fs_large, BAD, (cx, cy - app.u * 6),
                      "center", bold=True)
            font = app.fonts.get(app.fs_small)
            y = cy
            for line in wrap(font, self.detail, app.w - app.u * 8, 3):
                y = blit_text(surf, app.fonts, line, app.fs_small, TEXT, (cx, y), "midtop").bottom


class InstallScreen(HelperRun, MenuScreen):
    title = "Radio OS installeren"

    def __init__(self, app, first_run=False, targets=None):
        super().__init__(app)
        self.first_run = first_run
        self.phase = "choose"   # choose / running / done / error
        self.targets = []
        self.boot_name = None
        self._next_check = 0
        self.init_helper()
        self.detail = "Schijven zoeken…"
        self.done_btn = None
        app.run_bg(SYS.boot_disk, lambda res, err: setattr(self, "boot_name", res))
        if targets is not None:
            self.got_targets(targets, None)
        else:
            app.run_bg(SYS.install_targets, self.got_targets)

    def got_targets(self, res, err):
        self.targets = res or []
        if self.targets:
            self.detail = ("Tik op de schijf waarop Radio OS moet komen. LET OP: alles op die schijf wordt "
                           "gewist, ook Windows en al je bestanden.")
        else:
            self.detail = "Geen geschikte interne schijf gevonden."

    def rows(self):
        if self.phase != "choose":
            return []
        rows = [{"label": self.detail, "info": True}]
        for t in self.targets:
            rows.append({"label": f"Installeren op {t['model']}",
                         "sub": f"{t['dev']} · {SYS.human_size(t['size'])}"
                         + (f" · {t['tran'].upper()}" if t["tran"] else ""), "target": t, "style": "accent"})
        if self.first_run:
            rows.append({"label": "Niet installeren", "sub": "Alleen proberen vanaf de USB-stick",
                         "action": self.app.pop})
        return rows

    def draw_row(self, surf, rect, row, i):
        if row.get("info"):
            app = self.app
            font = app.fonts.get(app.fs_small)
            y = rect.y + app.u
            for line in wrap(font, row["label"], rect.w - app.u * 2, 2):
                y = blit_text(surf, app.fonts, line, app.fs_small, ACCENT, (rect.x + app.u, y)).bottom
            return
        super().draw_row(surf, rect, row, i)

    def tap_row(self, i, row, pos, rect):
        if row.get("action"):
            row["action"]()
            return
        t = row.get("target")
        if t:
            self.app.confirm("Weet je het zeker?",
                             f"Alle gegevens op {t['model']} ({SYS.human_size(t['size'])}) worden definitief "
                             "gewist en vervangen door Radio OS.", "Wissen en installeren",
                             lambda: self.start(t), danger=True)

    def start(self, t):
        self.phase = "running"
        self.detail = "Bezig met kopiëren…"
        self.list.set_items([])
        try:
            self.start_helper(SYS.start_install(t["dev"]))
        except OSError as exc:
            self.phase, self.detail = "error", str(exc)

    def tick(self):
        super().tick()
        # klaar en de stick is eruit gehaald: vanzelf herstarten van de interne schijf
        if self.phase == "done" and self.boot_name and time.monotonic() >= self._next_check:
            self._next_check = time.monotonic() + 1
            if not SYS.boot_disk_present(self.boot_name):
                self.phase = "rebooting"
                self.app.run_bg(SYS.reboot)
        res = self.poll_helper()
        if self.phase == "running" and res:
            self.phase = res

    def key(self, ev):
        return self.phase == "running" and ev.key == pygame.K_ESCAPE

    def tap(self, pos):
        if self.phase == "running":
            return True
        if self.phase == "done" and self.done_btn and self.done_btn.hit(pos):
            self.done_btn.action()
            return True
        return super().tap(pos)

    def draw(self, surf):
        super().draw(surf)
        app = self.app
        if self.phase == "choose":
            return
        cx, cy = app.w // 2, app.h // 2
        if self.phase == "running":
            draw_progress(surf, app, self.detail, self.progress, "niet uitzetten!")
        elif self.phase == "done":
            blit_text(surf, app.fonts, "Installatie voltooid", app.fs_large, GOOD, (cx, cy - app.u * 10),
                      "center", bold=True)
            blit_text(surf, app.fonts, "Haal de USB-stick eruit. De computer herstart dan vanzelf als radio.",
                      app.fs_small, TEXT, (cx, cy - app.u * 3), "center", max_w=app.w - app.u * 4)
            self.done_btn = Button((cx - app.u * 20, cy + app.u * 3, app.u * 40, app.bar_h), "Nu herstarten",
                                   lambda: app.run_bg(SYS.reboot), style="accent")
            self.done_btn.draw(surf, app, app.pressed(self.done_btn.rect))
        elif self.phase == "rebooting":
            blit_text(surf, app.fonts, "Herstarten…", app.fs_large, TEXT, (cx, cy), "center", bold=True)
        else:
            blit_text(surf, app.fonts, "Installatie mislukt", app.fs_large, BAD, (cx, cy - app.u * 6),
                      "center", bold=True)
            blit_text(surf, app.fonts, self.detail, app.fs_small, TEXT, (cx, cy), "center",
                      max_w=app.w - app.u * 4)


# =================================================================== dialogen
def draw_weather_icon(surf, kind, rect):
    """Eenvoudige weericonen: sun, moon, partly, partly-night, cloud, fog, rain, snow, storm."""
    u = max(1.0, rect.h / 10.0)
    cx, cy = rect.center
    sun_col, cloud_col, dark_cloud = (255, 196, 61), (205, 212, 222), (150, 158, 170)

    def sun(x, y, r):
        for k in range(8):
            a = k * math.pi / 4
            pygame.draw.line(surf, sun_col, (x + math.cos(a) * r * 1.35, y + math.sin(a) * r * 1.35),
                             (x + math.cos(a) * r * 1.75, y + math.sin(a) * r * 1.75), max(1, int(u * 0.6)))
        pygame.draw.circle(surf, sun_col, (x, y), r)

    def moon(x, y, r):
        pygame.draw.circle(surf, (230, 230, 210), (x, y), r)
        pygame.draw.circle(surf, PANEL, (x + r * 0.45, y - r * 0.3), r * 0.85)

    def cloud(x, y, w, col):
        h = w * 0.42
        pygame.draw.circle(surf, col, (x - w * 0.22, y), h * 0.55)
        pygame.draw.circle(surf, col, (x + w * 0.05, y - h * 0.3), h * 0.75)
        pygame.draw.circle(surf, col, (x + w * 0.3, y + h * 0.05), h * 0.5)
        pygame.draw.rect(surf, col, (x - w * 0.22, y, w * 0.52, h * 0.55))

    if kind == "sun":
        sun(cx, cy, rect.h * 0.24)
    elif kind == "moon":
        moon(cx, cy, rect.h * 0.3)
    elif kind in ("partly", "partly-night"):
        (sun if kind == "partly" else moon)(cx - rect.w * 0.12, cy - rect.h * 0.12, rect.h * 0.2)
        cloud(cx + rect.w * 0.05, cy + rect.h * 0.12, rect.w * 0.62, cloud_col)
    else:
        top = cy - rect.h * (0.1 if kind in ("rain", "snow", "storm") else 0)
        cloud(cx, top, rect.w * 0.78, dark_cloud if kind in ("rain", "storm") else cloud_col)
        y0 = top + rect.h * 0.28
        if kind == "rain":
            for dx in (-0.22, 0, 0.22):
                x = cx + rect.w * dx
                pygame.draw.line(surf, (90, 160, 255), (x, y0), (x - u * 1.2, y0 + u * 2.5), max(1, int(u * 0.7)))
        elif kind == "snow":
            for dx in (-0.22, 0, 0.22):
                pygame.draw.circle(surf, TEXT, (cx + rect.w * dx, y0 + u * 1.5), max(1, u * 0.7))
        elif kind == "storm":
            pts = [(cx + u, y0), (cx - u * 1.2, y0 + u * 2.2), (cx + u * 0.2, y0 + u * 2.2), (cx - u, y0 + u * 4.2),
                   (cx + u * 2, y0 + u * 1.4), (cx + u * 0.6, y0 + u * 1.4)]
            pygame.draw.polygon(surf, sun_col, pts)
        elif kind == "fog":
            for k in range(3):
                y = cy + rect.h * (0.05 + k * 0.13)
                pygame.draw.line(surf, MUTED, (cx - rect.w * 0.35, y), (cx + rect.w * 0.35, y), max(1, int(u * 0.7)))


class Dialog:
    def __init__(self, app, title, message, buttons):
        self.app, self.title, self.message = app, title, message
        self.spec = buttons
        self.layout(app.w, app.h)

    def layout(self, w, h):
        app = self.app
        dw = min(w - app.u * 6, app.u * 90)
        font = app.fonts.get(app.fs_small)
        self.lines = wrap(font, self.message, dw - app.u * 6, 4)
        dh = app.fs_large + len(self.lines) * (app.fs_small * 1.4) + app.bar_h + app.u * 12
        self.rect = pygame.Rect((w - dw) // 2, (h - dh) // 2, dw, dh)
        n = len(self.spec)
        bw = (dw - app.u * 3 * (n + 1)) / n
        by = self.rect.bottom - app.bar_h - app.u * 3
        self.buttons = []
        for i, (label, action, style) in enumerate(self.spec):
            def act(a=action):
                self.app.dialog = None
                if a:
                    a()
            self.buttons.append(Button((self.rect.x + app.u * 3 + i * (bw + app.u * 3), by, bw, app.bar_h),
                                       label, act, style=style))

    def draw(self, surf):
        app = self.app
        shade = pygame.Surface((app.w, app.h), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        surf.blit(shade, (0, 0))
        pygame.draw.rect(surf, PANEL, self.rect, border_radius=int(app.u * 2))
        pygame.draw.rect(surf, LINE, self.rect, 2, border_radius=int(app.u * 2))
        y = self.rect.y + app.u * 3
        y = blit_text(surf, app.fonts, self.title, app.fs_large, TEXT, (self.rect.x + app.u * 3, y),
                      bold=True, max_w=self.rect.w - app.u * 6).bottom + app.u * 2
        for line in self.lines:
            y = blit_text(surf, app.fonts, line, app.fs_small, MUTED, (self.rect.x + app.u * 3, y)).bottom + 4
        for b in self.buttons:
            b.draw(surf, app, app.pressed(b.rect))

    def tap(self, pos):
        for b in self.buttons:
            if b.hit(pos):
                b.action()
                return


# =================================================================== app
class App:
    def __init__(self, windowed=False, size=None):
        os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
        # Zonder libdecor-plugin wordt het venster in cage nooit zichtbaar (zwart scherm):
        # gebruik direct xdg-shell, cage tekent toch geen vensterranden.
        os.environ.setdefault("SDL_VIDEO_WAYLAND_ALLOW_LIBDECOR", "0")
        # Aanraakscherm: de app verwerkt vingers zelf (zie handle), dus SDL hoeft er geen
        # nep-muisklikken van te maken (en andersom geen nep-aanrakingen van de muis).
        os.environ.setdefault("SDL_TOUCH_MOUSE_EVENTS", "0")
        os.environ.setdefault("SDL_MOUSE_TOUCH_EVENTS", "0")
        pygame.init()
        pygame.display.set_caption("Radio")
        self.lib = S.Library()
        flags = 0
        if windowed:
            self.display = pygame.display.set_mode(size or (1024, 600), pygame.RESIZABLE)
        else:
            self.display = pygame.display.set_mode((0, 0), pygame.FULLSCREEN | flags)
        pygame.key.set_repeat(400, 60)
        self.fonts = Fonts()
        runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
        self.player = P.Player(os.path.join(runtime, "radio-os-mpv.sock"),
                               volume=self.lib.state.get("volume", 60))
        self.local_player = self.player
        self.sonos_groups = []
        self._next_sonos = 0
        self.current_url = None
        self.current_name = None
        self.current_station = None
        self.logos = L.LogoCache(on_favicon=self.lib.set_favicon)
        self.battery = SYS.battery()
        self._next_battery = 0
        self.stack = [MainScreen(self)]
        self.dialog = None
        self.busy = None
        self.toast_msg = None
        self.sleep_until = None
        self.sleep_index = 0
        self.dark = False
        self._brightness = None
        self.net, self.ip = (None, None), None
        self.press_pos = None
        self.down_pos = None
        self.dragging = False
        self.touchpad_until = 0.0
        self.finger = None          # id van de vinger die nu het scherm aanraakt
        self.finger_at = 0.0
        self.finger_pos = (0, 0)
        self.touch_count = 0
        self.touch_released = 0
        self._input_log = 0
        self.night = False
        self.sleep_fade_from = None
        self.weather = None
        self._next_weather = 0
        self.news = []
        self._next_news = 0
        self.last_input = time.monotonic()
        self.history = S.load_history()
        self._last_title = None
        self.alarm_next = None
        self.alarm_index = None
        self.alarm_fired = None
        self.alarm_fade = None
        self.snooze_at = None
        self.alarm_changed()
        self.running = True
        self._bg_results = queue.Queue()
        self._state_dirty_at = None
        self._next_net = 0
        self.clock = pygame.time.Clock()
        self.setup_canvas()
        self.touch_input = None
        try:
            devices = SYS.input_devices()
            log.info("invoer: %s", "; ".join(f"{d['kind']}: {d['name']}" for d in devices) or "geen")
            if not os.environ.get("RADIO_NO_EVDEV"):
                self.touch_input = TOUCH.TouchInput(devices)
        except Exception:
            log.exception("invoerapparaten opvragen mislukt")
        self.night_tick(force=True)
        targets = self.installer_targets()
        if targets:
            # opgestart vanaf de USB-stick op een computer met een interne schijf: eerst installeren
            self.push(InstallScreen(self, first_run=True, targets=targets))
        elif self.lib.state.get("autoplay", True) and self.lib.state.get("last_url"):
            url = self.lib.state["last_url"]
            i = self.lib.index_of(url)
            st = self.lib.stations[i] if i >= 0 else {"name": self.lib.state.get("last_name") or "Radio",
                                                      "url": url}
            self.play_station(st, save=False)
        if self.lib.state.get("start") == "home" and not targets:
            self.push(HomeScreen(self))

    def installer_targets(self):
        if os.environ.get("RADIO_NO_INSTALLER"):
            return []
        try:
            return SYS.install_targets() if SYS.can_install() else []
        except Exception:
            log.exception("installatiecontrole mislukt")
            return []

    # ---------------------------------------------------------- weergave
    def setup_canvas(self):
        dw, dh = self.display.get_size()
        rot = self.lib.state.get("rotation", 0) % 360
        self.rotation = rot
        if rot in (90, 270):
            self.w, self.h = dh, dw
        else:
            self.w, self.h = dw, dh
        self.canvas = self.display if rot == 0 else pygame.Surface((self.w, self.h))
        self.u = max(4, int(min(self.w, self.h) / 100))
        base = max(min(self.w, self.h) / 100.0, 4.2)
        self.fs_small = int(base * 3.0)
        self.fs_normal = int(base * 3.8)
        self.fs_large = int(base * 5.2)
        self.fs_huge = int(base * 7.4)
        self.bar_h = int(max(self.fs_large * 1.9, self.u * 11))
        for s in self.stack:
            s.layout(self.w, self.h)
        if self.dialog:
            self.dialog.layout(self.w, self.h)

    def to_logical(self, pos):
        x, y = pos
        dw, dh = self.display.get_size()
        if self.rotation == 90:
            return (y, dw - 1 - x)
        if self.rotation == 180:
            return (dw - 1 - x, dh - 1 - y)
        if self.rotation == 270:
            return (dh - 1 - y, x)
        return (x, y)

    def _log_dir(self):
        base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
        return os.path.join(base, "radio-os")

    def _self_snapshot(self, frames, started):
        """Foutzoeken: wat de app zelf denkt te tonen (los van de compositor)."""
        log.info("%d beelden in %.0f s", frames, time.monotonic() - started)
        try:
            pygame.image.save(self.display, os.path.join(self._log_dir(), "app.png"))
        except Exception as exc:
            log.warning("app-schermafdruk mislukt: %s", exc)

    def _watchdog(self, frames):
        """Foutzoeken: als de app na 20 s nog geen beeld getekend heeft, schrijf dan op waar hij hangt."""
        time.sleep(20)
        if frames() == 0:
            import faulthandler
            log.error("na 20 s nog geen beeld getekend; stacktrace volgt in hang.txt")
            try:
                with open(os.path.join(self._log_dir(), "hang.txt"), "w") as f:
                    faulthandler.dump_traceback(f, all_threads=True)
            except OSError:
                pass

    def present(self):
        if self.rotation:
            self.display.blit(pygame.transform.rotate(self.canvas, -self.rotation), (0, 0))
        pygame.display.flip()

    def rotate(self):
        self.lib.state["rotation"] = (self.lib.state.get("rotation", 0) + 90) % 360
        self.lib.save_state()
        self.setup_canvas()

    # ---------------------------------------------------------- navigatie
    def push(self, screen):
        screen.layout(self.w, self.h)
        self.stack.append(screen)

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop()

    @property
    def screen(self):
        return self.stack[-1]

    def confirm(self, title, message, ok_label, action, danger=None):
        style = "danger" if (danger or ok_label in ("Uitzetten", "Verwijderen", "Vergeten")) else "accent"
        self.dialog = Dialog(self, title, message, [("Annuleren", None, "normal"), (ok_label, action, style)])

    def toast(self, msg, bad=False):
        self.toast_msg = (msg, bad, time.monotonic() + 3.5)

    def pressed(self, rect):
        return self.press_pos is not None and not self.dragging and rect.collidepoint(self.press_pos)

    # ---------------------------------------------------------- achtergrondtaken
    def run_bg(self, fn, done=None, busy=None):
        if busy:
            self.busy = busy

        def worker():
            try:
                res, err = fn(), None
            except Exception as exc:
                log.exception("achtergrondtaak faalde")
                res, err = None, exc
            self._bg_results.put((done, res, err, busy))

        threading.Thread(target=worker, daemon=True).start()

    def refresh_net(self):
        def fetch():
            return SYS.network_status(), SYS.ip_address()

        def done(res, err):
            if res:
                self.net, self.ip = res
        self.run_bg(fetch, done)

    # ---------------------------------------------------------- radio
    def play_station(self, st, save=True):
        self.current_url, self.current_name = st["url"], st["name"]
        self.current_station = st
        self.player.play(st["url"], st["name"])
        self.lib.state["last_url"], self.lib.state["last_name"] = st["url"], st["name"]
        if save:
            self.lib.save_state()
        main = self.stack[0]
        if isinstance(main, MainScreen):
            i = self.lib.index_of(st["url"])
            if i >= 0:
                main.list.ensure_visible(i)

    def toggle_play(self):
        if self.player.want_url:
            self.player.stop()
        elif self.current_url:
            self.player.play(self.current_url, self.current_name)
        elif self.lib.stations:
            self.play_station(self.lib.stations[0])

    def step_station(self, d):
        sts = self.lib.stations
        if not sts:
            return
        i = self.lib.index_of(self.current_url) if self.current_url else -1
        i = (i + d) % len(sts) if i >= 0 else (0 if d > 0 else len(sts) - 1)
        self.play_station(sts[i])

    def set_volume(self, v):
        self.alarm_fade = None  # zelf aan het volume gedraaid: wekker niet verder laten oplopen
        if self.night and v > NIGHT_MAX_VOLUME:
            v = NIGHT_MAX_VOLUME
            if self.player.volume >= NIGHT_MAX_VOLUME:
                self.toast(f"Nachtmodus: volume maximaal {NIGHT_MAX_VOLUME}%")
        if self.sleep_fade_from is not None:
            self.sleep_fade_from = v  # na de slaaptimer komt dit volume terug
        self.player.set_volume(v)
        if self.player is self.local_player:
            self.lib.state["volume"] = self.player.volume
            self._state_dirty_at = time.monotonic() + 2

    def change_volume(self, d):
        self.set_volume(self.player.volume + d)

    def end_sleep_fade(self):
        """Slaaptimer klaar of uitgezet: het volume van vóór het zachter worden terugzetten."""
        if self.sleep_fade_from is not None:
            self.player.set_volume(self.sleep_fade_from)
            self.sleep_fade_from = None

    def sleep_tick(self, now):
        if not self.sleep_until:
            return
        left = self.sleep_until - now
        if left <= 0:
            self.sleep_until, self.sleep_index = None, 0
            self.player.stop()
            self.end_sleep_fade()
        elif left <= SLEEP_FADE_S and self.player.want_url:
            if self.sleep_fade_from is None:
                self.sleep_fade_from = self.player.volume
            vol = int(self.sleep_fade_from * left / SLEEP_FADE_S)
            if vol != self.player.volume:
                self.player.set_volume(vol)

    def night_tick(self, force=False):
        start = self.lib.state.get("night", 0)
        hour = datetime.datetime.now().hour
        night = bool(start) and (hour < NIGHT_END if start >= 24 else (hour >= start or hour < NIGHT_END))
        if night == self.night and not force:
            return
        was, self.night = self.night, night
        if night and not was and not self.alarm_fade and self.dialog is None:
            if self.player.volume > NIGHT_MAX_VOLUME:
                self.player.set_volume(NIGHT_MAX_VOLUME)

    def cycle_sleep(self):
        self.end_sleep_fade()
        self.sleep_index = (self.sleep_index + 1) % len(SLEEP_STEPS)
        mins = SLEEP_STEPS[self.sleep_index]
        if mins:
            self.sleep_until = time.monotonic() + mins * 60
            self.toast(f"Slaaptimer: radio stopt over {mins} minuten")
        else:
            self.sleep_until = None
            self.toast("Slaaptimer uit")

    # ---------------------------------------------------------- nieuws en klokscherm
    def refresh_news(self):
        self.news = []
        self._next_news = 0

    def news_tick(self, now):
        key = self.lib.state.get("news", "nos")
        if key not in NEWS.SOURCES:
            self.news = []
            return
        if now < self._next_news or self.net[0] not in ("wifi", "ethernet"):
            return
        self._next_news = now + 300

        def done(res, err):
            if res and self.lib.state.get("news", "nos") == key:
                self.news = res
                self._next_news = time.monotonic() + NEWS.REFRESH_S
        self.run_bg(lambda: NEWS.fetch(key), done)

    def idle_tick(self, now):
        mins = self.lib.state.get("idle_clock", 5)
        if not mins or now - self.last_input < mins * 60:
            return
        self.last_input = now
        if self.dark or self.dialog or self.busy or isinstance(
                self.screen, (ClockScreen, InstallScreen, UpdateScreen, TextInputScreen)):
            return
        self.push(ClockScreen(self))

    # ---------------------------------------------------------- sonos
    def output_name(self):
        return self.player.name if self.player is not self.local_player else "Deze radio"

    def sonos_tick(self, now):
        if now < self._next_sonos or self.net[0] not in ("wifi", "ethernet"):
            return
        self._next_sonos = now + (600 if self.sonos_groups else 120)

        def done(res, err):
            if err:
                return
            self.sonos_groups = res or []
            saved = self.lib.state.get("output") or {}
            if saved.get("sonos") and self.player is self.local_player:
                g = next((g for g in self.sonos_groups if g["id"] == saved["sonos"]), None)
                if g:
                    self.select_output(g, save=False)
        self.run_bg(SONOS.find_groups, done)

    def rescan_sonos(self):
        self._next_sonos = 0

    def select_output(self, group, save=True):
        """group=None: deze radio zelf; anders een Sonos-groep."""
        old = self.player
        if group is None and old is self.local_player:
            return
        if group is not None and old is not self.local_player and old.group["id"] == group["id"]:
            return
        playing = old.want_url is not None
        old.stop()
        if old is not self.local_player:
            old.shutdown()
        self.alarm_fade = None
        if group is None:
            self.player = self.local_player
            self.player.set_volume(self.lib.state.get("volume", 60))
        else:
            self.player = SONOS.SonosPlayer(group)
        if playing and self.current_url:
            self.player.play(self.current_url, self.current_name)
        if save:
            self.lib.state["output"] = {"sonos": group["id"], "name": group["name"]} if group else None
            self.lib.save_state()
            self.toast(f"Speelt nu op {self.output_name()}")

    # ---------------------------------------------------------- weer
    def weather_place(self):
        p = self.lib.state.get("weather")
        return p if isinstance(p, dict) and "lat" in p and "lon" in p else None

    def open_weather(self):
        if self.weather_place():
            self.push(WeatherScreen(self))
        else:
            self.ask_weather_place()

    def ask_weather_place(self):
        self.push(TextInputScreen(self, "Plaats voor het weer", on_ok=self.search_weather_place))

    def search_weather_place(self, name):
        if not name.strip():
            return

        def done(res, err):
            if err:
                self.toast("Zoeken mislukt – is er internet?", bad=True)
            elif not res:
                self.toast(f"Geen plaats gevonden met de naam {name}", bad=True)
            elif len(res) == 1:
                self.set_weather_place(res[0])
            else:
                self.push(PlacePickScreen(self, res))

        self.run_bg(lambda: W.geocode(name), done, busy="Plaats zoeken…")

    def set_weather_place(self, place):
        self.lib.state["weather"] = place
        self.lib.save_state()
        self.weather = None
        self.toast(f"Weer voor {place['name']}")
        if not isinstance(self.screen, WeatherScreen):
            self.push(WeatherScreen(self))
        self.refresh_weather()

    def refresh_weather(self):
        self._next_weather = 0

    def weather_tick(self, now):
        place = self.weather_place()
        if not place or now < self._next_weather or self.net[0] not in ("wifi", "ethernet"):
            return
        self._next_weather = now + 300  # bij een fout over 5 minuten opnieuw

        def done(res, err):
            if res:
                res["at"] = time.strftime("%H:%M")
                self.weather = res
                self._next_weather = time.monotonic() + W.REFRESH_S
            elif err:
                log.info("weer ophalen mislukt: %s", err)

        self.run_bg(lambda: W.forecast(place["lat"], place["lon"]), done)

    # ---------------------------------------------------------- wekker
    def alarm_changed(self):
        self.alarm_next, self.alarm_index = A.next_alarm(self.lib.state, datetime.datetime.now())

    def alarm_label(self):
        """'Wekker 07:00' als er binnen een dag een wekker afgaat."""
        if self.alarm_next and self.alarm_next - datetime.datetime.now() < datetime.timedelta(hours=24):
            return f"Wekker {self.alarm_next:%H:%M}"
        return None

    def alarm_default_station(self):
        url = self.lib.state.get("last_url")
        i = self.lib.index_of(url) if url else -1
        if i >= 0:
            return self.lib.stations[i]
        return self.lib.stations[0] if self.lib.stations else None

    def fire_alarm(self, index=None):
        items = A.alarms(self.lib.state)
        if index is None:
            index = self.alarm_index
        cfg = items[index] if index is not None and index < len(items) else A.config(self.lib.state)
        self.alarm_fired = index
        st = None
        if cfg["url"]:
            i = self.lib.index_of(cfg["url"])
            st = self.lib.stations[i] if i >= 0 else {"url": cfg["url"], "name": cfg["name"] or "Radio"}
        st = st or self.alarm_default_station()
        if not st:
            return
        if self.dark:
            self.screen_on()
        while len(self.stack) > 1:
            self.pop()
        self.sleep_until, self.sleep_index = None, 0
        self.sleep_fade_from = None
        self.player.set_volume(A.START_VOLUME)
        self.play_station(st, save=False)
        self.alarm_fade = (time.monotonic(), A.START_VOLUME, cfg["volume"])
        self.dialog = Dialog(self, "Goedemorgen!", f"Wekker {time.strftime('%H:%M')} · {st['name']}",
                             [("Sluimeren", self.snooze, "normal"), ("Stoppen", self.stop_alarm, "normal"),
                              ("Luisteren", None, "accent")])

    def stop_alarm(self):
        self.alarm_fade = None
        self.player.stop()

    def snooze(self):
        self.player.stop()
        self.alarm_fade = None
        self.snooze_at = time.monotonic() + A.SNOOZE_MIN * 60
        self.toast(f"Wekker gaat over {A.SNOOZE_MIN} minuten weer af")

    def alarm_tick(self, now):
        if self.alarm_next and datetime.datetime.now() >= self.alarm_next:
            late = (datetime.datetime.now() - self.alarm_next).total_seconds()
            index = self.alarm_index
            self.alarm_changed()
            if late < 300:  # niet alsnog afgaan als de computer lang uit of bevroren was
                self.fire_alarm(index)
        if self.snooze_at and now >= self.snooze_at:
            self.snooze_at = None
            self.fire_alarm(self.alarm_fired)
        if self.alarm_fade:
            t0, start, target = self.alarm_fade
            frac = max(0.0, min(1.0, (now - t0) / A.FADE_S))
            vol = int(start + (target - start) * frac)
            if vol != self.player.volume:
                self.player.set_volume(vol)
            if frac >= 1.0:
                self.alarm_fade = None

    def record_title(self):
        t = (self.player.title or "").strip()
        if not t or t == self._last_title:
            return
        self._last_title = t
        if t == self.current_name or t.lower().startswith(("http://", "https://")):
            return
        self.history.append({"title": t, "station": self.current_name or "", "url": self.current_url,
                             "time": time.strftime("%H:%M")})
        del self.history[:-S.HISTORY_MAX]
        S.save_history(self.history)

    def screen_off(self):
        self.pop()  # terug naar het hoofdscherm voor als het scherm weer aangaat
        self.dark = True

        def off():
            self._brightness = SYS.get_brightness()
            SYS.set_brightness(0)
        self.run_bg(off)

    def screen_on(self):
        self.dark = False
        level = self._brightness
        if level:
            self.run_bg(lambda: SYS.set_brightness(level))

    def shutdown_power(self):
        self.player.stop()
        self.lib.save_state()
        SYS.poweroff()

    # ---------------------------------------------------------- invoer
    def touch_event(self, kind, x, y, finger=0):
        """Aanraking ('down'/'move'/'up', x en y als fractie van het scherm) -> dezelfde afhandeling
        als de muis. Alleen de eerste vinger telt."""
        dw, dh = self.display.get_size()
        pos = (min(dw - 1, max(0, int(x * dw))), min(dh - 1, max(0, int(y * dh))))
        now = time.monotonic()
        if kind == "down":
            if self.finger is not None:
                if now - self.finger_at < 2.0:
                    return None  # tweede vinger tegelijk: negeren
                # de vorige vinger is nooit losgelaten (gemist bericht): niet blijven hangen
                log.info("aanraking zonder loslaten vergeten (vinger %s)", self.finger)
                self.press_pos = self.down_pos = None
                self.dragging = False
            self.finger, self.finger_at, self.finger_pos = finger, now, pos
            self.touch_count += 1
            if self.touch_count == 1:
                log.info("eerste aanraking ontvangen op %s", pos)
            return pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos, finger=True)
        if finger != self.finger:
            return None
        if kind == "up":
            self.finger = None
            if not self.touch_released:
                log.info("eerste aanraking losgelaten op %s", self.finger_pos)
            self.touch_released += 1
            # waar de vinger het laatst was (sommige systemen geven bij loslaten geen goede plek)
            return pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=self.finger_pos, finger=True)
        self.finger_at, self.finger_pos = now, pos
        return pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(1, 0, 0), finger=True)

    def finger_event(self, ev):
        """Aanraking via SDL (alleen gebruikt als het aanraakscherm niet rechtstreeks te lezen is)."""
        kind = {pygame.FINGERDOWN: "down", pygame.FINGERUP: "up"}.get(ev.type, "move")
        return self.touch_event(kind, ev.x, ev.y, ("sdl", ev.finger_id))

    def poll_touch(self):
        """Aanrakingen die rechtstreeks van het aanraakscherm gelezen zijn (zie touch.py)."""
        if not self.touch_input:
            return
        while True:
            try:
                kind, x, y = self.touch_input.events.get_nowait()
            except queue.Empty:
                break
            ev = self.touch_event(kind, x, y, "evdev")
            if ev is not None:
                self.handle(ev)

    def handle(self, ev):
        if self._input_log < 30 and ev.type in (pygame.FINGERDOWN, pygame.FINGERUP, pygame.MOUSEBUTTONDOWN,
                                                 pygame.MOUSEBUTTONUP):
            # foutzoeken: de eerste klikken en aanrakingen in het logboek
            self._input_log += 1
            log.info("invoer: %s", ev)
        if ev.type in (pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION):
            if self.touch_input and self.touch_input.active:
                return  # het aanraakscherm wordt al rechtstreeks gelezen
            ev = self.finger_event(ev)
            if ev is None:
                return
        elif ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION) and \
                getattr(ev, "touch", False):
            return  # door SDL van een aanraking gemaakte muisklik: die vinger is hierboven al verwerkt
        if ev.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN, pygame.MOUSEWHEEL):
            self.last_input = time.monotonic()
        if ev.type == pygame.QUIT:
            self.running = False
            return
        if self.dark:
            # scherm uit: de eerste tik of toets zet het alleen weer aan
            if ev.type in (pygame.MOUSEBUTTONUP, pygame.KEYDOWN):
                self.screen_on()
            if ev.type not in (pygame.VIDEORESIZE, getattr(pygame, "WINDOWSIZECHANGED", -1)):
                return
        if ev.type == pygame.VIDEORESIZE or ev.type == getattr(pygame, "WINDOWSIZECHANGED", -1):
            self.display = pygame.display.get_surface()
            self.setup_canvas()
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            pos = self.to_logical(ev.pos)
            self.press_pos = self.down_pos = self.last_pos = pos
            self.dragging = False
        elif ev.type == pygame.MOUSEMOTION and self.down_pos:
            pos = self.to_logical(ev.pos)
            if not self.dragging and math.dist(pos, self.down_pos) > self.u * 2.5:
                self.dragging = True
            if self.dragging and not self.dialog:
                self.screen.drag(self.down_pos, pos[1] - self.last_pos[1])
            self.last_pos = pos
            self.press_pos = pos
        elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            pos = self.to_logical(ev.pos)
            if self.down_pos and not self.dragging and not self.busy:
                if self.dialog:
                    self.dialog.tap(pos)
                else:
                    self.screen.tap(pos)
            self.press_pos = self.down_pos = None
            self.dragging = False
        elif ev.type == pygame.MOUSEWHEEL and not self.dialog:
            dy = self.wheel_scroll(ev)
            if dy:
                self.screen.drag(self.last_mouse(), dy)
        elif ev.type == pygame.TEXTINPUT and not self.dialog:
            self.screen.text(ev.text)
        elif ev.type == pygame.KEYDOWN:
            self.key(ev)

    def wheel_scroll(self, ev):
        """Scrollwiel of touchpad -> verschuiving in pixels. Een muiswiel geeft hele stappen,
        een touchpad (twee vingers) kommagetallen. Het touchpad scrollt 'natuurlijk' zoals op
        Windows en een telefoon: de inhoud volgt de vingers. Instelling 'Scrollrichting' draait alles om."""
        y = float(getattr(ev, "precise_y", ev.y) or ev.y)
        now = time.monotonic()
        if y != int(y):
            self.touchpad_until = now + 1.0  # de hele beweging als touchpad behandelen
        if now < self.touchpad_until:
            dy = -y * self.u * 3
        else:
            dy = y * self.u * 8
        if self.lib.state.get("scroll_invert"):
            dy = -dy
        return dy

    def last_mouse(self):
        return self.to_logical(pygame.mouse.get_pos())

    def key(self, ev):
        k = ev.key
        if self.dialog:
            if k == pygame.K_ESCAPE:
                self.dialog = None
            elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.dialog.buttons[-1].action()
            return
        if self.screen.key(ev):
            return
        if k == pygame.K_ESCAPE or k == getattr(pygame, "K_AC_BACK", -1):
            self.pop()
            return
        media = {
            getattr(pygame, "K_AUDIOPLAY", -1): self.toggle_play,
            getattr(pygame, "K_AUDIOSTOP", -1): self.player.stop,
            getattr(pygame, "K_AUDIONEXT", -1): lambda: self.step_station(1),
            getattr(pygame, "K_AUDIOPREV", -1): lambda: self.step_station(-1),
            getattr(pygame, "K_VOLUMEUP", -1): lambda: self.change_volume(5),
            getattr(pygame, "K_VOLUMEDOWN", -1): lambda: self.change_volume(-5),
            getattr(pygame, "K_AUDIOMUTE", -1): lambda: self.set_volume(0),
        }
        if k in media:
            media[k]()
        elif isinstance(self.screen, MainScreen):
            if k == pygame.K_RIGHT:
                self.step_station(1)
            elif k == pygame.K_LEFT:
                self.step_station(-1)
            elif k == pygame.K_UP:
                self.change_volume(5)
            elif k == pygame.K_DOWN:
                self.change_volume(-5)
            elif k in (pygame.K_SPACE, pygame.K_RETURN):
                self.toggle_play()

    # ---------------------------------------------------------- hoofdlus
    def step(self):
        for ev in pygame.event.get():
            self.handle(ev)
        self.poll_touch()
        while True:
            try:
                done, res, err, busy = self._bg_results.get_nowait()
            except queue.Empty:
                break
            if busy and self.busy == busy:
                self.busy = None
            if done:
                try:
                    done(res, err)
                except Exception:
                    log.exception("afhandeling achtergrondtaak faalde")
        now = time.monotonic()
        if now >= self._next_net:
            self._next_net = now + 5
            self.refresh_net()
        if now >= self._next_battery:
            self._next_battery = now + 30
            self.battery = SYS.battery()
        self.logos.poll()
        self.alarm_tick(now)
        self.weather_tick(now)
        self.sonos_tick(now)
        self.news_tick(now)
        self.idle_tick(now)
        self.record_title()
        self.sleep_tick(now)
        self.night_tick()
        if self._state_dirty_at and now >= self._state_dirty_at:
            self._state_dirty_at = None
            self.lib.save_state()
        self.player.update()
        self.screen.tick()
        self.draw()

    def draw(self):
        c = self.canvas
        if self.dark:
            c.fill((0, 0, 0))
            self.present()
            return
        c.fill(BG)
        self.screen.draw(c)
        if self.toast_msg:
            msg, bad, until = self.toast_msg
            if time.monotonic() > until:
                self.toast_msg = None
            else:
                img = self.fonts.render(msg, self.fs_small, TEXT)
                r = img.get_rect(midbottom=(self.w // 2, self.h - self.bar_h * 1.4))
                bg = r.inflate(self.u * 5, self.u * 3)
                pygame.draw.rect(c, BAD if bad else PANEL_HI, bg, border_radius=int(self.u * 1.5))
                c.blit(img, r)
        if self.dialog:
            self.dialog.draw(c)
        if self.night:
            c.fill(NIGHT_TINT, special_flags=pygame.BLEND_RGB_MULT)
        if self.busy:
            shade = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
            shade.fill((0, 0, 0, 150))
            c.blit(shade, (0, 0))
            t = time.monotonic()
            cx, cy = self.w // 2, self.h // 2 - self.u * 4
            for i in range(8):
                a = t * 4 + i * math.pi / 4
                col = tuple(int(v * (0.3 + 0.7 * i / 7)) for v in ACCENT)
                pygame.draw.circle(c, col, (cx + math.cos(a) * self.u * 5, cy + math.sin(a) * self.u * 5),
                                   int(self.u * 0.9))
            blit_text(c, self.fonts, self.busy, self.fs_normal, TEXT, (cx, cy + self.u * 9), "center")
        self.present()

    def run(self):
        frames = 0
        started = time.monotonic()
        snap_at = started + 20
        info = pygame.display.Info()
        log.info("start: video=%s scherm=%sx%s venster=%s sdl=%s pygame=%s", pygame.display.get_driver(),
                 info.current_w, info.current_h, self.display.get_size(), pygame.get_sdl_version(),
                 pygame.version.ver)
        threading.Thread(target=self._watchdog, args=(lambda: frames,), daemon=True).start()
        try:
            while self.running:
                self.step()
                frames += 1
                if frames == 1:
                    log.info("eerste beeld getekend")
                if snap_at and time.monotonic() >= snap_at:
                    snap_at = None
                    self._self_snapshot(frames, started)
                self.clock.tick(20)
        finally:
            self.lib.save_state()
            self.player.shutdown()
            if self.player is not self.local_player:
                self.local_player.shutdown()
            pygame.quit()

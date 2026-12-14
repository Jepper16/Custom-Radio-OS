"""Aanraakscherm rechtstreeks uitlezen (/dev/input/eventN).

Waarom: in cage + SDL komt bij een tik wel 'vinger neer' bij de app aan, maar 'loslaten' niet,
waardoor geen enkele tik werkt. Daarom leest de app het aanraakscherm zelf, zoals Linux het
ontvangt. Een kalibratie die udev voor het apparaat kent (LIBINPUT_CALIBRATION_MATRIX) wordt
toegepast, net als libinput dat doet.
"""

import fcntl
import logging
import os
import queue
import struct
import threading

log = logging.getLogger("radio.touch")

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_REPORT, SYN_DROPPED = 0, 3
BTN_TOUCH = 0x14A
ABS_X, ABS_Y = 0x00, 0x01
ABS_MT_SLOT, ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_TRACKING_ID = 0x2F, 0x35, 0x36, 0x39
EVENT = struct.Struct("llHHi")       # struct input_event (64-bit)
ABSINFO = struct.Struct("iiiiii")    # value, minimum, maximum, fuzz, flat, resolution


def eviocgabs(axis):
    return (2 << 30) | (ABSINFO.size << 16) | (ord("E") << 8) | (0x40 + axis)


def calibration(event, udev_dir="/run/udev/data"):
    """LIBINPUT_CALIBRATION_MATRIX uit de udev-database, of None."""
    try:
        with open(os.path.join("/sys/class/input", event, "dev")) as f:
            major, minor = f.read().strip().split(":")
        with open(os.path.join(udev_dir, f"c{major}:{minor}")) as f:
            for line in f:
                if line.startswith("E:LIBINPUT_CALIBRATION_MATRIX="):
                    vals = [float(v) for v in line.split("=", 1)[1].split()]
                    if len(vals) == 6:
                        return vals
    except (OSError, ValueError):
        pass
    return None


class Tracker:
    """Zet ruwe evdev-berichten om in ('down'|'move'|'up', x, y) met x en y als fractie (0..1).
    Alleen de eerste vinger telt; ook apparaten zonder multitouch (alleen ABS_X/ABS_Y) werken."""

    def __init__(self, ranges, matrix=None):
        self.ranges = ranges          # {as: (min, max)}
        self.matrix = matrix
        self.mt = ABS_MT_POSITION_X in ranges
        self.slot = 0
        self.ids = {}                 # slot -> tracking id
        self.pos = {}                 # slot -> [x, y] (ruw)
        self.btn = False
        self.down = False
        self.last = (0.0, 0.0)

    def _norm(self, axis, v):
        lo, hi = self.ranges.get(axis, (0, 1))
        return min(1.0, max(0.0, (v - lo) / float(hi - lo))) if hi > lo else 0.0

    def feed(self, typ, code, value):
        if typ == EV_ABS:
            if code == ABS_MT_SLOT:
                self.slot = value
            elif code == ABS_MT_TRACKING_ID:
                if value < 0:
                    self.ids.pop(self.slot, None)
                else:
                    self.ids[self.slot] = value
            elif code in (ABS_MT_POSITION_X, ABS_MT_POSITION_Y) and self.mt:
                self.pos.setdefault(self.slot, [None, None])[code - ABS_MT_POSITION_X] = value
            elif code in (ABS_X, ABS_Y) and not self.mt:
                self.pos.setdefault(0, [None, None])[code] = value
        elif typ == EV_KEY and code == BTN_TOUCH:
            self.btn = bool(value)
        elif typ == EV_SYN and code == SYN_REPORT:
            return self._report()
        elif typ == EV_SYN and code == SYN_DROPPED:
            self.ids.clear()
        return None

    def _report(self):
        if self.mt:
            active = sorted(s for s in self.ids if s in self.pos and None not in self.pos[s])
            down = bool(active)
            raw = self.pos[active[0]] if active else None
            axes = (ABS_MT_POSITION_X, ABS_MT_POSITION_Y)
        else:
            raw = self.pos.get(0)
            down = self.btn and raw is not None and None not in raw
            axes = (ABS_X, ABS_Y)
        if down:
            x, y = self._norm(axes[0], raw[0]), self._norm(axes[1], raw[1])
            if self.matrix:
                a, b, c, d, e, f = self.matrix
                x, y = a * x + b * y + c, d * x + e * y + f
            self.last = (min(1.0, max(0.0, x)), min(1.0, max(0.0, y)))
        was, self.down = self.down, down
        if down and not was:
            return ("down",) + self.last
        if down:
            return ("move",) + self.last
        if was:
            return ("up",) + self.last
        return None


class TouchInput:
    """Leest alle gevonden aanraakschermen in achtergrondthreads; berichten komen in self.events."""

    def __init__(self, devices, dev_dir="/dev/input"):
        self.events = queue.Queue()
        self.active = []
        for d in devices:
            if d.get("kind") != "touchscreen" or not d.get("event"):
                continue
            path = os.path.join(dev_dir, d["event"])
            try:
                fd = os.open(path, os.O_RDONLY)
            except OSError as exc:
                log.info("aanraakscherm %s niet te openen: %s", path, exc)
                continue
            ranges = {}
            for axis in (ABS_X, ABS_Y, ABS_MT_POSITION_X, ABS_MT_POSITION_Y):
                try:
                    buf = fcntl.ioctl(fd, eviocgabs(axis), bytes(ABSINFO.size))
                    _, lo, hi, _, _, _ = ABSINFO.unpack(buf)
                    if hi > lo:
                        ranges[axis] = (lo, hi)
                except OSError:
                    pass
            if not ({ABS_X, ABS_Y} <= set(ranges) or {ABS_MT_POSITION_X, ABS_MT_POSITION_Y} <= set(ranges)):
                os.close(fd)
                continue
            matrix = calibration(d["event"])
            log.info("aanraakscherm rechtstreeks gelezen: %s (%s) bereik=%s kalibratie=%s",
                     d["name"], path, ranges, matrix)
            self.active.append(d["name"])
            threading.Thread(target=self._read, args=(fd, Tracker(ranges, matrix)), daemon=True).start()

    def _read(self, fd, tracker):
        try:
            with os.fdopen(fd, "rb", buffering=0) as f:
                while True:
                    data = f.read(EVENT.size * 64)
                    if not data:
                        break
                    for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                        _, _, typ, code, value = EVENT.unpack_from(data, i)
                        ev = tracker.feed(typ, code, value)
                        if ev:
                            self.events.put(ev)
        except OSError as exc:
            log.info("aanraakscherm gestopt: %s", exc)

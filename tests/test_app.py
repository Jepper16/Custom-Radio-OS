"""Rooktests voor de radio-app. Draaien met:  python3 -m pytest tests/  (of: python3 tests/test_app.py)"""

import os
import sys
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
os.environ["RADIO_NO_REMOTE"] = "1"      # webpagina alleen in de test die erom vraagt
os.environ["RADIO_REMOTE_PORTS"] = "0"   # willekeurige vrije poort
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))

import pygame  # noqa: E402

from radio_os import player as P  # noqa: E402
from radio_os import sonos as SONOS  # noqa: E402
from radio_os import stations as S  # noqa: E402
from radio_os import system as SYS  # noqa: E402
from radio_os import ui  # noqa: E402

P.shutil.which = lambda name: None  # geen echte mpv/audio in tests

SYS.network_status = lambda: ("wifi", "Test")
SYS.ip_address = lambda: "10.0.0.2"
SYS.can_install = lambda: False
S.real_lookup_favicon = S.lookup_favicon
S.lookup_favicon = lambda st: ""  # geen radio-browser.info in tests
SONOS.find_groups = lambda timeout=2.0: []  # geen echte Sonos zoeken


def make_app(size=(1024, 600)):
    app = ui.App(windowed=True, size=size)
    assert not app.player.available
    return app


def tap(app, logical_pos):
    """Simuleer een tik op een logische positie (rekening houdend met schermrotatie)."""
    dw, dh = app.display.get_size()
    x, y = logical_pos
    phys = {0: (x, y), 90: (dw - 1 - y, x), 180: (dw - 1 - x, dh - 1 - y), 270: (y, dh - 1 - x)}[app.rotation]
    for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        pygame.event.post(pygame.event.Event(t, pos=phys, button=1))
    app.step()


def test_split_terse():
    assert SYS.split_terse(r"*:Mijn\:Net:80:WPA2") == ["*", "Mijn:Net", "80", "WPA2"]
    assert SYS.split_terse(r"a\\b:c") == ["a\\b", "c"]


def test_find_boot_disk():
    usb = {"name": "sdb", "type": "disk", "tran": "usb", "rm": True, "fstype": "iso9660", "label": "RADIO-OS",
           "children": [{"name": "sdb1", "type": "part", "fstype": "iso9660", "label": "RADIO-OS"},
                        {"name": "sdb2", "type": "part", "fstype": "vfat", "label": "EFI"},
                        {"name": "sdb3", "type": "part", "fstype": "ext4", "label": "persistence"}]}
    internal = {"name": "nvme0n1", "type": "disk", "tran": "nvme", "rm": False,
                "children": [{"name": "nvme0n1p1", "type": "part", "fstype": "iso9660", "label": "RADIO-OS"}]}
    windows = {"name": "sda", "type": "disk", "tran": "sata", "rm": False,
               "children": [{"name": "sda1", "type": "part", "fstype": "vfat"},
                            {"name": "sda3", "type": "part", "fstype": "BitLocker"}]}
    rufus_iso = {"name": "sdc", "type": "disk", "tran": "usb", "rm": True,
                 "children": [{"name": "sdc1", "type": "part", "fstype": "vfat", "label": "RADIO-OS"}]}
    cd = {"name": "sr0", "type": "rom", "fstype": "iso9660", "label": "RADIO-OS"}
    f = SYS._find_boot_disk
    assert f([windows, usb], "") == "sdb"                    # toram: medium is geen schijf meer
    assert f([windows, usb], "/dev/sdb1") == "sdb"
    assert f([internal, usb], "") == "sdb"                   # USB-stick heeft voorrang
    assert f([internal, usb], "/dev/nvme0n1p1") == "nvme0n1"  # gestart vanaf interne schijf
    assert f([windows, rufus_iso], "") is None               # Rufus ISO-modus: niet ondersteund
    assert f([cd], "") is None


def test_rotation_roundtrip():
    app = make_app((800, 480))
    for rot in (0, 90, 180, 270):
        app.lib.state["rotation"] = rot
        app.setup_canvas()
        dw, dh = app.display.get_size()
        for p in [(0, 0), (10, 20), (app.w - 1, app.h - 1)]:
            x, y = p
            phys = {0: (x, y), 90: (dw - 1 - y, x), 180: (dw - 1 - x, dh - 1 - y), 270: (y, dh - 1 - x)}[rot]
            assert app.to_logical(phys) == p, (rot, p)
        app.step()


def test_rotation_matches_pixels():
    """Wat logisch linksboven getekend wordt, moet na draaien op de juiste fysieke plek staan."""
    app = make_app((800, 480))
    for rot in (90, 180, 270):
        app.lib.state["rotation"] = rot
        app.setup_canvas()
        app.canvas.fill((0, 0, 0))
        app.canvas.set_at((5, 7), (255, 0, 0))
        app.display.blit(pygame.transform.rotate(app.canvas, -rot), (0, 0))
        found = [(x, y) for x in range(800) for y in range(480) if app.display.get_at((x, y))[0] > 200]
        assert len(found) == 1
        assert app.to_logical(found[0]) == (5, 7), (rot, found)


def test_tap_station_and_volume():
    app = make_app()
    main = app.screen
    row = main.list.rect
    tap(app, (row.centerx, row.y + main.list.row_h // 2))
    assert app.current_name == app.lib.stations[0]["name"]
    vol = app.player.volume
    tap(app, main.btn_vup.rect.center)
    assert app.player.volume == min(100, vol + 5)
    tap(app, main.btn_next.rect.center)
    assert app.current_name == app.lib.stations[1]["name"]


def test_navigation_all_screens_render():
    for size in ((1280, 800), (600, 1024), (800, 480)):
        app = make_app(size)
        tap(app, app.screen.nav[-1].rect.center)  # Instellingen
        assert isinstance(app.screen, ui.SettingsScreen)
        app.step()
        app.push(ui.ManageScreen(app))
        app.step()
        app.pop()
        app.push(ui.SearchScreen(app))
        for ch in "jazz":
            app.screen.text(ch)
        assert app.screen.query == "jazz"
        app.step()
        app.pop()
        app.pop()
        assert isinstance(app.screen, ui.MainScreen)


def test_keyboard_types():
    app = make_app()
    scr = ui.TextInputScreen(app, "Wachtwoord", secret=True)
    app.push(scr)
    for r, label, val in scr.kb.keys:
        if val in ("a", "1"):
            tap(app, r.center)
    assert scr.value == "1a"
    shift = next(r for r, label, val in scr.kb.keys if val == "SHIFT")
    tap(app, shift.center)
    b = next(r for r, label, val in scr.kb.keys if val == "B")
    tap(app, b.center)
    assert scr.value == "1aB"


def test_screen_off_and_wake():
    app = make_app()
    calls = []
    SYS.get_brightness = lambda: 80
    SYS.set_brightness = lambda v: calls.append(v)
    app.push(ui.SettingsScreen(app))
    app.screen_off()
    assert app.dark and isinstance(app.screen, ui.MainScreen)
    for _ in range(5):
        app.step()
    vol = app.player.volume
    tap(app, app.screen.btn_vup.rect.center)  # eerste tik zet alleen het scherm aan
    assert not app.dark and app.player.volume == vol
    for _ in range(5):
        app.step()
    assert calls[0] == 0 and calls[-1] == 80


def test_manage_reorder_and_persist():
    app = make_app()
    first = app.lib.stations[0]["name"]
    app.lib.move(0, 1)
    assert app.lib.stations[1]["name"] == first
    from radio_os.stations import Library
    assert Library().stations[1]["name"] == first


def test_start_install_uses_plain_shell(monkeypatch):
    # pkexec weigert met code 127 als $SHELL niet in /etc/shells staat
    seen = {}
    monkeypatch.setenv("SHELL", "/usr/lib/radio-os/session")
    monkeypatch.setattr(SYS.subprocess, "Popen", lambda cmd, **kw: seen.update(cmd=cmd, env=kw["env"]))
    SYS.start_install("/dev/sda")
    assert seen["cmd"][0] == "pkexec" and seen["env"]["SHELL"] == "/bin/sh"


def test_installer_shown_at_boot_from_usb():
    target = {"dev": "/dev/sda", "size": 128 * 1024 ** 3, "model": "Interne SSD", "tran": "sata"}
    calls = []
    saved = (SYS.can_install, SYS.install_targets, SYS.boot_disk, SYS.boot_disk_present, SYS.reboot)
    SYS.can_install = lambda: True
    SYS.install_targets = lambda: [target]
    SYS.boot_disk = lambda: "sdb"
    SYS.boot_disk_present = lambda name: False
    SYS.reboot = lambda: calls.append("reboot")
    try:
        app = make_app()
        scr = app.screen
        assert isinstance(scr, ui.InstallScreen) and scr.first_run
        rows = scr.rows()
        assert rows[0].get("info") and rows[1]["target"] is target and rows[-1]["label"] == "Niet installeren"
        for _ in range(5):
            app.step()
        # de stick is eruit gehaald na een geslaagde installatie: vanzelf herstarten
        scr.phase = "done"
        for _ in range(5):
            app.step()
        assert scr.phase == "rebooting"
        for _ in range(20):
            app.step()
            if calls:
                break
        assert calls == ["reboot"]
        # "Niet installeren" gaat gewoon naar de radio
        app2 = make_app()
        app2.screen.rows()[-1]["action"]()
        assert isinstance(app2.screen, ui.MainScreen)
    finally:
        SYS.can_install, SYS.install_targets, SYS.boot_disk, SYS.boot_disk_present, SYS.reboot = saved
    assert not isinstance(make_app().screen, ui.InstallScreen)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)

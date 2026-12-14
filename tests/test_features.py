"""Tests voor logo's, accu, geluid, bijwerken en de opstart-/flash-scripts."""

import importlib.machinery
import importlib.util
import os
import struct
import subprocess
import time

import pygame
import pytest

from test_app import S, SYS, make_app, tap, ui
from radio_os import logos as L
from radio_os import version as V

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "live", "includes.chroot", "usr", "lib", "radio-os")


def load_storage():
    loader = importlib.machinery.SourceFileLoader("radio_storage", os.path.join(LIB, "radio-storage"))
    spec = importlib.util.spec_from_loader("radio_storage", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_version():
    assert V.parse("v1.10") > V.parse("v1.9") > V.parse("1.2")
    assert V.parse("v2.0") > V.parse("1.2")
    assert V.VERSION == open(os.path.join(ROOT, "VERSION")).read().strip()


def _supply(base, name, **files):
    d = base / name
    d.mkdir()
    for k, v in files.items():
        (d / k).write_text(v + "\n")


def test_battery(tmp_path):
    assert SYS.battery(str(tmp_path)) is None  # desktop: geen accu
    _supply(tmp_path, "AC", type="Mains", online="0")
    _supply(tmp_path, "BAT0", type="Battery", capacity="57", status="Discharging")
    _supply(tmp_path, "hid-mouse", type="Battery", scope="Device", capacity="5", status="Discharging")
    assert SYS.battery(str(tmp_path)) == {"percent": 57, "charging": False, "plugged": False}
    (tmp_path / "AC" / "online").write_text("1\n")
    (tmp_path / "BAT0" / "status").write_text("Charging\n")
    assert SYS.battery(str(tmp_path)) == {"percent": 57, "charging": True, "plugged": True}


SINKS = [
    {"name": "alsa_output.pci-0000_00_1f.3.analog-stereo", "description": "Ingebouwde audio",
     "active_port": "analog-output-speaker",
     "ports": [{"name": "analog-output-speaker", "description": "Speakers", "type": "Speaker",
                "availability": "unknown"},
               {"name": "analog-output-headphones", "description": "Headphones", "type": "Headphones",
                "availability": "available"},
               {"name": "analog-output-lineout", "description": "Line Out", "availability": "not available"}]},
    {"name": "bluez_output.AA_BB_CC_DD_EE_FF.1", "description": "JBL Flip", "ports": []},
]
CARDS = [{"name": "alsa_card.pci-0000_00_1f.3", "active_profile": "output:analog-stereo+input:analog-stereo",
          "properties": {"device.description": "Ingebouwde audio"},
          "profiles": {"output:analog-stereo": {"description": "Analoog", "sinks": 1, "available": True},
                       "output:hdmi-stereo": {"description": "Digital Stereo (HDMI)", "sinks": 1,
                                              "available": True},
                       "output:hdmi-stereo-extra1": {"description": "HDMI 2", "sinks": 1, "available": False},
                       "off": {"description": "Uit", "sinks": 0}}}]


def test_audio_outputs(monkeypatch):
    import json

    def fake_run(cmd, timeout=40):
        if cmd[:2] == ["pactl", "get-default-sink"]:
            return 0, SINKS[0]["name"] + "\n", ""
        if cmd[-1] == "sinks":
            return 0, json.dumps(SINKS), ""
        if cmd[-1] == "cards":
            return 0, json.dumps(CARDS), ""
        return 1, "", ""

    monkeypatch.setattr(SYS, "_run", fake_run)
    opts = SYS.audio_outputs()
    labels = [o["label"] for o in opts]
    assert labels[0] == "Luidsprekers" and labels[1] == "Koptelefoon"
    assert opts[0]["active"] and not opts[1]["active"]
    assert any(o["kind"] == "sink" and o["sink"].startswith("bluez") for o in opts)
    hdmi = [o for o in opts if o["kind"] == "profile"]
    assert len(hdmi) == 1 and hdmi[0]["profile"] == "output:hdmi-stereo"
    assert "Line Out" not in " ".join(labels)


def test_sound_and_bluetooth_screens_render(monkeypatch):
    monkeypatch.setattr(SYS, "audio_outputs", lambda: [
        {"kind": "port", "sink": "s", "port": "p", "label": "Luidsprekers", "sub": "x", "active": True}])
    monkeypatch.setattr(SYS, "bt_available", lambda: True)
    monkeypatch.setattr(SYS, "bt_devices", lambda: [])
    monkeypatch.setattr(SYS, "bt_scan", lambda seconds=12: None)
    app = make_app()
    app.push(ui.SoundScreen(app))
    for _ in range(5):
        app.step()
    app.push(ui.BluetoothScreen(app))
    for _ in range(5):
        app.step()


def test_logo_cache(monkeypatch, tmp_path):
    img = pygame.Surface((64, 32))
    img.fill((200, 10, 10))
    pygame.image.save(img, str(tmp_path / "logo.png"))
    data = (tmp_path / "logo.png").read_bytes()
    calls = []
    monkeypatch.setattr(L, "_download", lambda url: calls.append(url) or data)
    monkeypatch.setattr(S, "lookup_favicon", lambda st: "https://example.org/logo.png")
    saved = []
    cache = L.LogoCache(on_favicon=lambda url, fav: saved.append((url, fav)))
    cache.dir = str(tmp_path)
    st = {"name": "Test FM", "url": "http://stream.example/test"}
    got = None
    for _ in range(200):
        got = cache.get(st, 40)
        cache.poll()
        if got:
            break
        time.sleep(0.01)
    assert got is not None and max(got.get_size()) == 40
    assert saved == [(st["url"], "https://example.org/logo.png")] and calls == ["https://example.org/logo.png"]
    # tweede keer uit de schijfcache, zonder te downloaden
    again = L.LogoCache()
    again.dir = str(tmp_path)
    st2 = dict(st, favicon="https://example.org/logo.png")
    for _ in range(200):
        if again.get(st2, 40):
            break
        again.poll()
        time.sleep(0.01)
    assert len(calls) == 1
    assert L.initials("Radio 538") == "R5" and L.initials("NPO Radio 1")[:1] == "N"


def test_update_screen(monkeypatch):
    class FakeProc:
        def __init__(self, lines, code):
            self.stdout = iter(lines)
            self.code = code

        def wait(self):
            return self.code

    monkeypatch.setattr(SYS, "can_update", lambda: True)
    monkeypatch.setattr(SYS, "check_update", lambda cur: {"tag": "v99.0", "newer": True, "notes": ""})
    started = []
    monkeypatch.setattr(SYS, "start_update", lambda tag: started.append(tag) or FakeProc(
        ["STEP Downloaden…\n", "PROGRESS 50\n", "PROGRESS 100\n", "DONE\n"], 0))
    app = make_app()
    scr = ui.UpdateScreen(app)
    app.push(scr)
    for _ in range(50):
        app.step()
        if scr.phase == "list":
            break
    rows = scr.rows()
    assert "v99.0" in rows[0]["label"] and rows[1]["label"] == "Bijwerken naar v99.0"
    scr.start("v99.0")
    for _ in range(50):
        app.step()
        if scr.phase == "ready":
            break
    assert started == ["v99.0"] and scr.phase == "ready" and scr.progress == 1.0
    # mislukt
    monkeypatch.setattr(SYS, "start_update", lambda tag: FakeProc(["ERROR Te weinig ruimte\n"], 2))
    scr.start("v99.0")
    for _ in range(50):
        app.step()
        if scr.phase == "error":
            break
    assert scr.phase == "error" and scr.detail == "Te weinig ruimte"


def test_settings_has_update_and_sound():
    app = make_app()
    tap(app, app.screen.nav[2].rect.center)
    labels = [r.get("label") for r in app.screen.rows()]
    assert "Geluid" in labels and "Bijwerken" in labels


def test_patch_boot_options(tmp_path):
    rs = load_storage()
    assert rs.TAG_RE.match("v2.0") and not rs.TAG_RE.match("v2.0; rm -rf /")
    img = tmp_path / "img"
    chunk = 8 * 1024 * 1024
    data = bytearray(chunk * 2)
    line = b"linux /live/vmlinuz boot=live usbcore.autosuspend=-1 toram splash"
    data[100:100 + len(line)] = line
    at = chunk - 10  # over de grens van twee blokken
    data[at:at + len(rs.TORAM_FROM)] = rs.TORAM_FROM
    img.write_bytes(bytes(data))
    assert rs.patch_boot_options(str(img)) == 2
    out = img.read_bytes()
    assert len(out) == len(data) and b"toram" not in out
    assert b"usbcore.autosuspend=-1       splash" in out
    assert rs.patch_boot_options(str(img)) == 0


def _iso(nsect, seed):
    data = bytearray((seed * 512) * nsect)
    data[32808:32816] = b"RADIO-OS"
    data[0:512] = bytes(512)
    data[446:462] = struct.pack("<B3sB3sII", 0x80, b"\0\0\0", 0x00, b"\0\0\0", 0, nsect)  # type 0, wel grootte
    data[462:478] = struct.pack("<B3sB3sII", 0, b"\0\0\0", 0xEF, b"\0\0\0", 64, 128)
    data[510:512] = b"\x55\xaa"
    return bytes(data)


def _has(prog):  # test_app vervangt shutil.which, dus zelf zoeken
    return any(os.access(os.path.join(d, prog), os.X_OK) for d in os.environ.get("PATH", "").split(os.pathsep))


@pytest.mark.skipif(not _has("busybox"), reason="busybox ontbreekt")
def test_flash_keeps_persistence(tmp_path):
    flash = os.path.join(LIB, "radio-os-flash")
    old, new = _iso(4000, b"o"), _iso(6000, b"n")
    start = 8192
    disk = tmp_path / "disk.img"
    with open(disk, "wb") as f:
        f.write(old)
        f.truncate(16384 * 512)
        f.seek(start * 512)
        f.write(b"PERSISTENCE-DATA" * 100)
        f.seek(478)
        f.write(struct.pack("<B3sB3sII", 0, b"\0\0\0", 0x83, b"\0\0\0", start, 8192))
    (tmp_path / "new.iso").write_bytes(new)
    r = subprocess.run(["busybox", "sh", flash, str(tmp_path / "new.iso"), str(disk), str(start)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    d = disk.read_bytes()
    assert len(d) == 16384 * 512 and d[512:6000 * 512] == new[512:]
    assert d[start * 512:start * 512 + 16] == b"PERSISTENCE-DATA"
    slots = [(d[446 + 16 * i + 4], *struct.unpack("<II", d[454 + 16 * i:462 + 16 * i])) for i in range(4)]
    assert (0x83, start, 8192) in slots and (0xEF, 64, 128) in slots
    # te groot voor de ruimte vóór de persistence-partitie: niets doen
    before = disk.read_bytes()
    r = subprocess.run(["busybox", "sh", flash, str(tmp_path / "new.iso"), str(disk), "4000"],
                       capture_output=True, text=True)
    assert r.returncode != 0 and disk.read_bytes() == before
    # nieuw image zonder vrij slot: ook niets doen
    full = bytearray(new)
    for i in (2, 3):
        full[446 + 16 * i:462 + 16 * i] = struct.pack("<B3sB3sII", 0, b"\0\0\0", 0x83, b"\0\0\0", 1, 1)
    (tmp_path / "full.iso").write_bytes(bytes(full))
    r = subprocess.run(["busybox", "sh", flash, str(tmp_path / "full.iso"), str(disk), str(start)],
                       capture_output=True, text=True)
    assert r.returncode != 0 and disk.read_bytes() == before


def test_wifi_wrong_password_asks_again(monkeypatch):
    calls = []

    def fake_run(cmd, timeout=40):
        calls.append(cmd)
        if cmd[:4] == ["nmcli", "--wait", "30", "device"]:
            if cmd[-1] == "goed":
                return 0, "", ""
            return 4, "", "Error: Connection activation failed: (7) Secrets were required, but not provided.\n"
        if cmd[:3] == ["nmcli", "-t", "-f"]:
            return 0, "", ""  # geen bewaarde netwerken
        return 0, "", ""

    monkeypatch.setattr(SYS, "_run", fake_run)
    ok, msg, need = SYS.wifi_connect("Thuis", "fout")
    assert (ok, msg, need) == (False, "Verkeerd wachtwoord", True)
    assert calls[-1] == ["nmcli", "connection", "delete", "id", "Thuis"]  # fout wachtwoord niet bewaard
    assert SYS.wifi_connect("Thuis", "goed") == (True, "Verbonden met Thuis", False)

    # in de app: na een fout wachtwoord komt het invulscherm terug, met de vorige poging ingevuld
    app = make_app()
    scr = ui.WifiScreen(app)
    app.push(scr)
    scr.connect("Thuis", "fout")
    for _ in range(100):
        app.step()
        if isinstance(app.screen, ui.TextInputScreen):
            break
        time.sleep(0.01)
    inp = app.screen
    assert isinstance(inp, ui.TextInputScreen) and inp.value == "fout" and "Verkeerd" in inp.note
    app.step()
    inp.value = "goed"
    inp.submit()
    for _ in range(100):
        app.step()
        if not app.busy:
            break
        time.sleep(0.01)
    assert isinstance(app.screen, ui.WifiScreen)

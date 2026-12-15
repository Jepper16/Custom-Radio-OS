"""Systeemfuncties: wifi (NetworkManager), aan/uit, installatie op interne schijf."""

import json
import logging
import os
import re
import shutil
import socket
import subprocess
import time

log = logging.getLogger("radio.system")

INSTALL_HELPER = "/usr/lib/radio-os/install-to-disk"
UPDATE_HELPER = "/usr/lib/radio-os/update-system"
RELEASES_API = "https://api.github.com/repos/Jepper16/Custom-Radio-OS/releases/latest"


def _run(cmd, timeout=40):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} niet gevonden"
    except subprocess.TimeoutExpired:
        return 124, "", "time-out"


def split_terse(line):
    """Splits een regel van 'nmcli -t' (':' als scheiding, '\\:' als escape)."""
    fields, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


# ------------------------------------------------------------------- netwerk
def network_status():
    """Geeft (soort, naam) terug, bijv. ('wifi', 'Thuis') of (None, None)."""
    code, out, _ = _run(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device"], timeout=5)
    if code != 0:
        return (None, None)
    best = (None, None)
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 3 and f[1] == "connected":
            if f[0] == "ethernet":
                return ("ethernet", f[2])
            if f[0] == "wifi":
                best = ("wifi", f[2])
    return best


def ip_address():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # er wordt niets verstuurd
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def wifi_scan():
    code, out, err = _run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY",
                           "device", "wifi", "list", "--rescan", "yes"])
    if code != 0:
        raise RuntimeError(err.strip() or "Wifi zoeken mislukt")
    nets = {}
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) < 4 or not f[1]:
            continue
        ssid = f[1]
        try:
            signal = int(f[2])
        except ValueError:
            signal = 0
        net = {"ssid": ssid, "signal": signal, "secure": f[3] not in ("", "--"),
               "active": f[0].strip() == "*"}
        old = nets.get(ssid)
        if old is None or signal > old["signal"] or net["active"]:
            net["active"] = net["active"] or (old or {}).get("active", False)
            nets[ssid] = net
    return sorted(nets.values(), key=lambda n: (not n["active"], -n["signal"]))


def wifi_known(ssid):
    code, out, _ = _run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"], timeout=5)
    if code != 0:
        return False
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 2 and f[0] == ssid and "wireless" in f[1]:
            return True
    return False


PASSWORD_ERRORS = ("secrets were required", "802-11-wireless-security", "psk", "password", "no secrets")


def wifi_connect(ssid, password=None):
    """Verbinden; geeft (gelukt, melding, wachtwoord_nodig) terug. Een wachtwoord dat niet werkt
    wordt niet bewaard, zodat het bij de volgende poging opnieuw gevraagd wordt."""
    if password is None and wifi_known(ssid):
        cmd = ["nmcli", "--wait", "30", "connection", "up", "id", ssid]
    else:
        if password:
            wifi_forget(ssid)  # oud (fout) wachtwoord weg, anders komt er een tweede profiel bij
        cmd = ["nmcli", "--wait", "30", "device", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
    code, out, err = _run(cmd, timeout=45)
    if code == 0:
        return True, f"Verbonden met {ssid}", False
    msg = (err or out).strip().splitlines()
    text = msg[-1] if msg else "onbekende fout"
    need_password = any(e in text.lower() for e in PASSWORD_ERRORS)
    if need_password:
        text = "Verkeerd wachtwoord"
        wifi_forget(ssid)
    elif password:
        wifi_forget(ssid)  # mislukt om een andere reden: niets half bewaren
    return False, text, need_password


def wifi_forget(ssid):
    _run(["nmcli", "connection", "delete", "id", ssid], timeout=10)


# --------------------------------------------------------------- beeldscherm
def _backlight():
    base = "/sys/class/backlight"
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return None
    # voorkeur voor de 'echte' paneelregeling boven firmware/platform-varianten
    names.sort(key=lambda n: (not n.startswith(("intel", "amdgpu", "radeon", "nvidia")), n))
    return os.path.join(base, names[0]) if names else None


def get_brightness():
    bl = _backlight()
    if not bl:
        return None
    try:
        with open(os.path.join(bl, "brightness")) as f:
            return int(f.read())
    except (OSError, ValueError):
        return None


def brightness_percent():
    """Helderheid in procenten, of None zonder regelbare verlichting (bijv. een losse monitor)."""
    bl = _backlight()
    cur = get_brightness()
    if not bl or cur is None:
        return None
    try:
        with open(os.path.join(bl, "max_brightness")) as f:
            top = int(f.read())
    except (OSError, ValueError):
        return None
    return round(cur * 100 / top) if top > 0 else None


def set_brightness_percent(pct):
    bl = _backlight()
    if not bl:
        return False
    try:
        with open(os.path.join(bl, "max_brightness")) as f:
            top = int(f.read())
    except (OSError, ValueError):
        return False
    pct = max(5, min(100, int(pct)))  # nooit helemaal zwart: daar is 'Scherm uit' voor
    return set_brightness(max(1, round(top * pct / 100)))


def set_brightness(value):
    """Zet de achtergrondverlichting via systemd-logind (mag de ingelogde gebruiker zelf)."""
    bl = _backlight()
    if not bl or value is None:
        return False
    code, _, _ = _run(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                       "org.freedesktop.login1.Session", "SetBrightness", "ssu", "backlight",
                       os.path.basename(bl), str(int(value))], timeout=5)
    return code == 0


# ----------------------------------------------------------------- aan / uit
# ------------------------------------------------------------------- geluid
def _pactl_json(*args):
    code, out, _ = _run(["pactl", "-f", "json", *args], timeout=8)
    if code != 0:
        return []
    try:
        data = json.loads(out)
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def set_stream_volume(binary, pct):
    """Volume van het geluid van één programma (bijv. librespot) in PipeWire/PulseAudio zetten."""
    pct = max(0, min(100, int(pct)))
    done = False
    for si in _pactl_json("list", "sink-inputs"):
        props = si.get("properties") or {}
        if binary in (props.get("application.process.binary"), props.get("application.name")):
            _run(["pactl", "set-sink-input-volume", str(si.get("index")), f"{pct}%"], timeout=8)
            done = True
    return done


def _port_label(port, fallback):
    text = f"{port.get('name', '')} {port.get('type', '')} {port.get('description', '')}".lower()
    for key, label in (("headphone", "Koptelefoon"), ("headset", "Headset"), ("speaker", "Luidsprekers"),
                       ("hdmi", "HDMI / beeldscherm"), ("displayport", "Beeldscherm (DisplayPort)"),
                       ("line", "Lijnuitgang"), ("spdif", "Digitale uitgang")):
        if key in text:
            return label
    return port.get("description") or fallback


def _sink_label(sink):
    name = sink.get("name", "")
    desc = sink.get("description") or name
    if name.startswith("bluez_output"):
        return desc, "Bluetooth"
    if "hdmi" in name.lower() or "hdmi" in desc.lower():
        return "HDMI / beeldscherm", desc
    if "usb" in name.lower():
        return desc, "USB"
    return desc, ""


def audio_outputs():
    """Alle geluidsuitgangen: aparte apparaten, poorten (luidspreker/koptelefoon) en kaartprofielen (HDMI)."""
    _, default, _ = _run(["pactl", "get-default-sink"], timeout=5)
    default = default.strip()
    opts = []
    for sk in _pactl_json("list", "sinks"):
        name = sk.get("name", "")
        label, sub = _sink_label(sk)
        ports = [p for p in sk.get("ports") or [] if p.get("availability") != "not available"]
        if len(ports) > 1:
            for p in ports:
                opts.append({"kind": "port", "sink": name, "port": p.get("name"), "label": _port_label(p, label),
                             "sub": sk.get("description") or name,
                             "active": name == default and p.get("name") == sk.get("active_port")})
        else:
            if ports:
                label = _port_label(ports[0], label) if not name.startswith("bluez_output") else label
            opts.append({"kind": "sink", "sink": name, "label": label, "sub": sub or (sk.get("description") or ""),
                         "active": name == default})
    for card in _pactl_json("list", "cards"):
        if not card.get("name", "").startswith("alsa_card"):
            continue
        active = (card.get("active_profile") or "").split("+")[0]
        cdesc = (card.get("properties") or {}).get("device.description", "")
        profiles = card.get("profiles") or {}
        for pname, pr in profiles.items():
            if not pname.startswith("output:") or "+input" in pname or pname == active:
                continue
            if not isinstance(pr, dict) or pr.get("available") is False or not pr.get("sinks"):
                continue
            desc = pr.get("description") or pname
            label = "HDMI / beeldscherm" if "hdmi" in pname else desc
            opts.append({"kind": "profile", "card": card["name"], "profile": pname, "label": label,
                         "sub": f"{desc} · {cdesc}".strip(" ·"), "active": False})
    return opts


def _use_sink(sink):
    _run(["pactl", "set-default-sink", sink], timeout=5)
    _run(["pactl", "set-sink-mute", sink, "0"], timeout=5)
    _run(["pactl", "set-sink-volume", sink, "100%"], timeout=5)
    _, out, _ = _run(["pactl", "list", "short", "sink-inputs"], timeout=5)
    for line in out.splitlines():  # wat al speelt meteen verplaatsen
        idx = line.split("\t")[0].split()[0] if line.strip() else ""
        if idx.isdigit():
            _run(["pactl", "move-sink-input", idx, sink], timeout=5)


def _wait_for_sink(match, before=(), seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for sk in _pactl_json("list", "sinks"):
            name = sk.get("name", "")
            if name not in before and match(name):
                return name
        time.sleep(0.4)
    return None


def set_audio_output(opt):
    """Kies een uitgang uit audio_outputs(). Geeft (gelukt, melding)."""
    if opt["kind"] == "profile":
        before = {sk.get("name") for sk in _pactl_json("list", "sinks")}
        code, _, err = _run(["pactl", "set-card-profile", opt["card"], opt["profile"]], timeout=8)
        if code != 0:
            return False, f"Overschakelen mislukt: {err.strip()}"
        sink = _wait_for_sink(lambda n: True, before)
        if not sink:
            return False, "Deze uitgang is niet beschikbaar (is het scherm aangesloten?)"
    else:
        sink = opt["sink"]
        if opt["kind"] == "port":
            _run(["pactl", "set-sink-port", sink, opt["port"]], timeout=5)
    _use_sink(sink)
    return True, f"Geluid via {opt['label']}"


# ---------------------------------------------------------------- bluetooth
MAC_RE = re.compile(r"^Device ((?:[0-9A-F]{2}:){5}[0-9A-F]{2}) (.*)$")


def _bt(*args, timeout=10):
    return _run(["bluetoothctl", *args], timeout=timeout)


def bt_available():
    if not shutil.which("bluetoothctl"):
        return False
    code, out, _ = _bt("list", timeout=5)
    return code == 0 and "Controller" in out


def bt_info(mac):
    _, out, _ = _bt("info", mac, timeout=5)
    props = {}
    for line in out.splitlines():
        if ":" in line and line.startswith(("\t", " ")):
            k, v = line.strip().split(":", 1)
            props.setdefault(k.strip(), v.strip())
    props["_audio"] = "Audio Sink" in out or props.get("Icon", "").startswith("audio")
    return props


def bt_devices():
    """Bekende en gevonden audio-apparaten (luidsprekers, koptelefoons)."""
    _bt("power", "on", timeout=8)
    _, out, _ = _bt("devices", timeout=8)
    devs = []
    for line in out.splitlines():
        m = MAC_RE.match(line.strip())
        if not m:
            continue
        mac, name = m.groups()
        info = bt_info(mac)
        if not info["_audio"]:
            continue
        name = info.get("Alias") or name
        if re.fullmatch(r"(?:[0-9A-F]{2}-){5}[0-9A-F]{2}", name):
            continue  # apparaat zonder naam
        devs.append({"mac": mac, "name": name, "paired": info.get("Paired") == "yes",
                     "connected": info.get("Connected") == "yes"})
    devs.sort(key=lambda d: (not d["connected"], not d["paired"], d["name"].lower()))
    return devs


def bt_scan(seconds=12):
    _bt("power", "on", timeout=8)
    _bt("--timeout", str(seconds), "scan", "on", timeout=seconds + 5)
    return bt_devices()


def bt_connect(mac):
    """Koppelen (indien nodig), vertrouwen en verbinden; daarna het geluid erheen sturen."""
    if not MAC_RE.match(f"Device {mac} x"):
        return False, "Ongeldig apparaat"
    if bt_info(mac).get("Paired") != "yes":
        _run(["bluetoothctl", "--agent", "NoInputNoOutput", "--timeout", "25", "pair", mac], timeout=35)
        if bt_info(mac).get("Paired") != "yes":
            return False, "Koppelen mislukt – staat het apparaat in koppelmodus?"
    _bt("trust", mac, timeout=8)
    _bt("--timeout", "15", "connect", mac, timeout=25)
    if bt_info(mac).get("Connected") != "yes":
        return False, "Verbinden mislukt – staat het apparaat aan en dichtbij?"
    sink = _wait_for_sink(lambda n: n.startswith("bluez_output") and mac.replace(":", "_") in n)
    if sink:
        _use_sink(sink)
        return True, "Verbonden – het geluid komt nu uit dit apparaat"
    return True, "Verbonden"


def bt_forget(mac):
    if MAC_RE.match(f"Device {mac} x"):
        _bt("remove", mac, timeout=10)


# ------------------------------------------------------------------- accu
POWER_SUPPLY = "/sys/class/power_supply"


def _read_sys(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def battery(base=None):
    """{'percent', 'charging', 'plugged'} van de laptopaccu, of None als er geen accu is."""
    base = base or POWER_SUPPLY
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return None
    caps, statuses, ac = [], [], False
    for n in names:
        d = os.path.join(base, n)
        kind = _read_sys(os.path.join(d, "type"))
        if kind == "Battery" and _read_sys(os.path.join(d, "scope")) != "Device":  # geen muis/toetsenbord
            cap = _read_sys(os.path.join(d, "capacity"))
            if cap.isdigit():
                caps.append(int(cap))
                statuses.append(_read_sys(os.path.join(d, "status")))
        elif kind in ("Mains", "USB") and _read_sys(os.path.join(d, "online")) == "1":
            ac = True
    if not caps:
        return None
    charging = "Charging" in statuses
    plugged = ac or charging or all(st in ("Full", "Not charging") for st in statuses)
    return {"percent": round(sum(caps) / len(caps)), "charging": charging, "plugged": plugged}


INPUT_DEVICES = "/proc/bus/input/devices"
ABS_MT_POSITION_X = 0x35


def _bits(words):
    """'B: ABS=3 0' -> verzameling bitnummers (woorden van 64 bit, hoogste eerst)."""
    out = set()
    for n, word in enumerate(reversed(words.split())):
        try:
            v = int(word, 16)
        except ValueError:
            continue
        for b in range(64):
            if v >> b & 1:
                out.add(n * 64 + b)
    return out


def input_devices(path=INPUT_DEVICES):
    """Invoerapparaten die de kernel ziet: [{'name', 'kind'}]. kind is 'touchscreen', 'pen',
    'touchpad', 'muis' of 'toetsenbord'; knoppen zoals de aan/uit-knop worden overgeslagen."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return []
    found = []
    for block in blocks:
        info = {}
        for line in block.splitlines():
            if line.startswith("N: Name="):
                info["name"] = line[8:].strip().strip('"')
            elif line.startswith("H: Handlers="):
                info["handlers"] = line[12:].split()
            elif line.startswith("B: "):
                key, _, val = line[3:].partition("=")
                info[key] = val
        if "name" not in info:
            continue
        try:
            prop = int(info.get("PROP", "0").split()[-1] or "0", 16)
            ev = int(info.get("EV", "0") or "0", 16)
        except ValueError:
            prop, ev = 0, 0
        absb = _bits(info.get("ABS", ""))
        keys = _bits(info.get("KEY", ""))
        name = info["name"]
        low = name.lower()
        handlers = info.get("handlers", [])
        kind = None
        if ev & 0x8 and absb:
            if prop & 0x2 or (ABS_MT_POSITION_X in absb and not prop & 0x1 and "touch" in low):
                kind = "pen" if any(w in low for w in ("pen", "stylus")) else "touchscreen"
            elif prop & 0x1 or "touchpad" in low:
                kind = "touchpad"
        if not kind and ev & 0x4 and any(h.startswith("mouse") for h in handlers):
            kind = "muis"
        if not kind and "kbd" in handlers and len(keys) >= 30:
            kind = "toetsenbord"
        if kind:
            event = next((h for h in handlers if h.startswith("event")), None)
            found.append({"name": name, "kind": kind, "event": event})
    return found


def poweroff():
    _run(["systemctl", "poweroff"], timeout=10)


def reboot():
    _run(["systemctl", "reboot"], timeout=10)


# --------------------------------------------------------------- installatie
def _lsblk():
    code, out, _ = _run(["lsblk", "-J", "-b", "-o", "NAME,TYPE,SIZE,MODEL,TRAN,RM,RO,PKNAME"],
                        timeout=5)
    if code != 0:
        return []
    try:
        return json.loads(out).get("blockdevices", [])
    except ValueError:
        return []


def _find_boot_disk(lsblk_json, medium_source):
    """Zoek de schijf met het Radio OS-image (iso9660, label RADIO-OS).

    Werkt ook met 'toram', waarbij /run/live/medium geen schijf meer is.
    Geeft de schijfnaam terug (bijv. 'sdb') of None.
    """
    found = []

    def walk(devs, parent=None):
        for d in devs or []:
            name = d.get("name") or ""
            if (d.get("fstype") == "iso9660" and (d.get("label") or "") == "RADIO-OS"
                    and not name.startswith(("sr", "loop"))):
                disk = name if d.get("type") == "disk" else (d.get("pkname") or parent or name)
                top = parent_info.get(disk, {})
                if disk not in [f[0] for f in found]:
                    found.append((disk, top))
            walk(d.get("children"), name if d.get("type") == "disk" else parent)

    parent_info = {d.get("name"): d for d in lsblk_json}
    walk(lsblk_json)
    if not found:
        return None
    if medium_source:
        src = os.path.basename(medium_source)
        for disk, _ in found:
            if src == disk or src.startswith(disk):
                return disk
    if len(found) > 1:  # bijv. al geïnstalleerd op de interne schijf: kies de USB-stick
        for disk, info in found:
            if info.get("tran") == "usb" or str(info.get("rm")) in ("1", "True", "true"):
                return disk
    return found[0][0]


def boot_disk():
    """De schijf waarvan Radio OS gestart is (bijv. 'sdb'), of None als het geen live-systeem is."""
    if not os.path.isdir("/run/live"):
        return None
    src = ""
    if os.path.ismount("/run/live/medium"):
        code, out, _ = _run(["findmnt", "-n", "-o", "SOURCE", "/run/live/medium"], timeout=5)
        src = out.strip() if code == 0 else ""
    code, out, _ = _run(["lsblk", "-J", "-o", "NAME,PKNAME,TYPE,FSTYPE,LABEL,TRAN,RM"], timeout=5)
    if code != 0:
        return None
    try:
        devs = json.loads(out).get("blockdevices", [])
    except ValueError:
        return None
    return _find_boot_disk(devs, src if src.startswith("/dev/") else "")


def install_targets():
    """Interne schijven waarop geïnstalleerd kan worden (niet de opstartschijf)."""
    boot = boot_disk()
    if boot is None:
        return []
    targets = []
    for dev in _lsblk():
        name = dev.get("name", "")
        if dev.get("type") != "disk" or name == boot:
            continue
        if name.startswith(("loop", "zram", "sr", "ram")) or str(dev.get("ro")) in ("1", "True", "true"):
            continue
        if dev.get("tran") == "usb" or str(dev.get("rm")) in ("1", "True", "true"):
            continue  # nooit andere USB-sticks of losse schijven wissen
        size = int(dev.get("size") or 0)
        if size < 2 * 1024 ** 3:
            continue
        targets.append({
            "dev": "/dev/" + name,
            "size": size,
            "model": (dev.get("model") or "").strip() or name,
            "tran": dev.get("tran") or "",
        })
    return targets


def booted_from_usb():
    """True als Radio OS van een USB-stick (of andere verwisselbare schijf) draait."""
    name = boot_disk()
    if not name:
        return False
    for d in _lsblk():
        if d.get("name") == name:
            return d.get("tran") == "usb" or str(d.get("rm")) in ("1", "True", "true")
    return False


def can_install():
    """Installeren kan alleen vanaf de USB-stick."""
    return (os.path.exists(INSTALL_HELPER) and shutil.which("pkexec") is not None
            and booted_from_usb())


def boot_disk_present(name):
    return bool(name) and os.path.exists(f"/sys/block/{name}")


def _pkexec(*cmd):
    # pkexec weigert (code 127) als $SHELL niet in /etc/shells staat; de 'shell' van de
    # radio-gebruiker is het radioprogramma, dus geef een gewone shell mee.
    env = dict(os.environ, SHELL="/bin/sh")
    return subprocess.Popen(["pkexec", *cmd], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)


def start_install(dev):
    """Start de installatie; geeft het Popen-object terug (stdout = voortgangsregels)."""
    return _pkexec(INSTALL_HELPER, dev)


# ---------------------------------------------------------------- bijwerken
def can_update():
    """Bijwerken kan op een geïnstalleerde radio (niet vanaf de USB-stick)."""
    return (os.path.exists(UPDATE_HELPER) and shutil.which("pkexec") is not None
            and boot_disk() is not None and not booted_from_usb())


def check_update(current):
    """Nieuwste release op GitHub: {'tag', 'newer', 'notes'}."""
    import urllib.request
    from .version import parse
    req = urllib.request.Request(RELEASES_API, headers={"User-Agent": "RadioOS",
                                                        "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        rel = json.loads(resp.read().decode("utf-8"))
    tag = rel.get("tag_name", "")
    return {"tag": tag, "newer": parse(tag) > parse(current), "notes": (rel.get("body") or "").strip()}


def start_update(tag):
    return _pkexec(UPDATE_HELPER, tag)


def human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000.0

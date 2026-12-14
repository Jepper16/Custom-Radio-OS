"""Systeemfuncties: wifi (NetworkManager), aan/uit, installatie op interne schijf."""

import json
import logging
import os
import shutil
import socket
import subprocess

log = logging.getLogger("radio.system")

INSTALL_HELPER = "/usr/lib/radio-os/install-to-disk"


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


def wifi_connect(ssid, password=None):
    if password is None and wifi_known(ssid):
        cmd = ["nmcli", "--wait", "30", "connection", "up", "id", ssid]
    else:
        cmd = ["nmcli", "--wait", "30", "device", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
    code, out, err = _run(cmd, timeout=45)
    if code == 0:
        return True, f"Verbonden met {ssid}"
    msg = (err or out).strip().splitlines()
    text = msg[-1] if msg else "onbekende fout"
    if "Secrets were required" in text or "802-11-wireless-security" in text:
        text = "Verkeerd wachtwoord"
    return False, text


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


def start_install(dev):
    """Start de installatie; geeft het Popen-object terug (stdout = voortgangsregels)."""
    # pkexec weigert (code 127) als $SHELL niet in /etc/shells staat; de 'shell' van de
    # radio-gebruiker is het radioprogramma, dus geef een gewone shell mee.
    env = dict(os.environ, SHELL="/bin/sh")
    return subprocess.Popen(["pkexec", INSTALL_HELPER, dev], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)


def human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000.0

# Radio OS

Een eigen besturingssysteem dat van een Windows-pc, laptop of tablet een
**internetradio** maakt, en verder niets. Het apparaat start meteen op in de radio-app.
Er is geen bureaublad, geen browser, geen opdrachtregel en geen manier om iets anders te starten.

Radio OS draait op een sterk uitgeklede Linux (Debian 13) en vervangt Windows op het
apparaat. De USB-stick is een **installatiestick**: je start ervan op, tikt één keer op
Installeren en daarna draait de radio vanaf de interne schijf, zonder stick.

![Hoofdscherm](docs/main.png)

| Zoeken | Instellingen | Wifi |
|---|---|---|
| ![Zoeken](docs/search-results.png) | ![Instellingen](docs/settings.png) | ![Wifi](docs/wifi.png) |

## Wat kan de radio?

- **Luisteren**: tik op een zender. Je hebt vorige/volgende, afspelen/stoppen en het volume.
  De titel van het nummer dat speelt verschijnt als de zender die meestuurt.
- **Zenders zoeken** op naam, of kies uit *Populair in Nederland/België*. Met **+** bewaar je een zender.
- **Zenders beheren**: volgorde veranderen, verwijderen of de standaardlijst terugzetten.
- **Slaaptimer** van 15, 30, 60 of 90 minuten.
- **Scherm uit** voor 's nachts: de radio speelt door. Tik op het scherm om het weer aan te zetten.
- **Automatisch afspelen**: na het aanzetten gaat de laatst gekozen zender meteen spelen.
- **Herverbinden**: valt de stream of de wifi weg, dan probeert de radio het zelf opnieuw.
- **Wifi instellen** met een schermtoetsenbord. Een netwerkkabel werkt zonder instellen.
- **Scherm draaien** in stappen van 90°. Handig voor tablets met een staand scherm.
- **Bediening** met aanraakscherm, muis of toetsenbord:
  - ← → kiest een andere zender, ↑ ↓ regelt het volume, spatie speelt of stopt.
  - Mediatoetsen en volumeknoppen werken ook.
- **Aan/uit-knop** zet het apparaat netjes uit. Doe je het deksel van een laptop dicht, dan speelt de radio gewoon door.

## Wat is er dichtgetimmerd?

- Het apparaat logt automatisch in als gebruiker `radio`. Die gebruiker heeft als "shell" alleen het
  radioprogramma ([`session`](live/includes.chroot/usr/lib/radio-os/session)). Stopt de app, dan start hij meteen opnieuw.
- De app draait in [cage](https://github.com/cage-kiosk/cage), een kiosk-compositor die precies één
  programma volledig scherm laat zien. Met Ctrl+Alt+F1–F12 wissel je niet naar een andere console.
- Ctrl+Alt+Del, SysRq, de debug-shell en de slaapstand staan uit.
- Het root-account is vergrendeld en `sudo` is niet geïnstalleerd. Ook een nood-shell zit er dus niet in.
- Het opstartmenu is verborgen: het apparaat start direct door naar de radio.
- Via polkit mag de radio-gebruiker alleen drie dingen: wifi beheren, uitzetten/herstarten en installeren.
  Installeren kan alleen vanaf de USB-stick.
- Logs staan alleen in het geheugen. Op schijf blijven alleen je zenders, instellingen en
  wifi-netwerken bewaard. De rest van het systeem is bij elke start weer schoon.

## Aan de slag

### 1. De ISO ophalen

Bij elke push bouwt GitHub Actions automatisch `radio-os-amd64.iso`
([workflow](.github/workflows/build.yml)):

- **Actions** → laatste run → artefact **radio-os-iso**, of
- download hem bij **Releases**. Een nieuwe release maak je door het versienummer in
  [`VERSION`](VERSION) te verhogen en naar `main` te pushen. De workflow bouwt dan de ISO,
  test hem en publiceert de release.

Zelf bouwen kan ook, zie [Zelf bouwen](#zelf-bouwen).

### 2. Een USB-stick maken (minimaal 2 GB)

- **Windows / Mac**: gebruik [balenaEtcher](https://etcher.balena.io/) en kies de ISO en de stick.
  Met **Rufus** kies je **DD-modus** als Rufus daarom vraagt.
- **Linux**:

  ```bash
  sudo tools/make-usb.sh radio-os-amd64.iso /dev/sdX
  ```

### 3. Opstarten vanaf de stick

1. Zet het Windows-apparaat uit en steek de stick erin.
2. Zet het aan en druk meteen op de toets voor het opstartmenu. Die verschilt per merk:
   - **F12**: Dell, Lenovo, Acer
   - **F9**: HP
   - **Esc**: Asus
   - **F11**: MSI
   - **Volume-omlaag + aan/uit**: veel tablets
3. Kies de USB-stick.

Lukt het niet? Kies dan in Windows **Instellingen → Systeem → Herstel → Geavanceerd opstarten → Een apparaat gebruiken**.

Secure Boot hoeft normaal niet uit, want Radio OS gebruikt de ondertekende Debian-bootloader.
Start het toch niet op, zet Secure Boot dan uit in het BIOS/UEFI.

### 4. Installeren

Start je vanaf de stick op een computer met een interne schijf, dan verschijnt meteen
**Radio OS installeren**:

1. Tik op **Installeren op …** (de interne schijf) en bevestig met **Wissen en installeren**.
2. Wacht tot **Installatie voltooid** verschijnt (een paar minuten).
3. Haal de USB-stick eruit. De computer herstart dan vanzelf, nu als radio vanaf de interne schijf.
   Start hij toch weer van de stick? Kies dan in het opstartmenu (F12 bij Dell) de interne schijf.

> ⚠️ **Alles op die schijf wordt gewist, ook Windows en BitLocker.** Maak eerst een back-up van wat je wilt houden.

Wil je eerst alleen proberen? Tik dan op **Niet installeren**. De radio draait dan vanaf de stick
en er verandert niets aan de interne schijf.

### 5. Eerste start na installatie

- Kies **Instellingen → Wifi**, tik op je netwerk en typ het wachtwoord.
- Wifi-netwerken en zenders worden opgeslagen in een aparte opslagpartitie op de schijf.
- Start je de stick op een apparaat zonder interne schijf, dan maakt Radio OS die opslag op de
  stick zelf en herstart het één keer vanzelf.

## Zelf bouwen

Je hebt Linux met Docker nodig. Op Windows kan dat met WSL2 en Docker Desktop.

```bash
tools/build-in-docker.sh
```

Het resultaat komt in `out/radio-os-amd64.iso`. Gebruik je zelf Debian, dan kan het ook zonder Docker:

```bash
sudo apt install live-build debootstrap xorriso squashfs-tools isolinux syslinux-common grub-efi-amd64-bin grub-pc-bin mtools dosfstools cpio
```

```bash
sudo ./build.sh
```

Uitproberen in een virtuele machine:

```bash
tools/run-in-qemu.sh out/radio-os-amd64.iso
```

```bash
FIRMWARE=uefi tools/run-in-qemu.sh out/radio-os-amd64.iso
```

De app zelf in een venster op je eigen computer draaien. Daarvoor heb je `pip install pygame` en `mpv` nodig:

```bash
python3 app/radio.py --windowed --size 1024x600
```

Tests draaien:

```bash
python3 -m pytest tests
```

## Aanpassen

- **Standaardzenders**: [`app/radio_os/default_stations.json`](app/radio_os/default_stations.json).
  Elke zender heeft een naam, een stream-URL en een korte omschrijving.
- **Pakketten** in de image: [`live/package-lists/radio.list.chroot`](live/package-lists/radio.list.chroot).
- **Systeeminstellingen**, zoals het dichttimmeren: [`live/hooks/normal/0100-radio-os.hook.chroot`](live/hooks/normal/0100-radio-os.hook.chroot)
  en de bestanden onder [`live/includes.chroot/`](live/includes.chroot/).
- **Een andere audio-uitgang** (bijvoorbeeld HDMI): zet in `session` een regel als
  `export RADIO_MPV_EXTRA="--audio-device=…"`.

## Hoe het in elkaar zit

```
aan → GRUB (verborgen) → Linux + live-boot (systeem read-only, instellingen op 'persistence')
    → systemd → autologin 'radio' op tty1 → session → cage → radio-app (pygame) → mpv → luidspreker
```

| Map / bestand | Wat |
|---|---|
| `app/radio.py`, `app/radio_os/` | De radio-app: scherm (`ui.py`), speler via mpv-IPC (`player.py`), zenders en zoeken (`stations.py`), wifi, aan/uit en installatie (`system.py`) |
| `live/` | Configuratie voor [live-build](https://live-team.pages.debian.net/live-manual/): pakketlijst, hook en systeembestanden |
| `live/includes.chroot/usr/lib/radio-os/radio-storage` | Maakt de opslagpartitie bij de eerste start en kopieert het systeem bij installatie |
| `build.sh` | Bouwt de ISO met live-build |
| `tools/` | Bouwen in Docker, USB-stick schrijven, testen in QEMU |
| `tests/` | Automatische tests voor de app |

## Bekende beperkingen

- Alleen **64-bit x86**-apparaten (vrijwel alle Windows-pc's en -laptops). Windows-tablets met een
  32-bits UEFI (oudere Intel Atom "Bay Trail") of met een ARM-processor (Snapdragon) worden niet ondersteund.
- De wifi- en geluidschips moeten door Linux ondersteund worden. Alle vrij beschikbare
  firmware zit in de image, maar bij heel exotische hardware kan geluid of wifi ontbreken.
  Een netwerkkabel of USB-wifi en USB-geluid werken vrijwel altijd.
- Alleen internetradio. Voor echte FM-ontvangst is extra hardware nodig, zoals een RTL-SDR-stick.

# Radio OS

A custom operating system that turns a Windows PC, laptop or tablet into an
**internet radio with a home screen**, and nothing else. The device boots straight into the radio app.
There is no desktop, no browser, no command line and no way to start anything else.

Everything works without accounts or extra hardware. What you already have joins in by itself:
**Sonos** speakers on the same network show up as places to play the radio, and the radio shows up as a
speaker in the **Spotify** app on your phone.

Radio OS runs on a heavily stripped-down Linux (Debian 13) and replaces Windows on the
device. The USB stick is an **installer**: boot from it, tap Install once, and from then on
the radio runs from the internal disk, without the stick.

> The radio's interface is in Dutch. Button names below are given in Dutch, with the English
> meaning in parentheses.

| Radio | Home screen |
|---|---|
| ![Main screen](docs/main.png) | ![Home screen](docs/home.png) |

| Search | Settings | Wi-Fi | Sound |
|---|---|---|---|
| ![Search](docs/search-results.png) | ![Settings](docs/settings.png) | ![Wi-Fi](docs/wifi.png) | ![Sound](docs/sound.png) |

## What can it do?

### Radio

- **Listen**: tap a station. You get previous/next, play/pause and volume.
  The title of the song that is playing appears when the station sends it.
- **Pause and rewind**: pause keeps the stream coming in, so you continue where you were (for example after
  the doorbell). **↺ 30 s** goes back half a minute; **Live** jumps back to the live broadcast.
- **Save a song**: tap the heart next to the song title. **Instellingen → Bewaarde nummers** (Saved songs)
  lists them with station, date and time.
- **Station logos** in the lists and next to the playing station, fetched from
  [radio-browser.info](https://www.radio-browser.info/) and cached on the device. If radio-browser has
  no logo, the radio takes the icon from the station's own website. Stations without any logo get their initials.
- **Search stations** by name, pick from *Popular in the Netherlands/Belgium* or browse **genres** (pop, jazz,
  classical, news, 80s, …). Tap **+** to save a station.
- **Manage stations**: change the order, delete stations, restore the default list, or **add your own station**
  with the address of its stream.
- **Sound presets**: normal, more bass, speech, or night (loud passages quieter), under **Instellingen → Geluid**.
- **Sleep timer** of 15, 30, 60 or 90 minutes. In the last minute the sound fades out slowly;
  the next time you listen, the volume is back where it was.
- **Autoplay**: after power-on, the last station you picked starts playing right away.
- **Reconnect**: if the stream or the Wi-Fi drops, the radio retries on its own.
- **Screen off** for the night: the radio keeps playing. Tap the screen to turn it back on.
- **Recently played**: a list of the songs you heard, with station and time. Tap one to play that station again.
- **Brightness** of the screen, adjustable under Settings.
- **Night mode**: from 22:00, 23:00 or midnight until 07:00 the screen is dimmer and warmer, and the volume
  stays at 30% or below.
- **Play on Sonos**: Sonos speakers and groups on your network are found automatically. Tap the speaker
  button in the top bar (or **Instellingen → Geluid**) and pick a room. The Sonos fetches the stream itself;
  station, play/stop, volume and sleep timer then control that speaker. No Sonos account is needed,
  and the choice is remembered after a restart.

### Home screen

Tap **Thuis** (Home) for a large clock, the weather with a **rain radar for the next two hours**, the forecast
for three days, **news headlines**, your **first four stations as big buttons** (one tap and it plays,
tap again to stop) and a mini player. Tap a headline to read its summary. The order of the station
buttons follows your station list (**Zenders beheren**, Manage stations).
Under Settings you can choose:

- **Startscherm** (Start screen): the radio or the home screen.
- **Nieuws** (News): NOS, NU.nl, VRT NWS, BBC News or off.
- **Klokscherm bij niets doen** (Clock when idle): after 2, 5 or 15 minutes without a touch, a calm, dimmed
  clock with the weather and the current song appears (dimmer at night). Tap to go back.

### AI radio

Your own station, **Radio OS FM** (rename it as you like), at the top of your station list. A presenter with an
AI voice does what a real station does:

- an opening with a greeting, the time and the weather;
- **the news every hour** (from the news source you chose, read in full sentences) with the weather report,
  and the **top headlines at half past**;
- between songs: what you just heard and what is coming ("Dat was Bohemian Rhapsody van Queen. En nu: …"),
  the time, the temperature, the name of the station, a **rain warning** when rain is on its way;
- a **jingle** before the news and now and then between songs.

**Fully AI, the music too**: switch on **Alles AI, ook de muziek** (Everything AI, the music too) and the
music comes from the **AI composer**, which writes and plays new pieces on the radio itself: every piece gets
its own key, tempo, chords, melody and a made-up title ("Regen op het raam"), in lofi, ambient or both. The
presenter announces them ("Dat was Kamer met uitzicht, van onze AI-componist"). It is a composing program with
rules for harmony and rhythm (generative music), not a big neural music model: instrumental, without vocals,
and it needs no internet. The AI composer can also be one of the sources in a mix.

Otherwise the music comes from your stations, or from a **mix of stations and genres**: after every few songs (2, 3, 5 or
8, your choice) the presenter announces the switch ("Tijd voor iets anders. We gaan verder met jazz.") and the
music continues from the next source. For a genre the radio picks one of the most popular stations in that
genre, and not the same one every time. While the presenter talks the music pauses and then continues where it
was, so you miss nothing. **Instellingen → AI-radio** sets the name, the
voice (**Ronnie**, Dutch, or **Nathalie**, Flemish), the music station, how much the presenter talks, and the
news on the hour and headlines at half past. Tap pause to interrupt the presenter.

The voice is [Piper](https://github.com/rhasspy/piper), a neural text-to-speech that runs on the radio itself:
no internet needed for the voice, no account. The presenter's texts are put together by the radio from the news,
the weather and the song titles (not by a chatbot).

### Control from your phone

Open **Instellingen → Bediening via telefoon** (Control from your phone) on the radio and scan the QR code with
your phone's camera, or type the address shown (for example `http://192.168.1.23`) on any phone, tablet or laptop
in the house. No app and no account: it is a web page served by the radio itself, on your home network only.
The first time, the page asks for the six-digit code on the radio's screen; after that the phone stays linked.
**Alle telefoons ontkoppelen** (Unlink all phones) undoes that, and the whole feature can be switched off.

From the phone you can pick and search stations (with the phone's own keyboard), play/pause, rewind, change the
volume, set the sleep timer, choose this radio or a Sonos, change the sound preset, add your own station, reorder
or delete stations, see your saved songs and connect the radio to a Wi-Fi network.

### Spotify

The radio appears as **Radio OS** in the Spotify app on your phone, tablet or computer (Spotify Connect,
like a Sonos or a smart speaker). Pick it there and the music plays on the radio; the screen shows the song,
the artist and the album cover. The volume buttons and the sleep timer work as usual. Tap a station and the
radio takes over again. Logging in happens on your phone: the radio itself needs no account.
Spotify only allows this with **Spotify Premium**. **Instellingen → Spotify** switches it on or off and shows
the latest messages from Spotify when something goes wrong.
Playback is done by the open-source [librespot](https://github.com/librespot-org/librespot). Spotify sometimes
refuses to release songs to librespot ([librespot#1649](https://github.com/librespot-org/librespot/issues/1649)),
after which it used to skip through the whole queue in seconds. Radio OS therefore builds librespot with two
fixes that are not yet in an official release (#1844: ask for song keys calmly and wait after a refusal; #1799:
stop instead of skipping). If Spotify keeps refusing, the radio stops and says so, instead of skipping.

### Device and settings

- **Themes**: orange, blue, green or a light theme for daytime, under **Instellingen → Thema** (Settings → Theme).

- **Date and weather** in the top bar. Set your town under **Instellingen → Weer** (Settings → Weather);
  tap the weather for today and the next two days. Weather data comes from [Open-Meteo](https://open-meteo.com/)
  (free, no account). The Wi-Fi name is shown under Settings; the top bar only warns when there is no network.
- **Wi-Fi setup** with an on-screen keyboard. A network cable works without any setup.
- **Sound output**: under **Instellingen → Geluid** (Settings → Sound) pick the speakers,
  headphones, HDMI or a **Bluetooth speaker** (search, pair and connect from the same screen).
- **Battery indicator** next to the clock on laptops and tablets, with a charging symbol.
- **Updates without wiping**: **Instellingen → Bijwerken** (Settings → Update) downloads the latest
  release from GitHub and installs it on the next restart. Stations, Wi-Fi and Bluetooth devices are kept.
- **Boot screen** with the Radio OS logo and a progress bar instead of text messages.
- **Rotate the screen** in steps of 90°. Handy for tablets with a portrait screen.
- **Scrolling** with a touchpad works like on Windows (the content follows your fingers); a mouse wheel
  scrolls the usual way. **Instellingen → Scrollrichting** (Scroll direction) flips both.
- **Touchscreen**: tap and swipe with one finger. **Instellingen → Aanraakscherm en invoer**
  (Touchscreen and input) shows which touchscreen, touchpad and keyboard the system found and whether
  touches reach the radio. Handy when a touchscreen does not respond.
- **Controls** by touchscreen, mouse or keyboard:
  - ← → picks another station, ↑ ↓ changes the volume, space plays or stops.
  - Media keys and volume buttons work too.
- **Power button** shuts the device down cleanly. Closing a laptop lid leaves the radio playing.

## What is locked down?

- The device logs in automatically as user `radio`. That user's "shell" is just the
  radio program ([`session`](live/includes.chroot/usr/lib/radio-os/session)). If the app stops, it restarts immediately.
- The app runs in [cage](https://github.com/cage-kiosk/cage), a kiosk compositor that shows exactly one
  program full screen. Ctrl+Alt+F1–F12 does not switch to another console.
- Ctrl+Alt+Del, SysRq, the debug shell and suspend are disabled.
- The root account is locked and `sudo` is not installed, so there is no emergency shell either.
- The boot menu is hidden: the device boots straight into the radio.
- Through polkit, the radio user may do only four things: manage Wi-Fi, shut down/reboot, install and
  update. Installing is only possible from the USB stick; updating only on an installed radio, and only
  with a release image from this repository (the checksum and the volume name are checked).
- Logs are kept in memory only. The only things saved to disk are your stations, settings and
  Wi-Fi networks. The rest of the system is clean again on every boot.

## Getting started

### 1. Get the ISO

GitHub Actions builds `radio-os-amd64.iso` automatically on every push
([workflow](.github/workflows/build.yml)):

- **Actions** → latest run → artifact **radio-os-iso**, or
- download it from **Releases**.

### Versions

Every change to the radio gets its own version number in [`VERSION`](VERSION):

- **+1.0** for a big change (for example 2.2 → 3.0: home screen and Sonos),
- **+0.1** for a small change or a fix (for example 3.8 → 3.9).

A version that is never released (because a test failed) still keeps its number; the fix gets the next one.

**Template for a push:**

1. Raise the number in `VERSION`.
2. Commit with the title `Versie X.Y: what was done` (in Dutch), optionally followed by a few lines on what
   changed and why. Example: `Versie 3.7: Spotify, thema's, logo's van de website; wekker eruit`.
   The runs under **Actions** then read like a changelog.
3. Push to `main`.
4. The workflow runs the app tests, the screen test, builds the ISO and boots it in three virtual machines
   (BIOS, UEFI and an update of an installed radio, including a tap on a virtual touchscreen and a check that
   Spotify Connect starts). Only when everything passes is release `vX.Y` published, with the ISO. Radios then
   find it under **Instellingen → Bijwerken** (Settings → Update).

Changes to only the README or `docs/` don't start a build and don't need a new version.

What comes next: see the [roadmap](ROADMAP.md).

**Version history** (✅ released, ⏭️ not released, included in the next version):

| Version | | What changed |
|---|---|---|
| 1.0–1.2 | ✅ | Radio, stations, search, Wi-Fi, installing on the internal disk; no beeps at start-up |
| 2.0 | ✅ | Updates without wiping, boot screen, station logos, sound output and Bluetooth, battery indicator |
| 2.1 | ✅ | Wrong Wi-Fi password: ask again |
| 2.2 | ✅ | Alarm, weather and date, recently played, brightness, scroll direction |
| 3.0 | ⏭️ | Home screen (clock, weather, rain radar, news, mini player), Sonos, idle clock, start screen |
| 3.1 | ✅ | 3.0 plus a fix in the boot test |
| 3.2–3.5 | ⏭️ | Favourites on the home screen, multiple alarms, fading sleep timer, night mode, touchscreen read directly |
| 3.6 | ✅ | 3.2–3.5; touch test in the boot test works |
| 3.7 | ✅ | Spotify Connect, themes, logos from the station's website; alarm removed |
| 3.8 | ⏭️ | Spotify no longer skips through all songs, **Instellingen → Spotify** |
| 3.9 | ✅ | 3.8, with the librespot fixes made to fit together |
| 4.0 | ✅ | Control from your phone (web page with QR code and pairing code), pause and rewind, save songs, own stations, genres, sound presets |
| 5.0 | | AI radio: your own station with a presenter (AI voice), news every hour, weather, jingles |
| 5.1 | ✅ | AI radio: music from a mix of stations and genres, switching after a few songs |
| 5.2 | ⏭️ | Fully AI radio: the AI composer writes new music on the radio itself |
| 5.3 | | 5.2, with the AI radio tests made independent of the time of day |

You can also build it yourself, see [Building it yourself](#building-it-yourself).

### 2. Make a USB stick (at least 2 GB)

- **Windows / Mac**: use [balenaEtcher](https://etcher.balena.io/) and pick the ISO and the stick.
  With **Rufus**, choose **DD mode** when Rufus asks.
- **Linux**:

  ```bash
  sudo tools/make-usb.sh radio-os-amd64.iso /dev/sdX
  ```

### 3. Boot from the stick

1. Turn the Windows device off and plug in the stick.
2. Turn it on and immediately press the boot menu key. It depends on the brand:
   - **F12**: Dell, Lenovo, Acer
   - **F9**: HP
   - **Esc**: Asus
   - **F11**: MSI
   - **Volume down + power**: many tablets
3. Pick the USB stick.

Doesn't work? Then in Windows choose **Settings → System → Recovery → Advanced startup → Use a device**.

Secure Boot normally doesn't need to be turned off, because Radio OS uses the signed Debian bootloader.
If it still won't boot, turn Secure Boot off in the BIOS/UEFI.

### 4. Install

When you boot from the stick on a computer with an internal disk, the
**Radio OS installeren** (Install Radio OS) screen appears right away:

1. Tap **Installeren op …** (Install on …, the internal disk) and confirm with
   **Wissen en installeren** (Erase and install).
2. Wait until **Installatie voltooid** (Installation complete) appears. This takes a few minutes.
3. Remove the USB stick. The computer then restarts on its own, now as a radio running from the internal disk.
   Does it boot from the stick again anyway? Then pick the internal disk in the boot menu (F12 on a Dell).

> ⚠️ **Everything on that disk is erased, including Windows and BitLocker.** Back up anything you want to keep first.

Just want to try it first? Tap **Niet installeren** (Don't install). The radio then runs from the stick
and nothing on the internal disk is changed.

### 5. First boot after installing

- Choose **Instellingen → Wifi** (Settings → Wi-Fi), tap your network and type the password.
- Wi-Fi networks and stations are saved in a separate storage partition on the disk.
- If you boot the stick on a device without an internal disk, Radio OS creates that storage on the
  stick itself and restarts once on its own.
- From the internal disk, Radio OS boots without first copying the whole system into memory
  (that is only needed for slow or flaky USB sticks), so it starts faster.

### 6. Updating

Tap **Instellingen → Bijwerken** (Settings → Update). If there is a newer release, tap
**Bijwerken naar vX.Y** (Update to vX.Y). The radio downloads it (about 1 GB) and asks you to restart.
During the restart it writes the new version over the old system, shows *Radio OS wordt bijgewerkt*
(Radio OS is being updated) on the boot screen and restarts once more. Do not turn it off during that step.

> **Coming from version 1.x?** Reinstall once from a USB stick with version 2.0 or newer.
> From 2.0 on, the installer leaves room on the disk for future versions; after that you never need the stick again.

## Building it yourself

You need Linux with Docker. On Windows you can use WSL2 and Docker Desktop.

```bash
tools/build-librespot.sh
```

```bash
tools/fetch-voices.sh
```

```bash
tools/build-in-docker.sh
```

The first command builds librespot (Spotify Connect) for Debian 13, the second downloads Piper and the voices
for the AI radio; skip them and the radio simply has no Spotify or uses a robot voice. The result ends up in `out/radio-os-amd64.iso`. If you run Debian yourself, you can also build without Docker:

```bash
sudo apt install live-build debootstrap xorriso squashfs-tools isolinux syslinux-common grub-efi-amd64-bin grub-pc-bin mtools dosfstools cpio
```

```bash
sudo ./build.sh
```

Try it in a virtual machine:

```bash
tools/run-in-qemu.sh out/radio-os-amd64.iso
```

```bash
FIRMWARE=uefi tools/run-in-qemu.sh out/radio-os-amd64.iso
```

To run just the app in a window on your own computer, you need `pip install pygame` and `mpv`:

```bash
python3 app/radio.py --windowed --size 1024x600
```

Run the tests:

```bash
python3 -m pytest tests
```

## Customizing

- **Default stations**: [`app/radio_os/default_stations.json`](app/radio_os/default_stations.json).
  Each station has a name, a stream URL and a short description.
- **Packages** in the image: [`live/package-lists/radio.list.chroot`](live/package-lists/radio.list.chroot).
- **System settings**, such as the lockdown: [`live/hooks/normal/0100-radio-os.hook.chroot`](live/hooks/normal/0100-radio-os.hook.chroot)
  and the files under [`live/includes.chroot/`](live/includes.chroot/).
- **A different audio output** (for example HDMI): add a line like
  `export RADIO_MPV_EXTRA="--audio-device=…"` to `session`.

## How it fits together

```
power on → GRUB (hidden) → Linux + live-boot (system read-only, settings on 'persistence')
         → systemd → autologin 'radio' on tty1 → session → cage → radio app (pygame) → mpv → speaker
```

Disk layout after installing (disks of 12 GB or more):

```
| Radio OS image (~1 GB) | room for bigger future versions | storage 'persistence' from 4 GiB: stations, Wi-Fi, Bluetooth |
```

An update replaces only the first part. The update is staged on the storage partition and written
at the next boot, from the initramfs, before the system on the disk is in use.

| Folder / file | What |
|---|---|
| `app/radio.py`, `app/radio_os/` | The radio app: screens (`ui.py`), touchscreen read directly from the kernel (`touch.py`), player via mpv IPC (`player.py`), stations and search (`stations.py`), Wi-Fi, sound, power and installation (`system.py`), Sonos over UPnP (`sonos.py`), weather (`weather.py`), news (`news.py`), Spotify Connect (`spotify.py`), control from your phone (`remote.py` and `web/index.html`), AI radio (`airadio.py`) and its composer (`composer.py`), themes in `ui.py` |
| `live/` | Configuration for [live-build](https://live-team.pages.debian.net/live-manual/): package list, hook and system files |
| `live/includes.chroot/usr/lib/radio-os/radio-storage` | Creates the storage partition on first boot, copies the system when installing and downloads updates |
| `live/includes.chroot/usr/lib/radio-os/radio-os-flash` | Runs in the initramfs at boot: writes a downloaded update over the system and puts the storage partition back |
| `live/includes.chroot/usr/share/plymouth/themes/radio-os/` | Boot screen (images made with `tools/make-splash.py`) |
| `build.sh` | Builds the ISO with live-build |
| `tools/` | Building in Docker (also librespot for Spotify: `build-librespot.sh`), writing a USB stick, testing in QEMU (also an update test on an installed disk) |
| `tests/` | Automated tests for the app |

## Known limitations

- Only **64-bit x86** devices (nearly all Windows PCs and laptops). Windows tablets with a
  32-bit UEFI (older Intel Atom "Bay Trail") or an ARM processor (Snapdragon) are not supported.
- The Wi-Fi and sound chips must be supported by Linux. All freely available
  firmware is included in the image, but very exotic hardware may lack sound or Wi-Fi.
  A network cable, or USB Wi-Fi and USB sound, almost always work.
- Internet radio only. Real FM reception needs extra hardware, such as an RTL-SDR stick.
- The AI radio plays on the radio's own speakers (not on a Sonos). The presenter's texts are built from
  templates, so they vary but do not improvise like a chatbot would.
- Sound presets and pause/rewind work on the radio's own speakers; a Sonos plays the stream itself, and
  Spotify is controlled from the Spotify app.
- Spotify needs Spotify Premium (a Spotify rule for Connect speakers). While Spotify plays on the radio,
  it always uses the radio's own speakers, even when a Sonos is chosen for the radio.

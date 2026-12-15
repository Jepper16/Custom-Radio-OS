# Roadmap

Where Radio OS is heading. The plan is grouped into releases; each release is a theme, and the version
numbers follow the rules in the README (**+1.0** for a big step, **+0.1** for smaller ones).
Nothing here is a promise: priorities change with what works well in daily use.

## Principles

Every item on this roadmap has to fit these rules:

1. **The radio stays the core.** It starts in seconds and plays with one tap. New features never get in the way.
2. **No accounts and no extra hardware.** Things you already have (Sonos, Spotify, your phone, your calendar)
   join in by themselves. Nothing requires signing up for a new service.
3. **Works without the internet where it can.** The clock, the screen and saved settings keep working offline.
4. **Every release is tested before it ships.** App tests, a screen test and boot tests in virtual machines
   (BIOS, UEFI, updating an installed radio, touchscreen, Spotify) must pass, or there is no release.
5. **Updating never wipes anything.** Stations, Wi-Fi, Bluetooth and settings survive every update.

## Where we are: 5.0

Internet radio with a home screen (clock, weather, rain radar, news, favourites), Sonos, Spotify Connect,
themes, night mode, touchscreen, Bluetooth and updates over the air. Since 4.0 also **control from your phone**
and everything from phase 4.x below, and since 5.0 the **AI radio**.

---

## 3.x: polish and confidence (now)

Small releases that make what exists more reliable. No big new features.

| Item | Why |
|---|---|
| Spotify confirmed on real hardware | The fixes for skipping songs (librespot #1844 and #1799) are built in, but only real use shows they work. Switch to an official librespot release as soon as one includes them. |
| **Automatic updates at night** | Install new versions at about 04:00 when nothing is playing, with a note in the morning ("Bijgewerkt naar 3.x"). Can be switched off. Nobody has to think about updates again. |
| Release notes on the radio | Show what is new in a version on the **Bijwerken** (Update) screen before installing. |
| Sonos tested on real speakers | Discovery, playback and volume were tested against a simulated Sonos only. |
| Diagnostics screen | One screen with version, network, sound output, touchscreen and Spotify status, to make problems easy to report. |

## 4.0: control from your phone ✅ done in 4.0

The biggest wish that fits the principles: use the radio from the sofa without installing an app.

| Item | How |
|---|---|
| **Web page on the home network** | Scan the QR code on the radio's screen, or open the address it shows (`http://<radio's address>`), on any phone or laptop in the house. A `radio.local` name is still to come. |
| Remote control | Pick a station, play/stop, volume, sleep timer and output (radio, Sonos). |
| Easy typing | Search stations and enter Wi-Fi details with your phone's keyboard instead of the on-screen one. |
| Safety | Only reachable on the home network; a short code shown on the radio's screen links a phone the first time. |

## 4.x: more from the radio itself ✅ done in 4.0

| Item | How |
|---|---|
| **Add your own station** | Paste a stream link (easiest from the phone page). For stations radio-browser does not know. |
| **Save a song** | One tap on the song title adds it to a list of songs you liked, with station and time. Visible on the phone page too. |
| Discover by genre | Browse jazz, classical, 80s, news, … with the most popular stations per genre (radio-browser). |
| Sound presets | "More bass", "Speech" and "Night" (loud passages quieter), for the radio on its own speakers. Spotify still to come. |
| Pause and rewind | Keep the last few minutes of a stream, so you can continue after the doorbell. |

## 5.0: AI radio ✅ done in 5.0

Your own station with a presenter with an AI voice (Piper, on the radio itself): opening, news every hour with
the weather, headlines at half past, announcing songs, time, rain warnings and jingles. Music from a station
of your choice.

| Next for the AI radio | How |
|---|---|
| Smarter presenter (optional) | Let a language model write the texts, for people who want to add their own API key. Off by default, so the radio keeps working without an account. |
| More voices | Extra Dutch and Flemish voices as they become available for Piper. |
| Traffic | Traffic jams in the morning and evening, if a free source without an account is found. |
| On Sonos | Presenter and music together on a Sonos speaker. |

## 6.0: more things you already have

Other sources that join in without accounts, like Sonos and Spotify do now.

| Item | How |
|---|---|
| **AirPlay** | The radio appears as a speaker on iPhones, iPads and Macs (open-source receiver, like librespot for Spotify). |
| Music from your own network | Play music from a NAS or computer that shares it on the network (DLNA/UPnP). |
| **Podcasts** | Follow podcasts by their public feed, no account. Continue where you stopped. |
| Sonos groups | Group and ungroup Sonos rooms from the radio, volume per room. |

## 7.0: a fuller home screen

| Item | How |
|---|---|
| **Calendar** | Paste a calendar link (Google, Outlook, iCloud all offer one); today's appointments appear. Read-only, no login. |
| Bin collection | Enter the days once, get a reminder the evening before. |
| Countdown | "12 days to the holidays" on the home screen. |
| Photo frame | The idle clock shows photos from a USB stick or a shared folder. |

## Ongoing: hardware and reliability

Work that runs alongside every release.

- **More devices:** touchscreens that need extra firmware (for example Silead in cheap Windows tablets),
  more Wi-Fi and sound chips, and better portrait-screen layouts for tablets.
- **Recovery:** if an update fails to start, boot the previous version automatically.
- **Settings backup:** export and import stations and settings (for example via the phone page).
- **Faster start-up** and lower power use on laptops and tablets.

---

## Not planned

Ideas that were considered and set aside, and why.

| Idea | Why not |
|---|---|
| Alarm clock | Removed in 3.7: not needed. |
| Voice control | Needs a microphone and either a cloud service (accounts) or a lot of computing power. |
| FM radio | Needs extra hardware (such as an RTL-SDR stick). |
| Apps, a browser or a desktop | Radio OS stays a radio. Everything else is deliberately locked out. |
| Chromecast receiver | Google does not allow open-source receivers. |

## Suggesting something

Open an issue on GitHub with what you would like and why. Ideas that fit the principles above have the best
chance of making it onto the roadmap.

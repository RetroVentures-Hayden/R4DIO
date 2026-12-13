# R4DIO 📻

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-ffdd00?style=flat&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/retroventures_hayden)

📸 Instagram: [@triple_dino07](https://www.instagram.com/p/Dg5lVvnD8Ai/)

**Terminal radio scanner — companion to [R4PTOR](https://github.com/RetroVentures-Hayden/R4PTOR).**
Hacker-green on black, arrow keys, no mouse required.

R4DIO figures out where you are (or lets you tell it), scans your area for
aviation, emergency, and music channels, lets you pick one or more, and
plays them — through online streams, or through your own RTL-SDR dongle
tuned to the actual frequency.

```
  ____  _  _  ____ ___ ___
 |  _ \| || ||  _ \_ _/ _ \
 | |_) | || || | | | | | | |
 |  _ <|__  _| |_| | | |_| |
 |_| \_\  |_||____/___\___/
  terminal radio scanner · companion to R4PTOR

STEP 3 · FM CHANNELS NEAR MORGANTON, NC (74 found, 2 selected)
────────────────────────────────────────────────────────────────
▶[x]    ---.--- FM [music    ]   78.4km Blue Ridge Public Radio Classic
 [ ]    162.400 FM [emergency]           NOAA Weather Radio 1
 [x]    146.520 FM [emergency]           Ham 2m calling (146.52)
 🔒   ---.--- FM [emergency]           Local police/fire/EMS — …
────────────────────────────────────────────────────────────────
♪ NOW PLAYING [1/2] Blue Ridge Public Radio Classic
↑/↓ move · space select · enter play selected · n next · s stop · b back · q quit
```

## How it works

1. **Location** — auto-detected from your IP and shown to you. Don't like
   it? Override with a ZIP/postal code, a city name, or raw coordinates.
   You choose which one R4DIO uses.
2. **Band** — pick **AM** (aviation towers, CTAF/UNICOM, ATIS/AWOS, guard
   121.5) or **FM** (music stations, NOAA weather, marine, ham, FRS/GMRS).
3. **Scan** — R4DIO queries public datasets for channels near you and
   lists them with distance.
4. **Select** — `space` marks channels (one or many), `enter` plays them
   as a queue: one at a time, `n` skips to the next, auto-advance when a
   stream ends. (Mixing several live voices at once is unintelligible, so
   R4DIO cycles instead of mixing.)
5. **Listen** — music plays from its online stream. Frequencies with no
   stream (most aviation/emergency) play through an **RTL-SDR** if you
   have one plugged in; otherwise R4DIO tells you exactly what to install.

🔒 **Encrypted channels are shown locked and are never decrypted.**
R4DIO is receive-only. It does not transmit, does not decrypt, and does
not bypass anything. See [Legal notes](#legal-notes).

## Install & run

Requires Python 3.10+. No pip dependencies — standard library only.

```bash
git clone https://github.com/RetroVentures-Hayden/R4DIO.git
cd R4DIO
python3 -m r4dio
```

For audio playback install one player:

| OS | Player | RTL-SDR tools (optional) |
|---|---|---|
| Linux | `sudo apt install mpv` (or `ffmpeg` for ffplay) | `sudo apt install rtl-sdr ffmpeg` |
| macOS | `brew install mpv` | `brew install librtlsdr ffmpeg` |
| Windows | install [mpv](https://mpv.io/installation/) or [ffmpeg](https://ffmpeg.org/download.html) and add to PATH; run in Windows Terminal (curses needs `pip install windows-curses`) | [rtl-sdr blog drivers](https://www.rtl-sdr.com/rtl-sdr-quick-start-guide/) + Zadig WinUSB driver |

Non-interactive / scripting mode:

```bash
python3 -m r4dio --list --band AM --zip 28655
python3 -m r4dio --list --band FM --city "Morganton, NC" --radius 80
python3 -m r4dio --list --coords "35.7454,-81.6848"
python3 -m r4dio --sdr-check
```

## RTL-SDR support

Plug in an RTL-SDR dongle, install `rtl-sdr` + `ffmpeg`, and any selected
frequency channel is tuned directly:

- Aviation AM → `rtl_fm -M am` (narrowband, 12 kHz audio)
- FM broadcast (76–108 MHz) → `rtl_fm -M wbfm`
- NOAA / marine / ham / FRS-GMRS → narrowband `rtl_fm -M fm`

`python3 -m r4dio --sdr-check` reports whether the tools are found.
R4DIO never transmits — an RTL-SDR is a receiver only.

## Data sources & attribution

| Data | Source | License/terms |
|---|---|---|
| Airport frequencies | [OurAirports](https://ourairports.com/data/) (`airports.csv`, `airport-frequencies.csv`), cached locally for 7 days | Public domain |
| Music stations + streams | [Radio Browser API](https://api.radio-browser.info/) | Free community API; streams belong to their stations |
| IP location | [ip-api.com](http://ip-api.com/) | Free tier |
| ZIP lookup | [zippopotam.us](https://zippopotam.us/) | Free |
| City lookup | [Open-Meteo geocoding](https://open-meteo.com/en/docs/geocoding-api) | Free, CC BY 4.0 |
| Emergency common frequencies | Nationally published allocations (NOAA, marine VHF, ham calling, FRS/GMRS, 121.5 guard) | Public |

R4DIO does **not** invent local police/fire frequencies. Those systems
vary by county; check [RadioReference](https://www.radioreference.com/)
for yours. Many are P25 digital and/or encrypted — those show as 🔒.

## Legal notes

- **Receive-only.** R4DIO never transmits.
- **Encrypted communications cannot and must not be decrypted.** R4DIO
  lists encrypted channels with a 🔒 and refuses to play them. Attempting
  to decrypt them may be illegal where you live.
- Listening laws vary by country/state (e.g. some places restrict mobile
  scanner use or divulging intercepted communications). Know your local
  laws; you are responsible for how you use this software.
- Only public datasets and publicly offered streams are used. No
  account-gated feeds are scraped or rebroadcast.

## Tests

```bash
python3 -m unittest discover -v
```

Covers distance math, frequency/coordinate parsing, channel filtering,
SDR/stream command construction, and the encrypted-channel lockout.

## Roadmap

- [ ] Favorites / saved scan profiles
- [ ] Signal-strength meter + waterfall in the TUI (RTL-SDR)
- [ ] P25/DMR *unencrypted* decoding via external tools, where legal
- [ ] NOAA SAME alert tone detection
- [ ] Recording to file (where legal)

## License

MIT — see [LICENSE](LICENSE). Built by
[RetroVentures-Hayden](https://github.com/RetroVentures-Hayden), companion
to the R4PTOR Kali ISO.

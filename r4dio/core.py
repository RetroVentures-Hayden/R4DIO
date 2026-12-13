"""Core data model and pure logic for R4DIO (no network, no curses)."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

EARTH_RADIUS_KM = 6371.0088


@dataclass
class Location:
    lat: float
    lon: float
    label: str = ""
    source: str = ""  # "ip", "zip", "city", "coords", "manual"

    def describe(self) -> str:
        base = self.label or f"{self.lat:.4f}, {self.lon:.4f}"
        return f"{base} ({self.lat:.4f}, {self.lon:.4f})" if self.label else base


@dataclass
class Channel:
    name: str
    category: str  # "aviation", "emergency", "music"
    mode: str  # "AM" or "FM"
    freq_mhz: float | None = None
    stream_url: str | None = None
    distance_km: float | None = None
    detail: str = ""
    encrypted: bool = False
    source: str = ""

    @property
    def playable_online(self) -> bool:
        return bool(self.stream_url) and not self.encrypted

    @property
    def tunable_sdr(self) -> bool:
        return self.freq_mhz is not None and not self.encrypted

    def freq_label(self) -> str:
        if self.freq_mhz is None:
            return "  ---.---"
        return f"{self.freq_mhz:9.3f}"

    def line(self) -> str:
        lock = "🔒 " if self.encrypted else "   "
        dist = f" {self.distance_km:6.1f}km" if self.distance_km is not None else "        "
        return f"{lock}{self.freq_label()} {self.mode:<2} [{self.category:<9}]{dist} {self.name}"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


_COORD_RE = re.compile(
    r"^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$"
)


def parse_coords(text: str) -> tuple[float, float] | None:
    m = _COORD_RE.match(text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        return lat, lon
    return None


def parse_frequency_mhz(text: str) -> float | None:
    """Parse '122.700', '122.7 MHz', '162400 kHz', '146520000 Hz' -> MHz float."""
    if text is None:
        return None
    s = str(text).strip().lower().replace(",", "")
    if not s:
        return None
    mult = 1.0
    for suffix, factor in (("ghz", 1000.0), ("mhz", 1.0), ("khz", 0.001), ("hz", 1e-6)):
        if s.endswith(suffix):
            mult = factor
            s = s[: -len(suffix)].strip()
            break
    try:
        value = float(s) * mult
    except ValueError:
        return None
    if value <= 0:
        return None
    # Bare numbers >= 10000 are almost certainly Hz/kHz typed without a unit.
    if mult == 1.0 and value >= 10000:
        value = value / 1e6 if value >= 1_000_000 else value / 1000.0
    return round(value, 6)


def filter_channels(
    channels: list[Channel],
    band: str | None = None,
    category: str | None = None,
    max_distance_km: float | None = None,
) -> list[Channel]:
    out = []
    for ch in channels:
        if band and ch.mode.upper() != band.upper():
            continue
        if category and ch.category != category:
            continue
        if (
            max_distance_km is not None
            and ch.distance_km is not None
            and ch.distance_km > max_distance_km
        ):
            continue
        out.append(ch)
    return sorted(
        out,
        key=lambda c: (
            c.category,
            c.distance_km if c.distance_km is not None else 1e9,
            c.freq_mhz if c.freq_mhz is not None else 1e9,
            c.name.lower(),
        ),
    )


def dedupe_channels(channels: list[Channel]) -> list[Channel]:
    seen: set[tuple] = set()
    out = []
    for ch in channels:
        key = (ch.category, ch.mode, ch.freq_mhz, ch.name.lower(), ch.stream_url)
        if key in seen:
            continue
        seen.add(key)
        out.append(ch)
    return out


@dataclass
class PlaybackPlan:
    """How one selected channel will be played."""

    channel: Channel
    kind: str  # "stream", "sdr", "unavailable"
    commands: list[list[str]] = field(default_factory=list)  # pipeline stages
    note: str = ""


def build_stream_command(url: str, player: str) -> list[str]:
    if player == "mpv":
        return ["mpv", "--no-video", "--really-quiet", url]
    return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error", url]


def build_sdr_commands(
    freq_mhz: float, mode: str, gain: str | None = None, ppm: int | None = None
) -> list[list[str]]:
    """rtl_fm | ffplay pipeline for one frequency. Pure function; unit-tested."""
    freq = f"{freq_mhz:.6f}M"
    rtl = ["rtl_fm", "-f", freq]
    if mode.upper() == "AM":
        # Aviation AM: narrowband, 12 kHz audio.
        rtl += ["-M", "am", "-s", "12k", "-l", "0"]
        rate = "12000"
    elif 76 <= freq_mhz <= 108:  # FM broadcast band: wideband FM
        rtl += ["-M", "wbfm", "-s", "200k", "-r", "48000"]
        rate = "48000"
    else:  # Narrowband FM (NOAA, marine, FRS/GMRS, ham)
        rtl += ["-M", "fm", "-s", "12k", "-l", "0"]
        rate = "12000"
    if gain:
        rtl += ["-g", str(gain)]
    if ppm:
        rtl += ["-p", str(ppm)]
    rtl.append("-")
    player = [
        "ffplay", "-nodisp", "-autoexit", "-loglevel", "error",
        "-f", "s16le", "-ar", rate, "-ac", "1", "-i", "-",
    ]
    return [rtl, player]

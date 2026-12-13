"""Public data sources: IP location, geocoding, OurAirports, Radio Browser.

Everything here uses free, public, legal datasets. No scraping of
account-gated feeds, no fabricated local public-safety frequencies.
"""
from __future__ import annotations

import csv
import io
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .core import Channel, Location, haversine_km, parse_frequency_mhz

USER_AGENT = "R4DIO/0.1 (open-source terminal radio scanner; +https://github.com/RetroVentures-Hayden/R4DIO)"
CACHE_DIR = Path(os.environ.get("R4DIO_CACHE", Path.home() / ".cache" / "r4dio"))
CACHE_TTL_SECONDS = 7 * 24 * 3600

OURAIRPORTS_BASE = "https://davidmegginson.github.io/ourairports-data"
RADIO_BROWSER_SERVERS = [
    "https://de1.api.radio-browser.info",
    "https://de2.api.radio-browser.info",
    "https://nl1.api.radio-browser.info",
]


def _get(url: str, timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed public APIs
        return resp.read()


def _get_json(url: str, timeout: float = 15.0):
    return json.loads(_get(url, timeout).decode("utf-8", "replace"))


# ---------------------------------------------------------------- location

def detect_location_ip() -> Location | None:
    """Approximate location from public IP (ip-api.com, free tier)."""
    try:
        data = _get_json("http://ip-api.com/json/?fields=status,city,regionName,country,lat,lon")
    except Exception:
        return None
    if data.get("status") != "success":
        return None
    label = ", ".join(
        p for p in (data.get("city"), data.get("regionName"), data.get("country")) if p
    )
    return Location(float(data["lat"]), float(data["lon"]), label, source="ip")


def geocode_zip(zip_code: str, country: str = "us") -> Location | None:
    """ZIP/postal code via zippopotam.us (free, no key)."""
    code = urllib.parse.quote(zip_code.strip())
    try:
        data = _get_json(f"https://api.zippopotam.us/{country}/{code}")
    except Exception:
        return None
    places = data.get("places") or []
    if not places:
        return None
    p = places[0]
    label = f"{p.get('place name', zip_code)}, {p.get('state abbreviation', '')}".strip(", ")
    return Location(float(p["latitude"]), float(p["longitude"]), label, source="zip")


def geocode_city(query: str) -> Location | None:
    """City name via Open-Meteo geocoding (free, no key)."""
    q = urllib.parse.quote(query.strip())
    try:
        data = _get_json(
            f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language=en&format=json"
        )
    except Exception:
        return None
    results = data.get("results") or []
    if not results:
        return None
    r = results[0]
    label = ", ".join(p for p in (r.get("name"), r.get("admin1"), r.get("country")) if p)
    return Location(float(r["latitude"]), float(r["longitude"]), label, source="city")


# ---------------------------------------------------------------- aviation

def _cached_csv(name: str, url: str) -> str:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / name
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL_SECONDS:
        return path.read_text(encoding="utf-8", errors="replace")
    text = _get(url, timeout=60).decode("utf-8", "replace")
    path.write_text(text, encoding="utf-8")
    return text


# OurAirports frequency types worth showing a scanner user.
AVIATION_TYPES = {
    "TWR", "GND", "APP", "DEP", "CTAF", "UNIC", "UNICOM", "ATIS", "AWOS",
    "ASOS", "CLNC", "CLD", "RDO", "FSS", "CNTR", "CTA", "AFIS", "ARR",
    "EMERG", "A/D", "ATF", "MF", "INFO", "RCO", "ACC",
}


def aviation_channels(loc: Location, radius_km: float = 120.0) -> list[Channel]:
    """Nearby airport frequencies from OurAirports public-domain data."""
    airports_text = _cached_csv("airports.csv", f"{OURAIRPORTS_BASE}/airports.csv")
    freqs_text = _cached_csv(
        "airport-frequencies.csv", f"{OURAIRPORTS_BASE}/airport-frequencies.csv"
    )

    nearby: dict[str, tuple[str, float]] = {}  # ident -> (name, distance)
    for row in csv.DictReader(io.StringIO(airports_text)):
        try:
            lat, lon = float(row["latitude_deg"]), float(row["longitude_deg"])
        except (KeyError, TypeError, ValueError):
            continue
        dist = haversine_km(loc.lat, loc.lon, lat, lon)
        if dist <= radius_km:
            nearby[row["ident"]] = (row.get("name") or row["ident"], dist)

    channels: list[Channel] = []
    for row in csv.DictReader(io.StringIO(freqs_text)):
        ident = row.get("airport_ident", "")
        if ident not in nearby:
            continue
        ftype = (row.get("type") or "").upper()
        if ftype and ftype not in AVIATION_TYPES:
            continue
        freq = parse_frequency_mhz(row.get("frequency_mhz", ""))
        if freq is None:
            continue
        name, dist = nearby[ident]
        desc = (row.get("description") or "").strip()
        label = f"{name} ({ident}) {ftype}".strip()
        if desc and desc.lower() not in label.lower():
            label += f" — {desc}"
        channels.append(
            Channel(
                name=label,
                category="aviation",
                mode="AM",
                freq_mhz=freq,
                distance_km=round(dist, 1),
                detail="Aviation AM. Playable with an RTL-SDR; online audio depends on local stream availability.",
                source="OurAirports",
            )
        )
    return channels


# ------------------------------------------------------------------- music

def music_channels(loc: Location, radius_km: float = 120.0, limit: int = 60) -> list[Channel]:
    """Playable FM/music streams near the user via the Radio Browser API."""
    # Many stations lack geo coordinates, so widen the net if results are thin.
    stations = _radio_browser_geo(loc, radius_km, limit)
    if len(stations) < 20:
        wider = _radio_browser_geo(loc, radius_km * 3, limit)
        seen = {st.get("stationuuid") for st in stations}
        stations += [st for st in wider if st.get("stationuuid") not in seen]
    return _stations_to_channels(stations, loc)


def _radio_browser_geo(loc: Location, radius_km: float, limit: int) -> list:
    params = {
        "geo_lat": f"{loc.lat:.5f}",
        "geo_long": f"{loc.lon:.5f}",
        "geo_distance": str(int(radius_km * 1000)),
        "order": "votes",
        "reverse": "true",
        "hidebroken": "true",
        "limit": str(limit),
    }
    query = urllib.parse.urlencode(params)
    stations = None
    last_error: Exception | None = None
    for server in RADIO_BROWSER_SERVERS:
        try:
            stations = _get_json(f"{server}/json/stations/search?{query}")
            break
        except Exception as exc:  # try next mirror
            last_error = exc
    if stations is None:
        raise RuntimeError(f"Radio Browser unreachable: {last_error}")
    return stations


def _stations_to_channels(stations: list, loc: Location) -> list[Channel]:
    channels: list[Channel] = []
    for st in stations:
        url = (st.get("url_resolved") or st.get("url") or "").strip()
        name = (st.get("name") or "").strip()
        if not url or not name:
            continue
        dist = None
        try:
            if st.get("geo_lat") is not None and st.get("geo_long") is not None:
                dist = round(
                    haversine_km(loc.lat, loc.lon, float(st["geo_lat"]), float(st["geo_long"])), 1
                )
        except (TypeError, ValueError):
            dist = None
        tags = (st.get("tags") or "").split(",")[0].strip()
        channels.append(
            Channel(
                name=name,
                category="music",
                mode="FM",
                stream_url=url,
                distance_km=dist,
                detail=tags or "Internet radio stream",
                source="Radio Browser",
            )
        )
    return channels


# --------------------------------------------------------------- emergency

# Well-known, nationally published frequencies. These are NOT local police
# frequencies — R4DIO never fabricates those. Local public-safety systems
# vary by county and many are P25 digital / encrypted; see README.
COMMON_CHANNELS: list[Channel] = [
    Channel("Aviation emergency (guard)", "emergency", "AM", 121.500,
            detail="International aeronautical emergency frequency.", source="common"),
    Channel("NOAA Weather Radio 1", "emergency", "FM", 162.400, source="common"),
    Channel("NOAA Weather Radio 2", "emergency", "FM", 162.425, source="common"),
    Channel("NOAA Weather Radio 3", "emergency", "FM", 162.450, source="common"),
    Channel("NOAA Weather Radio 4", "emergency", "FM", 162.475, source="common"),
    Channel("NOAA Weather Radio 5", "emergency", "FM", 162.500, source="common"),
    Channel("NOAA Weather Radio 6", "emergency", "FM", 162.525, source="common"),
    Channel("NOAA Weather Radio 7", "emergency", "FM", 162.550, source="common"),
    Channel("Marine VHF Ch 16 (distress/hailing)", "emergency", "FM", 156.800, source="common"),
    Channel("Marine VHF Ch 9 (hailing)", "emergency", "FM", 156.450, source="common"),
    Channel("Ham 2m calling (146.52)", "emergency", "FM", 146.520, source="common"),
    Channel("Ham 70cm calling (446.00)", "emergency", "FM", 446.000, source="common"),
    Channel("FRS/GMRS Ch 1", "emergency", "FM", 462.5625, source="common"),
    Channel("FRS/GMRS Ch 20 (GMRS repeater out)", "emergency", "FM", 462.675, source="common"),
    Channel(
        "Local police/fire/EMS — check RadioReference for your county",
        "emergency", "FM", None,
        detail="Many systems are P25 digital and/or encrypted. Encrypted traffic is locked: R4DIO lists it, never decrypts it.",
        encrypted=True, source="common",
    ),
]


def common_channels(band: str) -> list[Channel]:
    return [c for c in COMMON_CHANNELS if c.mode == band.upper()]

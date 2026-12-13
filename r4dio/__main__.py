"""R4DIO entry point: TUI by default, --list for non-TTY / scripting."""
from __future__ import annotations

import argparse
import sys

from . import __version__, sources
from .core import Location, dedupe_channels, filter_channels, parse_coords
from .player import find_stream_player, sdr_tools_present


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="r4dio",
        description="R4DIO — terminal radio scanner. Finds aviation (AM), "
                    "emergency, and music (FM) channels near you and plays "
                    "the ones you select, via online streams or an RTL-SDR.",
    )
    p.add_argument("--version", action="version", version=f"R4DIO {__version__}")
    p.add_argument("--list", action="store_true",
                   help="print channels and exit (no TUI; good for scripts/pipes)")
    p.add_argument("--band", choices=["AM", "FM", "am", "fm"], default="FM",
                   help="band for --list mode (default FM)")
    p.add_argument("--zip", dest="zip_code", help="ZIP/postal code to scan around")
    p.add_argument("--city", help="city name to scan around")
    p.add_argument("--coords", help="'lat,lon' to scan around")
    p.add_argument("--radius", type=float, default=120.0,
                   help="scan radius in km (default 120)")
    p.add_argument("--sdr-check", action="store_true",
                   help="report RTL-SDR / audio player tool availability and exit")
    return p


def resolve_location(args) -> Location | None:
    if args.coords:
        coords = parse_coords(args.coords)
        return Location(coords[0], coords[1], source="coords") if coords else None
    if args.zip_code:
        return sources.geocode_zip(args.zip_code)
    if args.city:
        return sources.geocode_city(args.city)
    return sources.detect_location_ip()


def list_mode(args) -> int:
    loc = resolve_location(args)
    if loc is None:
        print("Could not determine location. Try --zip, --city, or --coords.", file=sys.stderr)
        return 2
    band = args.band.upper()
    print(f"R4DIO scan · {band} · near {loc.describe()} · radius {args.radius:.0f} km")
    channels = []
    try:
        if band == "AM":
            channels += sources.aviation_channels(loc, args.radius)
        else:
            channels += sources.music_channels(loc, args.radius)
    except Exception as exc:
        print(f"warning: {exc}", file=sys.stderr)
    channels += sources.common_channels(band)
    channels = filter_channels(dedupe_channels(channels), band=band)
    for ch in channels:
        suffix = " [stream]" if ch.playable_online else ""
        print(ch.line() + suffix)
    print(f"{len(channels)} channels · 🔒 = encrypted, locked, never decrypted")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.sdr_check:
        print(f"audio player : {find_stream_player() or 'none (install mpv or ffmpeg)'}")
        print(f"RTL-SDR tools: {'rtl_fm + ffplay found' if sdr_tools_present() else 'not found (install rtl-sdr + ffmpeg)'}")
        return 0
    if args.list or not sys.stdout.isatty():
        return list_mode(args)
    from .tui import run_tui

    run_tui(radius_km=args.radius)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

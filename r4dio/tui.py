"""Full-screen hacker TUI: green (#00ff41-ish) on black, arrow keys.

Screens: location -> band (AM/FM) -> scan results (space = multi-select,
enter = play queue) -> now-playing panel. q quits, b goes back.
"""
from __future__ import annotations

import curses

from . import sources
from .core import Channel, Location, dedupe_channels, filter_channels, parse_coords
from .player import Player, plan_playback, sdr_tools_present

BANNER = [
    r"  ____  _  _  ____ ___ ___  ",
    r" |  _ \| || ||  _ \_ _/ _ \ ",
    r" | |_) | || || | | | | | | |",
    r" |  _ <|__  _| |_| | | |_| |",
    r" |_| \_\  |_||____/___\___/ ",
    "  terminal radio scanner · companion to R4PTOR",
]


class TUI:
    def __init__(self, stdscr, radius_km: float = 120.0):
        self.scr = stdscr
        self.radius_km = radius_km
        self.player = Player()
        self.queue: list[Channel] = []
        self.queue_index = 0
        self.status = ""
        curses.curs_set(0)
        curses.start_color()
        curses.use_default_colors()
        # 256-color terminals get true #00ff41 (color 46); others fall back.
        if curses.COLORS >= 256:
            curses.init_pair(1, 46, -1)    # R4PTOR green
            curses.init_pair(2, 22, -1)    # dim green
            curses.init_pair(3, 0, 46)     # black on green (selection)
        else:
            curses.init_pair(1, curses.COLOR_GREEN, -1)
            curses.init_pair(2, curses.COLOR_GREEN, -1)
            curses.init_pair(3, curses.COLOR_BLACK, curses.COLOR_GREEN)
        self.green = curses.color_pair(1)
        self.dim = curses.color_pair(2)
        self.sel = curses.color_pair(3) | curses.A_BOLD
        self.scr.keypad(True)

    # ------------------------------------------------------------ helpers
    def draw_frame(self, title: str) -> int:
        """Clear, draw banner + title. Returns first usable row."""
        self.scr.erase()
        h, w = self.scr.getmaxyx()
        row = 0
        if h >= 16 and w >= 44:
            for line in BANNER:
                self.scr.addnstr(row, 2, line, w - 4, self.green | curses.A_BOLD)
                row += 1
            row += 1
        self.scr.addnstr(row, 2, title, w - 4, self.green | curses.A_BOLD)
        row += 1
        self.scr.addnstr(row, 2, "─" * max(0, min(w - 4, 72)), w - 4, self.dim)
        return row + 1

    def footer(self, text: str) -> None:
        h, w = self.scr.getmaxyx()
        self.scr.addnstr(h - 2, 2, text, w - 4, self.dim)
        if self.status:
            self.scr.addnstr(h - 1, 2, self.status, w - 4, self.green)

    def prompt_text(self, title: str, label: str) -> str | None:
        row = self.draw_frame(title)
        h, w = self.scr.getmaxyx()
        self.scr.addnstr(row + 1, 2, label, w - 4, self.green)
        self.footer("enter = confirm · esc = cancel")
        curses.curs_set(1)
        curses.echo()
        try:
            raw = self.scr.getstr(row + 2, 2, min(60, w - 6))
        except curses.error:
            raw = b""
        curses.noecho()
        curses.curs_set(0)
        text = raw.decode("utf-8", "replace").strip()
        return text or None

    def menu(self, title: str, items: list[str], footer: str) -> int | None:
        """Arrow-key menu. Returns index or None (q/esc)."""
        idx = 0
        while True:
            row = self.draw_frame(title)
            h, w = self.scr.getmaxyx()
            for i, item in enumerate(items):
                if row + i >= h - 3:
                    break
                marker = "▶ " if i == idx else "  "
                attr = self.sel if i == idx else self.green
                self.scr.addnstr(row + i, 2, marker + item, w - 4, attr)
            self.footer(footer)
            key = self.scr.getch()
            if key in (curses.KEY_UP, ord("k")):
                idx = (idx - 1) % len(items)
            elif key in (curses.KEY_DOWN, ord("j")):
                idx = (idx + 1) % len(items)
            elif key in (curses.KEY_ENTER, 10, 13):
                return idx
            elif key in (ord("q"), 27):
                return None

    # ------------------------------------------------------------- screens
    def choose_location(self, detected: Location | None) -> Location | None:
        while True:
            items = []
            if detected:
                items.append(f"Use auto-detected: {detected.describe()}")
            items += [
                "Enter ZIP / postal code",
                "Enter city name",
                "Enter coordinates (lat, lon)",
                "Quit",
            ]
            choice = self.menu(
                "STEP 1 · WHERE ARE YOU SCANNING FROM?",
                items,
                "↑/↓ move · enter select · q quit",
            )
            if choice is None:
                return None
            label = items[choice]
            if label.startswith("Use auto-detected"):
                return detected
            if label == "Quit":
                return None
            if "ZIP" in label:
                text = self.prompt_text("STEP 1 · ZIP CODE", "ZIP / postal code:")
                loc = sources.geocode_zip(text) if text else None
            elif "city" in label:
                text = self.prompt_text("STEP 1 · CITY", "City (e.g. Morganton, NC):")
                loc = sources.geocode_city(text) if text else None
            else:
                text = self.prompt_text("STEP 1 · COORDINATES", "Latitude, longitude:")
                coords = parse_coords(text) if text else None
                loc = Location(coords[0], coords[1], source="coords") if coords else None
            if loc:
                return loc
            self.status = "Could not resolve that location — try again."

    def choose_band(self) -> str | None:
        choice = self.menu(
            "STEP 2 · SELECT BAND",
            [
                "AM — aviation towers, CTAF, ATIS, guard 121.5",
                "FM — music stations, NOAA weather, marine, ham, FRS/GMRS",
                "Back",
            ],
            "↑/↓ move · enter select · q quit",
        )
        return {0: "AM", 1: "FM"}.get(choice) if choice is not None else None

    def scan(self, loc: Location, band: str) -> list[Channel]:
        row = self.draw_frame(f"SCANNING {band} NEAR {loc.describe().upper()} …")
        self.scr.addnstr(row + 1, 2, "Querying public datasets…", 60, self.green)
        self.scr.refresh()
        channels: list[Channel] = []
        errors = []
        if band == "AM":
            try:
                channels += sources.aviation_channels(loc, self.radius_km)
            except Exception as exc:
                errors.append(f"aviation data: {exc}")
        else:
            try:
                channels += sources.music_channels(loc, self.radius_km)
            except Exception as exc:
                errors.append(f"music data: {exc}")
        channels += sources.common_channels(band)
        channels = filter_channels(dedupe_channels(channels), band=band)
        self.status = " · ".join(errors)
        return channels

    def channel_list(self, loc: Location, band: str, channels: list[Channel]) -> bool:
        """Returns True to go back to band select, False to quit."""
        selected: set[int] = set()
        idx = 0
        offset = 0
        while True:
            h, w = self.scr.getmaxyx()
            row = self.draw_frame(
                f"STEP 3 · {band} CHANNELS NEAR {loc.describe().upper()} "
                f"({len(channels)} found, {len(selected)} selected)"
            )
            list_h = max(1, h - row - 7)
            if idx < offset:
                offset = idx
            if idx >= offset + list_h:
                offset = idx - list_h + 1
            for i in range(offset, min(len(channels), offset + list_h)):
                ch = channels[i]
                box = "[x]" if i in selected else "[ ]"
                cursor = "▶" if i == idx else " "
                attr = self.sel if i == idx else self.green
                self.scr.addnstr(row + i - offset, 2, f"{cursor}{box} {ch.line()}", w - 4, attr)
            # now-playing panel
            panel = h - 6
            self.scr.addnstr(panel, 2, "─" * max(0, min(w - 4, 72)), w - 4, self.dim)
            if self.player.playing and self.player.plan:
                ch = self.player.plan.channel
                self.scr.addnstr(
                    panel + 1, 2,
                    f"♪ NOW PLAYING [{self.queue_index + 1}/{len(self.queue)}] {ch.name}",
                    w - 4, self.green | curses.A_BOLD,
                )
                self.scr.addnstr(panel + 2, 2, self.player.plan.note, w - 4, self.dim)
            else:
                sdr = "RTL-SDR ready" if sdr_tools_present() else "no RTL-SDR tools detected"
                self.scr.addnstr(panel + 1, 2, f"♪ idle · {sdr}", w - 4, self.dim)
            self.footer("↑/↓ move · space select · enter play selected · n next · s stop · b back · q quit")
            self.scr.timeout(500)
            key = self.scr.getch()
            self.scr.timeout(-1)
            # auto-advance queue when a stream ends
            if self.queue and not self.player.playing and self.player.plan is not None:
                if self.queue_index + 1 < len(self.queue):
                    self.queue_index += 1
                    self._play_current()
                else:
                    self.player.plan = None
                    self.status = "Queue finished."
            if key == -1:
                continue
            if key in (curses.KEY_UP, ord("k")) and channels:
                idx = (idx - 1) % len(channels)
            elif key in (curses.KEY_DOWN, ord("j")) and channels:
                idx = (idx + 1) % len(channels)
            elif key == curses.KEY_PPAGE:
                idx = max(0, idx - list_h)
            elif key == curses.KEY_NPAGE:
                idx = min(len(channels) - 1, idx + list_h)
            elif key == ord(" ") and channels:
                selected.symmetric_difference_update({idx})
            elif key in (curses.KEY_ENTER, 10, 13):
                picks = [channels[i] for i in sorted(selected)] or (
                    [channels[idx]] if channels else []
                )
                if picks:
                    self.queue = picks
                    self.queue_index = 0
                    self._play_current()
            elif key == ord("n") and self.queue:
                self.queue_index = (self.queue_index + 1) % len(self.queue)
                self._play_current()
            elif key == ord("s"):
                self.player.stop()
                self.queue = []
                self.status = "Stopped."
            elif key == ord("b"):
                return True
            elif key in (ord("q"), 27):
                return False

    def _play_current(self) -> None:
        ch = self.queue[self.queue_index]
        plan = plan_playback(ch)
        self.status = self.player.play(plan)

    def run(self, detected: Location | None) -> None:
        try:
            while True:
                loc = self.choose_location(detected)
                if loc is None:
                    return
                while True:
                    band = self.choose_band()
                    if band is None:
                        break
                    channels = self.scan(loc, band)
                    if not self.channel_list(loc, band, channels):
                        return
        finally:
            self.player.stop()


def run_tui(radius_km: float = 120.0) -> None:
    detected = sources.detect_location_ip()

    def _main(stdscr):
        h, w = stdscr.getmaxyx()
        if h < 12 or w < 40:
            stdscr.addstr(0, 0, "Terminal too small for R4DIO (need >= 40x12).")
            stdscr.addstr(1, 0, "Resize, or use: python -m r4dio --list")
            stdscr.getch()
            return
        TUI(stdscr, radius_km).run(detected)

    curses.wrapper(_main)

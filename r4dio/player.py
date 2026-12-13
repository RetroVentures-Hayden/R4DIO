"""Audio playback: online streams and RTL-SDR, via external tools.

Multiple selected channels are played as a queue: one at a time, `n` for
next, auto-advance when a stream ends. Mixing several live streams into
one output is possible with ffmpeg amix but makes speech unintelligible,
so R4DIO deliberately cycles instead (documented in the README).
"""
from __future__ import annotations

import shutil
import subprocess

from .core import Channel, PlaybackPlan, build_sdr_commands, build_stream_command

STREAM_PLAYERS = ("mpv", "ffplay")


def find_stream_player() -> str | None:
    for name in STREAM_PLAYERS:
        if shutil.which(name):
            return name
    return None


def sdr_tools_present() -> bool:
    return bool(shutil.which("rtl_fm") and shutil.which("ffplay"))


def plan_playback(channel: Channel, prefer_sdr: bool = False) -> PlaybackPlan:
    if channel.encrypted:
        return PlaybackPlan(
            channel, "unavailable",
            note="🔒 Encrypted channel — locked. R4DIO never attempts decryption.",
        )
    player = find_stream_player()
    if prefer_sdr and channel.tunable_sdr and sdr_tools_present():
        return PlaybackPlan(
            channel, "sdr",
            commands=build_sdr_commands(channel.freq_mhz, channel.mode),
            note=f"RTL-SDR tuning {channel.freq_mhz:.3f} MHz {channel.mode}",
        )
    if channel.playable_online:
        if player:
            return PlaybackPlan(
                channel, "stream",
                commands=[build_stream_command(channel.stream_url, player)],
                note=f"Streaming via {player}",
            )
        return PlaybackPlan(
            channel, "unavailable",
            note="No audio player found. Install mpv or ffmpeg (ffplay): "
                 "https://mpv.io/installation/ or https://ffmpeg.org/download.html",
        )
    if channel.tunable_sdr:
        if sdr_tools_present():
            return PlaybackPlan(
                channel, "sdr",
                commands=build_sdr_commands(channel.freq_mhz, channel.mode),
                note=f"RTL-SDR tuning {channel.freq_mhz:.3f} MHz {channel.mode}",
            )
        return PlaybackPlan(
            channel, "unavailable",
            note="No online stream for this frequency and no RTL-SDR tools found. "
                 "Install rtl-sdr (rtl_fm) + ffmpeg, plug in an RTL-SDR dongle, "
                 "and R4DIO can tune it directly. See README 'RTL-SDR support'.",
        )
    return PlaybackPlan(channel, "unavailable", note="Nothing playable for this channel.")


class Player:
    """Runs one PlaybackPlan pipeline at a time; queue handled by caller."""

    def __init__(self) -> None:
        self.procs: list[subprocess.Popen] = []
        self.plan: PlaybackPlan | None = None

    @property
    def playing(self) -> bool:
        return bool(self.procs) and self.procs[-1].poll() is None

    def play(self, plan: PlaybackPlan) -> str:
        self.stop()
        self.plan = plan
        if plan.kind == "unavailable" or not plan.commands:
            return plan.note
        prev_stdout = None
        try:
            for i, cmd in enumerate(plan.commands):
                last = i == len(plan.commands) - 1
                proc = subprocess.Popen(
                    cmd,
                    stdin=prev_stdout,
                    stdout=subprocess.PIPE if not last else subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if prev_stdout is not None:
                    prev_stdout.close()
                prev_stdout = proc.stdout
                self.procs.append(proc)
        except OSError as exc:
            self.stop()
            return f"Could not start playback: {exc}"
        return plan.note

    def stop(self) -> None:
        for proc in reversed(self.procs):
            if proc.poll() is None:
                proc.terminate()
        for proc in reversed(self.procs):
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.procs = []
        self.plan = None

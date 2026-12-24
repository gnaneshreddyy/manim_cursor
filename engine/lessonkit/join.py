"""Joins finished clips into one video file without re-encoding, so nothing is lost."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av


def join(videos: list[Path], target: Path) -> Path:
    """All clips come from the same renderer, so their picture formats match and packets can be copied."""
    partial = target.with_suffix(".part.mp4")
    with av.open(str(partial), "w") as output:
        streams: dict[str, av.stream.Stream] = {}
        for video in videos:  # Declare every track first; a silent first clip must not drop later voices.
            with av.open(str(video)) as source:
                for stream in source.streams:
                    if stream.type in ("video", "audio") and stream.type not in streams:
                        streams[stream.type] = output.add_stream_from_template(stream)
        offset = Fraction(0)
        for video in videos:
            with av.open(str(video)) as source:
                chosen = [s for s in source.streams if s.type in streams]
                for packet in source.demux(chosen):
                    if packet.dts is None:
                        continue
                    shift = round(offset / packet.time_base)
                    packet.pts, packet.dts = packet.pts + shift, packet.dts + shift
                    packet.stream = streams[packet.stream.type]
                    output.mux(packet)
                offset += Fraction(source.duration, av.time_base)
    partial.replace(target)
    return target

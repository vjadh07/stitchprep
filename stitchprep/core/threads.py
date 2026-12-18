"""Thread charts, and the nearest real thread for each design color.

A chart is a GIMP palette (.gpl): "GIMP Palette" on the first line, then one
"R G B name" line per thread. Ink/Stitch's brand charts (Madeira, Isacord, and more)
use this format, so you can point the engine at one from your own Ink/Stitch install.
The engine ships one chart that is free to share: the 64 colors PES files use, with
Brother's names, from pyembroidery (MIT). See stitchprep/data/brother-pes-64.gpl.

Colors are compared with CIEDE2000, the standard difference for matching a color to a
physical sample. It is in scikit-image, which the engine already uses."""

from __future__ import annotations

import re
import stat
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import numpy as np
from skimage.color import deltaE_ciede2000, rgb2lab

from stitchprep.core.colors import RGB, to_hex
from stitchprep.core.config import ConfigError

BUNDLED_CHART = "brother-pes-64.gpl"

# Thread charts are a few kilobytes. Anything this big is the wrong file.
MAX_CHART_BYTES = 1_000_000

HEADER = "GIMP Palette"
_COLOR_LINE = re.compile(r"^\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)(?:\s+(.*))?$")


class ThreadChartError(ConfigError):
    """The thread chart file is missing or is not a GIMP palette."""


@dataclass(frozen=True)
class Thread:
    name: str
    color: RGB


@dataclass(frozen=True)
class ThreadChart:
    name: str
    threads: tuple[Thread, ...]


@dataclass(frozen=True)
class ThreadMatch:
    thread: Thread
    delta_e: float  # CIEDE2000 between the design color and the thread


def load_chart(path: Path | str | None = None) -> ThreadChart:
    """Read a .gpl thread chart. With no path, the bundled Brother PES chart."""
    if path is None:
        text = resources.files("stitchprep").joinpath("data", BUNDLED_CHART).read_text("utf-8")
        return parse_chart(text, BUNDLED_CHART)
    path = Path(path)
    return parse_chart(_read_chart(path), path.name)


def _read_chart(path: Path) -> str:
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            # A pipe or a device has no size to check and could be read forever.
            raise ThreadChartError(f"Thread chart {path} is not a file.")
        with path.open("rb") as chart:
            data = chart.read(MAX_CHART_BYTES + 1)
        if len(data) > MAX_CHART_BYTES:
            raise ThreadChartError(f"Thread chart {path} is too big to be a thread chart.")
        # utf-8-sig also reads files saved with a byte order mark, as some Windows editors do.
        return data.decode("utf-8-sig")
    except FileNotFoundError:
        raise ThreadChartError(f"Thread chart not found: {path}") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ThreadChartError(f"Could not read thread chart {path}: {error}") from None


def parse_chart(text: str, source: str) -> ThreadChart:
    lines = text.splitlines()
    if not lines or lines[0].strip() != HEADER:
        raise ThreadChartError(
            f'{source} is not a thread chart: the first line must be "{HEADER}" (a .gpl file).'
        )
    name = Path(source).stem
    threads = []
    for number, line in enumerate(lines[1:], start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("Columns:"):
            continue
        if stripped.startswith("Name:"):
            name = _clean(stripped.removeprefix("Name:")) or name
            continue
        threads.append(_thread(stripped, source, number))
    if not threads:
        raise ThreadChartError(f"{source} has no thread colors in it.")
    return ThreadChart(name=name, threads=tuple(threads))


def nearest_thread(color: RGB, chart: ThreadChart) -> ThreadMatch:
    target = rgb2lab(np.array([[color]], dtype=np.uint8))[0, 0]
    options = rgb2lab(np.array([[thread.color for thread in chart.threads]], dtype=np.uint8))[0]
    differences = deltaE_ciede2000(np.broadcast_to(target, options.shape), options)
    best = int(np.argmin(differences))
    return ThreadMatch(thread=chart.threads[best], delta_e=float(differences[best]))


def _thread(line: str, source: str, number: int) -> Thread:
    match = _COLOR_LINE.match(line)
    if not match:
        raise ThreadChartError(f'{source} line {number}: expected "R G B name", got {line!r}.')
    color = tuple(int(value) for value in match.group(1, 2, 3))
    if not all(0 <= value <= 255 for value in color):
        raise ThreadChartError(f"{source} line {number}: colors go from 0 to 255, got {line!r}.")
    name = _clean(match.group(4) or "") or to_hex(color)
    return Thread(name=name, color=color)


def _clean(text: str) -> str:
    """One space between words and no control characters, which could restyle a terminal
    when the name is printed."""
    kept = "".join(char for char in text if char.isprintable() or char.isspace())
    return " ".join(kept.split())

"""The plot cache (<workspace>/cache/plots/): PNGs drawn on demand from saved plot data (registry.render_plot), kept
so a plot looked at again isn't redrawn. Managed automatically, the usual way for a disk cache (user, 2026-12-02):

  - least recently VIEWED out first, whenever the cache is over MAX_BYTES;
  - an expiry: an image nobody has viewed for MAX_AGE_DAYS goes;
  - a deleted run's images go at once (remove_plots).

The server trims it when it starts and after each newly drawn plot. A file's modification time is its last use:
serving a cached image refreshes it, so plots in use stay. Nothing here is ever needed -- a removed image is drawn
again from the database the next time it's viewed.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable
from pathlib import Path

MAX_BYTES = 200 * 1024 * 1024  # ~2,500 plots at ~80 KB each
MAX_AGE_DAYS = 30


def _remove(path: Path) -> bool:
    try:
        path.unlink()
    except OSError:  # gone already, or open right now (Windows): the next trim gets it
        return False
    return True


def cached_plot(cache_dir: Path, plot_id: int) -> Path | None:
    """The cached image of plot `plot_id`, marked as just used; None if it isn't cached."""
    path = next(cache_dir.glob(f"{plot_id}_*.png"), None) if cache_dir.exists() else None
    if path is not None:
        try:
            os.utime(path)
        except OSError:
            pass
    return path


def prune(cache_dir: Path, max_bytes: int = MAX_BYTES, max_age_days: float = MAX_AGE_DAYS) -> int:
    """Removes images not used for max_age_days, then the least recently used until the cache fits max_bytes.
    Returns how many went."""
    entries = []
    for path in cache_dir.glob("*.png") if cache_dir.exists() else []:
        try:
            stat = path.stat()
        except OSError:
            continue
        entries.append((stat.st_mtime, stat.st_size, path))
    entries.sort()  # least recently used first
    cutoff = time.time() - max_age_days * 86400
    total = sum(size for _, size, _ in entries)
    removed = 0
    for used, size, path in entries:
        if used >= cutoff and total <= max_bytes:
            break  # everything after this is newer, and the cache fits
        if _remove(path):
            total -= size
            removed += 1
    return removed


def remove_plots(cache_dir: Path, plot_ids: Iterable[int]) -> int:
    """Removes the cached images of these plots (a deleted run's). Returns how many went."""
    ids = {str(i) for i in plot_ids}
    if not ids or not cache_dir.exists():
        return 0
    return sum(_remove(p) for p in cache_dir.glob("*.png") if p.name.split("_", 1)[0] in ids)


def cache_size(cache_dir: Path) -> tuple[int, int]:
    """(bytes, number of images) in the cache."""
    sizes = []
    for path in cache_dir.glob("*.png") if cache_dir.exists() else []:
        try:
            sizes.append(path.stat().st_size)
        except OSError:
            continue
    return sum(sizes), len(sizes)

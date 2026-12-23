"""
Agora AI - safe saves
=====================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Android can stop the app at any moment once it is in the background, even
halfway through writing a file. A state file cut off mid-write cannot be read
back, and on the next launch the companion either loses that part of what it
learned or, for its account record, cannot be opened at all.

Every save here follows the pattern Android's own AtomicFile and SQLite's
journal use: write the whole new copy beside the old one, flush it to disk,
then swap it into place in one step. A save that is interrupted leaves the
previous copy untouched, never a half-written one.
"""

import json
import os
import tempfile
from pathlib import Path


def write_json(path, data, **dump_kwargs) -> None:
    """Save ``data`` as JSON at ``path`` so a crash mid-save keeps the old copy."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, **dump_kwargs)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json_lines(path):
    """Read a JSON-lines journal, skipping a last line cut off by a crash."""
    out = []
    path = Path(path)
    if not path.exists():
        return out
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out

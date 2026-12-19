# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 yzddMr6
"""Guard RPM transactions against replacing files used by active VMs."""

import os
from pathlib import Path
import shutil

for process in Path("/proc").glob("[0-9]*"):
    try:
        executable = os.readlink(process / "exe")
        running = executable.removesuffix(" (deleted)") in (
            "/usr/lib/gunyahvm/crosvm/crosvm", "/usr/lib/gunyahvm/macos/crosvm/crosvm",
        )
        if not running:
            with (process / "cmdline").open("rb") as stream:
                running = b"/usr/lib/gunyahvm/python/gunyahvm/supervisor.py" in stream.read(4096).split(b"\0")
        if running:
            raise SystemExit("Stop virtual machines before changing the gunyahvm package.")
    except OSError:
        pass

for cache in Path("/usr/lib/gunyahvm/python").rglob("__pycache__"):
    if cache.is_dir() and not cache.is_symlink():
        shutil.rmtree(cache)

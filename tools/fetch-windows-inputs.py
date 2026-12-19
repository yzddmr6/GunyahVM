#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 yzddMr6
"""Fetch the locked public firmware sources, host tools and signed driver asset."""

import argparse
import json
from pathlib import Path
import subprocess

from prebuilt_inputs import fetch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    lock = json.loads((repo / "tools/windows.lock.json").read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    for item in [*lock["host_debs"], lock["drivers"], lock["openssh"]]:
        fetch(item, args.output)
    for item in lock["firmware_repositories"]:
        root = args.output / "firmware" / item["path"]
        root.mkdir(parents=True, exist_ok=True)
        if not (root / ".git").exists():
            subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(
            ["git", "-C", str(root), "fetch", "--depth=1", item["url"], item["commit"]],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(root), "checkout", "--detach", item["commit"]], check=True
        )


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 yzddMr6
"""Build the application and default 3D runtime packages from locked inputs."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from package_payload import REPO, SOURCE_DATE_EPOCH, assemble, copy, normalize_timestamps, sha
from gunyahvm import DEB_VERSION


def add_debian_metadata(root):
    control = root / "DEBIAN"
    control.mkdir()
    paragraphs = (REPO / "debian/control").read_text().strip().split("\n\n")
    binary = paragraphs[1]
    size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    fields = binary.replace(
        "Architecture: arm64",
        f"Version: {DEB_VERSION}\nArchitecture: arm64\n"
        "Maintainer: yzddMr6 <yzddmr6@gmail.com>\n"
        "Homepage: https://github.com/yzddmr6/GunyahVM",
    ).splitlines()
    fields.insert(2, f"Installed-Size: {(size + 1023) // 1024}")
    (control / "control").write_text("\n".join(fields) + "\n")
    for name in ["postinst", "prerm", "postrm"]:
        copy(REPO / "debian" / name, root, "DEBIAN/" + name, 0o755)
    copy(REPO / "debian/preinst", root, "DEBIAN/preinst", 0o755)
    (control / "conffiles").write_text(
        "".join(
            "/" + str(p.relative_to(root)) + "\n"
            for p in sorted((root / "etc").rglob("*"))
            if p.is_file()
        )
    )
    files = [
        p
        for p in sorted(root.rglob("*"))
        if p.is_file() and "DEBIAN" not in p.relative_to(root).parts
    ]
    (control / "md5sums").write_text(
        "".join(
            hashlib.md5(p.read_bytes()).hexdigest()
            + "  "
            + str(p.relative_to(root))
            + "\n"
            for p in files
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--input-cache", type=Path, default=REPO / "inputs/prebuilt")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--runtime-root",
        type=Path,
        help="staged runtime.json and payloads to overlay after capability validation",
    )
    parser.add_argument("--crosvm-build", type=Path)
    parser.add_argument("--windows-build", type=Path)
    args = parser.parse_args()
    if bool(args.crosvm_build) != bool(args.windows_build):
        parser.error("source builds require both --crosvm-build and --windows-build")
    os.umask(0o022)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    root = out / "stage"
    os.environ["SOURCE_DATE_EPOCH"] = str(SOURCE_DATE_EPOCH)
    assemble(
        root, args.input_cache, args.offline, args.runtime_root,
        args.crosvm_build, args.windows_build,
    )
    # One package: application, runtime, guest payloads and the macOS boot kit.
    roots = {"gunyahvm": root}
    sums = []
    manifests = {}
    for package, tree in roots.items():
        add_debian_metadata(tree)
        normalize_timestamps(tree)
        deb = out / f"{package}_{DEB_VERSION}_arm64.deb"
        subprocess.run(
            [
                "dpkg-deb",
                "--root-owner-group",
                "-Zxz",
                "-z1",
                "--threads-max=3",
                "--build",
                str(tree),
                str(deb),
            ],
            check=True,
        )
        sums.append(sha(deb) + "  " + deb.name + "\n")
        manifests[package] = {
            str(p.relative_to(tree)): sha(p)
            for p in tree.rglob("*")
            if p.is_file() and "DEBIAN" not in p.relative_to(tree).parts
        }
        print(deb)
    (out / "SHA256SUMS").write_text("".join(sums))
    (out / "manifest.json").write_text(json.dumps(manifests, indent=2) + "\n")


if __name__ == "__main__":
    main()

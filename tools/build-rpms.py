#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 yzddMr6
"""Build the GunyahVM and patched Casilda RPMs on Fedora aarch64."""

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile

from package_payload import REPO, SOURCE_DATE_EPOCH, assemble, normalize_timestamps
from gunyahvm import __version__
from prebuilt_inputs import fetch, sha

SPECS = REPO / "packaging/rpm"
CASILDA = REPO / "third_party/casilda"


def rpmbuild(topdir, spec, epoch, *, source=False, defines=()):
    subprocess.run(
        [
            "rpmbuild", "-ba" if source else "-bb", "--target", "aarch64",
            "--define", f"_topdir {topdir}", "--define", f"_tmppath {topdir}",
            *defines, str(SPECS / f"{spec}.spec"),
        ],
        env={**os.environ, "SOURCE_DATE_EPOCH": str(epoch), "LC_ALL": "C.UTF-8"},
        check=True,
    )
    return sorted(topdir.glob("RPMS/*/*.rpm")) + sorted(topdir.glob("SRPMS/*.rpm"))


def build_casilda(topdir, cache, offline):
    lock = json.loads((CASILDA / "source.json").read_text())
    sources = topdir / "SOURCES"
    sources.mkdir(parents=True)
    name = f"casilda_{lock['version']}.orig.tar.xz"
    archive = fetch({"filename": name, **lock["sources"][name]}, cache, offline)
    shutil.copyfile(archive, sources / name)
    for name, digest in lock["patches"].items():
        patch = CASILDA / name
        if sha(patch) != digest:
            raise ValueError("Casilda patch checksum mismatch: " + name)
        shutil.copyfile(patch, sources / name)
    return rpmbuild(topdir, "casilda", lock["source_date_epoch"], source=True)


def build_vnc_library(work, cache, offline):
    runtime = json.loads((REPO / "third_party/runtime/sources.json").read_text())
    vnc = runtime["libvncserver"]
    source_name = vnc["file"]
    source = cache / source_name
    if not source.is_file():
        release = json.loads((REPO / "tools/release.lock.json").read_text())
        bundle = fetch(release["source_inputs"], cache, offline)
        source = work / source_name
        with source.open("wb") as stream:
            subprocess.run(
                ["tar", "--zstd", "-xOf", str(bundle), "--wildcards", f"*/runtime-sources/{source_name}"],
                stdout=stream, check=True,
            )
    if sha(source) != runtime["source_archives"][source_name]["sha256"]:
        raise ValueError("LibVNCServer source checksum mismatch: " + source_name)

    tree = work / "libvncserver"
    tree.mkdir()
    subprocess.run(["tar", "-xzf", source, "--strip-components=1", "-C", tree], check=True)
    for item in runtime["patches"]["libvncserver"]:
        patch = REPO / item["file"]
        if sha(patch) != item["sha256"]:
            raise ValueError("LibVNCServer patch checksum mismatch: " + patch.name)
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", patch], cwd=tree, check=True)

    build = work / "libvncserver-build"
    subprocess.run(
        ["cmake", "-S", tree, "-B", build, "-G", "Ninja",
         "-DCMAKE_POLICY_VERSION_MINIMUM=3.5", *vnc["cmake_options"]],
        check=True,
    )
    subprocess.run(["cmake", "--build", build, "--target", "vncserver", "--parallel", "8"], check=True)
    return build / "libvncserver.so.1"


def build_application(topdir, cache, offline):
    sources = topdir / "SOURCES"
    sources.mkdir(parents=True)
    stage = topdir / "stage"
    assemble(stage, cache, offline)
    # Fedora's system JPEG library has a different SONAME from Ubuntu's.
    vnc_library = build_vnc_library(topdir, cache, offline)
    shutil.copyfile(vnc_library, stage / "usr/lib/gunyahvm/crosvm/libvncserver.so.1")
    normalize_timestamps(stage)
    with tarfile.open(sources / "gunyahvm-payload.tar", "w") as archive:
        archive.add(stage / "usr", arcname="usr")
    shutil.rmtree(stage)
    shutil.copyfile(SPECS / "check-vms.py", sources / "check-vms.py")
    return rpmbuild(
        topdir, "gunyahvm", SOURCE_DATE_EPOCH,
        defines=("--define", f"gunyahvm_version {__version__}"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--input-cache", type=Path, default=REPO / "inputs/prebuilt")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--casilda-only", action="store_true", help="build only the Casilda RPMs")
    args = parser.parse_args()
    if platform.machine() != "aarch64":
        parser.error("Casilda must be built in an aarch64 Fedora environment")
    if not shutil.which("rpmbuild"):
        parser.error("rpmbuild is required in the build environment")

    os.umask(0o022)
    output = args.output.resolve()
    if output.exists():
        parser.error(f"output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rpm-build-", dir=output.parent) as tmp:
        work = Path(tmp)
        packages = build_casilda(work / "casilda", args.input_cache, args.offline)
        if not args.casilda_only:
            packages += build_application(work / "gunyahvm", args.input_cache, args.offline)
        result = work / "result"
        result.mkdir()
        for package in packages:
            package.rename(result / package.name)
        (result / "SHA256SUMS").write_text(
            "".join(f"{sha(package)}  {package.name}\n" for package in sorted(result.glob("*.rpm")))
        )
        result.rename(output)
    print(output)


if __name__ == "__main__":
    main()

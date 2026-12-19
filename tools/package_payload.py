# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 yzddMr6
"""Assemble the verified application and runtime into an installation tree."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from windows_openssh import verify_openssh
from prebuilt_inputs import prepare
import translations
from runtime_inputs import prepare as prepare_runtime
from macos_public import validate as validate_public_macos

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from gunyahvm import components


SOURCE_DATE_EPOCH = 1794009600


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy(source, root, target, mode=0o644):
    destination = root / target
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(mode)


def stage(root, crosvm, crosvm_licenses, windows_assets, runtime_root=None):
    crosvm_lock = json.loads((REPO / "tools/crosvm.lock.json").read_text())
    windows_lock = json.loads((REPO / "tools/windows.lock.json").read_text())
    if sha(crosvm) != crosvm_lock["artifacts"]["crosvm"]:
        raise ValueError("Unverified crosvm binary")
    for name, expected in windows_lock["artifacts"].items():
        if sha(windows_assets / name) != expected:
            raise ValueError("Unverified Windows asset: " + name)
    verify_openssh(windows_assets, windows_lock["openssh"])
    inventory = json.loads((windows_assets / "driver-files.json").read_text())
    gpu_inventory = json.loads((windows_assets / "gpu/files.json").read_text())
    for rel, item in {**inventory, **gpu_inventory}.items():
        if (
            not (windows_assets / rel)
            .resolve()
            .is_relative_to(windows_assets.resolve())
            or sha(windows_assets / rel) != item["sha256"]
        ):
            raise ValueError("Unverified driver: " + rel)
    # Only files define the package skeleton; empty checkout directories are not inputs.
    root.mkdir(parents=True)
    for name in ("etc", "usr"):
        for source in (REPO / "packaging" / name).rglob("*"):
            if source.is_file():
                copy(source, root, str(source.relative_to(REPO / "packaging")))
    copy(crosvm, root, "usr/lib/gunyahvm/crosvm/crosvm", 0o755)
    (root / "usr/share/gunyahvm/crosvm/empty").mkdir(parents=True)
    shutil.copytree(REPO / "data/devices", root / "usr/share/gunyahvm/devices")
    for source in (REPO / "src/gunyahvm").rglob("*"):
        if (
            source.is_file()
            and "__pycache__" not in source.parts
            and source.suffix != ".c"
        ):
            copy(
                source,
                root,
                "usr/lib/gunyahvm/python/gunyahvm/"
                + str(source.relative_to(REPO / "src/gunyahvm")),
            )
    copy(REPO / "bin/gunyahvm", root, "usr/bin/gunyahvm", 0o755)
    translations.compile_all(root / "usr/share/locale")
    for source in (REPO / "libexec").iterdir():
        if not source.is_file():
            continue
        copy(source, root, "usr/libexec/gunyahvm/" + source.name, 0o755)
    shutil.copytree(windows_assets, root / "usr/share/gunyahvm/windows")
    docs = root / "usr/share/doc/gunyahvm"
    docs.mkdir(parents=True)
    shutil.copytree(crosvm_licenses, docs / "licenses")
    # Keep the same attribution files when packaging freshly rebuilt inputs.
    for family, destination in [
        ("licenses", "usr/share/doc/gunyahvm/licenses"),
        ("windows", "usr/share/gunyahvm/windows"),
    ]:
        annotations = REPO / "assets" / family
        for source in annotations.rglob("*.license"):
            copy(source, root, destination + "/" + str(source.relative_to(annotations)))
    for name in [
        "README.md",
        "README.zh-CN.md",
        "README.en.md",
        "LICENSE",
        "NOTICE",
        "CHANGELOG.md",
        "CHANGELOG.zh-CN.md",
    ]:
        copy(REPO / name, root, "usr/share/doc/gunyahvm/" + name)
    shutil.copytree(REPO / "LICENSES", docs / "LICENSES")
    shutil.copytree(REPO / "docs", docs / "guides")
    copy(REPO / "debian/copyright", root, "usr/share/doc/gunyahvm/copyright")
    for name in ["crosvm", "windows", "prebuilt"]:
        copy(
            REPO / f"tools/{name}.lock.json",
            root,
            f"usr/share/doc/gunyahvm/{name}-source-lock.json",
        )
    # Git records executable bits, not checkout umasks. Normalize installed
    # permissions so local builds and clean CI checkouts produce the same modes.
    root.chmod(0o755)
    for path in root.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)
    for path in [
        root / "usr/bin/gunyahvm",
        root / "usr/lib/gunyahvm/crosvm/crosvm",
        *(root / "usr/libexec/gunyahvm").iterdir(),
        *[p for p in [root / "usr/lib/gunyahvm/macos/kit/bin/mkapfs"] if p.exists()],
    ]:
        path.chmod(0o755)
    runtime = {
        "schema": 1,
        "architecture": "arm64",
        "components": {
            "crosvm": {
                "version": crosvm_lock["pkg_version"],
                "build_features": crosvm_lock["features"],
                "features": [
                    "gunyah",
                    "net",
                    "vhost-net",
                    "vnc",
                    "simplefb",
                    "p9",
                    "input-modes",
                ],
                "files": {"binary": "/usr/lib/gunyahvm/crosvm/crosvm"},
            },
            "uefi": {
                "version": windows_lock["firmware_version"],
                "features": ["windows-ecam"],
                "files": {"image": "/usr/share/gunyahvm/windows/firmware.fd"},
            },
            "windows_openssh": {
                "version": windows_lock["openssh"]["version"],
                "features": ["offline", "key-only"],
                "files": {
                    "archive": "/usr/share/gunyahvm/windows/OpenSSH-ARM64.zip",
                    "lock": "/usr/share/gunyahvm/windows/openssh.json",
                },
            },
            "windows_drivers": {
                "version": windows_lock["drivers"]["source_commit"],
                "features": ["test-signed"],
                "files": {
                    "inventory": "/usr/share/gunyahvm/windows/driver-files.json",
                    "certificate": "/usr/share/gunyahvm/windows/DroidVM_Test.cer",
                    "helper": "/usr/share/gunyahvm/windows/winpe-helper.exe",
                    **{
                        name: "/usr/share/gunyahvm/windows/" + name
                        for name in inventory
                    },
                },
            },
            # Guest-side GPU driver for Windows; the macOS component's VMM serves it.
            "windows_gpu": {
                "version": windows_lock["gpu_driver"]["version"]
                + "+turnip." + windows_lock["gpu_turnip"]["sha256"][:12]
                + "+d3d11." + windows_lock["gpu_d3d11"]["sha256"][:12],
                "features": ["wddm", "test-signed"],
                "files": {
                    "inventory": "/usr/share/gunyahvm/windows/gpu/files.json",
                    "certificate": "/usr/share/gunyahvm/windows/gpu/DroidVM-GPU-Test.cer",
                    **{
                        name: "/usr/share/gunyahvm/windows/" + name
                        for name in gpu_inventory
                    },
                },
            },
        },
    }
    if runtime_root:
        incoming = components.load(
            runtime_root / "usr/share/gunyahvm/runtime.json", runtime_root
        )
        if "macos" in incoming["components"]:
            validate_public_macos(runtime_root, incoming["components"]["macos"],
                                  json.loads((REPO / "tools/macos.lock.json").read_text()))
        for name, component in incoming["components"].items():
            for role, installed in component["files"].items():
                source = runtime_root / installed.lstrip("/")
                copy(
                    source,
                    root,
                    installed.lstrip("/"),
                    0o755 if role in ("binary", "render_server") else 0o644,
                )
            runtime["components"][name] = component
        kit = runtime_root / "usr/lib/gunyahvm/macos/kit"
        if kit.is_dir():
            # The boot kit is one validated tree (kit.json pins every file).
            for source in sorted(kit.rglob("*")):
                if source.is_file():
                    relative = str(source.relative_to(runtime_root))
                    copy(source, root, relative,
                         0o755 if relative.endswith("/bin/mkapfs") else 0o644)
        # Runtime builders supply their own notices alongside their payloads.
        notices = runtime_root / "usr/share/doc/gunyahvm-runtime"
        if not notices.is_dir():
            raise ValueError(
                "runtime root requires usr/share/doc/gunyahvm-runtime provenance/licenses"
            )
        shutil.copytree(notices, root / "usr/share/doc/gunyahvm-runtime")
    components.validate(runtime, root)
    (root / "usr/share/gunyahvm/runtime.json").write_text(
        json.dumps(runtime, indent=2) + "\n"
    )


def assemble(root, input_cache, offline, runtime_root=None, crosvm_build=None, windows_build=None):
    with tempfile.TemporaryDirectory(prefix=".package-", dir=root.parent) as tmp:
        tmp = Path(tmp)
        if crosvm_build:
            crosvm = crosvm_build / "crosvm"
            windows = windows_build / "assets"
            licenses = tmp / "licenses"
            for directory, label in [
                (crosvm_build / "src", "crosvm"),
                (crosvm_build / "src/third_party/minijail", "minijail"),
            ]:
                copy(directory / "LICENSE", licenses, label + "/LICENSE")
            for name in ["LICENSE.GPL-2.0", "ADDITIONAL-PERMISSIONS", "CREDITS"]:
                copy(crosvm_build / "src" / name, licenses, "crosvm/" + name)
            for crate in sorted(
                (crosvm_build / "cargo-home/registry/src").glob("*/*")
            ):
                for file in crate.rglob("*"):
                    if file.is_file() and file.name.upper().startswith(
                        ("LICENSE", "LICENCE", "COPYING", "NOTICE")
                    ):
                        copy(
                            file,
                            licenses,
                            crate.name + "/" + str(file.relative_to(crate)),
                        )
        else:
            assets = prepare(input_cache, tmp / "assets", offline)
            crosvm, licenses, windows = (
                assets / "crosvm",
                assets / "licenses",
                assets / "windows",
            )
        runtime_root = runtime_root or prepare_runtime(
            input_cache, tmp / "runtime", offline
        )
        if not crosvm_build:
            crosvm = runtime_root / "usr/lib/gunyahvm/crosvm/crosvm"
        stage(root, crosvm, licenses, windows, runtime_root)


def normalize_timestamps(root):
    for path in [root, *root.rglob("*")]:
        os.utime(path, (SOURCE_DATE_EPOCH, SOURCE_DATE_EPOCH), follow_symlinks=False)

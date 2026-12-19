# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 yzddMr6

# The staged runtime is hash-locked. Keep its bytes and private install paths.
%global debug_package %{nil}
%global _build_id_links none
%global __os_install_post %{nil}
%global __provides_exclude_from ^/usr/lib/gunyahvm/.*$
%global __requires_exclude ^lib(virglrenderer|vncserver)[.]so[.]1[(].*$

Name:           gunyahvm
Version:        %{gunyahvm_version}
Release:        1%{?dist}
Summary:        Linux, Windows and macOS virtual machines on Qualcomm Gunyah
License:        GPL-2.0-only AND LicenseRef-Upstream-Component
URL:            https://github.com/yzddmr6/GunyahVM
Source0:        gunyahvm-payload.tar
Source1:        check-vms.py
ExclusiveArch:  aarch64

Requires:       casilda-gunyahvm%{?_isa} >= 1.4.0-1.gunyahvm4
Requires:       glibc >= 2.43
Requires:       gtk4 >= 4.22.2
Requires:       libadwaita >= 1.9
Requires:       libdrm >= 2.4.131
Requires:       vulkan-loader
Requires:       libglvnd-glx
Requires:       python3 >= 3.11
Requires:       python3-gobject
Requires:       python3-dbus
Requires:       python3-cryptography
Requires:       python3-hivex
Requires:       lzfse-libs
Requires:       qemu-img
Requires:       e2fsprogs
Requires:       zstd
Requires:       genisoimage
Requires:       openssh-clients
Requires:       ca-certificates
Requires:       NetworkManager
Requires:       dnsmasq
Requires:       iproute
Requires:       polkit
Requires:       systemd
Requires:       systemd-udev
Requires:       kmod
Requires:       7zip
Requires:       wimlib-utils
Requires:       ntfs-3g
Requires:       dosfstools
Requires:       mtools
Requires:       util-linux
Requires(post): /usr/bin/systemd-sysusers

%description
GunyahVM runs virtual machines on supported Snapdragon tablets using the
Gunyah hypervisor. The package contains the GTK and command-line frontends,
crosvm, the Linux guest runtime and the macOS boot kit.

%install
mkdir -p %{buildroot}
tar -xf %{SOURCE0} -C %{buildroot}
install -m 0644 %{SOURCE1} %{buildroot}%{_libexecdir}/gunyahvm/check-vms.py
%find_lang %{name}

%pre -p "/usr/bin/python3 -IB" -f %{SOURCE1}

%post
systemd-sysusers /usr/lib/sysusers.d/gunyahvm.conf || exit $?
if [ -d /run/systemd/system ] && [ "$(stat -Lc %%d:%%i /)" = "$(stat -Lc %%d:%%i /proc/1/root 2>/dev/null)" ]; then
    if udevadm control --reload-rules; then
        for device in gunyah vhost-net udmabuf; do
            udevadm trigger --subsystem-match=misc --sysname-match="$device" || :
        done
    fi
    systemd-tmpfiles --create /usr/lib/tmpfiles.d/gunyahvm-memory.conf || :
fi

%preun
if [ "$1" -eq 0 ]; then
    /usr/bin/python3 -IB %{_libexecdir}/gunyahvm/check-vms.py
fi

%files -f %{name}.lang
%{_bindir}/gunyahvm
%{_libexecdir}/gunyahvm
/usr/lib/gunyahvm
/usr/lib/udev/rules.d/73-gunyahvm.rules
/usr/lib/sysusers.d/gunyahvm.conf
/usr/lib/tmpfiles.d/gunyahvm-memory.conf
%{_datadir}/gunyahvm
%{_datadir}/applications/io.github.yzddmr6.GunyahVM.desktop
%{_datadir}/dbus-1/services/io.github.yzddmr6.GunyahVM.service
%{_datadir}/icons/hicolor/scalable/apps/io.github.yzddmr6.GunyahVM.svg
%{_datadir}/metainfo/io.github.yzddmr6.GunyahVM.metainfo.xml
%{_datadir}/polkit-1/actions/io.github.yzddmr6.gunyahvm.*.policy
%{_datadir}/polkit-1/rules.d/50-gunyahvm.rules
%dir %{_docdir}/gunyahvm
%doc %{_docdir}/gunyahvm/README*.md
%doc %{_docdir}/gunyahvm/CHANGELOG*.md
%doc %{_docdir}/gunyahvm/guides
%doc %{_docdir}/gunyahvm/*-source-lock.json
%doc %{_docdir}/gunyahvm-runtime
%license %{_docdir}/gunyahvm/LICENSE
%license %{_docdir}/gunyahvm/LICENSES
%license %{_docdir}/gunyahvm/licenses
%license %{_docdir}/gunyahvm/NOTICE
%license %{_docdir}/gunyahvm/copyright

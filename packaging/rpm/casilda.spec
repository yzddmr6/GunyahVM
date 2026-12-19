# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 yzddMr6

%global _default_patch_fuzz 0

Name:           casilda
Version:        1.4.0
Release:        1.gunyahvm4%{?dist}
Summary:        GTK Wayland compositor widget with the GunyahVM patch series
License:        LGPL-2.1-only
URL:            https://gitlab.gnome.org/jpu/casilda
Source0:        https://archive.ubuntu.com/ubuntu/pool/universe/c/casilda/casilda_%{version}.orig.tar.xz
Patch1:         0001-forward-touch-to-wayland-clients.patch
Patch2:         0002-initialize-and-propagate-output-scale.patch
Patch3:         0003-hold-dmabuf-until-texture-release.patch
Patch4:         0004-notify-keyboard-focus-changes.patch
ExclusiveArch:  aarch64

BuildRequires:  gcc
BuildRequires:  meson
BuildRequires:  pkgconfig(gobject-introspection-1.0)
BuildRequires:  pkgconfig(gtk4) >= 4.22.2
BuildRequires:  pkgconfig(pixman-1)
BuildRequires:  pkgconfig(wayland-server)
BuildRequires:  pkgconfig(wlroots-0.20)
BuildRequires:  pkgconfig(x11-xcb)
BuildRequires:  pkgconfig(xkbcommon)
BuildRequires:  pkgconfig(xkbcommon-x11)
Provides:       casilda-gunyahvm%{?_isa} = %{version}-%{release}

%description
The Casilda compositor library and GObject Introspection typelib used by
GunyahVM, built with its touch, scaling, buffer lifetime and focus patches.

%package devel
Summary:        Development files for the GunyahVM build of Casilda
Requires:       %{name}%{?_isa} = %{version}-%{release}

%description devel
Headers, pkg-config data and introspection source for Casilda.

%prep
%autosetup -p1 -S patch

%build
%meson -Ddmabuf=true -Ddocumentation=false -Dvapi=false
%meson_build

%install
%meson_install

%files
%license COPYING
%doc README.md
%{_libdir}/libcasilda-1.0.so.1*
%{_libdir}/girepository-1.0/Casilda-1.0.typelib

%files devel
%{_includedir}/casilda
%{_libdir}/libcasilda-1.0.so
%{_libdir}/pkgconfig/casilda-1.0.pc
%{_datadir}/gir-1.0/Casilda-1.0.gir

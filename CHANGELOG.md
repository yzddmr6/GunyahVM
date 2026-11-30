<!-- SPDX-License-Identifier: GPL-2.0-only -->
<!-- Copyright (C) 2026 yzddMr6 -->
# Changelog

## 1.8.0 — The display has the window to itself

- **The display has the window to itself**: an open display shared the window with the list of virtual machines, and in full screen the header bar and the list stayed on the screen. An open display now takes the whole window, and the back button returns to the list. In full screen only the display remains: move the pointer to the top edge of the screen to bring the header bar back, or swipe down from the top edge of the touchscreen to leave full screen; full screen also ends when the virtual machine shuts down. New virtual machines open in full screen; **Full Screen** in a VM's settings changes that. Windows and macOS still scale their picture to the screen instead of changing resolution.

## 1.7.1 — Fix: the macOS screen stops updating with several apps open

- **macOS screen stops updating**: with several apps open, the macOS screen could stop updating a few minutes after start while macOS itself kept running. The guest's display driver freed the place of a finished GPU command only when the app that sent it called again, and macOS's window server used up every place while its next command waited for one. A command that finds no free place now collects the finished ones first. An existing macOS VM picks up the new driver the next time it starts.

## 1.7.0 — One VMM for every guest; fixes: keys stuck after the VM window loses focus, the display after a forced stop

- **One VMM for every guest**: macOS, and Windows with GPU acceleration, ran on a second VMM with its own renderer. Every guest now runs on the same crosvm and the same virglrenderer, so a display or input fix reaches Linux, Windows and macOS at once, and the package is about 4 MB smaller. Existing virtual machines need no change: their devices stay at the same addresses.
- **Keys stuck after the window loses focus**: when the VM window lost keyboard focus while a key was held, for example Alt in Alt+F4 or Super when it opened the overview, the guest never saw the key released and kept repeating it. The guest now sees every held key released when the window loses focus. This needs Casilda 1.4.0-1+gunyahvm4 (gir1.2-casilda-1.0 and libcasilda-1.0), which the APT archive of the supported systems provides.
- **Display after a forced stop**: after a VM had been stopped by force, `gunyahvm start` started it without opening its display. The display now opens.

## 1.6.0 — macOS on its GPU's screen and on PCIe, Windows setup pages without GPU resets, the tablet stays awake while a VM runs

- **macOS display on the GPU**: the window shows the screen macOS's GPU draws, and the tablet's GPU converts each frame into the window, so animations are smoother: Mission Control peaks at about 50 frames per second, where 1.5 reached 29.
- **macOS disk and network on PCIe**: the system disk and the network card are PCIe virtio devices with MSI-X interrupts, run by macOS's own drivers.
- **macOS boot kit from public sources**: the XNU kernel, board drivers, Metal plugin and boot loaders are built from public sources with macOS-DroidVM's own build environment; sources and build steps are in NOTICE and Building.
- **Existing macOS VMs**: a macOS VM made by GunyahVM 1.5 or earlier is brought up to date the first time it starts: its disk becomes a GPT disk where it lies, without copying data, and its Metal plugin and boot disk are replaced. This takes a few minutes and downloads about 23 MB from Apple once; if it fails, the disk is put back as it was and the next start tries again.
- **Windows setup pages with GPU acceleration** (GitHub issue #1): Windows' own setup pages, such as the privacy page at an account's first sign-in, "finish setting up your device" and the welcome after updates, faulted the GPU, and Windows restarted with VIDEO_TDR_FAILURE again and again. Setup now counts as finished only once these pages are closed, the GPU driver install waits for them, and GunyahVM turns off the privacy page at an account's first sign-in and the two settings that bring the other pages back, for every account. If Windows still loses the GPU three times within a minute, the VM starts again with the basic display and its page says why.
- **Closing the lid with a VM running**: while a virtual machine runs, closing the lid locks the screen and turns it off, and the virtual machine keeps running; idle suspend is held off as well. When the last running virtual machine shuts down with the lid closed, the tablet suspends. Previously closing the lid shut the virtual machine down and suspended the tablet.
- **System sleep delay limit**: GunyahVM no longer raises logind's global sleep delay limit to 300 seconds. That limit applies to every application, so a desktop component that did not release its sleep lock could keep the tablet in suspend preparation for five minutes, with the screen dark and the lid and power button ignored. An explicit suspend still asks running virtual machines to shut down, within the system's own limit (30 seconds on Ubuntu); a virtual machine that has not shut down by then, such as Windows, is stopped forcibly and may lose unsaved data. Shut virtual machines down before suspending.
- **Casilda**: GunyahVM now needs Casilda 1.4.0-1+gunyahvm3 (gir1.2-casilda-1.0 and libcasilda-1.0), which the APT archive of the supported systems provides.

## 1.5.1 — Fixes: boot memory under fragmentation, network configuration across display modes, SSH key rotation, keyboard shortcut passthrough

- **Boot memory allocation under fragmentation**: macOS, and Windows with GPU acceleration, previously failed to start once host memory was fragmented, because their boot memory could not be allocated. When there are not enough contiguous 2 MiB blocks, GunyahVM now falls back to the largest free contiguous blocks below 2 MiB, so these VMs start at the same level of fragmentation. Linux VMs with **Memory Protection** off behave the same way.
- **Network configuration preserved across display modes**: the Windows network card and disk use fixed PCI slots in both the basic display and GPU acceleration modes, so switching modes keeps the network card, the disk and any static IP configuration.
- **SSH key rotation**: after a Linux VM's SSH key is replaced on the host, the VM accepts only the new key from its next start. GunyahVM's guest services are now enabled at every start.
- **Keyboard shortcut passthrough**: while a VM window has keyboard focus, system shortcuts such as Alt+F4 and Super go to the VM, and Super+Esc returns them to the desktop. GNOME asks for permission on first use.
- **Network configuration of GPU-accelerated Windows VMs**: on the first start after upgrading from 1.5.0, a Windows VM that used GPU acceleration detects the network card and disk it was installed with again; network settings changed in GPU acceleration mode must be set again.

## 1.5.0 — Windows on the GPU, Linux at the window's resolution, several VMs at once

- Windows uses the tablet's Adreno GPU: on a device that supports it, new Windows VMs get GPU acceleration with the WDDM driver from Droid-VM, and D3D11 programs run on the GPU. Windows setup runs on the basic display; GPU acceleration starts with the next start after the first sign-in. The driver is test-signed, so the desktop shows "Test Mode", and with GPU acceleration the VM's memory is shared with the host instead of protected. D3D12 programs that need feature level 12_0 do not start yet.
- With GPU acceleration, window borders, app pages and text in Windows draw correctly: GunyahVM rebuilds the driver's Direct3D 11 part with a DXVK change, so it no longer uses 16-bit shader inputs and outputs that the tablet's Vulkan driver does not have.
- Windows VMs created by an earlier version get the driver with **Install GPU Driver** in the VM's menu (or `gunyahvm install-gpu-driver`) and use the GPU from their next start. This adds a one-time signing certificate in the VM; its private key is deleted right away.
- A Windows VM's **Settings** switch between **Basic Display** and **GPU Acceleration**. The basic display stays available as a way back, for example when a Windows update shows setup pages again.
- With GPU acceleration, the mouse and touchpad move a real pointer in Windows and fingers touch the screen.
- Windows no longer enters Modern Standby when idle and cuts off its network; VMs created earlier get this at their next start.
- Several virtual machines can run at once, as many as fit in memory; each has its own network, display and shutdown. When a VM does not fit at start, GunyahVM says how much memory is left and which running VMs hold it, and the sidebar shows how many are running. Other VMs keep running while macOS is created.
- When macOS, or Windows with GPU acceleration, cannot get its boot memory, the VM's page says so and suggests shutting down other virtual machines or closing some apps before starting it again, instead of only saying that it stopped unexpectedly.
- New, imported and cloned Linux VMs get a private network that no other VM in the library uses. A Linux or macOS VM whose network a running VM already uses moves to a free one when it starts, and its page says which; Windows, whose firewall is set up for its original network, is refused and the VM in the way is named.
- A port forward whose host port is already taken is shown on the VM page instead of being dropped silently.
- Linux guests render at the window's actual pixels and use the host's scale, and their resolution follows the window when you resize it or go full screen; the **Resolution** setting shows that it follows the window. Basic Display, Windows and macOS keep their fixed resolution and are scaled to fit.
- With virgl and native GPU graphics, Linux guest frames are shown without being copied: the viewer displays the guest's GPU textures directly, which takes less host CPU and power.
- When the network is unavailable at a new Linux VM's first start, its desktop is installed at a later start instead of never. A desktop install that stopped halfway, also in a VM created by an earlier version, is finished at the next start. A desktop you remove from the guest is not installed again.
- A Linux VM first started with networking off gets its network once networking is turned on: the guest configures its network card at every start, not only at the first. VMs created by an earlier version get this at their next start.
- Whether macOS can run is decided by what the running kernel can do, not by its name or version, so self-built kernels can run it too. The macOS guide names the two host-kernel msm fixes that heavy macOS graphics needs.
- macOS and Windows guests are reported ready as soon as they can answer, instead of at the next periodic check.
- macOS no longer copies every process's output into its kernel log and serial console. VMs created earlier get this at their next start, without changes to their disk.
- Every VMM thread gets a utilization floor, so the host CPUs keep up with a busy guest instead of staying at low frequencies. This works only on host kernels with utilization clamping (`CONFIG_UCLAMP_TASK`); on other kernels nothing changes.
- **New Virtual Machine** and a VM's **Settings**, opened right after the window opens, offer every graphics mode the host has, and Windows: they wait for the host check instead of offering only **Off** and no Windows. Before, switching memory protection in such **Settings** set a Linux VM's graphics to **Off**. If a Linux VM's graphics changed to **Off** on its own in an earlier version, set it back to the mode you used in the VM's **Settings**.

## 1.4.0 — Using the whole tablet

- Virtual machines no longer need **Load Drivers** first: starting or creating a VM loads the drivers the running kernel already has. **Load Drivers** in System Check still loads them without starting a VM.
- New VMs get all of the host's processors by default, and memory can go up to what the host currently has available; the fixed host reserve and the per-device memory and processor ceilings are gone. New Linux VMs start with about half of the available memory.
- Native GPU mode works on Xiaomi Pad 8 Pro and OnePlus Pad 2 Pro: the guest's Turnip and freedreno now recognize their Adreno 830. New Ubuntu VMs use this mode by default where it is available; virgl stays available.
- In native mode, programs started with `gunyahvm-graphics-run --native` use freedreno OpenGL on the Adreno 830; Vulkan programs use Turnip.
- The guest desktop logs into the session of the selected graphics mode. Before, automatic login always started the plain Ubuntu session, so Vulkan programs in a native desktop did not get Turnip.
- Guest displays follow the panel's refresh rate (120 Hz) for Linux, Windows and macOS. Linux guest frames are presented at the pace the application window draws, and an unchanged screen no longer wakes the host on a timer.
- Linux and Windows disks use io_uring with several workers, and new VMs with NAT networking use vhost-net when the host provides it, Windows included.
- Battery level and CPU throttling no longer block or stop VMs, and neither does a sensor that can't be read. Only a monitored zone reaching its kernel hot trip (critical when there is no hot trip) declines a start or requests a clean guest shutdown.
- Existing Linux VMs pick up this version's guest scripts at their next boot. Only GunyahVM's own files are updated; accounts, packages and your configuration are left alone.
- Linux desktop guests no longer wait about 2 minutes for the network at boot: when NetworkManager manages the network, the wait service that only applies to systemd-networkd is no longer enabled.
- Idle macOS VMs take much less host CPU: their processors wait for interrupts instead of spinning. VMs created by 1.3.0 get the corrected boot arguments at their next start, without changes to their disk.
- The macOS boot kit takes a newer Metal plugin and adds shader-cache warm-up, and the virtual GPU reports completed work by interrupt.

## 1.3.0 — macOS from Apple's servers, one package

- Create macOS 27.2 VMs from zero on the tablet: **+ → macOS** (or `gunyahvm create-macos`) downloads only the 7 files it needs from Apple's servers (about 13 GB), decrypts and assembles them locally, and the first boot reaches the login window. Creation shows progress, can be paused and resumed, and publishes the VM only when it is complete.
- Every new macOS VM gets its own control key and your own administrator account; only a salted password hash is kept while a creation is paused.
- A temporary Linux helper VM writes the macOS APFS disk, so the host kernel needs no APFS support and no administrator password is asked.
- GunyahVM is now a single `gunyahvm` package with the runtime, the Linux guest kernel and Mesa and the macOS boot kit built in; upgrading replaces the former `gunyahvm-runtime`, `gunyahvm-guest-kernel` and `gunyahvm-guest-mesa` packages.
- Existing macOS, Ubuntu and Windows VMs keep their disks, configuration and keys across the upgrade; a macOS boot bundle assembled earlier can still be imported.
- Host memory is prepared before macOS starts (clean page cache is dropped and memory compacted), so its boot memory gets enough contiguous 2 MiB blocks right after a creation or after other VMs have run.
- The macOS GPU renderer no longer writes a trace line for every GPU submission, so long macOS sessions stop growing a log in the runtime directory.
- The macOS host runtime is built from locked public sources, ships the licence texts of every linked component, and its sources are in the corresponding-source archive.

## 1.2.0 — Embedded display and everyday VM controls

- Use Linux and Windows displays inside GunyahVM with proportional scaling, fullscreen and display reconnection.
- Linux supports on-demand desktop clipboard text and read-only or writable virtiofs folders.
- Take and restore disk snapshots or clone an installed Linux or Windows VM while it is shut down.
- Linux guests request DHCP on a stable interface name. Host graphics detection queries the DRM driver interface.

## 1.1.0 — Redesigned interface

- A new interface built on current GNOME patterns: a sidebar of virtual machines and, for each one, a page with its state, the action that fits that state and an overview of its system, resources, graphics and network.
- The interface follows the system language, with complete English and Simplified Chinese translations; labels no longer show both languages at once.
- Creating a VM starts with choosing a system, then asks only for a name and resources with sensible defaults. Creation runs in the background, problems are flagged as you type, and Windows passwords are entered twice.
- Settings are grouped into General, Display, Network, Sharing and Advanced pages and saved as you change them. Shared folders are added with a folder picker and offer a copyable mount command; port forwards are added in a small dialog.
- System Check replaces Host information: it states whether the device can run virtual machines, what needs attention and how to fix it.
- Errors explain common causes in plain language and keep the original message under Details. While one VM runs, the others explain why they can't start instead of failing.
- While a Linux VM is still starting (the first start installs software; with a desktop this can take 20 minutes or more), its page says so; Shut Down explains why it has to wait and offers Force Off.
- Fixed: an Ubuntu VM created with graphics never finished its first start, because its desktop setup could not install the Firefox snap. The guest kernel (now 7.2.15-gvm63) mounts the compressed images snaps use, so the desktop installs completely. Ubuntu VMs created with graphics by 1.0.x did not finish that setup; delete and recreate them.
- Fixed: VMs with OpenGL acceleration closed as soon as they started on Xiaomi Pad 8 Pro system 1.2.0. The graphics sandbox blocked calls its Mesa makes (branch-protected code mappings and the shader cache); it now allows them, and writable code stays forbidden. These VMs also render on the tablet's GPU instead of in software: the sandbox now sees a host graphics driver that is installed outside the standard library directories.
- Fixed: in Ubuntu VMs every initramfs update failed with "Unsupported platform", which also broke the first-start desktop setup. New VMs are set up correctly; in an existing VM, run `echo linux,dummy-virt | sudo tee /etc/flash-kernel/machine` once.
- If first-start setup fails anyway, the VM still reports ready, so its network, port forwards and Shut Down keep working, and its page lists the steps that failed.
- Requires libadwaita 1.9 (Ubuntu 26.04).

## 1.0.1 — Windows guests

- Deploy offline from your own Windows 11 ARM64 ISO, create a local account through the application and use software display with local VNC.
- Configure OpenSSH from the installation media for key-authenticated guest control and clean shutdown; hide the control account from Windows sign-in.
- Complete offline local-account setup and read Windows PowerShell installer exit status reliably.
- Redesign bilingual usage and build guides, including Windows deployment, display and network limits.

- Follow the device's thermal trip points for temperature protection.

## 1.0.0 — first release

- Linux ARM64 virtual machines through the GTK4/libadwaita application and CLI: create from a local disk image, start and shut down cleanly. Closing and reopening the manager reconnects to running guests.
- Software display and guest GL acceleration (virgl).
- Check for new releases asynchronously at GUI startup, with a 24-hour cache, an optional update banner and a settings/environment opt-out.

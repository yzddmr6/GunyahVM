<!-- SPDX-License-Identifier: GPL-2.0-only -->
<!-- Copyright (C) 2026 yzddMr6 -->
# Linux guests

This guide takes you from choosing a Linux image to using graphics, SSH, shared folders and VM shutdown.

## Create your first VM

Use a normal account in an active local desktop session. Starting or creating a VM loads the VM modules already installed for the running host kernel, so there is nothing to load first. **Load Drivers** in **System Check** (main menu), or `gunyahvm load`, loads them without starting a VM. Neither can supply missing kernel support.

Click **+** and choose **Ubuntu 26.04 LTS** to download the catalogue image, or **Linux Disk Image** for a local raw/qcow2 disk. A local image must contain an installed ARM64 Linux system, not an installer ISO; cloud-init is needed for the application's account and guest-control setup. A graphical window also needs a guest desktop. The Ubuntu cloud route installs a minimal desktop and enables guest autologin when a graphics mode is selected. If the network is unavailable at the first start, the desktop is installed at a later start; a desktop you remove from the guest is not installed again.

Review the name, processors, memory and disk size, choose graphics and click **Create**. Creation continues in the background; when the VM is ready, click **Start**. The CLI uses the same core:

```sh
gunyahvm create ubuntu --mirror official --start
gunyahvm list
```

For a local disk, add `--image /path/to/linux.qcow2`. The application copies the disk into its own VM storage. `--mirror tuna` and `--mirror ustc` choose alternative download mirrors; image checksums still come from Ubuntu's official build directory. `--release YYYYMMDD` selects a catalogue build. By default the application extracts boot files from the guest disk; `--boot-dir PATH` supplies a matching kernel/initrd directory for a local image.

## Connect to the guest

```sh
gunyahvm console ubuntu
gunyahvm ssh ubuntu
```

Cloud-init provisions the guest control channel and a password-locked SSH account. The application generates an SSH key unless you supply `--ssh-key`. If you replace that key at the same path, the VM accepts the new key from its next start and no longer accepts the old one. Wait for `guest_ready` and `ipv4` in `gunyahvm list` before connecting. Imported images without the expected guest setup will not report readiness or accept these SSH credentials.

Ctrl-C detaches console log viewing. For `gunyahvm console ubuntu --interactive`, Ctrl-] detaches input. Reconnecting replays up to 256 KiB of console output.

## Select graphics

On the **Display** page of a stopped VM's **Settings**, choose **Basic Display** for software display, **OpenGL Acceleration** for virgl or **Native Adreno GPU**, where the guest drives the GPU through the DRM native context. New Ubuntu VMs use **Native Adreno GPU** when the host offers it. The available choices reflect host and runtime capabilities. The accelerated modes and **Standard 2D** (virtio-GPU 2D) automatically use the **GunyahVM Guest Kernel** with its matching modules. In a native desktop, Vulkan programs use Turnip; start a program with `gunyahvm-graphics-run --native` to give it freedreno OpenGL too. For example:

```sh
gunyahvm create desktop --guest-payload --gpu native --start
```

Start the VM in GunyahVM and select **Open Display**: the display takes the whole window, and the back button in the header bar returns to the list of virtual machines. A new virtual machine opens in full screen, where only its display is on the screen; move the pointer to the top edge of the screen to bring the header bar back, or swipe down from the top edge of the touchscreen to leave full screen. **Full Screen** in the VM's settings chooses whether it opens that way. With **Standard 2D**, **OpenGL Acceleration** or **Native Adreno GPU** the guest renders at the window's actual pixels and uses the host's scale; when you resize the window or go full screen, the guest's resolution changes with it instead of following the **Resolution** setting. An imported system must provide its own desktop. Install `wl-clipboard` in the guest Wayland login session to transfer text on demand from the VM menu. While the display has keyboard focus, shortcuts such as Alt+F4 and the Super key go to the VM; the first time, GNOME asks whether to allow this, and Super+Esc gives the shortcuts back to the desktop.

## Network and shared folders

**Internet via This Device** connects the guest through the host (NAT); **No Network** disables its virtual network. While the VM is stopped, add TCP/UDP rules under **Port Forwarding** on the **Network** page to expose a guest service on a host loopback port. Other local users can reach these forwarded services too, so retain authentication in the guest service. Optional vhost-net needs both host kernel support and device access.

Add a folder under **Sharing**, choose read-only or writable access and set the guest user and group. New Linux guests expose folders under `/mnt/gunyahvm/<tag>`. For existing guests, copy the mount command for that folder. Existing 9p configurations retain their backend. Guests can modify or delete files in a writable export.

## Shutdown, updates and data

```sh
gunyahvm stop ubuntu
gunyahvm restart ubuntu
```

`stop` requests a clean guest shutdown and waits for exit. **`stop --force` acts like cutting power and can lose data.** A failed guest shutdown is reported as a failure. Excessive temperature or host sleep also initiates shutdown; sleep may force termination after its deadline. Closing the manager only detaches it. Reopen the application to manage the running guest.

Stop all VMs before upgrading or removing the application. Release notifications open the download page; they do not install packages automatically. Disable checks in **Preferences** or launch with `GUNYAHVM_NO_UPDATE_CHECK=1`. Checks use a 24-hour cache and send no device information to GitHub.

VM data lives in `~/.local/share/gunyahvm/`, including disks under `vms/` and generated keys under `keys/`. Back up this directory with VMs stopped. Package removal preserves it. **`gunyahvm delete ubuntu` deletes the stopped VM and its disk**, so copy out needed data first.

With disk-managed boot files, the next start or guest-requested reset extracts kernel updates from the guest disk. With the **GunyahVM Guest Kernel** (Settings, **Advanced**), the kernel and modules instead come from the installed GunyahVM component package.

Battery level and passive throttling allow normal VM operation. When a monitored zone reaches its kernel hot trip (critical if hot is absent), the application declines startup or requests a clean guest shutdown.

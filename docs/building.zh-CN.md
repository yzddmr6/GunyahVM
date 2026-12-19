<!-- SPDX-License-Identifier: GPL-2.0-only -->
<!-- Copyright (C) 2026 yzddMr6 -->
# 构建 GunyahVM

本文说明如何用固定输入组装 Debian 和 Fedora 软件包、检查源码，以及准备分发所需的对应源码。

## 组装发布软件包

在 Linux 上安装 Git、Python 3.11 及以上版本、GNU tar、zstd 和 `dpkg-deb`。软件包组装使用预编译的 ARM64 输入，不编译 crosvm、固件、来宾内核或图形库。

```sh
python3 tools/build-release.py
```

命令构建当前检出的提交（`HEAD`），不包含未提交的改动，输出到 `dist/<版本>/`。输出包含应用 deb、`manifest.json`、对应源码和 `SHA256SUMS`，以及锁文件里 URL 指向本版本 release 的输入（macOS 套件、运行时输入和源码输入归档、Casilda 软件包）：它们就是本版本要发布的资产。再次构建前需移走或删除已有输出目录。

输入来自仓库中的锁文件。各工作树共用 `~/.cache/gunyahvm-build/<sha256>/<文件名>` 下载缓存，可用 `--cache DIR` 指定其他位置。`tools/release.lock.json` 固定提供上游输入和 Cargo 缓存的源码归档，以及 Casilda 软件包。源码打包器按各组件的锁校验这些输入，维护的源码则取自检出的提交。没有下载 URL 的输入须预先放入对应摘要的缓存路径。目前锁定的 Casilda 开发包尚未发布，首次构建前须先提供该缓存文件。

在受支持的 ARM64 宿主上，将应用和两份 Casilda 运行依赖一起安装（将 `<版本>` 替换为生成的目录）：

```sh
sudo apt install ./dist/<版本>/gunyahvm_*_arm64.deb ./dist/<版本>/gir1.2-casilda-1.0_*_arm64.deb ./dist/<版本>/libcasilda-1.0_*_arm64.deb
```

应用内显示还需要 wlroots 0.20。`tools/build-casilda.py` 在装有所声明构建依赖的 ARM64 构建系统上，从锁定源码重建 Casilda。

可用 `dpkg-deb --info PACKAGE.deb` 和 `dpkg-deb --contents PACKAGE.deb` 查看软件包，无需安装。[运行组件接口](runtime-components.zh-CN.md)定义运行组件清单和可选的 `--runtime-root ROOT` 暂存布局。

## 在容器内构建 Fedora RPM

使用 Fedora 44 aarch64 构建环境。[Fedora ARM64 RPMs 工作流](../.github/workflows/rpm.yml)会在相关改动提交到 `main` 的 Pull Request、推送到 `main` 或推送 `v*` 标签时自动运行，也可手动触发。成功后可从该次 Actions 运行的 `gunyahvm-fedora44-aarch64-rpm` 产物下载 RPM 和 `SHA256SUMS`。也可以在原生 ARM64 宿主上用 Podman，从检出目录运行以下命令。

```sh
mkdir -p dist
podman build -t gunyahvm-rpm -f packaging/rpm/Containerfile .
podman run --rm --userns=keep-id --security-opt label=disable \
  -v "$PWD:/src:ro" -v "$PWD/dist:/work" gunyahvm-rpm \
  --input-cache /work/inputs --output /work/rpm
```

构建依赖安装在容器镜像内。源码目录以只读方式挂载，缓存、临时构建文件和成品 RPM 都写入 `dist/`。标签选项仅对该容器生效，挂载目录保留各自的 SELinux 标签。若 `dist/inputs/` 已含全部锁定归档，可加 `--offline`。`--casilda-only` 单独构建打过补丁的 Casilda 软件包。

应用 RPM 复用锁定的运行时，并用 Fedora 的 JPEG 库重新编译私有 LibVNCServer。构建器可从缓存直接读取锁定的 LibVNCServer 源码归档，也可以从锁定的源码输入包中提取。Windows 签名驱动会从 GunyahVM v1.1.0 发布的输入包自动提取，同时校验输入包和驱动 ZIP 的 SHA256。

工作流在干净容器中检查依赖解析、Casilda 自省、运行时链接和安装、重装、卸载。在受支持的 Fedora ARM64 设备上，一起安装两份运行时 RPM，再执行系统检查。

```sh
sudo dnf install ./dist/rpm/gunyahvm-[0-9]*.aarch64.rpm ./dist/rpm/casilda-[0-9]*.aarch64.rpm
gunyahvm check
```

分发时附上两个运行时 RPM、`SHA256SUMS` 中对应的条目、Casilda 源码 RPM 和同版本的 GunyahVM 对应源码归档。GPU、Gunyah 和桌面会话授权仍需在受支持的设备上验证。

## 源码输入与重建

仓库存放应用源码、补丁、许可证和文档图片。可执行组件作为固定构建输入下载。各锁定文件记录组装使用的哈希，`third_party/runtime/sources.json` 记录图形组件的源码归档、补丁、工具链和构建选项。[NOTICE](../NOTICE)记录组件来源和作者声明。

重建公共 crosvm、virglrenderer 和 LibVNCServer 前，准备 `tools/crosvm.lock.json` 指定版本的编译器、Meson 1.9.2，以及对应源码归档中的源码和 Cargo 缓存：

```sh
python3 tools/fetch-crosvm-inputs.py --output inputs
python3 tools/build-crosvm.py --inputs inputs --cargo-cache cargo-cache \
  --rust-toolchain /path/to/rust-1.88.0 --runtime-sources runtime-sources \
  --meson /path/to/meson-1.9.2 --output build/crosvm
```

构建器应用唯一的 53 个 crosvm 补丁，以 `--frozen --offline` 构建，并发最多八个任务；sysroot 由锁定的开发 deb 组装。特性为 `gunyah,net,vnc,virgl_renderer,wayland_gpu_blit,virtio_wl`。唯一的 virglrenderer 1.3.0 包含五个补丁，同时启用 MSM 和 Venus；LibVNCServer 保留基于 poll 的套接字处理。renderer 源码归档已包含前四个补丁，锁文件记录这一状态，构建器继续应用第五个。全部输出 ELF 均有固定哈希。`macos` 组件只保留启动套件。两条补丁队列使用[英文构建说明](building.md#source-inputs-and-rebuilds)中的稳定导出命令，保留原文件名，省略提交号、补丁总数和 Git 版本签名。

`tools/build-runtime.py --input-cache inputs/prebuilt --output build/runtime` 组装锁定的运行时输入，保留既有来宾内核、initrd 和 Mesa。对应源码归档携带同一检出提交的应用源码。

macOS 启动套件（`gunyahvm-macos-kit-1.6.0.tar.zst`，逐个文件锁在 `tools/macos.lock.json` 的 `kit`）分两步从公开源码构建：

```sh
python3 tools/build-macos-kit-inputs.py --workspace build/macos-droidvm --apple-kc kc27.bin \
  --fdt board.dtb --output kit-sources.json
python3 tools/build-macos-kit.py --sources kit-sources.json --output build/macos-kit
```

`tools/build-macos-kit-inputs.py` 编译 XNU 内核、板级 kext、Metal 插件及其 Turnip 驱动和 Shader Cache 应用、UniXNU 与 DarwinBoot 启动器，以及 EDK2 固件（Droid-VM/edk2-gunyah 加 `third_party/macos/kit/edk2-gunyah-virtio-gpu-queue-size.patch`）。它按 `kit` 的 `source` 锁定的提交检出 [Droid-VM/macOS-DroidVM](https://github.com/Droid-VM/macOS-DroidVM)，打上 `third_party/macos/kit/` 里的改动（XNU 的大内存布局配 4 KiB 页表，来宾才能用 9 GiB；Turnip 的 virtio 后端在 GPU 提交里写明 3D 管线，宿主的 msm 驱动要求这一项），再运行该仓库自己的构建环境 `scripts/setup-env.py` 和 `scripts/product.py`；它们按 `configs/env.lock.json` 里的提交和哈希获取每一份源码和工具。这些步骤在由 `third_party/macos/kit/Dockerfile` 构建的容器里运行（Ubuntu 26.04，固定的软件源快照），因此当前用户要能使用 Docker；第一次构建约下载 5 GB。`--apple-kc` 是 Apple 26B123 的 arm64 内核集合（从 IPSW 的 `kernelcache.release.vma2` 解出），显示 kext 的 ABI 生成器要读它；任何 Apple 文件都不会进入产物。每次构建的产物都逐字节相同：XNU 和 EDK2 的构建时间取自 `SOURCE_DATE_EPOCH`（`third_party/macos/kit/xnu-source-date-epoch.patch` 和 `edk2-reproducible.patch`，后者也用它生成 EDK2 的栈保护值），构建路径也不会进入任何产物。`--save-mirror DIR` 把构建从小型社区仓库取得的内容归档，`--mirror DIR` 把它恢复到新的工作区。

`kit-sources.json` 列出构建出的文件和板级设备树（crosvm 按 macOS 配置用 `--dump-device-tree-blob` 写出）；它们的哈希都在锁里。`tools/build-macos-kit.py` 再从 `macos-sources/` 里锁定的源码编译助手虚拟机的 apfs.ko（针对打包的 7.2.15-gvm64 来宾内核，按同一内核完整构建的 `Module.symvers` 严格检查导入）和 arm64 mkapfs，并放入 Ubuntu 的 GNU tar。套件里没有 Apple 文件；设备在创建 macOS 时从 Apple 下载其余部分。

## 检查改动

```sh
python3 tools/lint.py
python3 -m pytest -q tools/tests
```

Lint 检查语法、SPDX 声明、本地文档链接、中英文标题结构和固定输入。纯源码测试离线运行，跳过需要二进制组件的测试。具备已校验的输入缓存后，再运行：

```sh
python3 -m pytest -q tools/tests --input-cache inputs/prebuilt
```

缓存启用打包集成和编译助手测试。可在 qemu-user 下的干净 Ubuntu 26.04 ARM64 根文件系统中检查依赖安装。虚拟机运行、图形和桌面会话权限需要受支持的 Gunyah 设备，构建成功不能证明这些能力。

## 分发对应源码

```sh
python3 tools/bundle-virtualization-source.py --inputs inputs --cargo-cache cargo-cache --runtime-sources inputs/runtime-sources --macos-sources macos-sources --output gunyahvm-1.8.0-source.tar.zst
```

提供固定的上游归档和 Cargo registry 源码缓存。打包器验证归档哈希与 crate 校验值，包含维护的源码、补丁、许可证和构建脚本，排除可执行组件、Git 元数据、构建产物和日志。来宾 Linux、virglrenderer 和 Mesa 源码归档是必需输入，按 `third_party/runtime/sources.json` 校验；macOS 宿主源码归档按 `tools/macos.lock.json` 校验。

检查生成的源码清单，将对应源码归档随二进制软件包一起分发，保留上游版权和许可证文件。构建工具和 CI 生成产物，不发布 Release。

## Windows 安装载荷

`tools/windows.lock.json` 固定 ARM64 OpenSSH ZIP 的版本、来源和 SHA256。离线缓存还须包含 `OpenSSH-ARM64.zip`。打包与安装介质准备均校验该包，保留上游许可证；来宾首次配置在本地安装服务，不通过 Windows Update 下载功能。将 `pwsh` 放入 `PATH` 可运行 PowerShell 脚本测试。Windows 的实际安装和控制仍需设备验证。

Windows GPU 驱动原样使用 Gl1ch5 build-43 的驱动包（WDDM 驱动、D3D11 和 D3D12 用户态驱动、Vulkan 加载器和 Turnip），只有 `vulkan_freedreno.dll` 和 `dx11um_virtio.dll` 例外。`vulkan_freedreno.dll` 用同一个 Droid-VM Mesa 提交、同样的补丁、llvm-mingw 工具链和 Meson 选项重新编译，另加 `third_party/windows/gpu/` 里的 Adreno 830 第 1 版芯片 ID。`dx11um_virtio.dll` 用同样的 virtio-d3d11 和 DXVK 提交、Gl1ch5 的补丁和工具链重新编译，另加 `third_party/windows/gpu/` 里的 DXVK 修改：只有 GPU 支持 16 位着色器输入输出时，才把最低精度的着色器数值降为 16 位类型。URL、哈希和编译方法记在 `tools/windows.lock.json` 的 `gpu_driver`、`gpu_turnip` 和 `gpu_d3d11` 中。

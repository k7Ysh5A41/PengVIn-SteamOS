# 兼容性和来源

| 项目 | 实机记录 |
|---|---|
| OS | SteamOS 3.10.3，构建 20261217.100，x86_64 |
| 图形与桌面 | Gamescope 3.17.2，Plasma 6.8.2，Wayland，Xwayland |
| 显示 | AMD 1002:73a5，DP-1 主屏 X71QN HDR，HDMI-A-1 副屏 LG 2560×1080 SDR |
| 音视频 | PipeWire 1.6.8，Flatpak OBS 33.0.3、Chrome 159.0.8154.112-1 |
| 脚本 | Bash、Python 3.11 或更新，普通用户 /home/deck |
| 存储 | NTFS3 只读，/run/media/deck/Windows10，游戏位于 PA |

版本号仅描述采样环境。双屏预检还比对系统 Gamescope 和原会话脚本的哈希。升级后若指纹变化，先重新核实系统启动方式和参数，再调整兼容性检查。

## 可复现范围

- native/ 下的两个启动脚本和 pv-r4.py 来自实机。native/hdr-release.json 用于核对另行取得的发行文件。新安装使用发行版 HardwareMonitor，不能保证逐字节还原旧机的混合版本。
- dual-screen/ 基于 R6.6 和后续修复。check、desk-check、controls 与 libseat 为已核对的运行件。当前 controls 未找回完全匹配的 C 源码。早期仓库的 controls.c 不能替代此版本。Gamescope 在安装时从本机复制并核验。
- capture/ 保留 1.1 安装器、源码、资源生成器与模拟测试。安装器含预编译组件。构建依赖及字体版本可能影响生成物哈希。
- input-method/ 保留 1.3 离线修复脚本、托盘代码和配置参考。基础运行库依赖原有 70,019,262 字节的 Deck-Setup.sh，提取器核验内嵌归档 SHA-256。该包未随仓库发布。
- network/nodes.tsv 是历史记录。节点可达性、上游分支和未来组件需求都会变化。没有收录旧 RR 更新器或节点测试 EXE。

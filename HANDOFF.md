# PengVIn 维护交接 · 2026-12-25

本页供接手现有安装时使用。历史指纹见 [PROJECT_STATE.md](PROJECT_STATE.md) 和 [manifest.json](manifest.json)。下列版本只代表最近一次有证据的状态。没有待自动执行的安装、升级或清理任务。

## 先确认现场

1. 先读 [维护约定](AGENTS.md) 和 [故障排查](KNOWN_ISSUES.md)。区分 Windows、SteamOS 普通桌面、游戏模式主屏和副屏 KDE。普通桌面容器里的 Play 与游戏模式的原生 Steam 入口要分别记录。
2. 官方更新一直使用 [PengVIn 官方 unstable 历史](https://radicle.network/nodes/oak.radicle.garden/rad:z2K8fticzSEZb5PF9YDFk2GHY3V3b/remotes/z6MkkqggdCL9gzKmDcrEYVjT4NW5TbB8E6jmkrnW34sj9oih/history/unstable)。核对仓库 ID 和远端身份。记录实机版本、更新前后的变化和最后正常的操作。不要按镜像最新提交猜测已安装版本。
3. 在 SteamOS 主机的仓库根目录按需运行以下只读检查。Windows 下可从 Linux 的 home 分区只读提取 `deck/pv_logs` 内对应日志。找不到关键证据时，请使用者提供版本、现象和相关日志，避免让对方为已提供的信息重复切换系统。

```bash
readlink -f "$HOME/.local/share/PengVIn/current"
findmnt -T /run/media/deck/Windows10/PA -o TARGET,FSTYPE,OPTIONS
bash Install.sh --verify
bash Install.sh --check
```

挂载目标必须确实是预期的 Windows 卷，并含 `ro`。未挂载时 `findmnt -T` 可能显示上层文件系统。保持 Windows 分区只读，诊断输出到 `~/pv_logs`。指纹差异需要解释，不能据此整套覆盖。

## 常用入口与已知边界

| 模块 | 最近一次确认 | 接手时注意 |
|---|---|---|
| 游戏启动 | 桌面官方启动器位于 `pengvin-steamos` 容器，Steam 游戏模式通过 Grand Theft Auto VI 原生入口启动 | 保留已有条目、关闭 Proton、跟随 current。若数秒后退回开始游戏，先核对官方组件和 PV-Native.log。此前补齐组件后恢复，未定位到单一缺件 |
| 双屏与采集 | R6.6，Scroll Lock 切键鼠。[PV-OBS 1.1](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/tree/80420dd9fcb28dd7fcd0e9badc298cee751a272f/capture/pv-obs) 直采已获实机反馈 | 通过普通 OBS 加源，声音单独采集。保留 Chrome 资料。Ctrl+8 和 PV Game Audio 属于旧窗口流程。升级 HDR 前先用直采包还原 |
| 输入法 | 普通桌面可输入中文 | 副屏是独立会话。需复测 nihao 候选，切换指示正常不能证明输入正常 |
| CPU 优先级 | 容器依赖已通过。映射检测修正版已入库 | 见 [PV Manager](installer/MAPPING.md)。映射、官方开关与重启后持久性仍需实测。不要默认禁用系统只读保护 |
| 显卡风扇与监控 | 历史实机 HardwareMonitor 与发行包的哈希不同 | 单独核对 HardwareMonitor、libX71QN.so、pv-preview。保留采集调度脚本。独立风扇脚本的归档状态尚未确认 |

## 已备份版本与恢复入口

- [PV-Win.zip](windows-tools/PV-Win.zip) · [98bd20e](https://github.com/k7Ysh5A41/PengVIn-SteamOS/commit/98bd20e62003abc7d6d96016d91d4487b0a38744)。用户反馈 LMK 流程成功。仅需重建时按包内说明，在 Windows 运行 Start.cmd，保留自己生成的三个捕获包。退出游戏与启动器后，在 SteamOS 普通桌面运行 `python3 /run/media/deck/Windows10/PA/PV-Win/SteamOS.py`。由官方 setup 导入并构建。不要上传捕获包、缓存或厂商文件。排错看 `~/pv_logs/PV-Win-Import.log`。不要为例行检查重跑此前卡住的 Proton 捕获。
- [HDR R13.5](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/commit/0bfbd79ca16fbef6e049b80af0d4e4599ab33eaa) · 对应 PV unstable `0f70610`。用户确认 HDR 和 SDR 修正效果。后续回归应进入 3D 场景，核对场景纸白、交换链重建后的匹配状态，以及 PNG 和副屏预览的 SDR 映射。单看 HDR10 输出不足以判定插件匹配。
- [GameSub 1.1.4](https://github.com/k7Ysh5A41/gamesub-overlay/commit/8176d5def61877f5ec798863c1231e86e55c4deb) · 保留当前语言模式。回归覆盖双语、歌词比例、警用播报和动画。改 Linux 端时同时检查 Windows 构建。
- [leonidaCN K7 R4](https://github.com/k7Ysh5A41/leonida-pc/tree/2e043f90e8058e720196bab9260d1d3c55830f5e/linux) · 在 `linux` 分支维护。源码重编译与原包插件一致，模拟更新保留语言表。需要自备 K7 资源。尚未验证实际游戏中的走路姿势修复。

## 工作范围

XboxTriggers、RumbleLab、PengVIn Windows、PV 节点测速和 D4R 锐化已搁置。暂不补传其他 DLSS 工具。旧 RR 更新器和 xmem 已停用。若后续明确重启某项，先核对当时的分支与交付文件，避免把旧仓库版本当作最新版。

默认直接交付文件。仅在明确要求备份、提交或发布时操作对应仓库，按 [维护约定](AGENTS.md) 核验身份和范围。提交后从目标分支回读验证，区分源码、发行包、实机安装和用户反馈。不要把个人日志或原始会话放进仓库。

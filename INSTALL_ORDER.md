# 安装和撤销

[PV Manager](installer/MAPPING.md) 统一管理图形依赖、CPU 优先级映射和本地诊断。运行 `bash Install.sh --manager` 或单独下载 [PV-Manager.py](installer/PV-Manager.py)。

从普通 KDE 桌面打开 Konsole，进入仓库根目录，用 deck 账号操作。每条命令单独执行，检查结果后再继续。已有正常环境跳过安装。不要用 sudo 运行总入口。

## 1　核对环境

```bash
bash Install.sh --verify
bash Install.sh --check
```

只在匹配[兼容性条件](COMPATIBILITY.md)的机器上安装。确认 Windows10 处于只读状态，且 /run/media/deck/Windows10/PA 下可读 game_scarlett_master.exe 和 shaders.rpf。当前原生脚本依赖这个固定位置。若检查时只有 automount，手动访问路径后再查实际挂载状态。

如需重建只读规则，先在主目录的私有位置用以下命令生成副本。把示例变量换成本机 NTFS 文件系统的 16 位 UUID，不能使用 PARTUUID。目标目录必须尚不存在。

```bash
bash Install.sh --storage --uuid "$NTFS_UUID" "$HOME/pv_logs/mount-review"
```

预先创建父目录。脚本不会安装单元、卸载磁盘或代替已有规则。检查服务引用 /etc/deckdesk-win10.py，其他三个文件为系统级 systemd 单元。模板假设 UID/GID 为 1000。管理员需先排除 fstab 或其他同名规则冲突，并核对设备、权限和路径。遇到休眠或 NTFS 错误时停止，禁止强挂或自动修复。

## 2　官方安装和更新

只在需要新装时运行 `bash Install.sh --bootstrap /run/media/deck/Windows10/PA`。依赖 Distrobox、Podman、网络和 Arch 容器，容器内可能运行 pacman 更新。若提示缺少 Radicle CLI 和 git-remote-rad，在 pengvin-steamos 容器内准备这两个工具后重跑。脚本调用上游安装器、setup mesa 和 GUI。installer 中的两个 desktop 文件可供核对已有入口。

在官方启动器中选定通道，装好该版本要求的全部组件，先验证能启动，再退出游戏和启动器。以后只用官方入口更新，保留 current。

## 3　原生游戏入口

基础启动用 `bash Install.sh --native`。需要 HDR 和 Ctrl+8 时，先从 [HDR v1.1.5](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/releases/tag/v1.1.5) 取得 R13.5，解压后改用以下命令。参数指向含 libX71QN.so、HardwareMonitor 和 media 的目录。

```bash
bash Install.sh --native "$HOME/Downloads/PV-X71QN-R13.5"
```

安装器只补缺失文件，发生冲突即停止。不会覆盖正常工作的旧 HardwareMonitor 或已启用采集的 pv-preview。不要在旧机上强行消除这些差异。

完全退出 Steam 后执行 `bash Install.sh --steam`。多账号需要时在末尾指定本机账号目录编号。已存在的匹配条目保留，变更前保留一份本地 VDF 备份。已有同名但目标不同的条目需手动核对。撤销用 `bash Install.sh --steam --remove`，仅移除匹配的入口。

| Steam 属性 | 值 |
|---|---|
| 名称 | Grand Theft Auto VI |
| 目标 | /usr/bin/bash |
| 起始位置 | /home/deck |
| 启动选项 | `"/home/deck/.local/share/PengVIn/native-r3/launch-r4.sh"` |
| 强制兼容工具 | 关闭 |

## 4　双屏

在普通桌面退出 Steam，先运行 `bash Install.sh --dual --check`。通过后运行 `bash Install.sh --dual` 试用，切换到游戏模式，验证两屏信号、HDR、Scroll Lock 双向切换和键鼠操作。试用限本次开机。确认稳定后才回普通桌面，退出 Steam 并运行 `bash Install.sh --dual --persist`。

停用自动启动用 `bash Install.sh --dual --reset`。退出 Steam 后可用 `bash Install.sh --dual --remove` 同时移除副屏入口，保留文件和用户数据。

## 5　采集

[PV-OBS 1.1](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/tree/80420dd9fcb28dd7fcd0e9badc298cee751a272f/capture/pv-obs) 由 HDR 修复仓库维护。[下载 PV-OBS-1.1.zip](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/raw/80420dd9fcb28dd7fcd0e9badc298cee751a272f/dist/PV-OBS-1.1.zip)。在 SteamOS 普通桌面退出 PV 和 OBS，解压后在包内执行 `bash Install.sh`。用普通 OBS 添加「PV 游戏画面 (SDR)」，默认跟随 OBS，声音直接采集声卡。无需打开 Ctrl+8。

仅支持匹配的 native-r3 环境。安装时会清理旧的三个专用入口。更新 HDR 前在直采包内执行 `bash Install.sh --restore`。遇到校验错误请保留 ~/pv_logs/PV-OBS.log。测试后运行 `bash Report.sh`，报告为 ~/pv_logs/PV-OBS-report.txt。

### 旧版窗口采集（与直采二选一）

先测试原版 Ctrl+8 预览，关闭预览、游戏、OBS 和全部 Chrome 实例。运行 `bash Install.sh --capture --check`，通过后再运行 `bash Install.sh --capture`。按 [README](README.md) 的流程测试画面和游戏音频。卸载用 `bash Install.sh --capture --remove`。切换 HDR 版本前先恢复原预览。

## 6　可选工具

- 键位编辑器用 `bash Install.sh --keyboard --verify` 检查。退出 Steam 后用 `bash Install.sh --keyboard` 安装。卸载用 `bash Install.sh --keyboard --remove`。详见 [键位说明](keyboard/README.txt)。
- 鼠标与 Decky 的状态检查为 `bash Install.sh --desktop --status`。仅改游戏模式鼠标速度可用 `bash Install.sh --desktop --mouse 50`。Decky 为独立可选项，会访问上游。
- 全新拼音环境需要原版 Deck-Setup.sh。用 `bash Install.sh --input-base "$HOME/Downloads/Deck-Setup.sh"` 只提取校验过的输入法资源，不执行旧挂载逻辑。已有环境跳过。主屏 KDE Wayland 下运行 `bash Install.sh --pinyin`，按提示完成验证，必要时重新登录后重跑。确认 1.3 可用后运行 `bash Install.sh --input-setup` 设置托盘和小键盘，重新登录。已有相同托盘组件可保留。`--pinyin --undo` 仅回退按键更新。
- GameSub、XboxTriggers 按各自版本管理。本仓库只记录实机指纹，不自动下载模组。
- `bash Install.sh --export` 生成 ~/pv_logs/PV-Export.zip。导出含本机信息，禁止直接提交。Windows 侧 Check-C.cmd 只收集既有事件，会在同目录生成私人报告。

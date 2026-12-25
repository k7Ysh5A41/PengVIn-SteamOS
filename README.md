# PengVIn on SteamOS

[维护交接](HANDOFF.md) · 已验证版本、恢复入口、待核对事项与暂停范围。

[PV Manager](installer/MAPPING.md) 统一管理图形依赖、CPU 优先级映射和本地诊断。运行 `bash Install.sh --manager` 或单独下载 [PV-Manager.py](installer/PV-Manager.py)。

这套脚本把 PengVIn 的官方更新入口、Steam 游戏模式、独立副屏和窗口采集连在一起。它记录了 2026-12-23 一台 RX 6950 XT 主机的工作环境。双屏安装对系统构建、显卡和显示接口有严格要求。

**已有可用环境时，先在仓库根目录运行以下命令。两项都不安装组件。**

```bash
bash Install.sh --verify
bash Install.sh --check
```

第一条在本地校验仓库，第二条对照 [91 个实机文件指纹](manifest.json) 和当前挂载状态。缺少可选功能或升级版本都会产生差异。不要为消除差异重装。

| 需要做什么 | 从哪里看 |
|---|---|
| 接手项目、核对实机状态 | [当前基线](PROJECT_STATE.md) · [维护约定](AGENTS.md) |
| 新装或只补一个模块 | [安装顺序、前提和撤销](INSTALL_ORDER.md) |
| 查每个组件的职责和文件位置 | [架构](ARCHITECTURE.md) · [兼容性](COMPATIBILITY.md) |
| 查启动失败、双屏、中文输入和采集 | [已知问题](KNOWN_ISSUES.md) · [变更记录](CHANGELOG.md) |

## 平时怎么用

- 从桌面容器里的官方启动器更新 PV，补齐它要求的组件。从 Steam 的 Grand Theft Auto VI 条目运行游戏，保持 Proton 关闭。
- Scroll Lock 切换主副屏键鼠。游戏模式中主屏保留 HDR，LG 副屏使用独立 SDR 桌面。
- [PV-OBS 1.1](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/tree/80420dd9fcb28dd7fcd0e9badc298cee751a272f/capture/pv-obs) 由 HDR 修复仓库维护。[下载 PV-OBS-1.1.zip](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/raw/80420dd9fcb28dd7fcd0e9badc298cee751a272f/dist/PV-OBS-1.1.zip)。在 SteamOS 普通桌面退出 PV 和 OBS，解压后在包内执行 `bash Install.sh`。用普通 OBS 添加「PV 游戏画面 (SDR)」，默认跟随 OBS，声音直接采集声卡。无需打开 Ctrl+8。
- 以下两项仅用于旧版窗口采集。直采安装后不用运行仓库根目录的 `--capture`。
- 在副屏启动「PV 采集 · OBS」或「PV 采集 · Chrome」。先彻底退出原 Chrome 实例，再从采集入口启动，以便沿用现有资料。主屏游戏中按 Ctrl+8，窗口选 **PengVIn Game**。
- 游戏音频单独选 **PV Game Audio**。Discord 和黑盒语音网页不提供窗口声音时，可把它选为麦克风。这样会占用网站的麦克风通道。OBS 里关闭该源的监听，避免重复播放。

## 仓库范围

保存集成代码、安装工具、经过核对的运行组件和脱敏状态。游戏、官方核心、完整容器、第三方大体积离线包、个人设置、账号、日志、存档与原始导出包均不入库。各组件保留原有许可文件。部分运行件只有二进制，详见[兼容性](COMPATIBILITY.md)。本仓库没有打包成整机恢复镜像。

[HDR 与硬件监控](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix) · [GameSub](https://github.com/k7Ysh5A41/gamesub-overlay) · [双屏早期源码](https://github.com/k7Ysh5A41/SteamOS-DualScreen)

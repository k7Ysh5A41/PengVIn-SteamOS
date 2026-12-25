# 组件和边界

| 目录 | 职责 | 运行位置或依赖 |
|---|---|---|
| installer | 建立 Arch Distrobox，调用上游安装器和 GUI。desktop 文件为入口模板 | pengvin-steamos，共用主目录 |
| native | launch-r4.sh 优先运行 pv-r4.py，缺少该文件时转 launch.sh。使用官方 current | ~/.local/share/PengVIn/native-r3 |
| steam | 读写 Steam 二进制快捷方式表，按目标匹配，保留其他条目 | 本机 Steam userdata，操作前退出 Steam |
| dual-screen | setup 校验系统，session 管理启动，secondary 负责 LG 会话，controls 管理输入切换 | ~/.local/share/PV-LG-R6，独立 desktop-config |
| capture | Ctrl+8 调度、预览、X11 窗口、PipeWire 音频和桌面入口 | ~/.local/share/PV-Capture |
| input-method | Fcitx 私有环境、KWin 接入、按键和托盘 | ~/.local/share/DeckPinyin |
| storage | NTFS 只读挂载单元和状态检查模板 | 本地渲染，管理员另行审阅 |
| keyboard · desktop | PV 键位编辑器、鼠标和可选 Decky 工具 | 普通 KDE 桌面安装 |
| diagnostics · windows-tools | 离线实机导出、Windows 既有事件读取 | 导出包和报告均只留本地 |
| network | 以前记录的更新节点和用途 | 静态清单，未测试当前可达性 |

## OBS 直采

[PV-OBS 1.1](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/tree/80420dd9fcb28dd7fcd0e9badc298cee751a272f/capture/pv-obs) 在 PV 图层将 HDR 映射为 SDR，通过 DMA-BUF 或共享内存交给 OBS，SDR 直接采集。直采插件与图层须配套升级。

## 旧版窗口采集链路

启用采集会把 HDR 目录的 pv-preview 换成 relay，原预览保存在 PV-Capture/wayland-preview。因此实机预览哈希与原版发行包不同。游戏发出 Ctrl+8 请求后，副屏的采集程序显示独立窗口。音频通过 PipeWire 单独接入。视频不依赖浏览器选择主屏的整个桌面。升级 HDR 前先移除采集，再核对新预览兼容性。

capture/PV-Capture.sh 是离线安装入口。修改源码后在有编译器、XCB 与 XCB SHM 开发库、Pillow 和所需字体的构建环境运行 bash capture/build.sh。构建会重新生成安装器。发布前重新核对载荷与源码。

## 数据位置

主要诊断放在 ~/pv_logs。双屏可能同时保留主目录中的同一日志硬链接。应用自己的状态仍由对应应用管理。只读挂载不会阻止第三方程序尝试写游戏目录，需要写入的插件应单独配置本地数据目录。

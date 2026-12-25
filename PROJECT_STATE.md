# 实机基线 · 2026-12-23

## 2026-12-25 · 后续核对

[维护交接](HANDOFF.md) 汇总 LMK 工具、HDR 适配与 leonidaCN R4 的归档和验证范围。没有新的整机导出，以下 12 月 23 日的指纹保持原样。

换会话时先读这页，再读 [manifest.json](manifest.json)。清单中的路径相对于 ~/.local/share，SHA-256 记录当时实机内容。仓库中的安装器和新测试工具不属于这份实机清单。

## 已有证据

- PV-Export 1.0 导出包的 103 个归档文件校验通过。导出器跳过一个引导源码目录和一份 GameSub C 源码。没有复制容器或直接发布 ZIP。引导脚本根据之前交付的安装器整理。
- 官方启动器运行在 pengvin-steamos 容器内。当时 current 指向 1d6b2fc0e0f2-ac57edc6。只将这个编号用于比对。用户在官方启动器补齐组件后已能从游戏模式启动。确切缺少的组件未单独隔离。
- 双屏为 R6.6，controls 与 PV-Resolve 1.1 携带的修正版一致，LG 输入法包含 1.2 修订。游戏模式鼠标倍率为 100%。普通桌面和副屏的 KDE NumLock 值为 0。
- HDR 已获用户确认。目录 x71qn-r13.4 内 libX71QN.so 与 R13.5 发行版一致。实机 HardwareMonitor 清单为 1.6.0，库哈希以 5acffe 开头，与发行包中的 2b8913 不同。两者不要互相覆盖。
- GameSubPV 1.1.4 已获用户确认，含警用、歌词及双语修复。将上游 linux/pv/src/pv.c 的日志版本字符串由 1.1.4 还原为 1.1.2 后，文件哈希与实机相符。该比较只涉及这份源文件。XboxTriggers Linux 清单为 1.2.0。
- Ctrl+8 能显示预览。用户报告 OBS 画面和声音看起来正常，Chrome 改为沿用原资料后正常。尚未测量 XeSS FG 插入帧是否进入预览。普通桌面中文输入正常，副屏的多应用候选词仍需复测。
- Windows10 在 SteamOS 只读，PA 是挂载点下的游戏目录。此前两次修复不能单独证明损坏原因。保持只读，不向 PA 同步诊断。

## 接下来如何更新

先保留当前可用环境，用 --check 对照。若需要新证据，运行 --export，在本地核对输出再私下传递。记录用户实际看到的结果、测试场景和版本，独立更新指纹与文档。不能从配置存在推断功能已验证。新整合入口仅做过离线测试，尚未在全新 SteamOS 上从头装过。

## 2026-12-24 · 后续改动，待实测

用户提供的新版界面显示 DLSS 缺少 numpy，CPU priority 写入 /usr/local/libexec 失败。已根据公开镜像中的两个 unstable 提交核对助手和启动器。新增 [修复工具](installer/MAPPING.md)。尚未在用户主机部署。需要核对官方 DLSS 重试结果、实际运行记录和内核 ops。不要用此次仓库改动推断实机已更新。

## 2026-12-24 · 官方优先级目录映射

用户的两份 DMDE 截图都没有 /usr/local/libexec，offload/opt 为空。导出的 atomic-update-keep.conf 包含 systemd 单元、.d 和 .wants。已增加目录映射管理工具，未在用户系统执行。等待验证 /opt 实际挂载、官方开关、重启和原生游戏。

## 2026-12-24 · 统一入口

只分发 installer/PV-Manager.py。保留旧映射目录和桌面入口路径用于原位迁移，旧独立服务仅允许核对后移除。总入口 --manager，旧 --repair --remove 仍然只指向独立服务。离线测试不代表完成 SteamOS 真机验证。

容器依赖在实机通过。两次实机启动均因仅按 ST_RDONLY 判断可写而提前退出，尚未执行映射。已补充子卷检查与匿名文件探测。子卷实际状态、映射及官方开关仍需实测。

## 2026-12-25 · [PV-OBS 1.1](https://github.com/k7Ysh5A41/gta3-3-PengVIn-SteamOS-HDR-fix/tree/80420dd9fcb28dd7fcd0e9badc298cee751a272f/capture/pv-obs)

RX 6950 XT 双屏环境已收到使用者反馈，OBS 1.1 采集正常。暂未取得新版持续帧率、XeSS FG 逐帧覆盖率和内置 SDR 录像实测数据。原 manifest.json 记录旧窗口采集，保留为历史基线。

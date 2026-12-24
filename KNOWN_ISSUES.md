# 排查顺序

### Steam 显示正在启动，几秒后恢复开始游戏

先看 ~/pv_logs/PV-Native.log 和 PV-R13.log，核对 current、只读挂载和 Steam 属性。在官方启动器检查这次更新要求的组件。上一次补齐组件后已恢复。桌面容器与原生入口的运行环境不同，分别测试并记录结果。

### 副屏无信号、切换后只剩鼠标移动或音量键有效

如果控制窗口仍接收事件，尝试 Ctrl+Alt+Home 返回主屏。可回到普通桌面时用 --dual --reset 停用自动启动。保留 PV-LG-R6.6.log，核对系统更新、启动脚本和显示接口，先试用再常驻。不要反复启用不匹配的版本。

### HDR 目录名比发行版旧

保留 x71qn-r13.4 路径。独立比较 libX71QN.so、HardwareMonitor 和 pv-preview 的哈希。安装采集后 pv-preview 会变成调度脚本。

### Chrome 只能共享标签或看起来没有原资料

先从菜单完全退出已有 Chrome，再从副屏的采集入口启动。检查 Ctrl+8 是否显示 PengVIn Game。避免指定新的用户数据目录。若网站限制声音来源，选择单独的 PV Game Audio。预览为 1920×1080 SDR，不能凭主屏帧率判断是否含 XeSS FG。

### 副屏切换拼音正常但只输入字母

在副屏的 KDE 输入框关闭 Caps Lock，切换到拼音后输入 nihao，检查候选。分别记录普通桌面和副屏的结果。两处 KWin 与会话总线不同，主屏成功不能证明副屏正常。避免全局强制 GTK_IM_MODULE 和 QT_IM_MODULE。

### C 盘无法挂载

保留只读保护。检查 Windows 是否完整关机、卷是否休眠、检查服务是否拒绝挂载。不要强制读写。历史上的 chkdsk 修复记录不足以把原因归于某个系统、应用或重启操作。

### CPU priority 只读错误或缺少 NumPy

运行 [PV Manager](installer/MAPPING.md)。旧独立服务必须先用「移除旧独立服务」清理。日常 CPU 开关归官方 PV 管理。映射异常时不要强制卸载或直接删除 /opt 下的文件。容器依赖安装成功后，在官方启动器里重试图形组件。

若依赖通过后 pv-steamos-map.service 返回 1，单独用 --enable 重试，查看 ~/pv_logs/PV-Map-Failure.log。退出码本身无法确定挂载错误。

旧版提示「当前 /usr/local 可写」仅说明挂载未设置 ST_RDONLY。使用新版 --enable 核实子卷与实际目录。若明确提示允许创建匿名文件，先试官方 Turn on，不强行覆盖。

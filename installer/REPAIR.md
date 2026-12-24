# 现有安装 · NumPy 与 CPU priority

适用 /home/deck、UID 1000、x86_64 SteamOS，官方启动器在 pengvin-steamos 这个 Arch Distrobox 中。游戏通过 Steam 原生入口运行。没有必要重装 PV 或编辑已有的 Steam 快捷方式。

## 新版使用入口

当前修复脚本默认只处理依赖。推荐使用 [PV-Map](MAPPING.md) 让官方启动器管理 CPU priority。下文关于版本旧和不要点官方开关的提示仅适用于旧版独立服务。旧版独立服务现需明确传 --priority。

## 运行

退出游戏和官方启动器。在普通桌面的 Konsole 进入仓库目录后运行以下命令。不要在整条命令前加 sudo。

```bash
bash Install.sh --repair
```

也可单独下载 [PV-Repair.py](PV-Repair.py)，在下载目录运行 `python3 -IB PV-Repair.py`。以下选项也适用于这个独立文件。

| 参数 | 用途 |
|---|---|
| --deps | 只处理容器内的 DLSS 构建依赖 |
| --priority | 只部署或更新宿主机调度服务 |
| --check | 核对助手及依赖，可能启动现有 Distrobox，会写本地检查日志 |
| --status | 查看宿主机状态及最近一次原生游戏记录，不进容器 |
| --watch | 运行期间每 5 秒记录一次，最长 10 分钟，Ctrl+C 结束 |
| --remove | 只移除本工具的宿主机服务、套接字单元及助手副本，保留容器软件包和诊断日志 |

### 容器

在指定容器中检查 Python 实际能否导入 NumPy，检查已知构建依赖。缺项通过容器内的 pacman 安装。单包安装失败时，只有明确输入 YES 才继续容器整体升级，不更改 SteamOS 宿主机软件包。若 Rust 默认工具链不可用，脚本报告错误，不覆盖现有 rustup 设置。

完成后重新打开官方启动器，在 Graphics Components 中点 DLSS 的 Retry。实际模型下载、编译和组件校验由官方处理。NumPy 测试通过不能证明 DLSS 已装好或支持特定硬件。

### 宿主机

授权前确认本机 PV 来自信任的官方安装。脚本从 current 对应版本取出 pengvin-priority，在普通用户下检查文件与 version 输出。仅接受已核对的助手版本 a8c5a31389ff35ca。版本号和本地 SHA-256 用于兼容性和副本一致性检查，不能认证发布者。没有下载替代助手，也不会把用户可写的 current 直接用作系统服务路径。

需要管理员授权将该程序复制到 /var/lib/pv-steamos-priority 并登记 /etc/systemd/system 下的 pv-steamos-priority.socket 和 .service。该服务以系统权限按需启动，沿用上游 BPF、PERFMON、SYS_ADMIN 和 DAC_OVERRIDE 能力上限及隔离设置，可以加载内核调度器并调整 cgroup。仅在信任脚本和本机助手时授权。游戏保持普通用户权限。套接字归 UID 1000 所有，权限为 0600。脚本不会抢占其他调度器，也不会解锁系统分区、覆盖 /usr 或修改 C 盘。

**不要再用官方 CPU priority 按钮执行安装、更新或移除。** 上游版本检查固定读取 /usr/local/libexec/pengvin-priority。即使本地副本完全一致，启动器仍可能显示 Old 或提示更新。助手副本的更新和卸载使用本页的参数。上游改变接口后先复核再适配。遇到未知版本，脚本不会替换旧副本。必要时可用 --remove 停用本工具的服务。

## 实机验证

1. 重开 PV 并重试 DLSS。之后从 Steam 游戏模式进入游戏。按 Scroll Lock 到副屏桌面，在仓库目录执行 `bash Install.sh --repair --status`，或在独立文件目录执行 `python3 -IB PV-Repair.py --status`。
2. 查看 ~/pv_logs/PV-Repair.log。socket=True 只代表端点存在且权限符合预期。服务待命说明 systemd 正在监听。只有当次原生游戏日志出现 CPU priority: on，且游戏运行中 sched_ext=enabled、ops=pengvin 时，才有充分依据判定这次接入成功。线程 nice 和 policy 用于辅助排查，无法代替这两项证据。
3. 若没有 on，核对运行编号，查看系统服务日志 `journalctl -b -u pv-steamos-priority.service --no-pager -n 30`。游戏退出后调度器可恢复 disabled。容器若使用独立 PID 命名空间，官方服务会拒绝该容器内的游戏进程。优先测试原生入口。

安装时不主动加载调度器，首次使用仍可能因内核、BPF 权限或其他调度器冲突而失败。对照 [上游镜像提交](https://github.com/LloydNicholson/PengVIn/commit/46cf46abb348c6881ee5e1a53b1e6764a8a5bf50) 的 apps/pengvin-priority/src、apps/pengvin/src/priority.rs 和 crates/pengvin-linux/src/priority.rs，并复核了 [后续版本的构建依赖](https://github.com/LloydNicholson/PengVIn/blob/876533abfe11572b7c23f198577b97e49492f564/apps/pengvin/src/setup/nvidia.rs)。不保证所有未来版本均兼容。

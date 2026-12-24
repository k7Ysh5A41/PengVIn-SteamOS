# PV CPU 优先级映射

目标环境是普通 KDE 桌面、SteamOS deck 用户 UID 1000、独立挂载的可执行 /opt、只读 /usr/local。已做离线测试，尚未完成 SteamOS 真机重启、A/B 切换和游戏验证。

## 启用

退出 PV 游戏和启动器。在普通桌面用 Konsole 运行 `bash Install.sh --map`。单独下载 [PV-Map.py](PV-Map.py) 时用 `python3 -IB PV-Map.py`。不要给整条命令加 sudo。无参数首次运行会安装开始菜单入口「PV CPU 优先级映射」，不会自动挂载。选择「启用映射并开机自动挂载」，通过 Polkit 授权。

若提示旧独立服务，先退出游戏和 PV，运行 `bash Install.sh --repair --remove` 或旧文件的 `python3 -IB PV-Repair.py --remove` 再启用。旧服务和官方服务不能并存。容器缺少 NumPy 时单独用 `bash Install.sh --repair --deps`。

重新打开官方 PV，点击 **CPU priority → Turn on** 并按官方提示授权。以后通过官方 Turn on / Turn off 管理助手。映射工具不会替你授予官方助手权限。若容器中仍提示版本旧，在退出容器内应用后重新启动对应容器，再核对 /run/host 下的路径。

## 操作和验证

| 菜单功能 | 独立文件参数 | 效果 |
|---|---|---|
| 启用 | --enable | 建立映射、安装系统服务并启用开机挂载。已有官方安装时依据原有启用链接恢复监听 |
| 刷新状态 | --status | 查看挂载、开机链接、版本、官方套接字及调度器，写入 ~/pv_logs/PV-Map.log |
| 禁用 | --disable | 退出 PV 后停止官方监听、解除映射、取消开机挂载，保留数据和保护条件 |
| 彻底卸载 | --remove | 映射启用时先用官方 Turn off 移除官方组件，退出 PV 后再移除工具及专用目录，保留诊断日志 |

可从仓库运行 `bash Install.sh --map --status` 等等。直接 --status 不安装桌面入口。禁用期间不要操作官方按钮。更新工具时先禁用映射，再运行新版并重新启用。若某个进程仍占用目录，工具会拒绝强制卸载。退出相关程序后再试。

第一次启用后，先查「已挂载且来源一致」。官方 Turn on 后核对两个助手版本及监听状态。进入原生游戏后再看 sched_ext 是否 enabled、ops 是否为 pengvin，并核对本次 PV 游戏日志的 CPU priority: on。退出游戏后调度器可以恢复 disabled。重启及每次系统升级后复查，不能以开机链接存在代替实际挂载检查。

## 范围和故障处理

- root 管理的 /opt/pv-steamos-map/libexec 提供持久化数据。目录整体绑定到 /usr/local/libexec，允许官方先写 .new 再重命名。普通用户不获得写权限。
- 系统没有 libexec 时先在 /usr/local 挂只读 OverlayFS，使用 /run/pv-steamos-map/stub 提供空目录，不使用可写 upperdir。此时整个 /usr/local 的挂载视图会变化，已有内容来自原系统。若目录存在且为空，仅使用绑定。遇到已有内容、符号链接、嵌套挂载或不可执行的 /opt 时停止。
- pv-steamos-map.service 是一次性 systemd 服务，挂入 sockets.target.wants。官方 UID 1000 的 socket 和 service 通过 75-pv-map.conf 添加顺序和挂载条件。不会改写官方单元正文。开机不要求整个系统依赖映射成功，失败时查 `journalctl -b -u pv-steamos-map.service --no-pager -n 40`。
- 已提供的 SteamOS 保留清单覆盖 service、socket、其 .d 配置和 .wants 链接。没有修改更新保留清单。/opt 的跨版本保留、具体挂载传播和新内核兼容性仍需实机核实。
- 管理工具不下载或替换官方助手，不修改 Steam 入口、Windows 挂载和游戏文件。卸载只处理识别出的工具专用文件。用户菜单启动器在 ~/.local/share/PV-Map，系统服务执行 /opt 下的 root 副本。

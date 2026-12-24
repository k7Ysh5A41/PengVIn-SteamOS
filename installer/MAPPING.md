# PV Manager

单独下载 [PV-Manager.py](PV-Manager.py)，在 SteamOS 主屏普通 KDE 桌面进入下载目录，运行以下命令。不要给整条命令加 sudo。

```bash
python3 -IB PV-Manager.py
```

从仓库运行用 `bash Install.sh --manager`。首次启动在 KDE 菜单中登记「PV Manager · 系统与组件」，原 PV-Map 菜单会原位升级。只需一个下载文件。管理器在用户目录保留菜单运行副本，启用映射后会在 /opt 保留独立的 root 副本供开机使用。

## 依赖已通过，映射启动失败

关闭游戏和官方启动器，运行 `python3 -IB PV-Manager.py --enable`，仅重试映射，无需更新容器。失败时查看 `~/pv_logs/PV-Map-Failure.log`。管理器在回滚前读取该服务状态和最近 35 条日志，可能包含之前的启动记录。状态查询不会覆盖这份最近失败记录。若只需查看历史，可用 `--export`，能否看到之前的记录取决于日志保留和当前账号权限。

## 一键安装及修复

退出游戏和官方启动器。若菜单提示旧独立服务，先选择「移除旧独立服务」。该操作校验旧服务文件及助手哈希，不移除官方服务。再选择「一键安装及修复」。Konsole 会显示依赖检查和软件包确认。终端提示操作结束后按 Enter 返回菜单。

1. 在已有的 pengvin-steamos Arch Distrobox 中检查 NumPy、构建工具、Vulkan 和 Rust。只在该容器内执行 pacman。单包安装失败后只有输入 YES 才会尝试完整升级容器。Rust 工具链异常会报错。依赖失败时不会继续新增映射。
2. 通过 Polkit 授权安装目录映射。若已启用旧版映射，一键修复会先禁用再重新启用，可能需要两次授权。若取消第二次授权，请重新启用映射。容器中已安装的软件包不会回退。
3. 重开官方 PV，重试图形组件。需要时点 CPU priority 的 Turn on。日常使用官方 Turn on / Turn off。管理器不替你打开 CPU 优先级，不接管官方更新。若容器看到的版本仍然旧，退出容器内应用并重启对应容器后再查。

## 独立文件选项

| 参数 | 作用 |
|---|---|
| --fix | 一键修复依赖并启用开机映射 |
| --check / --deps | 检查或修复容器内的依赖，可能启动容器 |
| --enable / --disable | 单独启用或禁用映射和开机挂载，禁用保留官方助手数据 |
| --status | 显示 current 构建、官方监听、助手版本、挂载和最近一次运行记录 |
| --export | 导出当前状态和线程调度摘要至 ~/pv_logs/PV-Manager.log |
| --watch | 每 5 秒记录一次状态，最多 10 分钟，Ctrl+C 可停止 |
| --remove-legacy | 专门移除旧自制优先级服务 |
| --remove | 卸载映射及管理器入口，保留容器软件包、原下载文件和日志 |

常规操作复用 PV-Manager.log。最近一次映射启用错误单独保存在 PV-Map-Failure.log，成功后旧错误仍可能存在，请核对时间。没有自动上传。不要在映射禁用期间操作官方优先级按钮。卸载前先在映射已启用的情况下用 PV 官方 Turn off，退出游戏及启动器再卸载。若提示有其他进程占用，先退出占用程序再试。不要强制卸载。

## 实机核验

目标为 SteamOS 普通用户 deck，UID 1000，独立可执行的 /opt，以及只读的助手安装目录或其上级目录。先确认映射来源、官方 Turn on 后的两个助手版本以及监听状态。进入原生游戏后，查看本次运行编号、CPU priority: on 和内核状态 enabled、ops 为 pengvin。退出游戏后内核状态可恢复 disabled。未在用户机器验证开机挂载、系统升级和实际调度。

## 范围和故障处理

- 先检查实际安装位置。缺少 libexec 时检查 /usr/local，已有空目录时检查 libexec。挂载未标记只读时，核对同一设备上最近的 Btrfs 子卷 ro 属性。仍未证实只读时用 O_TMPFILE | O_EXCL 尝试创建无名空文件，成功就关闭并停止映射，不留下目录项。只有明确返回 EROFS 才继续。权限不足、空间不足和不支持探测均停止。判断依据记录在服务日志中。不切换系统读写状态。
- root 管理的 /opt/pv-steamos-map/libexec 提供持久化数据。目录整体绑定到 /usr/local/libexec，允许官方先写 .new 再重命名。普通用户不获得写权限。
- 系统没有 libexec 时先在 /usr/local 挂只读 OverlayFS，使用 /run/pv-steamos-map/stub 提供空目录，不使用可写 upperdir。此时整个 /usr/local 的挂载视图会变化，已有内容来自原系统。若目录存在且为空，仅使用绑定。遇到已有内容、符号链接、嵌套挂载或不可执行的 /opt 时停止。
- pv-steamos-map.service 是一次性 systemd 服务，挂入 sockets.target.wants。官方 UID 1000 的 socket 和 service 通过 75-pv-map.conf 添加顺序和挂载条件。不会改写官方单元正文。开机不要求整个系统依赖映射成功，失败时查 `journalctl -b -u pv-steamos-map.service --no-pager -n 40`。
- 已提供的 SteamOS 保留清单覆盖 service、socket、其 .d 配置和 .wants 链接。没有修改更新保留清单。/opt 的跨版本保留、具体挂载传播和新内核兼容性仍需实机核实。
- 管理工具不下载或替换官方助手，不修改 Steam 入口、Windows 挂载和游戏文件。卸载只处理识别出的工具专用文件。用户菜单启动器在 ~/.local/share/PV-Map，系统服务执行 /opt 下的 root 副本。

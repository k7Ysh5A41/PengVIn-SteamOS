PV 键位编辑器 1.0   |   PengVIn · SteamOS

首次安装
1. 在 SteamOS 桌面模式解压压缩包，打开 PV-Keys 文件夹。
2. 从 Steam 菜单选「退出 Steam」。在文件夹空白处右键，选「在终端中打开」，执行 bash Install.sh
3. 回到游戏模式，从库里的「非 Steam 游戏」打开「PV 键位编辑器」。不要为它启用 Proton。
游戏仍从原游戏入口打开。首次安装需要桌面模式，以后改键、搜索、备份与恢复都能在游戏模式里做。
无需联网、编译或管理员权限。需要系统 Python 3.11+、SDL2、Cairo、Pango 与中文字体。
多账号机器优先使用最近登录的账号。也可用 PV_STEAM_USER=账号数字目录名 bash Install.sh 指定。
不想自动登记入口可用 bash Install.sh --files-only，再按终端提示手动添加。bash Install.sh --verify 仅检查文件与运行库。

使用
先退出 PV 游戏，再打开编辑器。左、右切换分类，上、下选择动作，PageUp / PageDown 翻页。
键盘按 Enter 后直接按下新键，可录入鼠标左、中、右、侧键与滚轮。Esc 取消录入。要绑定 Esc，请按 F2 并在按键表里选。
鼠标点一行选中，点右侧「直接改键」后再按新键。点击按键表可直接选键。
F3 后按一个键可反查它的所有动作。F4 搜索中文、英文或键名，Enter 确认，Esc 清除筛选。搜索框支持系统提交的文本。
手柄十字键导航，A 打开按键表并确认，B 返回，Y 按键反查，左右扳机翻页，菜单键保存，视图键打开更多。选用 Steam Input 标准游戏手柄模板。
F5 或 Ctrl+S 保存，再按 Enter / A 确认。请等待出现「已保存」。下一次从原入口启动 PV 时生效。
F1 打开更多操作，Backspace 撤销一步，Delete 还原所选项。恢复上一次可取回保存前的键位。使用内置默认会让 PV 再次使用自身默认表。
普通键允许多个动作在不同情境下共用。编辑一个按键不会连带更改同键的其他动作。移动和半按键是特例，遵循 PV 的交换规则，先提示再执行。
同名动作后有数字时表示同一动作的多条绑定。按键后的 if、unless、!、^、@ 会保留。名称不明的情境操作会保留原始动作编号，中文名仅供辨认。
本工具编辑 PV 原生 RICO 键鼠表。手柄可操作编辑器，「映射」是手柄动作对应的键盘按键。实体手柄按键布局仍由 Steam Input 管理。RR 的 0 以及监控、模组的快捷键各自管理，可能优先拦截相同按键。
若游戏里原本关闭了键鼠输入，请先在 PV 的 Input 下启用 Keyboard and mouse。

配置与备份
优先只读识别 ~/.local/share/PengVIn/native-r3/launch.sh 使用的 --config 和 --profile，兼容带 RR 的启动行。没有 R3 时使用 XDG_CONFIG_HOME 或 ~/.config 下的 PengVIn/config.toml。
只改已选档案的 input.key_binds。每次写入先备份，原自定义键位文件保留。配置文件旁 bindings/pv-keys/ 下的键位与备份不可随意删除。
内置表优先读 RR 管理器本机源码中的 config/key-binds.rdr2.txt，找不到时使用随附的参考表。PV 其他版本可能有不同动作。已有键位文件则直接读取这个文件的动作。内联绑定按内联模式写回。
保存时会复查配置、档案和源文件；若外部程序修改过，选「更多 → 重新读取当前配置」后再编辑。异常日志在 ~/.local/state/PengVIn/PV-Keys.log。
安装只写独立程序目录 ~/.local/share/PengVIn/pv-keys、当前 Steam 账号的快捷方式及其备份。不会替换 PV、RR、HDR、双屏或启动脚本。
卸载前若要恢复默认按键，先在编辑器内选择恢复内置默认。退出 Steam 后在安装包文件夹运行 bash Uninstall.sh。保留正在使用的配置和备份。

许可
编辑器和附带源码遵循 GPL-3.0-or-later，见 LICENSE。app/defaults.txt 来自 PengVIn 仓库 config/key-binds.rdr2.txt。
https://github.com/LloydNicholson/PengVIn/tree/9293224623de3e6800214d2cdaad20cc475cdb5d
键位分类和中文显示由本工具提供。Steam 快捷方式与绘制代码改自同系列 PV Native R3 和 PV 更新器。

文件夹中的 Preview.png 是界面预览。app/defaults.txt 是随附的完整参考键位表，Windows 记事本可以打开。实际键位请从编辑器修改，不要直接修改安装包，否则安装时校验会失败。
开发者自测可在本文件夹中运行 python3 -B tests.py，使用临时用户目录和 SDL 虚拟显示。

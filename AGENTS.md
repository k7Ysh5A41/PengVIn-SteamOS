# 维护约定

接手现有环境时先读 [HANDOFF.md](HANDOFF.md)，再按下列约定核对历史基线。

1. 先读 PROJECT_STATE.md、KNOWN_ISSUES.md 和 manifest.json。文档描述历史实机，修改前核对当前版本。缺少关键信息时询问使用者，标清已验证、推测和待验证项。
2. 本仓库仅允许通过仓库拥有者 k7Ysh5A41 的已认证身份提交。推送前核实当前账号与仓库 owner 相同，作者和提交者均须归属该账号。不得借用机器人、改署名冒充、添加代提交者或强推。若身份不符，保留本地更改并说明。
3. 不提交原始导出包、日志、设备标识、卷 UUID、账号信息、个人配置、浏览器资料、游戏数据或整个容器。新诊断写 ~/pv_logs。Windows10 保持只读。
4. 只通过官方 PV 更新。不要恢复旧 RR 更新器和 xmem。不要把 current 改为固定版本。保留已有 Steam 条目、Chrome 资料、主屏 HDR、独立副屏和用户设置。
5. 修改后运行 bash Install.sh --verify、python3 -B keyboard/tests.py 和 python3 -B capture/audio_test.py。涉及采集时在隔离环境复测模拟窗口，涉及真机时记录硬件和复现条件。修改双屏文件同步 SHA256SUMS，修改键位编辑器同步其清单。不要用本地生成物覆盖实机指纹。
6. 更新 CHANGELOG.md、PROJECT_STATE.md 和对应说明。避免向用户主目录反复堆放历史安装文件。不得把未经验证的新安装流程写成实机成功结果。

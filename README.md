<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="MoteDeck：把电视遥控器变成 Windows 的快捷键和麦克风">
</p>

<p align="center">
  <a href="https://hzdavy.github.io/MoteDeck/"><img src="https://img.shields.io/badge/%E6%BA%90%E9%A1%B9%E7%9B%AE-hzdavy.github.io%2FMoteDeck-111111?style=flat-square&logo=githubpages&logoColor=FFFFFF" alt="源项目地址"></a>
  <a href="https://github.com/jackenHjk/JMoteDeck/releases/latest"><img src="https://img.shields.io/github/v/release/jackenHjk/JMoteDeck?style=flat-square&label=release&color=111111&labelColor=55534F" alt="最新版本"></a>
  <a href="https://github.com/jackenHjk/JMoteDeck/releases"><img src="https://img.shields.io/github/downloads/jackenHjk/JMoteDeck/total?style=flat-square&label=%E4%B8%8B%E8%BD%BD&color=111111&labelColor=55534F" alt="下载量"></a>
  <img src="https://img.shields.io/badge/Windows%2010%2F11-x64-111111?style=flat-square&labelColor=55534F" alt="平台">
  <a href="LICENSE.md"><img src="https://img.shields.io/github/license/jackenHjk/JMoteDeck?style=flat-square&label=license&color=111111&labelColor=55534F" alt="许可"></a>
</p>

欢迎通过 [Issues](https://github.com/jackenHjk/JMoteDeck/issues) 提交功能建议与 Bug 反馈，也欢迎直接提交 [Pull Request](https://github.com/jackenHjk/JMoteDeck/pulls)；原项目使用说明见[源项目帮助](https://hzdavy.github.io/MoteDeck/help/)。

> [!IMPORTANT]
> **JMoteDeck** 是 `jackenHjk` 从 [HZDavy/MoteDeck](https://github.com/HZDavy/MoteDeck) fork 的个人定制版，以源项目 **v0.4.4** 为合并基线，完整保留上游归属与 GPL-3.0 修改声明。本仓库负责发布定制版安装包与变更记录；软件内“源项目地址”一栏仍指向原作者官网。

### JMoteDeck 相对源项目的定制功能（完整清单）

> 以下只列本地定制、修复与新增；源项目 v0.4.0–v0.4.4 已合入的能力（关闭应用、聚焦输入框、组合动作基础、更新弹窗排版与缓存、符号下载系统代理、双模遥控器 BLE 优先识别、语音探测与电量补启动等）不计入本清单。

#### 蓝牙识别、配对修复与连接自愈

- 设备页把上游“检查更新”卡片改为“蓝牙服务”卡片，只反映 Windows 配对状态，并在异常时提供“修复连接”入口。
- 自动解绑修复只在“曾配对遥控 2 分钟内 4 次真实连接翻转”或“桥接连续 3 轮报告陈旧/重复 HID 宿主”时触发，远离、关机、单次重连、服务重启失败均不误触发。
- 配对修复改为“先扫描广播、扫到才解绑重配”；扫不到时如实报 `no_advertisement`，保留旧配对，不计失败、不重启服务、不提示删除重加。
- 手动修复若未改变配对不再写入 15 分钟长冷却，只触发 60 秒短节流；`broken_since` 跨服务/应用重启持久记录“已配对但身份未确认”，累计 30 秒即可触发自动修复。
- WinRT 枚举、解绑、广播扫描与配对全部加硬超时，并区分“枚举超时”和“确实没有设备”；配对命令成功即视为修复成功，旧配对已移除的阶段照常重启服务并自动打开蓝牙设置引导。
- 用 AEP `System.Devices.Aep.ContainerId` 与 PnP `System.Devices.ContainerId` 双摘要确认同一台遥控器；名称只做型号复核，绝不作为身份依据，多台同型号不会串线。
- 换用蓝牙 5.4 USB 适配器导致其中一个 ContainerId 变化时，仍把遥控器识别为同一台，不再误报 `no_candidate`；全程不保存蓝牙地址、不按名称盲选、不切换到别的物理遥控器。
- `unverified` 不再被当成修复成功，也不计入连续失败；AEP key 变化会报 `key_changed` 并附新 key 前缀，兜底原因 `capture_failed` 不触发自动解绑。
- Win10 默认蓝牙适配器返回 `None` 时不再中断接收，改用设备 key 派生的稳定摘要，并把 `radio_ambiguous` 归入“重启无法修复”，根治反复重启服务却始终连不上。
- 以“右下角电量组件是否显示”判断真实可用性：系统显示已连接但 GATT 电量迟迟不报时，假连接 3 秒内触发自动修复；未连接或超距仍保留 45 秒宽限，避免误删配对。
- 修复成功、验证超时、配对失败或扫不到广播都进入 5 分钟 `reconnect_followup` 监控；电量一出现即自动收尾，否则按 20 秒冷却最多 3 次自动重启服务。
- Windows 已断开但桥接快照仍写“已连接”时立即纠正状态并清掉陈旧电量；系统“已配对（未连接）”不再显示“连接中”，按钮改为“重新连接”。
- 真正连接成功时托盘弹出一次“用户名 已连接 · 电量 N%”气泡，3000ms 后消失，断开重连才重新武装，点击不再误跳“检查更新”。
- 服务停止期间由设置窗口只读 AEP 轮询接管，发现选中的遥控器 `connected=True` 即自动启动服务；20 秒节流且遥控器离开后重新武装，用户显式“关闭服务”仍被尊重。
- 回连后旧 HID 租约失效时自动重启服务并进入 5 分钟监控，同一回连只处理一次，无需点“修复连接”。
- 常驻 BLE 广播监听子进程匹配 `chromecast remote` 广播名或 HID 服务 `0x1812` + Google 公司 ID `0x00E0`，命中后 0.5 秒内写状态；服务停止即拉起，运行中打断 1/2/5/10 秒退避，2.5 秒仍未连上则重建连接，并按 2.5 秒安静期与 5 秒冷却去抖。
- 广播只监听已选中的型号并经身份摘要复核，不写原始蓝牙地址、不解绑、不配对，不会连到附近同型号别人的遥控器；AEP 回连或“立即重连”会唤醒链路并走经身份校验的 `retry` 控制帧。
- 程序长时间运行且遥控器长期未连接时，服务按独立“期望运行状态”在冷却期后自动拉起；广播监听子进程和 AEP 被动监视线程退出后由维护循环复活，用户显式停止仍优先。
- 侧栏新增蓝牙信号强度三格组件，真实 dBm 按 -90→0% / -40→100% 映射并在弱信号时变红；真值缺失时隐藏，而不是用假 80% 兜底。
- 弱信号下在手势分发前合并按键抖动边沿：同键 350ms 内重复 down/up 只产生一次动作（双击键保留 120ms 间隔），无抬起跟随的重复 down 丢弃，10 秒陈旧状态自动清理，并扩展到方向键等导航动作。
- 蓝牙候选诊断同时支持 Chromecast 语音遥控器，本机实测由 `no_candidate` 恢复为 `single_match`；适配器自身仍以“暂不支持”只展示不启用。
- 修复链路写入 `remote pairing repair: stage=... outcome=...` 日志，现场可直接定位失败阶段。

#### 按键与手势

- 在映射卡片上直接点击“单击 / 双击 / 长按”格，编辑面板会落到被点击的手势，不再固定回到单击。
- 长按栏新增鼠标左键、右键、X1、X2 的长按：按住约 0.55 秒后保持鼠标按下，遥控器松手即释放；这四项不出现在单击/双击栏。
- 录制鼠标路径的动作名称直接显示在按键卡片上，内部“录制鼠标路径：”前缀不再挤占窄卡片；编辑与保存仍用完整动作文本。

#### 鼠标路径录制与编辑

- 新增“录制鼠标路径”动作：可录制鼠标移动、左右键点击与等待延时，逐项编辑 X/Y 坐标、每段移动时长和等待时间并排序删除；按下映射键后在后台线程按录制顺序回放。
- 录制从按下“开始录制”时的鼠标位置起，每个采样到的新位置都作为独立移动步骤记录，左键点击按发生顺序落盘，不再压缩成“起点 + 终点”；单条容量提高到 4096 步，覆盖 30 秒采样。
- 录制时自动过滤 3px 以内手抖与长时间停留，抖动段和静止段只保留一条代表性坐标，真实移动与点击顺序保持完整。
- 扩展屏/副屏位于主屏左侧或上方时，Windows 虚拟桌面负坐标在录制、编辑输入与回放全链路保留，原正数配置继续兼容。
- 编辑已录制路径时按住 Shift 点击首尾行可选中区间并一次批量删除，撤销也只重置一次模型；批量更新期间不逐行触发动画，删除后不空白、不错位。
- 修复同名改步骤后“完成”置灰且保存不生效：步骤变更独立于显示文本置脏，模型对同名鼠标宏强制刷新并重新取最新注册表动作。
- 录制开始前只显示“开始录制”和结束方式提示，操作名、手动添加、步骤列表和底部确认按钮均隐藏，右上角关闭仍可用。
- 录制期间始终显示置顶的“正在录制”提示窗与“结束录制”按钮；结束后切到编辑界面，不与空闲态混淆。
- 步骤列表改为可局部增删的 `ListView`，编辑/移动/删除后保持滚动位置并增加过渡动画；插入动作落在选中行之后，数字输入改为紧凑无箭头样式，移动步明确标注 X/Y。
- 操作名称必填最多 12 字符并直接显示在按键卡片上，已保存路径可点“编辑路径”重新进入，关闭弹窗后还能再次打开。
- 放大的只是“编辑已录制路径”窗口；空闲/录制宿主保持紧凑，点“开始录制”后整个宿主窗口隐藏，只留置顶“结束录制”提示窗，结束后恢复宿主供编辑/确认。

#### 组合动作

- 组合动作可填写自定义备注，包含录制鼠标路径时自动以路径名作为备注。
- 鼠标路径改名会同步更新已保存组合动作，但用户手改过的备注不再被路径名覆盖。
- 组合动作弹窗与鼠标路径弹窗都能直接复用已保存的动作。
- 组合动作支持新增“录制鼠标路径”步骤，可在弹窗内录制/编辑命名路径并调整顺序；执行时在该步同步回放完整个路径再进入下一步。
- “切换到指定应用”也出现在组合动作弹窗的子动作目录里，复用同一个运行中程序选择器并保留应用族身份、显示名与放映中提示，无静默回退。

#### 用户页与多用户配置

- 在“语音”下方新增“用户”页，每只已配对遥控器对应一个可命名的用户槽，按键与语音修改仍按设备 key 分别保存。
- 按键页与语音页标题旁显示“当前方案：<用户名>”，未命名时显示“当前方案：默认”，随连接的遥控器自动切换。
- 用户页提供“按当前连接的遥控切换用户”开关且默认开启，只连着一只遥控且不是当前用户时自动切换到该用户的按键与语音方案。
- 每个用户新增“重新读取”按钮，二次确认后把当前软件里的按键映射与语音设置整份写入该用户的 `remote_settings`，不影响其它用户与当前选中遥控。
- 备份/导入入口集中到用户页，一份配置同时携带按键映射、语音配置与用户身份；导入他人配置必须二次确认，确认后写入当前用户的默认方案。
- 用户列表说明文字从卡片内部移到“用户列表”标题与卡片之间，不再被误认为某只遥控的说明。

#### 按应用切换

- 新增“切换到指定应用”动作，从当前运行的程序中按应用族选取目标并保存，不绑定文档名、窗口标题或 PID；Word/WPS 打开不同文件、同一应用多进程时仍切到用户选定的软件。
- 选择“放映中”提示后，PowerPoint/WPS 演示不论当前放映哪个文件都会定位并激活正在放映的窗口，不误切回编辑窗口；找不到目标时明确失败，不回退到别的程序。

#### 界面、安装包与归属

- 设备页顶部“当前设备”改为显示机型 + 唯一 key 前缀，多只同型号遥控器可直接区分。
- “修复连接”按钮只在异常且自动路径被冷却/失败次数/无当前设备挡住时才出现，正常连接时不再显示以免误导。
- WinUHid 虚拟键盘驱动包随安装包附带；上游只发布源码，本地在装有 WDK 的机器上按原样编译并把 DLL、驱动与签名文件放入构建目录。
- HID 辅助程序生成代际提升至 28 并重算源码摘要，避免升级后继续复用旧辅助程序。
- 本地正式候选包强制要求 `WinUHid.dll`，只有上游 CI 才可用 `MOTEDECK_ALLOW_MISSING_WINUHID` 在缺少预编译 DLL 时构建。
- 版本按“上游基线 + 本地递增位”命名，发布附件为 `MoteDeckSetup-<版本号>-unsigned.exe` 与同批 `SHA256SUMS.txt`。
- 关于页显示本仓库地址作为项目入口，原作者官网保留为“源项目地址”，并保留 GPL-3.0 §5(a) 所需的上游修改声明。

> [!NOTE]
> Motedeck是**完全开源，永久免费**的项目，理论上可以支持任何用键盘快捷键唤醒的输入法，与任何输入法无任何利益关联。

> [!Important]
> 本项目自身代码几乎全部由 AI 协助开发，可能存在疏漏，由此给您带来的不便敬请谅解。

MoteDeck 是一个以遥控器语音控制电脑为核心的 Windows 工具，支持**小米蓝牙遥控器 2 Pro**（RC003）、**小米蓝牙遥控器 2**（RC001）与 Google TV 款的**谷歌遥控器**（Chromecast；谷歌 TV 遥控器均为第三方生产，存在多个版本，不能保证所有版本都可以使用），通过按键映射与语音输入，把遥控器变成电脑的快捷键和麦克风；连接 OpenMexia 后还可用语音控制米家设备。

按键可以映射成键盘快捷键（可选驱动级注入）、鼠标操作或打开应用，同一按键的单击、双击、长按可以各设一个动作；语音键能触发输入法的语音快捷键，也能用本地 SenseVoice 模型离线识别成文字；连接 OpenMexia 后还能用一句语音开关整屋设备。

提供 Windows 10 / 11 x64 的桌面版本，单窗口四页设置界面（设备 / 按键 / 语音 / 用户），常驻通知区域并支持开机自启；安装包从本仓库 [Releases](https://github.com/jackenHjk/JMoteDeck/releases) 下载，未签名，首次运行按页面提示处理未就绪项即可。

程序全部在本机运行，不上传遥控器地址、按键记录、录音或个人数据。

**项目来源**：JMoteDeck 直接源自 [HZDavy/MoteDeck](https://github.com/HZDavy/MoteDeck)，以源项目 **v0.4.4** 标签为合并基线；源项目自身在 GPL-3.0 条件下基于 [`nijez/open-voice-bridge`](https://github.com/nijez/open-voice-bridge) 的 Windows 实现改造（历史仓库 [`ZSTDJan/windows-remote-mic-app`](https://github.com/ZSTDJan/windows-remote-mic-app)）。上游归属、改动范围与 GPL-3.0 §5(a) 修改声明见 [ATTRIBUTION.md](apps/windows/rc003/ATTRIBUTION.md)；其余第三方组件与上游项目的说明详见[致谢](#上游致谢)。

---

## 新增：支持小米蓝牙遥控器 2 与谷歌 TV 遥控器

<img src="./assets/readme/chromecast-support.svg" width="100%" alt="新增支持小米蓝牙遥控器 2 与谷歌 TV 遥控器：MoteDeck 0.1.9 起按键与语音都能用，欢迎测试">

0.1.9 起同时支持**小米蓝牙遥控器 2**（RC001）与 Google TV 款的**谷歌遥控器**（Chromecast）：设备页可以扫描、添加并选择它们，按键页与设备页会切换成对应遥控器的实物图和键位。小米蓝牙遥控器 2 与 2 Pro 的按键一致，语音按住话筒键录音、松手发送。

谷歌 TV 遥控器均为第三方生产，存在多个版本，不能保证所有版本都可以使用；遇到无法识别或按键对不上的版本，欢迎反馈到 [Issues](https://github.com/jackenHjk/JMoteDeck/issues)。

---

## 界面预览

<img src="docs/screenshots/device-overview.png" width="100%" alt="MoteDeck 设备页：已连接小米蓝牙遥控器 2 Pro，显示按键接收、遥控器服务、检查更新与诊断日志">

<p align="center">
  <img src="docs/screenshots/buttons-mapping.png" width="49%" alt="按键页：遥控器实物图与每个按键的单击、双击、长按动作">
  <img src="docs/screenshots/buttons-editor.png" width="49%" alt="按键页的编辑面板：为选中按键设置单击、双击、长按动作与注入方式">
</p>

<p align="center">
  <img src="docs/screenshots/voice-routing.png" width="49%" alt="语音页：虚拟音频、输出端点、麦克风权限与语音键配置">
  <img src="docs/screenshots/voice-keys.png" width="49%" alt="语音键配置：可调整顺序、单独停用多个语音键">
</p>

---

## 能做什么

- **按键映射**：方向、确认、返回、音量、菜单键可设为方向键、快捷键、鼠标操作、打开应用或 Quicker 动作；同一按键的单击、双击、长按可以各设一个动作。
- **语音输入**：按住遥控器语音键说话，文字直接落进当前输入框；录音源可以是遥控器自带话筒，也可以是电脑本机麦克风。
- **按应用切换**：为不同前台应用保存不同按键布局，切到该应用时自动生效，未配置的按键回落到全局映射。
- **驱动级注入**：每个按键可单独选择 `SendInput`、WinUHid 或 Interception；WinUHid 是推荐的可选驱动方案，长按和组合键更接近真实键盘手感。
- **米家设备联动**：和同作者的 [OpenMexia](https://github.com/HZDavy/OpenMexia) 连接后，按键动作里多出「米家设备」分组，可以直接开关灯、调亮度与色温。
- **配置管理**：复制、应用、重命名、删除配置副本，支持导出／导入；当前映射自动保存，应用条可以直接拖动排序。

---

## 联动 OpenMexia：用遥控器控制米家设备

<img src="./assets/readme/integration-banner.svg" width="100%" alt="联动 OpenMexia：MoteDeck 把遥控器按键变成设备指令，经本机回环 HTTP 交给 OpenMexia，由 OpenMexia 完成米家登录与设备控制">

已随 0.1.4 发布，配合同作者的智能家居控制中枢 [OpenMexia](https://github.com/HZDavy/OpenMexia)（0.1.11 及以上）使用：在沙发上按一下遥控器，就能开关灯、调亮度和色温，不必先走到电脑前。

分工保持清晰——MoteDeck 只负责「按键 → 指令」，米家登录、设备状态与通信全部由 OpenMexia 承担。两者通过本机回环 HTTP 通信（仅监听 `127.0.0.1`，每次启动随机 token 校验），MoteDeck 不会接触你的米家凭据，也不会上传任何设备数据。

- 覆盖范围：开关、亮度、色温、风速，以及 OpenMexia 里支持的自定义动作
- 配置方式：在「语音」页点「连接 OpenMexia」，按键页的动作下拉里就多出「米家设备」分组，选中「客厅灯 · 开灯」即完成绑定
- 语音控制：OpenMexia 连接后会多出一条专属语音键，按住说话、松手后由本机 SenseVoice 模型离线识别成文字交给 OpenMexia 执行；识别模型在「语音识别…」里按需安装（约 228MB，只下一次），不联网也不需要账号

---

## 原生支持 Vokie

<img src="./assets/readme/vokie-support.svg" width="100%" alt="原生支持 Vokie：MoteDeck 通过本机回环 TCP 把遥控器话筒的声音交给 Vokie 插件，由 Vokie 整理成文字后自动上屏">

Vokie 原生支持外接语音设备，MoteDeck 按它的插件协议做了适配，配套插件 [MoteDeck2Vokie](https://github.com/HZDavy/MoteDeck/tree/main/plugins/MoteDeck2Vokie) 当前版本为 0.2.1。装上之后，遥控器就是 Vokie 自己的语音设备：按住话筒键说话，音频由插件推进 Vokie 会话，松手后整理成完整文字再落进输入框。

**注意**：Vokie 本体升级到 2.0 版本后，原来的插件（0.1.5 及更早）无法使用，需要换成本次的 0.2.1。

- 不用再配虚拟声卡和模拟快捷键：插件与 MoteDeck 走本机回环 `127.0.0.1` 直连（随机端口 + 共享 token），控制指令和音频都从这里过
- Vokie 的语音模式会同步到 MoteDeck 的语音键配置，遥控器上按一下就能切换
- 插件按 Vokie 当前会话类型走：语音输入、旁听、翻译、语音指令、闪记各有各的通道，被拒时自动退回普通语音输入，不会出现「按了没反应」
- 安装：在 MoteDeck「语音」页点「下载插件」，或下载 [最新版 MoteDeck2Vokie-0.2.1.zip](https://github.com/HZDavy/MoteDeck/releases/latest/download/MoteDeck2Vokie-0.2.1.zip) 并装进 Vokie 的插件目录；在 Vokie 中启用插件后，从 MoteDeck「语音」页开启连接，插件会按保存的连接状态自动连接。

<img src="docs/screenshots/plugin-page.png" width="100%" alt="语音页的「外部应用程序支持」面板：Vokie 与 OpenMexia 两个外部程序入口，各有访问官网、下载和连接按钮">

<img src="./assets/readme/plugin-flow.svg" width="660" alt="插件语音通路总图：左边不开插件时走 CABLE Input、CABLE Output 到输入框，右边开插件后经本机回环 TCP 直连，短按只切换语音模式、长按才唤醒 Vokie 会话；下方是插件与 MoteDeck 的连接流程和语音键同步">

这是插件界面里的通路总图：左边是不开插件时的虚拟声卡链路，右边是开插件后的直连链路，下方是两者的连接与语音键同步流程。

---

## 语音是怎么走的

<img src="./assets/readme/voice-path.svg" width="100%" alt="语音通路示意：遥控器话筒进入 CABLE Input 输出端点，输入法从 CABLE Output 读取麦克风，文字落进当前输入框">

四段链路里只有两个地方需要你亲手选：MoteDeck 的「输出端点」选 `CABLE Input`，输入法里的麦克风选 `CABLE Output`。这两项选反了，麦克风就会“有声音但没文字”。

---

## 下载与安装

到本仓库 [Releases](https://github.com/jackenHjk/JMoteDeck/releases) 下载最新的 `MoteDeckSetup-<版本号>-unsigned.exe`；如需了解源项目说明，可访问 [源项目地址](https://hzdavy.github.io/MoteDeck/)。

当前正式版为 **0.4.72**（JMoteDeck，已合并源项目 v0.4.7 基线并保留本地定制）。直接下载 [MoteDeckSetup-0.4.72-unsigned.exe](https://github.com/jackenHjk/JMoteDeck/releases/download/v0.4.72/MoteDeckSetup-0.4.72-unsigned.exe)，或到[本版发布页](https://github.com/jackenHjk/JMoteDeck/releases/tag/v0.4.72)查看版本说明与后续更新。发布页同时提供 `SHA256SUMS.txt`，下载后可用 `Get-FileHash -Algorithm SHA256` 核对文件。

源项目最新正式版为 **0.4.7**，可从 [HZDavy/MoteDeck Releases](https://github.com/HZDavy/MoteDeck/releases) 获取；JMoteDeck 的定制改动与发布记录以本仓库为准。

需要 Vokie 插件时，下载[最新版 MoteDeck2Vokie-0.2.1.zip](https://github.com/HZDavy/MoteDeck/releases/latest/download/MoteDeck2Vokie-0.2.1.zip)，也可以直接在软件「语音」页的「外部应用程序支持」里点「下载插件」。

- 系统要求：64 位 Windows 10 1809 或更高版本。
- 双击安装包按提示安装，默认装到 `%LOCALAPPDATA%\MoteDeck`，并创建开始菜单与桌面快捷方式；之后从 Windows 设置 → 应用 → MoteDeck 卸载。
- 程序未签名，Windows 首次运行可能弹出 SmartScreen 提示，选择“更多信息 → 仍要运行”。请只从本仓库或官网下载。
- 完整的使用说明见 [使用说明](apps/windows/rc003/README.md)。

---

## 第一次使用

### 1. 连接遥控器

1. 先在 Windows 蓝牙设置里配对遥控器，再打开 MoteDeck。
2. 在“设备”页点“选择设备”，选中刚配对的遥控器并点“使用此设备”，然后点“启动服务”。
3. 按页面提示处理未就绪的项目，直到显示已连接。

### 2. 设置按键

在“按键”页选中遥控器上的按键，分别设置单击、双击或长按动作，点“完成”即保存。改完后按一次实体按键确认效果。

需要驱动级发送时，在“按键”页的“驱动管理”中安装推荐的 WinUHid，并为按键选择对应发送方式。建议 0.1.x 老用户卸载原有 Interception 驱动后改用 WinUHid；安装或卸载需要管理员授权。WinUHid 不接管物理键盘，但反作弊兼容性仍以具体游戏规则为准。

### 3. 设置语音输入

以下是虚拟声卡接入方式；使用 Vokie 插件直连时无需配置虚拟声卡和模拟快捷键，按[原生支持 Vokie](#原生支持-vokie)中的步骤操作即可。

1. 在“语音”页安装虚拟音频组件。MoteDeck 的“输出端点”选 `CABLE Input`，输入法的麦克风选 `CABLE Output`。
2. 核对 MoteDeck 里的「语音按键」与输入法里设置的语音快捷键一致；自动读取失败时可以手动录入。搜狗、微信、豆包、Vokie 等带语音快捷键的输入法都可以这样接。
3. 先在**记事本**里用电脑键盘试一次这个快捷键，确认能唤起语音输入；再把光标留在输入框里，用遥控器说话。微信和豆包输入法也可以从“设备”页的“快速配置”开始设置。

---

## 从源码运行

需要 Python 3.12（Windows x64）。

```powershell
Set-Location apps/windows/rc003
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
.\.venv\Scripts\python.exe -m motedeck --settings
```

构建、测试和发布流程见 [开发文档](apps/windows/rc003/DEVELOPMENT.md)。

---

## 检查更新

“设备”页的“检查更新”只查询本仓库 [HZDavy/MoteDeck](https://github.com/HZDavy/MoteDeck) 的 GitHub Releases。启动后每天最多自动检查一次；下载由你手动触发，**不会自动运行下载文件或覆盖当前安装**，保存到桌面后请先完全退出 MoteDeck，再手动运行新下载的安装包。

---

## 隐私与安全

- 遥控器地址、按键记录、录音、配置和日志都只保存在本机 `%LOCALAPPDATA%\MoteDeck`，不会上传到项目服务器。
- 检查更新只向 GitHub 请求公开发布信息，不发送本机数据。
- 关闭设置窗口默认只是隐藏到通知区域；需要结束时右键通知区域图标并选择“完全退出”。
- 自定义按键映射需要一次管理员授权安装本机权限助手；取消后自定义映射不会生效。普通按键和语音不受影响。

---

## 关于名字

MoteDeck 由 Mote（远程、轻巧）和 Deck（控制面板）组成。

---

## 交流与反馈

- 问题与建议：[GitHub Issues](https://github.com/HZDavy/MoteDeck/issues)
- 官网：[hzdavy.github.io/MoteDeck](https://hzdavy.github.io/MoteDeck/)

---

## 贡献者

不管是提 issue 报告问题、提建议，还是改代码、写文档、做设计、帮忙测试，都算贡献。感谢每一位帮过忙的人：

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/Ultraw"><img src="https://avatars.githubusercontent.com/u/25666456?v=4&size=80" width="80px" height="80px" alt="Ultraw"/><br /><sub><b>Ultraw</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3AUltraw" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/vermouth587"><img src="https://avatars.githubusercontent.com/u/50365488?v=4&size=80" width="80px" height="80px" alt="vermouth587"/><br /><sub><b>vermouth587</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Avermouth587" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/Auwuwu"><img src="https://avatars.githubusercontent.com/u/118379970?v=4&size=80" width="80px" height="80px" alt="Foodooo"/><br /><sub><b>Foodooo</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3AAuwuwu" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/SONNY-SUN-331"><img src="https://avatars.githubusercontent.com/u/279549537?v=4&size=80" width="80px" height="80px" alt="Sonny Sun"/><br /><sub><b>Sonny Sun</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3ASONNY-SUN-331" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/kumu-ze"><img src="https://avatars.githubusercontent.com/u/195470117?v=4&size=80" width="80px" height="80px" alt="枯木泽"/><br /><sub><b>枯木泽</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Akumu-ze" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/yunxiujun"><img src="https://avatars.githubusercontent.com/u/72745658?v=4&size=80" width="80px" height="80px" alt="yunxiujun"/><br /><sub><b>yunxiujun</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Ayunxiujun" title="Bug reports">🐛</a> <a href="#ideas-yunxiujun" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/lyxc135"><img src="https://avatars.githubusercontent.com/u/100792424?v=4&size=80" width="80px" height="80px" alt="lyxc135"/><br /><sub><b>lyxc135</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Alyxc135" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/creasting"><img src="https://avatars.githubusercontent.com/u/48618471?v=4&size=80" width="80px" height="80px" alt="creasting"/><br /><sub><b>creasting</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Acreasting" title="Bug reports">🐛</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/cnjingrui"><img src="https://avatars.githubusercontent.com/u/39755035?v=4&size=80" width="80px" height="80px" alt="cnjingrui"/><br /><sub><b>cnjingrui</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Acnjingrui" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/shaofengye"><img src="https://avatars.githubusercontent.com/u/14912408?v=4&size=80" width="80px" height="80px" alt="shaofengye"/><br /><sub><b>shaofengye</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Ashaofengye" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/Echo009"><img src="https://avatars.githubusercontent.com/u/24402043?v=4&size=80" width="80px" height="80px" alt="Echo009"/><br /><sub><b>Echo009</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3AEcho009" title="Bug reports">🐛</a> <a href="#ideas-Echo009" title="Ideas, Planning, & Feedback">🤔</a> <a href="https://github.com/HZDavy/MoteDeck/commits?author=Echo009" title="Code">💻</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/leophegorse"><img src="https://avatars.githubusercontent.com/u/152304465?v=4&size=80" width="80px" height="80px" alt="leophegorse"/><br /><sub><b>leophegorse</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Aleophegorse" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/amea13"><img src="https://avatars.githubusercontent.com/u/64626069?v=4&size=80" width="80px" height="80px" alt="Amea White"/><br /><sub><b>Amea White</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Aamea13" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/a199772"><img src="https://avatars.githubusercontent.com/u/56496416?v=4&size=80" width="80px" height="80px" alt="a199772"/><br /><sub><b>a199772</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Aa199772" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/startsnewlife"><img src="https://avatars.githubusercontent.com/u/61904869?v=4&size=80" width="80px" height="80px" alt="Maya"/><br /><sub><b>Maya</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Astartsnewlife" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/alonespores"><img src="https://avatars.githubusercontent.com/u/38136877?v=4&size=80" width="80px" height="80px" alt="alonespores"/><br /><sub><b>alonespores</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Aalonespores" title="Bug reports">🐛</a> <a href="#ideas-alonespores" title="Ideas, Planning, & Feedback">🤔</a> <a href="#userTesting-alonespores" title="User Testing">📓</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/p2o521"><img src="https://avatars.githubusercontent.com/u/25809955?v=4&size=80" width="80px" height="80px" alt="p2o521"/><br /><sub><b>p2o521</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Ap2o521" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/rinceyuan"><img src="https://avatars.githubusercontent.com/u/6132902?v=4&size=80" width="80px" height="80px" alt="Rince Yuan"/><br /><sub><b>Rince Yuan</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Arinceyuan" title="Bug reports">🐛</a> <a href="https://github.com/HZDavy/MoteDeck/commits?author=rinceyuan" title="Code">💻</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/ZiChu365"><img src="https://avatars.githubusercontent.com/u/319907147?v=4&size=80" width="80px" height="80px" alt="ZiChu365"/><br /><sub><b>ZiChu365</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3AZiChu365" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/AndydevCn"><img src="https://avatars.githubusercontent.com/u/65384708?v=4&size=80" width="80px" height="80px" alt="Andy"/><br /><sub><b>Andy</b></sub></a><br /><a href="#ideas-AndydevCn" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/huguochen"><img src="https://avatars.githubusercontent.com/u/30554404?v=4&size=80" width="80px" height="80px" alt="hgc"/><br /><sub><b>hgc</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Ahuguochen" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/Atange2023"><img src="https://avatars.githubusercontent.com/u/132559702?v=4&size=80" width="80px" height="80px" alt="Atange2023"/><br /><sub><b>Atange2023</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3AAtange2023" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/360686531"><img src="https://avatars.githubusercontent.com/u/43776335?v=4&size=80" width="80px" height="80px" alt="bytewrench"/><br /><sub><b>bytewrench</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3A360686531" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/ratup-top"><img src="https://avatars.githubusercontent.com/u/6466879?v=4&size=80" width="80px" height="80px" alt="Aaron Huang"/><br /><sub><b>Aaron Huang</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Aratup-top" title="Bug reports">🐛</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/hszy23"><img src="https://avatars.githubusercontent.com/u/362530892?v=4&size=80" width="80px" height="80px" alt="hszy23"/><br /><sub><b>hszy23</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Ahszy23" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/wy3102820030802"><img src="https://avatars.githubusercontent.com/u/99575200?v=4&size=80" width="80px" height="80px" alt="XIANYU"/><br /><sub><b>XIANYU</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Awy3102820030802" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/v091154213-crypto"><img src="https://avatars.githubusercontent.com/u/228215500?v=4&size=80" width="80px" height="80px" alt="v091154213-crypto"/><br /><sub><b>v091154213-crypto</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Av091154213-crypto" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/tcyldw-bot"><img src="https://avatars.githubusercontent.com/u/352014780?v=4&size=80" width="80px" height="80px" alt="tcyldw-bot"/><br /><sub><b>tcyldw-bot</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Atcyldw-bot" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/yannicpan"><img src="https://avatars.githubusercontent.com/u/56973176?v=4&size=80" width="80px" height="80px" alt="yannicpan"/><br /><sub><b>yannicpan</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3Ayannicpan" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="12.5%"><a href="https://github.com/D3530L"><img src="https://avatars.githubusercontent.com/u/114880358?v=4&size=80" width="80px" height="80px" alt="D3530L"/><br /><sub><b>D3530L</b></sub></a><br /><a href="https://github.com/HZDavy/MoteDeck/issues?q=author%3AD3530L" title="Bug reports">🐛</a></td>
    </tr>
  </tbody>
  <tfoot>
    <tr>
      <td align="center" size="13px" colspan="8">
        <img src="https://raw.githubusercontent.com/all-contributors/all-contributors-cli/1b8533af435da9854653492b1327a23a4dbd0a10/assets/logo-small.svg">
          <a href="https://all-contributors.js.org/docs/en/bot/usage">Add your contributions</a>
        </img>
      </td>
    </tr>
  </tfoot>
</table>

<!-- markdownlint-restore -->
<!-- prettier-ignore-end -->

<!-- ALL-CONTRIBUTORS-LIST:END -->

---

## 开源与许可

代码按 [GPL-3.0-only](LICENSE.md) 发布；第三方组件和素材按各自的许可与授权使用，见 [第三方说明](THIRD_PARTY_LICENSES/README.md) 与 [素材授权](ASSET_LICENSES.md)。

本项目为个人学习交流用途，非官方软件，与小米／米家官方无任何关联，也未获其授权或背书。所用接口来自公开资料与开源项目，可能随固件或系统更新变化。请在符合当地法律法规和软件许可的前提下使用。

---

<details>
<summary>开发与技术资料</summary>

- Windows 客户端的运行、构建与技术说明：[开发文档](apps/windows/rc003/DEVELOPMENT.md)
- 元素导航的独立项目 OrthoFocus：[项目说明](apps/windows/orthofocus/README.md)

</details>

---

## 上游致谢

Windows 客户端（MoteDeck）在 GPL-3.0 条件下基于 [`nijez/open-voice-bridge`](https://github.com/nijez/open-voice-bridge) 改造，Windows 实现的历史仓库为 [`ZSTDJan/windows-remote-mic-app`](https://github.com/ZSTDJan/windows-remote-mic-app)。感谢原作者的贡献，完整归属说明见 [ATTRIBUTION.md](apps/windows/rc003/ATTRIBUTION.md)。

小米蓝牙遥控器 2（RC001）的实现，以及小米蓝牙遥控器 2 / 2 Pro 的型号判断（先按蓝牙名匹配，再读 GATT `0x2A24`），参考了 [`GetSayAll/remote-mic-app-windows`](https://github.com/GetSayAll/remote-mic-app-windows)（SayAll Windows 版），由 [Echo](https://github.com/HD838A) 提交（PR #7）。感谢他的公开实现。

元素导航与上游的独立项目 [`ZSTDJan/orthofocus`](https://github.com/ZSTDJan/orthofocus)（GPL-3.0-only）共源，两边使用同一套导航源码，导出快照与来源记录见 [OrthoFocus 项目说明](apps/windows/orthofocus/README.md)。感谢上游对 OrthoFocus 的维护。

一个可选的驱动级注入后端是第三方项目 [Interception](https://github.com/oblitum/Interception)（作者 [oblitum / Francisco Lopes](https://github.com/oblitum)）：使用的是官方发布包里未修改的 `interception.dll` 与 `install-interception.exe`（由官方安装程序安装原版驱动），按 LGPL-3.0 用于非商业用途，许可与校验信息见 [第三方说明](THIRD_PARTY_NOTICES.md)。新用户建议优先使用下文的 WinUHid。

推荐的驱动级注入后端是第三方的虚拟 HID 驱动 [WinUHid](https://github.com/cgutman/WinUHid)（作者 [cgutman / Cameron Gutman](https://github.com/cgutman)，MIT 许可）：它把上报的按键变成真实的 HID 设备，长按、组合键和部分不认 `SendInput` 的程序都能用。上游只发布源码，构建脚本在装有 Windows Driver Kit 的机器上按原样编译一次，随包附带的 `WinUHid.dll` 与驱动包未做任何修改；驱动绑定 `Root\WinUHid` 设备，安装与卸载只在设置页由你手动点击并确认 UAC，没装驱动时自动回落到 `SendInput`。

离线语音识别用 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)（Apache-2.0，随包附带并内置 ONNX Runtime）跑 [SenseVoice](https://github.com/QwenAudio/SenseVoice)（MIT，阿里通义实验室）的模型；模型不随包分发，只在用户点击安装时下载，转换后的模型文件由 [csukuangfj](https://github.com/csukuangfj) 提供。

<table>
  <tr>
    <td width="116" align="center"><a href="https://github.com/nijez"><img src="https://avatars.githubusercontent.com/u/46086777?v=4" width="64px;" alt="nijez"/><br /><sub><b>nijez</b></sub></a><br /><sub>open-voice-bridge</sub></td>
    <td width="116" align="center"><a href="https://github.com/ZSTDJan"><img src="https://avatars.githubusercontent.com/u/166355097?v=4" width="64px;" alt="ZSTDJan"/><br /><sub><b>ZSTDJan</b></sub></a><br /><sub>windows-remote-mic-app</sub></td>
    <td width="116" align="center"><a href="https://github.com/HD838A"><img src="https://avatars.githubusercontent.com/u/126734171?v=4" width="64px;" alt="Echo"/><br /><sub><b>Echo</b></sub></a><br /><sub>remote-mic-app-windows</sub></td>
    <td width="116" align="center"><a href="https://github.com/oblitum"><img src="https://avatars.githubusercontent.com/u/1269815?v=4" width="64px;" alt="oblitum"/><br /><sub><b>oblitum</b></sub></a><br /><sub>Interception</sub></td>
    <td width="116" align="center"><a href="https://github.com/cgutman"><img src="https://avatars.githubusercontent.com/u/2695644?v=4" width="64px;" alt="cgutman"/><br /><sub><b>cgutman</b></sub></a><br /><sub>WinUHid</sub></td>
    <td width="116" align="center"><a href="https://github.com/k2-fsa"><img src="https://avatars.githubusercontent.com/u/71431748?v=4" width="64px;" alt="k2-fsa"/><br /><sub><b>k2-fsa</b></sub></a><br /><sub>sherpa-onnx</sub></td>
    <td width="116" align="center"><a href="https://github.com/QwenAudio"><img src="https://avatars.githubusercontent.com/u/167062371?v=4" width="64px;" alt="QwenAudio"/><br /><sub><b>QwenAudio</b></sub></a><br /><sub>SenseVoice</sub></td>
    <td width="116" align="center"><a href="https://github.com/csukuangfj"><img src="https://avatars.githubusercontent.com/u/5284924?v=4" width="64px;" alt="csukuangfj"/><br /><sub><b>csukuangfj</b></sub></a><br /><sub>SenseVoice 模型</sub></td>
  </tr>
</table>

> JMoteDeck **0.4.72** 是基于源项目 `HZDavy/MoteDeck` v0.4.7 合并本地定制的构建。保留设备页「蓝牙服务」卡片、手动/自动配对修复与 Chromecast 身份确认修复；「已连接但无电量」3 秒内自动修复，修复后全自动监控重连并重启服务；服务停止期间遥控器回连自动拉起服务，无需手动点「启动服务」；按物理按键合并抖动边沿，弱信号下一次按键只翻一页；系统「已配对（未连接）」不再误显示连接中；侧栏新增蓝牙信号强度组件。新增「用户」页管理多只遥控各自独立的按键与语音方案，按键/语音页标题显示当前用户；按键与语音备份/导入统一到用户页，一份配置携带用户身份，跨用户导入必须二次确认。「录制鼠标路径」支持完整轨迹、微抖动过滤、多屏负坐标、Shift 选首尾批量删除与撤销，录制窗口紧凑、编辑窗口放大；组合动作支持备注、复用已保存动作与鼠标路径改名同步；点击映射卡片的单击/双击/长按格可直接落到该触发器，卡片直接显示保存的鼠标路径名与组合动作备注；语音配置档案改用「遥控器话筒 / 电脑麦克风」说明，用户页标题与说明改为基线对齐；鼠标路径独立窗口按安全边距居中且可拖动，已保存组合动作可在编辑面板直接打开编辑。本版把用户页「重新读取」改为「保存当前配置」并在保存后刷新设备列表，消除「待重新读取」误解；展开动作分类后立即可点，修复偶发点击「组合动作」不弹窗；组合动作底部新增常驻「选择已保存的动作」入口，载入后可在上方直接修改或确定，取消按钮可正常关闭；鼠标路径弹窗改为「创建新方案 / 选择已保存的方案」左右等高卡片，主按钮改为「开始录制新的方案」；组合动作目录兜底补齐引擎支持的全部单一动作（含聚焦输入框与 Quicker）。本版修复用户页导入/导出配置因 Qt 6 文件对话框属性变化而点了没反应的问题，并让「选择设备」弹窗在后台读取或切换卡住时也能随时关闭；本版进一步修复「使用此用户」切换失败被静默吞掉的问题，用户页会直接显示失败原因，语音键配置按遥控器独立保存并随当前用户切换。0.4.72 修复无历史遥控回连时服务反复自动重启，手动关闭服务后必须再次点击「启动服务」才启动，语音输出端点保存失败提示按真实原因区分，并避免遥控语音模式误打开系统默认麦克风。安装包内置 WinUHid 虚拟键盘驱动包，并已整合上游 0.4.0–0.4.7 的关闭应用、聚焦输入框、组合动作、更新弹窗排版与缓存、谷歌遥控器符号下载系统代理适配、语音/电量开机恢复与双模遥控器 BLE 优先识别。发布附件为 `MoteDeckSetup-0.4.72-unsigned.exe`。详见 [CHANGELOG](apps/windows/rc003/CHANGELOG.md)。

<div align="center">

<img src="assets/banner.jpg" alt="workstation-net-kit 跨平台工作站桌面" width="100%" />

# workstation-net-kit

**macOS / Linux / Windows 工作站巡检、单台紧急修复与多设备联动**

[![CI](https://github.com/wchange77/workstation-net-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wchange77/workstation-net-kit/actions/workflows/ci.yml)
![系统](https://img.shields.io/badge/系统-macOS%20%7C%20Linux%20%7C%20Windows-38bdf8?style=flat-square)
![依赖](https://img.shields.io/badge/依赖-Python%203.9%2B%20纯标准库-a78bfa?style=flat-square)
![全局TUN](https://img.shields.io/badge/全局%20TUN-关闭-f472b6?style=flat-square)
![协议](https://img.shields.io/badge/License-MIT-34d399?style=flat-square)

[English README](README.md) · [19 个实操避坑记录](docs/PITFALLS.md) · [架构说明](docs/ARCHITECTURE.md) · [ProxyBridge 与 Antify](docs/PROXYBRIDGE_ANTIFY.md) · [VPS 分流指南](docs/VPS_SPLIT_GUIDE.md) · [隐私自检](docs/PRIVACY_CHECKLIST.md)

</div>

---

## 获取当前版本

从 [GitHub Releases](https://github.com/wchange77/workstation-net-kit/releases/latest) 下载对应系统的压缩包，用同页的 `SHA256SUMS.txt` 核对后解压到新目录。保留安装目录，不要把一台机器的个人配置复制到另一台。各平台均需 Python 3.9 或更新版本。

| 系统 | 启动方法 |
| --- | --- |
| Windows x64 | 解压整个包，运行 `WardWidget.exe`。需要 WebView2 Runtime。不要单独拿走 exe。 |
| Apple 芯片 Mac（macOS 13+） | 打开 `WardWidget.app`。这是本机构建签名，未经 Apple 公证；如系统不接受，请按下方源码步骤自行构建。Intel Mac 也请使用源码。 |
| Ubuntu / Linux | 在解压目录运行 `./widgets/linux/install-linux-widget.sh --launch`。需 GTK3、PyGObject、Cairo、WebKitGTK 4.1 的 Python 绑定和 C 编译器（立体材质）。 |

鼠标放上屏幕顶部的**灵动岛胶囊**（右上角趴着迷你形象）或悬停/点击托盘图标，即可向下展开带阻尼液柱的暖纸/暖炭状态窗；点击固定，移出自动收起。点**设置 → 配置向导**即可使用内置 **100% 本地对话式「巡线助手」**（无需 API、无需命令行）：自动体检本机环境与远控软件，支持直接粘贴 `hysteria2://`、`vless://`、`ss://`、`trojan://` 分享链接、Clash YAML 或一键导入已有配置，缺核心时从官方源自动安装 `mihomo`，并在对话中走 60 秒自动回滚保护开启系统代理与实测出口。首页的连接、液柱状态、一键明暗切换与单台修复一步直达。源码另含 [角色与界面制作 Skill](skills/companion-ui-studio/SKILL.md)，也可单独下载；使用产品不需要安装 Skill。

**想先试用？** 在源码目录运行 `python -B tests/preview_widget.py --compare ward.local.html`，打开生成的网页，选「设备」演练一次单台修复。真实部署请看 [四设备配置和恢复指南](docs/DEVICES.zh-CN.md)。

Windows 已有旧版时，可用[独立试用方式](docs/WINDOWS-TRIAL.zh-CN.md)并排体验，不要直接覆盖。

## 这个仓库解决什么问题

在同一台电脑上同时使用 **Tailscale + 自建 VPS（`mihomo`）+ 按应用代理（`Antify` / `ProxyBridge`）+ 远程桌面 + AI 编程工具** 时，常见问题是全局 TUN 与 Tailscale / 局域网冲突、代理重启瞬间泄漏真实 IP、远控被代理拖断。

本工具箱按**单机独立**方式部署，每台电脑互不依赖，个人节点和密码只保存在本机 `~/.config/workstation-net-kit/`，不进 Git：

- **不开全局 TUN**：局域网、Tailscale、SSH、远程桌面全部走物理网卡直连。
- **Fail-Closed 分流**：本机 `mihomo`（`127.0.0.1:7897`，`mode: rule`，`ipv6: false`）把 AI / Google 流量固定到指定 VPS 组且严禁 `DIRECT` 兜底；UDP 443（QUIC）和 STUN 置顶拦截；所有 `IP-CIDR` 排在受保护域名之后。
- **顽固应用单独代理**：macOS 14+ 用 Antify（`HTTP` 上游 + Kill Switch），Windows 用 `ProxyBridge_CLI` 开机任务，Linux 用 ProxyBridge eBPF。
- **60 秒自动回滚**：`wnk apply --fuse 60` 修改系统代理前先检查端口监听与远控白名单回读，60 秒内未从新终端或新 SSH 确认就自动还原。
- **三平台原生桌面萌宠与首次向导**：提供 macOS（SwiftUI）、Linux（GTK3 + Cairo）和 Windows（WPF）单实例悬浮萌宠小组件，以及离线网页浮窗（`wnk widget --app`）。点猫猫展开，常用操作就在窗内。在同窗的「设置 → 配置向导」，新电脑可直接查看 Tailscale / mihomo / Antify / ProxyBridge / VPS 节点是否就绪并走官方源一键安装。

---

## 怎么开始（按顺序做完 4 步）

### 第 1 步：克隆仓库、检查环境并初始化

新电脑如果还没装 `Tailscale`、`mihomo`、`Antify` 或 `ProxyBridge`，可以先跑 `wnk doctor`（或点桌宠的「设置 → 配置向导」），按提示用 `wnk install <组件>` 从官方源安装。引导脚本只生成本机 `machine.json` 和预览文件，**不会修改当前正在使用的网络设置**。

**macOS（14+）**
```bash
git clone https://github.com/wchange77/workstation-net-kit.git
cd workstation-net-kit
./bootstrap/setup-macos.sh --name macbook --remote-desktop sunlogin
wnk doctor --pretty
# 全新电脑可一键走官方源安装缺失组件：
wnk install tailscale && wnk install mihomo && wnk install antify
```

**Linux（Ubuntu / Debian）**
```bash
git clone https://github.com/wchange77/workstation-net-kit.git
cd workstation-net-kit
./bootstrap/setup-linux.sh --name linux-box --remote-desktop sunlogin
wnk doctor --pretty
```

**Windows（10 / 11 PowerShell）**
```powershell
git clone https://github.com/wchange77/workstation-net-kit.git
cd workstation-net-kit
.\bootstrap\setup-windows.ps1 -Name win-pc -RemoteDesktop sunlogin
# 后续命令统一使用 .\bin\wnk.cmd
.\bin\wnk.cmd doctor --pretty
.\bin\wnk.cmd install tailscale
```

### 第 2 步：配置你自己的 VPS 节点（仅存本机）

- **最省事（图形向导）**：运行 `wnk widget --app --open-setup`（或在桌宠面板选择「设置 → 配置向导」），填完后自动以 `0600` 权限写进本机 `~/.config/workstation-net-kit/vps-nodes.yaml` 并生成预览配置，绝不进 Git。
- **全新命令行配置**：复制节点模板，填入你自己的 VPS 地址和密码后渲染：
  ```bash
  cp templates/vps-nodes.example.yaml ~/.config/workstation-net-kit/vps-nodes.yaml
  wnk render \
    --config ~/.config/workstation-net-kit/machine.json \
    --nodes-file ~/.config/workstation-net-kit/vps-nodes.yaml \
    --out ~/.config/workstation-net-kit/rendered
  ```
- **已有现成 `mihomo` 配置**：直接本地拆分导入，原样保留自定义策略组、DNS、sniffer 和 listeners：
  ```bash
  wnk import-mihomo --from ~/.config/mihomo/config.yaml --name macbook --router antify
  wnk render --config ~/.config/workstation-net-kit/machine.json --out ~/.config/workstation-net-kit/rendered
  ```

### 第 3 步：校验配置、上锁并应用系统代理

```bash
# 1. 校验渲染后的配置，复制到本机 mihomo 路径并启动后上只读锁
mihomo -t -f ~/.config/workstation-net-kit/rendered/mihomo-config.yaml
wnk lock-config ~/.config/mihomo-split/config.yaml

# 2. macOS / Windows：预览并用 60 秒自动回滚应用系统代理与浏览器 WebRTC/DoH 策略
#    Linux：把 `wnk chrome-policy` 写入 Chrome 与 Chromium 托管策略目录，并导入 proxy-env.sh
wnk plan
wnk apply --fuse 60
# 在 60 秒内新开一个终端或 SSH 连接，执行屏幕打印的 confirm 命令确认生效。

# 3. 跑离线与实网门禁校验
wnk verify --gate --pretty
wnk verify --live --gate --pretty
```

遇到忽略 `HTTP_PROXY` 的桌面软件，可用启动器先校验再放行：

```bash
wnk app-guard -- open -a Gemini
```

### 第 4 步：安装桌面萌宠 / 托盘小组件（可选）

所有小组件都带**单实例锁**（重复运行不会多开）和 **30 秒前台 / 120 秒后台自适应轮询**。点猫猫或下方状态条直接展开面板，拖动可移动。**一键连接、一键修复、外观**都在首页。潮线上的光点与列表顺序一致，一个点代表一台设备；点光点或设备行查看原因。亮圈表示当前选择，橙色表示故障，灰色表示离线或未配置。波高不代表延迟。「记录」显示历次结果。

点右上角**设置**，原窗口直接切到带插画和六项读数的**总览**。点「检查依据」「配置向导」「设备」继续操作；「返回」回到刚才选中的设备。首页的 **＋** 直接进入同窗「设备」。不经过外观确认，也不会另开浏览器。

内嵌所需：macOS 自带 WebKit；Ubuntu 需要 `gir1.2-webkit2-4.1`；Windows x64 需要 WebView2 Runtime，构建时用 `-RestoreWebView` 获取并校验固定版本的 SDK，或把 `WNK_WEBVIEW2_PACKAGE` 指向已下载的 `microsoft.web.webview2.1.0.3351.48.nupkg`。SDK 由官方 NuGet 包提供，运行时不下载。缺少内嵌组件时保留本机组件检查，不主动跳转网页。

```bash
# macOS 原生菜单栏 + 悬浮萌宠（SwiftUI + AppKit）
./widgets/macos/build-macos-widget.sh --out ~/Applications
open ~/Applications/WardWidget.app

# Linux 原生悬浮萌宠（GTK3 + Cairo，Ubuntu 桌面零 pip 依赖）
./widgets/linux/install-linux-widget.sh --autostart --launch

# Windows 10/11 原生系统托盘 + 悬浮萌宠（内置 WPF；立体效果使用 MSVC 构建）
.\widgets\windows\build-windows-widget.ps1 -RestoreWebView -RegisterStartup -Launch

# 本机 Web 小窗（默认回环地址，外部出口检查需主动确认）
wnk widget --app
```

**外观**：直接点面板上的「外观」或左上角头像，可改为深海猫、侧脸巡线员、晴空巡线员、灯塔或星夜猫。人像看向内容，不会回到正面。这项选择单独保存在本机。

**网页「外观」**：直接套用暖纸巡线、经典仪表、暖砂清单或炭黑专注。也可以独立切换 4 种布局、5 组纸墨配色（暖纸浅色 / 经典纸白 / 暖炭深色 / 暖砂磨砂 / 深灰经典）和 3 种角色偏好（岬灯猫、巡线员、无角色）。外观和语言只保存在当前浏览器，本机检查不等于出口已实测。原生桌宠的明暗切换会自动同步到同窗「设置」面板。

**离线动态画廊**：在仓库根目录运行 `python -B tests/preview_widget.py --compare ward-compare.local.html`，用浏览器打开新生成的文件。去掉 `--compare` 可生成单窗体验页。每次导出请使用新文件名。

- 支持全部同屏、两款并排或放大单款。拖动字母排序，也可点按字母或用方向键换位。空间足够时可以在 320–474 像素间调节预览宽度。13 个场景、4 个页面可同步切换。
- 轻触或拖动岬灯猫和巡线员，试试眨眼、转头和视线跟随；无角色时可以点亮灯塔。顶部「一起打招呼」让四幅画同时回应。「暂停动效」不影响检查结果和倒计时。
- 在「外观」中用「按住看原样」对比，选「完成」确认，或按 Esc 撤销。画廊内再点「保存这款」，四个位置分别保存。用同一浏览器打开同一文件，在「我的搭配」中复看。试用偏好与正式小窗分开。
- 画廊可试填协议、端口和地区，地址与凭据锁定，不连接本机接口。正式小窗保存前列出工作站设置、节点文件、预览文件三项变更；整份替换节点会覆盖现有备用节点。核对后文件若有变化，必须重新核对。保存不等于应用。

点读数看对应依据；警告可跳到相关项目，长列表中可筛选和批量展开。方向键、Home、End 可切换导航、外观和预览类型。专注布局可展开六项读数。「本次变化」只在本页保留最近 20 条记录。「检查依据 → 求助摘要」先显示要复制的文字，不含原始日志、主机名或节点地址。倒计时归零后等待读回，不把超时当恢复成功。确认或恢复仍走现有终端流程。

**实现范围**：网页使用原创分区变形网格和内置海岸图，优先 WebGL，失败时试用本机软件渲染，最后回到静态图。[八组动作](docs/COAST-MOTION.md)可导出为 Cubism motion3.json 格式。项目没有集成 Live2D Cubism Core 或第三方角色模型。系统减少动态效果、手动暂停或页面隐藏时，动画停止。桌面角色使用离线分层动作图集，控件由本地几何渲染器驱动，光线、倾斜和按压随操作变化。Mac 构建时使用 Clang；Windows 和 Linux 分别使用本机可用的 MSVC 与 C 编译器；缺少编译器时保留可操作的文字界面，不会自动安装开发工具。单独设置网页外观请用 `wnk widget --app --open-looks`。

<p align="center">
  <img src="assets/ward-coast.png" alt="四款 Web 小窗：巡线图、仪表盘、清单、专注。均为示例数据。" width="100%" />
</p>

**角色与控件**：运行 `python -B tests/preview_actor.py crew.local.html` 生成离线动作校样。设备页实际读取原创 27 层侧身 K2D，按压反馈取自模型发饰。原生小窗用同一批动作采样出的姿态图，不需要 WebGPU。见[制作记录与质检结果](docs/ROWAN.md)。

### 第 5 步：连接设备与单台修复（可选）

点猫猫即可连接、核对故障、更换外观。下图是隔离数据渲染的原生面板，不代表当前设备状态。

<img src="assets/ward-shore.png" alt="猫猫首页：点光点选中模拟故障设备" width="332" /> <img src="assets/ward-inside.png" alt="点设置后，原窗口直接显示六项读数和四个工作区" width="332" />

![四款设备页：一个模拟故障，其他三台正常](assets/ward-devices.png)

- 用 `wnk widget --app --open-fleet` 打开设备页，Windows 用 `.\bin\wnk.cmd widget --app --open-fleet`。先以只读方式添加 SSH 别名，需要修复时在被协助的电脑开启协助并核对设备码。无需复制节点或密码。详见[跨平台部署和撤回授权](docs/DEVICES.zh-CN.md)。
- 点「一键连接」检查本机与已登记的设备。不必重新添加原设备，不会扫描陌生主机或开启修复权限。
- 只有一台可处理时点「一键修复」；有多台时先点选设备名再点「一键修复」。核对设备名与影响后点「确认修复」，只会尝试启动明确停止的受管服务，或从已核对的本机快照恢复超时、失败的设置。其他问题显示手动处理提示。复查的是本机状态，不代表已验证公网出口。
- 设备清单默认在本机 `~/.config/workstation-net-kit/fleet.json`，也可参考 [四台设备示例](templates/fleet.example.json)。原生窗先显示本机再补齐其他设备，`wnk fleet --progress` 提供逐行结果；`--gate` 仍按最终报告判定。
- **局域网优先 / Tailscale 回落 SSH（`wnk mesh`）**：如果还没有其他工具管理 `~/.ssh/config`，复制 `templates/peers.example.conf` 到 `~/.config/workstation-net-kit/peers.conf` 后执行：
  ```bash
  wnk mesh init-key --name macbook
  wnk mesh apply --peers ~/.config/workstation-net-kit/peers.conf --self macbook
  wnk mesh test  --peers ~/.config/workstation-net-kit/peers.conf --self macbook
  ```

---

## 代码里已内置的避坑检查

全部 19 个实操问题与排查方法见 [docs/PITFALLS.md](docs/PITFALLS.md)，核心项已直接写进自动化门禁：

| 常见问题 | 仓库里的处理方式 |
|---|---|
| Windows `ProxyBridgeSvc.exe` 显示运行中但无 GUI 时不加载规则 | `-RegisterProxyBridgeTask` 用 `SYSTEM` 任务跑 `ProxyBridge_CLI.exe`；`wnk verify` 识别 `standby-svc-only` |
| macOS 高频调用 `Tailscale.app` 触发每 15 秒重启循环 | `wnk verify` 查双栈内核路由（`ifconfig` + `route -n get`）与被动 `WidgetStatusData.json`，不调用 `Tailscale.app` |
| Antify 选 `SOCKS5` 导致 `8.8.8.8:53` DNS 走错副节点 | 默认推荐 `HTTP` 上游，并在规则第三段显式固定 `IP-CIDR,8.8.8.8/32` |
| Shell 写 `if nc -z 127.0.0.1 7897` 在代理重启瞬间直连泄漏 | 无条件设置 `HTTP_PROXY`/`HTTPS_PROXY` 并 `unset ALL_PROXY`；`wnk verify` 扫描 `ZDOTDIR` 与完整 zsh 启动链 |
| `IP-CIDR` / `DOMAIN-KEYWORD` 排在受保护域名前面或遮蔽 STUN 拦截 | `wnk render` 严格按四段顺序生成规则；`wnk verify` 拦截 `cidr-or-keyword-before-protected` 与 `google-stun-shadowed` |
| 策略组多跳间接兜底 `DIRECT`/`COMPATIBLE`/`PASS` 或误切 `mode: direct` | 三色 DFS 拓扑检查 + `/configs` 运行模式与端口归属核对 |
| Chrome 忽略废弃键 `WebRtcIPHandlingPolicy` | 统一使用 `WebRtcIPHandling` + `WebRtcIPHandlingUrl` + `DnsOverHttpsMode: off`，覆盖 Chrome 与 Chromium |
| 远程 SSH 改代理把自己锁在门外 | 端口探活 + 远控白名单回读 + 脱离终端 60 秒自动回滚守护 |
| 状态小组件重复多开和后台高频轮询耗资源 | 跨平台单实例锁（`flock`/`msvcrt`/`NSRunningApplication`/`Mutex`）+ 30s/120s 自适应轮询 |

---

## 给 AI 编程助手用的技能包（`skills/`）

把 `skills/` 目录复制到 `~/.claude/skills`、`~/.codex/skills`、`~/.gemini/config/skills` 或 `.agents/skills/`，即可让 Agent 按流程帮你配置或排障：

- [`skills/machine-net-setup`](skills/machine-net-setup/SKILL.md)：单机初始化、渲染、60 秒回滚应用与验收
- [`skills/machine-net-troubleshoot`](skills/machine-net-troubleshoot/SKILL.md)：ProxyBridge、Antify、Tailscale、DNS、WebRTC 与 SSH 排障
- [`skills/mesh-add-machine`](skills/mesh-add-machine/SKILL.md)：把新电脑接入可选的多机 SSH 互联

---

## 隐私检查与许可说明

- 仓库自带提交前隐私检查（[`bin/wnk-privacy-lint.py`](bin/wnk-privacy-lint.py) + [`githooks/pre-commit`](githooks/pre-commit)），自动拦截真实公网 IP、Tailscale 域名、SSH 私钥、本机用户名路径和硬编码密钥。
- 本仓库代码与文档使用 [MIT 协议](LICENSE)。
- `mihomo` 与 `ProxyBridge` 为第三方开源工具，需自行安装；`Antify` 为免费闭源 macOS 软件，本仓库只提供配置说明，不打包其二进制文件。

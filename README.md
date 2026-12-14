<div align="center">

<img src="assets/banner.jpg" alt="workstation-net-kit workstation desk" width="100%" />

# workstation-net-kit

**Check workstation health, link your own devices and recover one machine at a time on macOS, Linux and Windows.**

[![CI](https://github.com/wchange77/workstation-net-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wchange77/workstation-net-kit/actions/workflows/ci.yml)
![OS](https://img.shields.io/badge/OS-macOS%20%7C%20Linux%20%7C%20Windows-38bdf8?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.9%2B%20stdlib%20only-a78bfa?style=flat-square)
![Global TUN](https://img.shields.io/badge/Global%20TUN-Off-f472b6?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-34d399?style=flat-square)

[简体中文 (README.zh-CN.md)](README.zh-CN.md) · [19 Pitfalls](docs/PITFALLS.md) · [Architecture](docs/ARCHITECTURE.md) · [ProxyBridge & Antify](docs/PROXYBRIDGE_ANTIFY.md) · [VPS Split Guide](docs/VPS_SPLIT_GUIDE.md) · [Privacy Checklist](docs/PRIVACY_CHECKLIST.md)

</div>

---

## Download

Get the archive for your system from [GitHub Releases](https://github.com/wchange77/workstation-net-kit/releases/latest), verify it against `SHA256SUMS.txt`, and extract it into a fresh folder. Keep the files together. All platforms require Python 3.9 or later.

| Platform | Start here |
| --- | --- |
| Windows x64 | Run `WardWidget.exe` from the extracted folder. Requires WebView2 Runtime. |
| Apple silicon Mac (macOS 13+) | Open `WardWidget.app`. Locally signed, not Apple-notarized. If unavailable under your security policy, use the source build below. Intel Macs should build from source. |
| Ubuntu / Linux | Run `./widgets/linux/install-linux-widget.sh --launch`. Requires GTK3, PyGObject, Cairo, WebKitGTK 4.1 bindings and a C compiler for optical surfaces. |

Hover or click the top **Dynamic Island** capsule (with a petite companion perched on its corner) or the system tray icon to unfold the warm paper/charcoal status panel with damped liquid-wave health tubes, and choose **Settings** for the synchronized in-window overview. First-time users can open **Setup** for the built-in **100% local conversational Setup Assistant** (no external API or terminal commands required): paste any `hysteria2://`, `vless://`, `ss://`, or `trojan://` link (or import an existing Clash/mihomo config), auto-install official `mihomo` if missing, validate and start the local core, and apply system proxy with the 60-second rollback fuse right inside the chat. Back keeps your selected device. **Connect**, liquid health tubes, 1-click theme switching, and **Repair** stay on the first screen. The [companion design skill](skills/companion-ui-studio/SKILL.md) is a separate authoring resource; it is not required to run the app.

**Try it offline.** From the source checkout, run `python -B tests/preview_widget.py --compare ward.local.html`, open the generated page and select **Devices** to rehearse a one-device repair. See the [deployment and recovery guide](docs/DEVICES.md) before linking real machines.

On Windows, build a [side-by-side trial](docs/WINDOWS-TRIAL.zh-CN.md) with `-SideBySide -OutDir NEW_DIRECTORY`. It uses a separate profile and login registration is disabled. **Practice** is offline; explicitly linking real devices or installing components is not a simulation.

## What It Does

Sets up one workstation at a time with **Tailscale + local `mihomo` + per-app proxy (`Antify` / `ProxyBridge`) + remote desktop** without enabling global TUN:

- **No global TUN**: LAN, Tailscale, SSH, and remote desktop stay on the physical NIC.
- **Fail-closed split egress**: `mihomo` runs on `127.0.0.1:7897` (`mode: rule`, `ipv6: false`), pins AI/OAuth traffic to a fixed VPS group with no `DIRECT` fallback, blocks UDP 443 (QUIC) and STUN at the top, and puts all `IP-CIDR` rules after protected domains.
- **Per-app proxy for stubborn apps**: Antify (macOS 14+, `HTTP` upstream + Kill Switch) or ProxyBridge (Windows `SYSTEM` task / Linux eBPF).
- **60-second rollback fuse**: `wnk apply --fuse 60` backs up OS proxy settings, verifies port liveness and remote-desktop bypass read-back, and auto-reverts in 60 seconds unless confirmed from a new terminal or SSH session.
- **Desktop pet & setup widgets**: Native macOS (`SwiftUI`), Windows (`WPF`), and Linux (`GTK3 + Cairo`) single-instance floating cat-spirit widgets plus an offline web widget (`wnk widget --app`). Every desktop widget includes a **Settings** panel that checks `Tailscale` / `mihomo` / `Antify` / `ProxyBridge` / local VPS nodes and runs official one-click installs on brand-new machines.
- **Private data stays local**: Your VPS nodes, secrets, custom rules, and peer IPs live only under `~/.config/workstation-net-kit/` (`0600`) and are never committed.

```mermaid
flowchart LR
    subgraph HOST["Single Workstation (macOS / Linux / Windows)"]
        A1["Browsers, Terminal, CLIs"]
        A2["Stubborn Apps (Antify / ProxyBridge)"]
        A3["LAN, Tailscale, SSH, Remote Desktop"]
        M["Local mihomo (127.0.0.1:7897, tun: false)"]
    end

    subgraph EGRESS["Egress Lanes"]
        L1["AI-EGRESS (Pinned VPS, no DIRECT)"]
        L2["MEDIA (Secondary VPS)"]
        L3["CLEAN-AI (Optional residential exit)"]
        DIR["DIRECT (Physical NIC)"]
        REJ["REJECT (UDP 443 QUIC + STUN)"]
    end

    A1 -->|"System Proxy + HTTP_PROXY"| M
    A2 -->|"Per-App HTTP + Remote DNS"| M
    A3 --> DIR
    M --> L1
    M --> L2
    M --> L3
    M --> DIR
    M -.-> REJ
```

---

## How to Set Up (Step by Step)

### Step 1. Clone, check dependencies, and initialize one machine

On a fresh machine, run `wnk doctor` (or open **Settings** on the widget) to see which components are missing (`Tailscale`, `mihomo`, `Antify` / `ProxyBridge`) and install them from official sources with `wnk install <component>`. Bootstrap scripts only create `~/.config/workstation-net-kit/machine.json`, install the CLI/pre-commit hook, and render preview files — they do **not** change your live network settings.

**macOS (14+)**
```bash
git clone https://github.com/wchange77/workstation-net-kit.git
cd workstation-net-kit
./bootstrap/setup-macos.sh --name macbook --remote-desktop sunlogin
wnk doctor --pretty
# Optional one-click official installs on a clean Mac:
wnk install tailscale && wnk install mihomo && wnk install antify
```

**Linux (Ubuntu / Debian)**
```bash
git clone https://github.com/wchange77/workstation-net-kit.git
cd workstation-net-kit
./bootstrap/setup-linux.sh --name linux-box --remote-desktop sunlogin
wnk doctor --pretty
```

**Windows (10 / 11 PowerShell)**
```powershell
git clone https://github.com/wchange77/workstation-net-kit.git
cd workstation-net-kit
.\bootstrap\setup-windows.ps1 -Name win-pc -RemoteDesktop sunlogin
# Run subcommands with .\bin\wnk.cmd
.\bin\wnk.cmd doctor --pretty
.\bin\wnk.cmd install tailscale
```

### Step 2. Add your local VPS nodes (or import an existing `mihomo` config)

- **Easiest (GUI form)**: run `wnk widget --app --open-setup` (or choose **Settings → Setup** inside the desktop widget). Your VPS address and password/UUID are written only to local `~/.config/workstation-net-kit/vps-nodes.yaml` (`0600`) and never committed.
- **Fresh CLI setup**: copy the example nodes file and fill in your own VPS endpoints locally:
  ```bash
  cp templates/vps-nodes.example.yaml ~/.config/workstation-net-kit/vps-nodes.yaml
  wnk render \
    --config ~/.config/workstation-net-kit/machine.json \
    --nodes-file ~/.config/workstation-net-kit/vps-nodes.yaml \
    --out ~/.config/workstation-net-kit/rendered
  ```
- **Migrating an existing `mihomo` `config.yaml`**: split your current file into local `vps-nodes.yaml` + `local-overlay.json` + `machine.json` without losing custom groups, DNS policy, sniffers, or listeners:
  ```bash
  wnk import-mihomo --from ~/.config/mihomo/config.yaml --name macbook --router antify
  wnk render --config ~/.config/workstation-net-kit/machine.json --out ~/.config/workstation-net-kit/rendered
  ```

### Step 3. Validate, lock config, and apply system proxy safely

```bash
# 1. Test the rendered mihomo config, deploy it, start mihomo, then lock the file against drift
mihomo -t -f ~/.config/workstation-net-kit/rendered/mihomo-config.yaml
wnk lock-config ~/.config/mihomo-split/config.yaml

# 2. Preview and apply OS proxy + browser WebRTC/DoH hygiene with a 60s auto-rollback fuse
#    (On Linux: install `wnk chrome-policy` to Chrome & Chromium managed policy dirs and source proxy-env.sh)
wnk plan
wnk apply --fuse 60
# Open a NEW terminal or SSH session and run the printed `confirm` command within 60 seconds.

# 3. Run offline and live egress verification gates
wnk verify --gate --pretty
wnk verify --live --gate --pretty
```

For stubborn desktop apps (e.g., apps ignoring `HTTP_PROXY`), launch them through the fail-closed wrapper:

```bash
wnk app-guard -- open -a Gemini
```

### Step 4. Install the desktop pet / status widget (optional)

All widgets enforce a **single-instance lock** (never spawn duplicates) and use **30s visible / 120s hidden** adaptive polling. Click the cat or its status pill to see devices, **Connect**, **Repair** and **Style** in one panel. Drag to move it. Pick a shoreline light or a row to inspect a device. The ring marks the selection, orange a fault, and gray an offline or unconfigured device. The wave follows roster order, not latency.

**Settings** opens **Overview** directly in the same window. Inspect the six readings, review evidence, run setup or manage devices. **Back** returns to your selection. **+** on the home panel goes straight to Devices. Neither path launches a browser or asks you to pick a style.

The integrated view uses system WebKit on macOS, `gir1.2-webkit2-4.1` on Ubuntu, and WebView2 Runtime on Windows x64. The Windows build flag `-RestoreWebView` retrieves and verifies the pinned SDK from NuGet. For offline builds set `WNK_WEBVIEW2_PACKAGE` to the downloaded `microsoft.web.webview2.1.0.3351.48.nupkg` instead. No runtime download is made. Without the embedded component, the native component checklist remains available.

```bash
# macOS native menu-bar & floating desktop pet (SwiftUI + AppKit)
./widgets/macos/build-macos-widget.sh --out ~/Applications
open ~/Applications/WardWidget.app

# Linux native floating desktop pet (GTK3 + Cairo, zero pip deps on Ubuntu GNOME)
./widgets/linux/install-linux-widget.sh --autostart --launch

# Windows 10/11 native system-tray & floating desktop pet (built-in .NET WPF, optional native effects built with MSVC)
.\widgets\windows\build-windows-widget.ps1 -RestoreWebView -RegisterStartup -Launch

# Loopback web widget. External exit checks require an explicit confirmation.
wnk widget --app
```

Use **Style** or click the upper-left portrait to pick an illustration and a matching tint. Both navigators face the content, not the camera. Each computer remembers its own choice.

Choose **Style** in the web widget for Ocean trail, Sky panels, Sand ledger, or Iris focus. Mix four layouts with five palettes and three companion settings (Beacon, Pilot, or Off). Preferences are browser-local; native widgets have independent settings.

**Offline motion gallery.** Run `python -B tests/preview_widget.py --compare ward-compare.local.html` in the repository root and open the generated file. Omit `--compare` for a single-window studio. Use a new filename for each export.

- Compare all four, a pair, or a single layout. Reorder by dragging a letter, tapping it, or using the arrow keys. Resize a pair or single window from 320 to 474 px on wider displays. The 13 scenarios and four views are synchronized.
- Tap a character or drag to turn its head. The character-free scene lights up the lighthouse instead. Greet the whole group or pause motion without suspending checks or recovery timers.
- In Style, hold to compare the original, then select Done or press Esc to revert. Save each slot independently in the gallery. Reopen this file in the same browser to revisit or copy a look. This does not change the live widget.
- The rehearsal lets you change protocol, port and region. Addresses and credentials remain locked. Before a real save, review the workstation, node file and rendered preview. Replacing the node file removes existing secondary nodes. Changes after review require a new review. Saving does not apply network settings.

Select a reading or issue to see the evidence, filter the list, or expand all checks. Iris focus can reveal all six readings. This session keeps the latest 20 entries in memory. Checks → Support summary previews the exact text before copying. It excludes raw logs, machine names and node addresses. An expired timer waits for actual recovery status. Confirmation and recovery still use the existing terminal flow.

**Motion implementation.** Original deformation meshes reuse a local WebP atlas, with WebGL, software rendering, and a still image fallback. [Eight original clips](docs/COAST-MOTION.md) can be exported as Cubism motion3.json files with `node tests/export_ward_motion.js NEW_DIRECTORY`. No Live2D Cubism Core or third-party model is bundled. Motion pauses offscreen, on request and under the system's reduced-motion preference. The desktop panel projects a local shoreline and raycasts the pressure-sensitive controls. It uses Clang on macOS, MSVC on Windows and a system C compiler on Linux. Windows/Linux installations without a compiler retain text controls. The optional renderer never receives commands or device credentials. The desktop style selector stays in the panel. To edit the separate web theme, run `wnk widget --app --open-looks`.

<p align="center">
  <img src="assets/ward-coast.png" alt="Four web widget views with simulated data: route, panels, ledger and focus" width="100%" />
</p>

**Character and control art.** Run `python -B tests/preview_actor.py crew.local.html` for a local art proof. The Devices panel reads an original 27-layer side-view K2D rig. Controls use its actual hairpin; native clients sample the same poses without requiring WebGPU. See [Rowan and the production receipt](docs/ROWAN.md).

### Step 5. Link your devices and recover one at a time (optional)

Click the cat to connect, confirm a repair or change its appearance in place. The panel below uses an isolated example.

<img src="assets/ward-shore.png" alt="Native home with a simulated fault selected on the shoreline" width="332" /> <img src="assets/ward-inside.png" alt="Same window after selecting Settings: six readings and four work areas" width="332" />

![Four Devices views with one simulated fault and three healthy peers](assets/ward-devices.png)

- **Connect** checks installed devices on the trusted roster. New devices and optional pairing: **Add device** or `wnk widget --app --open-fleet` (Windows: `.\bin\wnk.cmd widget --app --open-fleet`). Start with a read-only SSH alias. For recovery, enable assistance on the target and check its device ID. See [setup, scope and revocation](docs/DEVICES.md).
- **Repair** requests confirmation for a single device. It starts a known stopped service or restores that device’s verified snapshot after an expired or failed change. Other faults get local guidance. Local checks do not prove public egress.
- The [four-device example](templates/fleet.example.json) shows how to structure a personal `fleet.json`. Native panels display local results first. `wnk fleet --progress` emits newline-delimited snapshots; normal output and `--gate` still use the final report.
- **LAN-first / Tailscale-fallback SSH (`wnk mesh`)**: if you do not already manage `~/.ssh/config` with another tool, copy `templates/peers.example.conf` to `~/.config/workstation-net-kit/peers.conf` and run:
  ```bash
  wnk mesh init-key --name macbook
  wnk mesh apply --peers ~/.config/workstation-net-kit/peers.conf --self macbook
  wnk mesh test  --peers ~/.config/workstation-net-kit/peers.conf --self macbook
  ```

---

## Pitfalls Prevented by Default

All 19 documented issues and fixes are in [docs/PITFALLS.md](docs/PITFALLS.md). Key checks enforced in code:

| Issue | Guard in `workstation-net-kit` |
|---|---|
| Windows `ProxyBridgeSvc.exe` stays running with 0 rules without GUI | `-RegisterProxyBridgeTask` runs `ProxyBridge_CLI.exe` under `SYSTEM`; `wnk verify` flags `standby-svc-only` |
| macOS polling `Tailscale.app` triggers 15s restart loops | `wnk verify` reads dual-stack kernel routes (`ifconfig` + `route -n get`) and passive `WidgetStatusData.json`; never invokes `Tailscale.app` |
| Antify `SOCKS5` leaks `8.8.8.8:53` DNS to secondary VPS | Recommends `HTTP` upstream and places `IP-CIDR,8.8.8.8/32` in Stage 3 |
| Shell `if nc -z 127.0.0.1 7897` leaks direct IP during restarts | Unconditional `HTTP_PROXY`/`HTTPS_PROXY` + `unset ALL_PROXY`; `wnk verify` scans `ZDOTDIR` and shell rc chain |
| `IP-CIDR` / `DOMAIN-KEYWORD` before protected domains or STUN shadowing | Strict 4-stage rule ordering in `wnk render`; `wnk verify` blocks `cidr-or-keyword-before-protected` and `google-stun-shadowed` |
| Multi-hop indirect `DIRECT`/`COMPATIBLE`/`PASS` fallback or `mode: direct` | 3-color DFS topology audit + runtime `/configs` mode and port-owner check |
| Deprecated Chrome `WebRtcIPHandlingPolicy` silently ignored | Uses `WebRtcIPHandling` + `WebRtcIPHandlingUrl` + `DnsOverHttpsMode: off` across Chrome & Chromium |
| Remote SSH lockout while editing proxy settings | Port check + remote-desktop bypass read-back + detached 60s rollback watcher |
| Duplicate status apps and excessive background polling | Cross-platform single-instance locks (`flock`/`msvcrt`/`NSRunningApplication`/`Mutex`) + 30s/120s adaptive polling |

---

## AI Agent Skills (`skills/`)

Copy `skills/*` to `~/.claude/skills`, `~/.codex/skills`, `~/.gemini/config/skills`, or `.agents/skills/` if you want an AI coding agent to run setup or diagnostics for you:

- [`skills/machine-net-setup`](skills/machine-net-setup/SKILL.md): standalone setup on macOS, Linux, or Windows
- [`skills/machine-net-troubleshoot`](skills/machine-net-troubleshoot/SKILL.md): diagnostic checklist for ProxyBridge, Antify, Tailscale, DNS, WebRTC, and SSH
- [`skills/mesh-add-machine`](skills/mesh-add-machine/SKILL.md): add a 2nd/Nth machine to the optional SSH mesh

---

## Privacy & License

- Pre-commit privacy check ([`bin/wnk-privacy-lint.py`](bin/wnk-privacy-lint.py) + [`githooks/pre-commit`](githooks/pre-commit)) blocks commits containing real public IPs, Tailscale domains, SSH keys, personal paths, or secrets.
- Code and documentation are MIT licensed ([LICENSE](LICENSE)).
- `mihomo` and `ProxyBridge` are third-party open-source tools installed separately; `Antify` is free closed-source macOS software (this repo only ships configuration templates and never bundles its binaries).

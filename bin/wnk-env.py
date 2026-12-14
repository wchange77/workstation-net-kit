#!/usr/bin/env python3
"""wnk-env.py — First-run environment readiness doctor & official-source installer (stdlib only).

Helps first-time users on a clean macOS / Linux / Windows machine see:
  - What is installed vs missing (Tailscale, mihomo, Antify / ProxyBridge, machine.json, VPS nodes)
  - Exact official install commands and safe one-click install for allowlisted components
  - Local-only VPS node writer (`~/.config/workstation-net-kit/vps-nodes.yaml`, mode 0600, never in Git)

Never reads or outputs passwords, UUIDs, controller secrets, or real VPS IPs.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
WIN = os.name == "nt"
MAC = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")
NO_WINDOW = 0x08000000 if WIN else 0

DEFAULT_CFG_DIR = Path.home() / ".config" / "workstation-net-kit"
DEFAULT_CONFIG = DEFAULT_CFG_DIR / "machine.json"
ALLOWED_COMPONENTS = frozenset({"init", "tailscale", "mihomo", "antify", "proxybridge"})


def _load_sibling(name: str, filename: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _norm_os() -> str:
    if MAC:
        return "darwin"
    if WIN:
        return "windows"
    return "linux"


def _find_mihomo_bin() -> str | None:
    for cand in ("mihomo", "verge-mihomo"):
        found = shutil.which(cand)
        if found:
            return found
    extra: list[Path] = []
    if MAC or LINUX:
        extra = [
            Path.home() / ".local/bin/mihomo",
            Path("/usr/local/bin/mihomo"),
            Path("/opt/homebrew/bin/mihomo"),
            Path("/usr/bin/verge-mihomo"),
            Path("/Applications/Clash Verge.app/Contents/MacOS/verge-mihomo"),
        ]
    elif WIN:
        la = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        extra = [
            la / "workstation-net-kit/mihomo/mihomo.exe",
            Path(r"C:\ProgramData\mihomo-split\mihomo.exe"),
            Path(r"C:\mihomo\mihomo.exe"),
            Path(r"C:\Program Files\Clash Verge\verge-mihomo.exe"),
        ]
    for p in extra:
        if p.is_file():
            return str(p)
    return None


def _find_tailscale_bin() -> tuple[bool, str]:
    if MAC and Path("/Applications/Tailscale.app").is_dir():
        return True, "/Applications/Tailscale.app"
    found = shutil.which("tailscale")
    if found:
        return True, found
    if WIN and Path(r"C:\Program Files\Tailscale\tailscale.exe").is_file():
        return True, r"C:\Program Files\Tailscale\tailscale.exe"
    return False, ""


def _find_per_app_router() -> tuple[str, bool, str]:
    if MAC:
        app = Path("/Applications/Antify.app")
        return "antify", app.is_dir(), str(app) if app.is_dir() else ""
    if WIN:
        cli = Path(r"C:\Program Files\ProxyBridge\ProxyBridge_CLI.exe")
        found = shutil.which("ProxyBridge_CLI") or (str(cli) if cli.is_file() else "")
        return "proxybridge", bool(found), found
    found = shutil.which("ProxyBridge") or ("/usr/local/bin/ProxyBridge" if Path("/usr/local/bin/ProxyBridge").is_file() else "")
    return "proxybridge", bool(found), found


def _inspect_vps_nodes(cfg: dict | None, cfg_dir: Path) -> dict:
    """Inspect local vps-nodes.yaml ONLY for readiness/count — NEVER emit IPs or secrets."""
    cands: list[Path] = []
    if isinstance(cfg, dict):
        nf = (cfg.get("proxy") or {}).get("nodes_file")
        if nf:
            cands.append(Path(str(nf)).expanduser())
    cands.append(cfg_dir / "vps-nodes.yaml")
    for p in cands:
        if p.is_file():
            try:
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                return {"status": "unreadable", "node_count": 0, "path": str(p)}
            node_count = sum(1 for ln in txt.splitlines() if re.match(r"^\s*-\s*name\s*:", ln))
            is_placeholder = (
                "REPLACE_WITH_" in txt
                or "primary.example.com" in txt
                or "203.0.113." in txt
                or "198.51.100." in txt
            )
            return {
                "status": "placeholder" if (is_placeholder or node_count == 0) else "configured",
                "node_count": node_count,
                "path": str(p),
            }
    return {"status": "missing", "node_count": 0, "path": str(cfg_dir / "vps-nodes.yaml")}


def get_install_plan(component: str, os_name: str | None = None) -> dict:
    comp = component.lower().strip()
    if comp not in ALLOWED_COMPONENTS:
        raise ValueError(f"unsupported component: {component}")
    os_norm = (os_name or _norm_os()).lower()

    if comp == "init":
        return {
            "component": "init",
            "method": "internal",
            "auto_supported": True,
            "cmd_display": "wnk init",
            "url": "",
            "note": "Initialize ~/.config/workstation-net-kit/machine.json safely (does not modify live network).",
        }

    if comp == "tailscale":
        if os_norm == "darwin":
            return {
                "component": "tailscale",
                "method": "exec",
                "argv": ["brew", "install", "--cask", "tailscale"],
                "auto_supported": bool(shutil.which("brew")),
                "cmd_display": "brew install --cask tailscale",
                "url": "https://tailscale.com/download/mac",
                "note": "Install official Tailscale macOS app via Homebrew.",
            }
        if os_norm == "windows":
            return {
                "component": "tailscale",
                "method": "exec",
                "argv": ["winget", "install", "--id", "Tailscale.Tailscale", "-e", "--accept-source-agreements", "--accept-package-agreements"],
                "auto_supported": bool(shutil.which("winget")),
                "cmd_display": "winget install --id Tailscale.Tailscale -e",
                "url": "https://tailscale.com/download/windows",
                "note": "Install official Tailscale Windows client via winget.",
            }
        return {
            "component": "tailscale",
            "method": "manual-sudo",
            "argv": [],
            "auto_supported": False,
            "cmd_display": "curl -fsSL https://tailscale.com/install.sh | sudo sh",
            "url": "https://tailscale.com/download/linux",
            "note": "Run in terminal (requires sudo password) to install official Tailscale Linux daemon.",
        }

    if comp == "mihomo":
        if os_norm == "darwin":
            return {
                "component": "mihomo",
                "method": "exec",
                "argv": ["brew", "install", "mihomo"],
                "auto_supported": bool(shutil.which("brew")),
                "cmd_display": "brew install mihomo",
                "url": "https://github.com/MetaCubeX/mihomo/releases/latest",
                "note": "Install official mihomo core via Homebrew.",
            }
        if os_norm == "windows":
            return {
                "component": "mihomo",
                "method": "open-url",
                "argv": [],
                "auto_supported": False,
                "cmd_display": "Download mihomo-windows-amd64 from MetaCubeX/mihomo releases -> C:\\ProgramData\\mihomo-split\\mihomo.exe",
                "url": "https://github.com/MetaCubeX/mihomo/releases/latest",
                "note": "Download official MetaCubeX/mihomo Windows binary and place at C:\\ProgramData\\mihomo-split\\mihomo.exe.",
            }
        return {
            "component": "mihomo",
            "method": "open-url",
            "argv": [],
            "auto_supported": False,
            "cmd_display": "Download mihomo-linux-amd64 from MetaCubeX/mihomo releases -> ~/.local/bin/mihomo",
            "url": "https://github.com/MetaCubeX/mihomo/releases/latest",
            "note": "Download official MetaCubeX/mihomo Linux binary (or reuse /usr/bin/verge-mihomo).",
        }

    if comp == "antify":
        return {
            "component": "antify",
            "method": "exec-seq",
            "argv_list": [
                ["brew", "tap", "cyberlesterr/antify"],
                ["brew", "trust", "--cask", "cyberlesterr/antify/antify"],
                ["brew", "install", "--cask", "antify"],
            ],
            "auto_supported": (os_norm == "darwin" and bool(shutil.which("brew"))),
            "cmd_display": "brew tap cyberlesterr/antify && brew trust --cask cyberlesterr/antify/antify && brew install --cask antify",
            "url": "https://antifyapp.com",
            "note": "macOS 14+ per-app proxy with system-level Kill Switch. Approve Network Extension in System Settings after install.",
        }

    # proxybridge
    if os_norm == "windows":
        return {
            "component": "proxybridge",
            "method": "open-url",
            "argv": [],
            "auto_supported": False,
            "cmd_display": "Install ProxyBridge from InterceptSuite/ProxyBridge releases, then run .\\bootstrap\\setup-windows.ps1 -RegisterProxyBridgeTask",
            "url": "https://github.com/InterceptSuite/ProxyBridge/releases/latest",
            "note": "Download official InterceptSuite/ProxyBridge Windows release, then register the headless SYSTEM task.",
        }
    return {
        "component": "proxybridge",
        "method": "open-url",
        "argv": [],
        "auto_supported": False,
        "cmd_display": "Install ProxyBridge from InterceptSuite/ProxyBridge releases (requires Linux Kernel >=5.11 + BTF + cgroup2)",
        "url": "https://github.com/InterceptSuite/ProxyBridge/releases/latest",
        "note": "Optional on Linux when running stubborn apps that ignore HTTP_PROXY.",
    }


def run_doctor(config_path: Path = DEFAULT_CONFIG) -> dict:
    cfg_p = Path(config_path).expanduser()
    cfg_dir = cfg_p.parent
    os_norm = _norm_os()
    cfg = None
    if cfg_p.is_file():
        try:
            cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            cfg = None

    verify_mod = _load_sibling("wnk_verify", "wnk-verify.py")
    verify_rep = verify_mod.run_verify(cfg, offline=True, live=False) if isinstance(cfg, dict) else None

    ts_installed, ts_path = _find_tailscale_bin()
    ts_state = (verify_rep or {}).get("tailscale") or {}
    ts_required = bool(((cfg or {}).get("tailscale") or {}).get("enabled", True))
    ts_ready = bool(ts_installed and ts_state.get("exit_active") is not True) if ts_required else (ts_state.get("exit_active") is not True)

    mh_bin = _find_mihomo_bin()
    mh_state = (verify_rep or {}).get("mihomo") or {}
    mh_ready = bool(mh_bin and mh_state.get("listening") and mh_state.get("controller_ok"))

    rt_kind, rt_installed, rt_path = _find_per_app_router()
    rt_state = (verify_rep or {}).get("per_app_router") or {}
    rt_required = (cfg or {}).get("proxy", {}).get("per_app_router", rt_kind) not in ("none", "system-proxy")
    rt_ready = (rt_state.get("state") == "active") if rt_required else True

    vps = _inspect_vps_nodes(cfg, cfg_dir)
    vps_ready = vps["status"] == "configured"

    gate_ok = bool(verify_rep and verify_rep.get("ok"))
    blocking_cnt = int((verify_rep or {}).get("blocking_count") or 0)

    items = [
        {
            "id": "machine_config",
            "component": "init",
            "name": "单机配置 (machine.json)",
            "installed": cfg is not None,
            "ready": cfg is not None,
            "status": "ready" if cfg is not None else "missing",
            "detail": str(cfg_p) if cfg is not None else "尚未初始化（点一键初始化，不会改动现网）",
            "install_plan": get_install_plan("init", os_norm),
        },
        {
            "id": "tailscale",
            "component": "tailscale",
            "name": "Tailscale 内网直连",
            "installed": ts_installed,
            "ready": ts_ready,
            "status": "ready" if ts_ready else ("warn" if ts_installed else ("optional" if not ts_required else "missing")),
            "detail": (
                f"已安装 · {ts_state.get('source', 'detected')} · exit={'ON!' if ts_state.get('exit_active') else 'off'}"
                if ts_installed
                else ("可选（当前单机模式未开启多机直连）" if not ts_required else "未安装（用于多机外网直连，建议安装且不开 Exit Node）")
            ),
            "install_plan": get_install_plan("tailscale", os_norm),
        },
        {
            "id": "mihomo",
            "component": "mihomo",
            "name": "mihomo 分流核心",
            "installed": bool(mh_bin),
            "ready": mh_ready,
            "status": "ready" if mh_ready else ("warn" if mh_bin else "missing"),
            "detail": (
                f"已安装 · :{mh_state.get('port', 7897)} {'UP' if mh_state.get('listening') else '未监听'}"
                if mh_bin
                else "未安装（本地分流核心，不启全局 TUN）"
            ),
            "install_plan": get_install_plan("mihomo", os_norm),
        },
        {
            "id": "per_app_router",
            "component": rt_kind,
            "name": "Antify 按应用代理" if rt_kind == "antify" else "ProxyBridge 按应用代理",
            "installed": rt_installed,
            "ready": rt_ready,
            "status": "ready" if rt_ready else ("warn" if rt_installed else ("optional" if not rt_required else "missing")),
            "detail": (
                f"{rt_kind} · state={rt_state.get('state', 'installed')}"
                if rt_installed
                else ("可选（Linux 中枢可仅用系统代理）" if not rt_required else f"未安装 {rt_kind}（用于顽固 App 防直连泄漏）")
            ),
            "install_plan": get_install_plan(rt_kind, os_norm),
        },
        {
            "id": "vps_nodes",
            "component": "vps",
            "name": "本机 VPS 节点 (仅存本机)",
            "installed": vps["status"] != "missing",
            "ready": vps_ready,
            "status": "ready" if vps_ready else ("warn" if vps["status"] == "placeholder" else "missing"),
            "detail": (
                f"已配置 {vps['node_count']} 个本机节点（0600 仅本机保存）"
                if vps_ready
                else ("当前仍是占位示例，请填写你自己的 VPS 节点" if vps["status"] == "placeholder" else "尚未填写本机 vps-nodes.yaml")
            ),
            "install_plan": None,
        },
        {
            "id": "verify_gate",
            "component": "verify",
            "name": "防漏门禁 (wnk verify)",
            "installed": True,
            "ready": gate_ok,
            "status": "ready" if gate_ok else ("missing" if cfg is None else "warn"),
            "detail": "全部防漏检查已通过" if gate_ok else (f"存在 {blocking_cnt} 项待处理阻断项" if cfg is not None else "完成上述步骤后自动校验"),
            "install_plan": None,
        },
    ]

    ready_count = sum(1 for it in items if it["ready"])
    missing_installs = [it["component"] for it in items if it["status"] == "missing" and it["component"] in ALLOWED_COMPONENTS]
    return {
        "schema_version": 1,
        "platform": os_norm,
        "host": socket.gethostname().split(".")[0],
        "config_path": str(cfg_p),
        "summary": {
            "total": len(items),
            "ready": ready_count,
            "all_ready": ready_count == len(items),
            "missing_installs": missing_installs,
            "needs_vps": not vps_ready,
        },
        "items": items,
    }


def _default_machine() -> dict:
    os_norm = _norm_os()
    cfg = json.loads((REPO_ROOT / "templates/machine.example.json").read_text(encoding="utf-8-sig"))
    cfg["machine"]["name"] = socket.gethostname().split(".")[0].lower()
    cfg["machine"]["os"] = os_norm
    cfg["proxy"]["controller_secret"] = secrets.token_hex(16)
    cfg["proxy"]["per_app_router"] = "antify" if os_norm == "darwin" else ("proxybridge" if os_norm == "windows" else "none")
    cfg["proxy"]["config_path"] = r"C:\ProgramData\mihomo-split\config.yaml" if os_norm == "windows" else "~/.config/mihomo-split/config.yaml"
    return cfg


def _init_default_machine_json(config_path: Path) -> Path:
    cfg = _default_machine()
    config_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Exclusive creation protects an existing config if two setup windows race.
    with os.fdopen(os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
        json.dump(cfg, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return config_path


def run_install(component: str, dry_run: bool = False, config_path: Path = DEFAULT_CONFIG) -> dict:
    plan = get_install_plan(component)
    if dry_run:
        return {"ok": True, "dry_run": True, "component": component, "plan": plan, "message": plan["cmd_display"]}

    if component == "init":
        cfg_p = Path(config_path).expanduser()
        if cfg_p.is_file():
            return {"ok": True, "component": "init", "message": f"已存在本机配置：{cfg_p}"}
        _init_default_machine_json(cfg_p)
        return {"ok": True, "component": "init", "message": f"已初始化本机配置：{cfg_p}"}

    method = plan.get("method")
    if method == "exec" and plan.get("auto_supported"):
        res = subprocess.run(
            plan["argv"],
            capture_output=True,
            text=True,
            timeout=300,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        out = (res.stdout or res.stderr or "").strip().splitlines()[-4:]
        return {
            "ok": res.returncode == 0,
            "component": component,
            "returncode": res.returncode,
            "message": "\n".join(out) or (f"Installed {component}" if res.returncode == 0 else f"Install failed (rc={res.returncode})"),
        }

    if method == "exec-seq" and plan.get("auto_supported"):
        logs: list[str] = []
        for argv in plan.get("argv_list") or []:
            res = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=300,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
            )
            if res.returncode != 0:
                err = (res.stderr or res.stdout or f"rc={res.returncode}").strip()
                return {"ok": False, "component": component, "returncode": res.returncode, "message": err[-400:]}
            logs.append(" ".join(argv))
        return {"ok": True, "component": component, "message": f"已通过官方源安装 {component}（请在系统设置中授权扩展）"}

    return {
        "ok": False,
        "manual_required": True,
        "component": component,
        "url": plan.get("url", ""),
        "cmd": plan.get("cmd_display", ""),
        "message": f"需手动完成：{plan.get('cmd_display', '')}",
    }


def _safe_yaml_str(val: str) -> str:
    return json.dumps(str(val).strip(), ensure_ascii=False)


class SetupChanged(ValueError):
    """The approved set of local files is no longer current."""


def _setup_targets(cfg: Path) -> dict[str, Path]:
    if cfg.name.casefold() in {"vps-nodes.yaml", "rendered"} or not cfg.name:
        raise ValueError("conflicting local setup targets")
    return {"nodes": cfg.parent / "vps-nodes.yaml",
            "rendered": cfg.parent / "rendered/mihomo-config.yaml",
            "machine": cfg}


def _setup_stat(path: Path, directory: bool = False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            or (not directory and info.st_nlink != 1)):
        raise ValueError("unsupported local setup target")
    return info


def setup_file_plan(config_path: Path) -> dict:
    """Only inspect file metadata; return no paths, addresses, sizes or file contents."""
    cfg = Path(config_path).expanduser()
    targets = _setup_targets(cfg)
    _setup_stat(cfg.parent, directory=True)
    _setup_stat(targets["rendered"].parent, directory=True)
    actions = {"machine": "update", "nodes": "replace", "rendered": "regenerate"}
    stamps = {}
    for key, path in targets.items():
        info = _setup_stat(path)
        if info is None:
            actions[key] = "create"
            stamps[key] = None
        else:
            stamps[key] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    revision = hashlib.sha256(json.dumps(stamps, sort_keys=True).encode()).hexdigest()
    return {"files": actions, "revision": revision}


def _publish_setup(cfg: Path, contents: dict[str, str], approved: dict) -> None:
    """Stage private files together, commit machine.json last; never apply live settings."""
    targets = _setup_targets(cfg)
    cfg.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    targets["rendered"].parent.mkdir(mode=0o700, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".wnk-save-", dir=cfg.parent))
    published = []
    keep_recovery = False
    try:
        for key, text in contents.items():
            with (stage / key).open("xb") as out:
                out.write(text.encode("utf-8"))
            if not WIN:
                os.chmod(stage / key, 0o600)
        if setup_file_plan(cfg) != approved:
            raise SetupChanged()
        # Hard links keep the previous files available without reading node data.
        # A filesystem without same-volume links fails before the first replacement.
        for key, path in targets.items():
            if approved["files"][key] != "create":
                os.link(path, stage / (key + ".old"))
        try:
            for key, path in targets.items():
                os.replace(stage / key, path)
                published.append(key)
        except OSError:
            keep_recovery = True
            for key in reversed(published):
                if approved["files"][key] == "create":
                    os.replace(targets[key], stage / key)
                else:
                    os.replace(stage / (key + ".old"), targets[key])
            keep_recovery = False
            raise
    finally:
        # If recovery itself failed, leave the private directory for manual recovery.
        if not keep_recovery:
            for key in targets:
                (stage / key).unlink(missing_ok=True)
                (stage / (key + ".old")).unlink(missing_ok=True)
            stage.rmdir()


def save_local_vps_nodes(payload: dict, config_path: Path = DEFAULT_CONFIG) -> dict:
    """Write local ~/.config/workstation-net-kit/vps-nodes.yaml (mode 0600) and render preview configs.

    Never writes into any git repo and never echoes credentials back in its return value.
    """
    protocol = str(payload.get("protocol") or "hysteria2").strip().lower()
    if protocol not in ("hysteria2", "vless", "ss"):
        raise ValueError("protocol must be hysteria2, vless, or ss")
    server = str(payload.get("server") or "").strip()
    credential = str(payload.get("credential") or "").strip()
    sni = str(payload.get("sni") or server).strip()
    cipher = str(payload.get("cipher") or "aes-256-gcm").strip()
    try:
        value = payload.get("port", 443)
        if type(value) not in (int, str):
            raise ValueError
        port = int(value)
    except (TypeError, ValueError):
        raise ValueError("port must be an integer 1..65535")
    if not server or any(ch in server for ch in ("\n", "\r", " ", "\t")):
        raise ValueError("invalid primary VPS server host/IP")
    if not (1 <= port <= 65535):
        raise ValueError("port must be 1..65535")
    if not credential:
        raise ValueError("primary VPS password/UUID is required")

    blocks = ["proxies:"]
    if protocol == "hysteria2":
        blocks.append(
            f'  - name: "vps-primary-hy2"\n'
            f"    type: hysteria2\n"
            f"    server: {_safe_yaml_str(server)}\n"
            f"    port: {port}\n"
            f"    password: {_safe_yaml_str(credential)}\n"
            f"    sni: {_safe_yaml_str(sni)}\n"
            f"    client-fingerprint: chrome\n"
            f"    skip-cert-verify: false"
        )
    elif protocol == "vless":
        blocks.append(
            f'  - name: "vps-primary-vless"\n'
            f"    type: vless\n"
            f"    server: {_safe_yaml_str(server)}\n"
            f"    port: {port}\n"
            f"    uuid: {_safe_yaml_str(credential)}\n"
            f"    tls: true\n"
            f"    network: tcp\n"
            f"    flow: xtls-rprx-vision\n"
            f"    servername: {_safe_yaml_str(sni)}\n"
            f"    client-fingerprint: chrome"
        )
    else:
        blocks.append(
            f'  - name: "vps-primary-ss"\n'
            f"    type: ss\n"
            f"    server: {_safe_yaml_str(server)}\n"
            f"    port: {port}\n"
            f"    cipher: {_safe_yaml_str(cipher)}\n"
            f"    password: {_safe_yaml_str(credential)}\n"
            f"    udp: true"
        )

    sec_server = str(payload.get("secondary_server") or "").strip()
    sec_cred = str(payload.get("secondary_credential") or "").strip()
    sec_sni = str(payload.get("secondary_sni") or sec_server).strip()
    if bool(sec_server) != bool(sec_cred):
        raise ValueError("incomplete secondary VPS")
    node_count = 1
    if sec_server and sec_cred:
        raw = payload.get("secondary_port")
        if raw not in (None, "") and (type(raw) not in (int, str) or not str(raw).isdigit()):
            raise ValueError("invalid secondary port")
        sec_port = 443 if raw in (None, "") else int(raw)
        if any(ch in sec_server for ch in ("\n", "\r", " ", "\t")) or not (1 <= sec_port <= 65535):
            raise ValueError("invalid secondary VPS host or port")
        blocks.append(
            f'  - name: "vps-secondary-hy2"\n'
            f"    type: hysteria2\n"
            f"    server: {_safe_yaml_str(sec_server)}\n"
            f"    port: {sec_port}\n"
            f"    password: {_safe_yaml_str(sec_cred)}\n"
            f"    sni: {_safe_yaml_str(sec_sni)}\n"
            f"    client-fingerprint: chrome\n"
            f"    skip-cert-verify: false"
        )
        node_count = 2

    cfg_p = Path(config_path).expanduser()
    approved = setup_file_plan(cfg_p)
    if "revision" in payload and payload["revision"] != approved["revision"]:
        raise SetupChanged()
    if approved["files"]["machine"] == "create":
        cfg = _default_machine()
    else:
        cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
    if not isinstance(cfg, dict) or not isinstance(cfg.setdefault("proxy", {}), dict):
        raise ValueError("invalid machine settings")
    targets = _setup_targets(cfg_p)
    nodes_path = targets["nodes"]
    rendered_mihomo = targets["rendered"]
    nodes_yaml = "\n".join(blocks) + "\n"
    cfg["proxy"]["nodes_file"] = str(nodes_path)
    if payload.get("expected_country"):
        cc = str(payload["expected_country"]).strip()
        if not re.fullmatch("[A-Za-z]{2}", cc):
            raise ValueError("expected_country must be two letters")
        cfg["proxy"]["expected_country"] = cc.upper()
    render_mod = _load_sibling("wnk_render", "wnk-render.py")
    _publish_setup(cfg_p, {
        "nodes": nodes_yaml,
        "rendered": render_mod.render_mihomo_yaml(cfg, nodes_yaml=nodes_yaml),
        "machine": json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
    }, approved)

    return {
        "ok": True,
        "node_count": node_count,
        "nodes_file": str(nodes_path),
        "rendered_mihomo": str(rendered_mihomo),
        "message": f"已安全保存 {node_count} 个节点到本机（0600，不进 Git），并生成了预览配置 {rendered_mihomo}",
    }


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass
    ap = argparse.ArgumentParser(description="Environment readiness doctor & official-source installer.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="Check local installation & setup readiness")
    p_doc.add_argument("--config", default=os.environ.get("WNK_CONFIG") or str(DEFAULT_CONFIG))
    p_doc.add_argument("--pretty", action="store_true")

    p_ins = sub.add_parser("install", help="Install an allowlisted official component")
    p_ins.add_argument("component", choices=sorted(ALLOWED_COMPONENTS))
    p_ins.add_argument("--config", default=os.environ.get("WNK_CONFIG") or str(DEFAULT_CONFIG))
    p_ins.add_argument("--dry-run", action="store_true")
    p_ins.add_argument("--pretty", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "doctor":
        rep = run_doctor(Path(args.config))
        print(json.dumps(rep, ensure_ascii=False, indent=2 if args.pretty else None))
        return 0
    res = run_install(args.component, dry_run=args.dry_run, config_path=Path(args.config))
    print(json.dumps(res, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

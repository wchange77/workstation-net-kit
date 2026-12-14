#!/usr/bin/env python3
"""wnk-setup-agent.py — 100% local conversational setup & troubleshooting engine (stdlib only).

Powers the Cindy-styled Setup Agent inside wnk-ui.py with zero external LLM calls:
  - Deep local environment inspection (OS, mihomo, existing Clash/mihomo configs, remote desktop apps, ports)
  - Universal proxy URI / Base64 / Clash YAML / natural-text node parser (Hysteria2, VLESS, SS, Trojan)
  - Official MetaCubeX/mihomo user-space installer (zero admin/sudo required)
  - Config syntax validation (`mihomo -t`), atomic deployment, and managed start/reload
  - Local UI-mediated 60s rollback-fuse apply, gated confirm, and instant rollback

Never echoes passwords, UUIDs, controller secrets, raw file paths, or fuse tokens to callers.
"""
from __future__ import annotations

import base64
import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
WIN = os.name == "nt"
MAC = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")
NO_WINDOW = 0x08000000 if WIN else 0
DETACHED = (0x00000008 | 0x00000200 | NO_WINDOW) if WIN else 0

ALLOWED_DOWNLOAD_HOSTS = frozenset({
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})
MAX_DOWNLOAD_BYTES = 45 * 1024 * 1024
MAX_EXTRACT_BYTES = 90 * 1024 * 1024

REMOTE_DESKTOP_PRESETS = {
    "sunlogin": ([".oray.com", ".oray.net", ".awesun.com", ".sunlogin.net"], ["sunlogin", "awesun", "oray"]),
    "todesk": ([".todesk.com", ".todesk.net"], ["todesk", "todeskd"]),
    "rustdesk": ([".rustdesk.com"], ["rustdesk"]),
    "none": ([], []),
}

COUNTRY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("US", ("🇺🇸", "美国", "美西", "美东", "洛杉矶", "圣何塞", "硅谷", "西雅图", "纽约", "芝加哥", "达拉斯", "usa", "united states", "los angeles", "san jose", "seattle", "new york")),
    ("JP", ("🇯🇵", "日本", "东京", "大阪", "japan", "tokyo", "osaka")),
    ("SG", ("🇸🇬", "新加坡", "狮城", "singapore")),
    ("HK", ("🇭🇰", "香港", "hong kong", "hongkong")),
    ("TW", ("🇹🇼", "台湾", "台北", "taiwan", "taipei")),
    ("GB", ("🇬🇧", "英国", "伦敦", "uk", "united kingdom", "london", "britain")),
    ("DE", ("🇩🇪", "德国", "法兰克福", "germany", "frankfurt")),
    ("KR", ("🇰🇷", "韩国", "首尔", "korea", "seoul")),
    ("NL", ("🇳🇱", "荷兰", "阿姆斯特丹", "netherlands", "amsterdam")),
    ("CA", ("🇨🇦", "加拿大", "多伦多", "温哥华", "canada", "toronto", "vancouver")),
    ("AU", ("🇦🇺", "澳大利亚", "澳洲", "悉尼", "australia", "sydney")),
    ("FR", ("🇫🇷", "法国", "巴黎", "france", "paris")),
)

URI_RE = re.compile(r"(?:hysteria2|hy2|vless|ss|trojan)://[^\s<>'\"`]+", re.IGNORECASE)
SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9._:\-\[\]]{1,253}$")
SAFE_LABEL_RE = re.compile(r"[^A-Za-z0-9._-]+")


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


def _norm_arch() -> str:
    m = (platform.machine() or "").lower()
    if m in ("arm64", "aarch64"):
        return "arm64"
    if m in ("x86_64", "amd64", "x64"):
        return "amd64"
    return m or "amd64"


def _macos_major() -> int:
    if not MAC:
        return 0
    try:
        return int(platform.mac_ver()[0].split(".")[0])
    except (ValueError, IndexError):
        return 0


def _mask_host(host: str) -> str:
    h = host.strip().strip("[]")
    if not h:
        return "***"
    if len(h) <= 4:
        return h[0] + "***"
    parts = h.split(".")
    if len(parts) >= 2 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.*.*.{parts[-1]}"
    if len(parts) >= 2:
        first = parts[0]
        head = first[:2] if len(first) > 2 else first[:1]
        return f"{head}***." + ".".join(parts[-1:])
    return h[:2] + "***" + h[-2:]


def _infer_country(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    for code, needles in COUNTRY_HINTS:
        for needle in needles:
            if needle in low or needle in raw:
                return code
    m = re.search(r"(?:^|[\s\-_|#\[\(])(US|JP|SG|HK|TW|GB|UK|DE|KR|NL|CA|AU|FR)(?:$|[\s\-_|#\]\)0-9])", raw.upper())
    if m:
        c = m.group(1)
        return "GB" if c == "UK" else c
    return ""


def _b64_decode_loose(raw: str) -> str | None:
    s = re.sub(r"\s+", "", raw or "")
    if not s or len(s) < 4:
        return None
    pad = (-len(s)) % 4
    padded = s + ("=" * pad)
    for fn in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            decoded = fn(padded.encode("ascii"))
            txt = decoded.decode("utf-8")
            if txt:
                return txt
        except Exception:
            continue
    return None


def _safe_yaml_str(val: str) -> str:
    return json.dumps(str(val).strip(), ensure_ascii=False)


def _clean_node_name(raw: str, prefix: str, idx: int) -> str:
    label = urllib.parse.unquote(raw or "").strip()
    cleaned = SAFE_LABEL_RE.sub("-", label).strip("-")[:32]
    if not cleaned:
        return f"{prefix}-{idx}"
    return cleaned


def _validate_host(host: str) -> str:
    h = (host or "").strip()
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    if not h or not SAFE_HOST_RE.fullmatch(h) or any(ch in h for ch in (" ", "\t", "\r", "\n", "/", "?", "#", "@")):
        return ""
    return h


def _parse_port(raw, default: int | None = None) -> int | None:
    if raw is None or raw == "":
        return default
    try:
        p = int(str(raw).strip())
        return p if 1 <= p <= 65535 else None
    except ValueError:
        return None


def _parse_single_uri(uri: str, idx: int) -> dict | None:
    try:
        parsed = urllib.parse.urlsplit(uri.strip())
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("hysteria2", "hy2", "vless", "ss", "trojan"):
        return None

    qs = {k.lower(): (v[0] if v else "") for k, v in urllib.parse.parse_qs(parsed.query, keep_blank_values=True).items()}
    frag = urllib.parse.unquote(parsed.fragment or "").strip()

    if scheme in ("hysteria2", "hy2"):
        host = _validate_host(parsed.hostname or "")
        port = _parse_port(parsed.port, 443)
        cred = urllib.parse.unquote(parsed.username or "")
        if parsed.password:
            cred = f"{cred}:{urllib.parse.unquote(parsed.password)}"
        if not host or not port or not cred:
            return None
        sni = _validate_host(qs.get("sni") or qs.get("peer") or "") or host
        insecure = qs.get("insecure", qs.get("skip-cert-verify", "")).lower() in ("1", "true", "yes")
        obfs = (qs.get("obfs") or "").strip().lower()
        obfs_pw = urllib.parse.unquote(qs.get("obfs-password") or "").strip()
        pin = (qs.get("pinsha256") or "").strip()
        node: dict = {
            "protocol": "hysteria2",
            "name": f"vps-primary-hy2" if idx == 0 else (f"vps-secondary-hy2" if idx == 1 else _clean_node_name(frag, "vps-hy2", idx + 1)),
            "display_name": frag or f"Hysteria2 #{idx + 1}",
            "server": host,
            "port": port,
            "credential": cred,
            "sni": sni,
            "skip_cert_verify": insecure,
            "network": "udp",
            "inferred_country": _infer_country(frag),
        }
        if obfs in ("salamander",) and obfs_pw:
            node["obfs"] = obfs
            node["obfs_password"] = obfs_pw
        if pin:
            node["fingerprint"] = pin
        return node

    if scheme == "vless":
        host = _validate_host(parsed.hostname or "")
        port = _parse_port(parsed.port, 443)
        uuid = urllib.parse.unquote(parsed.username or "").strip()
        if not host or not port or not uuid:
            return None
        security = (qs.get("security") or "tls").lower()
        sni = _validate_host(qs.get("sni") or qs.get("servername") or "") or host
        net = (qs.get("type") or "tcp").lower()
        if net not in ("tcp", "ws", "grpc", "h2"):
            net = "tcp"
        flow = (qs.get("flow") or "").strip()
        if not flow and net == "tcp" and security in ("tls", "reality"):
            flow = "xtls-rprx-vision"
        fp = (qs.get("fp") or "chrome").strip() or "chrome"
        pbk = (qs.get("pbk") or "").strip()
        sid = (qs.get("sid") or "").strip()
        ws_path = urllib.parse.unquote(qs.get("path") or "").strip()
        ws_host = _validate_host(qs.get("host") or "")
        grpc_svc = urllib.parse.unquote(qs.get("servicename") or "").strip()
        insecure = qs.get("allowinsecure", qs.get("insecure", "")).lower() in ("1", "true", "yes")
        node = {
            "protocol": "vless",
            "name": "vps-primary-vless" if idx == 0 else ("vps-secondary-vless" if idx == 1 else _clean_node_name(frag, "vps-vless", idx + 1)),
            "display_name": frag or f"VLESS #{idx + 1}",
            "server": host,
            "port": port,
            "credential": uuid,
            "sni": sni,
            "tls": security in ("tls", "reality"),
            "security": security,
            "network": net,
            "flow": flow,
            "fp": fp,
            "skip_cert_verify": insecure,
            "inferred_country": _infer_country(frag),
        }
        if security == "reality" and pbk:
            node["reality_pbk"] = pbk
            node["reality_sid"] = sid
        if net == "ws":
            node["ws_path"] = ws_path or "/"
            if ws_host:
                node["ws_host"] = ws_host
        elif net == "grpc" and grpc_svc:
            node["grpc_service"] = grpc_svc
        return node

    if scheme == "trojan":
        host = _validate_host(parsed.hostname or "")
        port = _parse_port(parsed.port, 443)
        cred = urllib.parse.unquote(parsed.username or "")
        if parsed.password:
            cred = f"{cred}:{urllib.parse.unquote(parsed.password)}"
        if not host or not port or not cred:
            return None
        sni = _validate_host(qs.get("sni") or qs.get("peer") or "") or host
        net = (qs.get("type") or "tcp").lower()
        if net not in ("tcp", "ws", "grpc"):
            net = "tcp"
        fp = (qs.get("fp") or "chrome").strip() or "chrome"
        insecure = qs.get("allowinsecure", qs.get("insecure", "")).lower() in ("1", "true", "yes")
        node = {
            "protocol": "trojan",
            "name": "vps-primary-trojan" if idx == 0 else ("vps-secondary-trojan" if idx == 1 else _clean_node_name(frag, "vps-trojan", idx + 1)),
            "display_name": frag or f"Trojan #{idx + 1}",
            "server": host,
            "port": port,
            "credential": cred,
            "sni": sni,
            "network": net,
            "fp": fp,
            "skip_cert_verify": insecure,
            "inferred_country": _infer_country(frag),
        }
        if net == "ws":
            node["ws_path"] = urllib.parse.unquote(qs.get("path") or "/").strip() or "/"
            ws_host = _validate_host(qs.get("host") or "")
            if ws_host:
                node["ws_host"] = ws_host
        elif net == "grpc":
            grpc_svc = urllib.parse.unquote(qs.get("servicename") or "").strip()
            if grpc_svc:
                node["grpc_service"] = grpc_svc
        return node

    # Shadowsocks (SIP002 & legacy base64)
    host = _validate_host(parsed.hostname or "")
    port = _parse_port(parsed.port)
    cipher = ""
    password = ""
    if host and port and parsed.username:
        user_raw = urllib.parse.unquote(parsed.username)
        if parsed.password is not None:
            cipher = user_raw
            password = urllib.parse.unquote(parsed.password)
        else:
            decoded = _b64_decode_loose(user_raw)
            if decoded and ":" in decoded:
                cipher, password = decoded.split(":", 1)
    else:
        body = uri.strip()[5:].split("#", 1)[0].split("?", 1)[0]
        decoded = _b64_decode_loose(body)
        if decoded and "@" in decoded:
            userinfo, hostport = decoded.rsplit("@", 1)
            if ":" in userinfo and ":" in hostport:
                cipher, password = userinfo.split(":", 1)
                h_raw, p_raw = hostport.rsplit(":", 1)
                host = _validate_host(h_raw)
                port = _parse_port(p_raw)
    if not host or not port or not cipher or not password:
        return None
    return {
        "protocol": "ss",
        "name": "vps-primary-ss" if idx == 0 else ("vps-secondary-ss" if idx == 1 else _clean_node_name(frag, "vps-ss", idx + 1)),
        "display_name": frag or f"Shadowsocks #{idx + 1}",
        "server": host,
        "port": port,
        "cipher": cipher.strip(),
        "credential": password,
        "sni": "",
        "network": "tcp",
        "inferred_country": _infer_country(frag),
    }


def _parse_yaml_proxies_block(text: str) -> tuple[list[dict], str] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    has_proxies_header = bool(re.search(r"(?m)^proxies\s*:", raw))
    has_item_header = bool(re.search(r"(?m)^\s*-\s*name\s*:", raw))
    if not has_proxies_header and not has_item_header:
        return None

    if has_proxies_header:
        imp_mod = _load_sibling("wnk_import", "wnk-import.py")
        sec = imp_mod.split_mihomo_sections(raw)["sections"]
        if "proxies" not in sec:
            return None
        lines = sec["proxies"]
    else:
        lines = ["proxies:"] + [("  " + ln if not ln.startswith("  ") else ln) for ln in raw.splitlines()]

    nodes: list[dict] = []
    cur: dict | None = None
    for ln in lines[1:]:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m_name = re.match(r"""^-\s*name\s*:\s*["']?([^"'#\n]+?)["']?\s*$""", s)
        if m_name:
            cur = {"display_name": m_name.group(1).strip(), "protocol": "", "server": "", "port": 0, "sni": "", "inferred_country": _infer_country(m_name.group(1))}
            nodes.append(cur)
        elif cur is not None and ":" in s and not s.startswith("- "):
            k, v = s.split(":", 1)
            k = k.strip().lower()
            v = v.strip().strip("\"'")
            if k == "type":
                cur["protocol"] = v.lower()
            elif k == "server":
                cur["server"] = _validate_host(v)
            elif k == "port":
                cur["port"] = _parse_port(v, 0) or 0
            elif k in ("sni", "servername"):
                cur["sni"] = v
            elif k in ("password", "uuid"):
                cur["has_cred"] = bool(v)

    valid = [n for n in nodes if n["protocol"] and n["server"] and n["port"] > 0]
    if not valid:
        return None
    clean_yaml = "\n".join(lines).rstrip() + "\n"
    return valid, clean_yaml


def _parse_conversational_fields(text: str, draft: dict | None = None) -> dict:
    raw = (text or "").strip()
    low = raw.lower()
    merged = dict(draft or {})

    # Protocol detection
    if re.search(r"\b(hysteria2|hy2)\b", low):
        merged["protocol"] = "hysteria2"
    elif re.search(r"\bvless\b", low):
        merged["protocol"] = "vless"
    elif re.search(r"\btrojan\b", low):
        merged["protocol"] = "trojan"
    elif re.search(r"\b(shadowsocks|ss)\b", low):
        merged["protocol"] = "ss"

    # Key-value patterns (Chinese or English; require word/punctuation boundary + separator)
    kv_host = re.search(r"(?:^|[\s,，;；])(?:服务器|地址|主机|节点地址|server|host|ip)(?:\s*[:：=]\s*|\s+)([A-Za-z0-9._\-:\[\]]+)", raw, re.IGNORECASE)
    if kv_host:
        cand = kv_host.group(1)
        if ":" in cand and not cand.startswith("[") and cand.count(":") == 1:
            h_part, p_part = cand.split(":", 1)
            if _validate_host(h_part) and _parse_port(p_part):
                merged["server"] = _validate_host(h_part)
                merged["port"] = _parse_port(p_part)
        elif _validate_host(cand):
            merged["server"] = _validate_host(cand)

    kv_port = re.search(r"(?:^|[\s,，;；])(?:端口|port)(?:\s*[:：=]\s*|\s+)(\d{1,5})", raw, re.IGNORECASE)
    if kv_port:
        p = _parse_port(kv_port.group(1))
        if p:
            merged["port"] = p

    kv_cred = re.search(r"(?:^|[\s,，;；])(?:密码|口令|凭据|密钥|uuid|password|pass|pwd)(?:\s*[:：=]\s*|\s+)(\S+)", raw, re.IGNORECASE)
    if kv_cred:
        merged["credential"] = kv_cred.group(1).strip().strip("\"'")

    kv_sni = re.search(r"(?:^|[\s,，;；])(?:sni|servername|伪装域名)(?:\s*[:：=]\s*|\s+)([A-Za-z0-9._\-]+)", raw, re.IGNORECASE)
    if kv_sni and _validate_host(kv_sni.group(1)):
        merged["sni"] = kv_sni.group(1).strip()

    kv_cipher = re.search(r"(?:^|[\s,，;；])(?:加密|cipher|method)(?:\s*[:：=]\s*|\s+)([A-Za-z0-9\-]+)", raw, re.IGNORECASE)
    if kv_cipher:
        merged["cipher"] = kv_cipher.group(1).strip()

    # Bare UUID detection
    if not merged.get("credential"):
        u = re.search(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", raw)
        if u:
            merged["credential"] = u.group(0)
            merged.setdefault("protocol", "vless")

    # Bare host:port detection
    if not merged.get("server"):
        hp = re.search(r"\b((?:\d{1,3}\.){3}\d{1,3}|[a-zA-Z0-9][a-zA-Z0-9\-]*(?:\.[a-zA-Z0-9\-]+)+):(\d{1,5})\b", raw)
        if hp and _validate_host(hp.group(1)) and _parse_port(hp.group(2)):
            merged["server"] = _validate_host(hp.group(1))
            merged.setdefault("port", _parse_port(hp.group(2)))
    if not merged.get("server"):
        bare_h = re.search(r"\b((?:\d{1,3}\.){3}\d{1,3}|[a-zA-Z0-9][a-zA-Z0-9\-]*(?:\.[a-zA-Z]{2,})+)\b", raw)
        if bare_h and _validate_host(bare_h.group(1)):
            merged["server"] = _validate_host(bare_h.group(1))

    # If draft already had server (or multi-line turn gave server then bare password token)
    if merged.get("server") and not merged.get("credential"):
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if draft and draft.get("server") and len(raw.split()) == 1 and len(raw) >= 4 and not raw.isdigit():
            merged["credential"] = raw
        elif len(lines) >= 2:
            tail = lines[-1]
            if len(tail.split()) == 1 and len(tail) >= 4 and not tail.isdigit() and tail != merged["server"]:
                merged["credential"] = tail

    country = _infer_country(raw)
    if country:
        merged["inferred_country"] = country

    return merged


def render_nodes_yaml(nodes: list[dict], raw_yaml: str | None = None) -> str:
    if raw_yaml:
        return raw_yaml if raw_yaml.endswith("\n") else raw_yaml + "\n"

    blocks = ["proxies:"]
    used_names: set[str] = set()
    for idx, n in enumerate(nodes):
        proto = n["protocol"]
        name = n.get("name") or f"vps-node-{idx + 1}"
        if name in used_names:
            name = f"{name}-{idx + 1}"
        used_names.add(name)
        sni = n.get("sni") or n["server"]
        insecure = "true" if n.get("skip_cert_verify") else "false"
        if proto == "hysteria2":
            lines = [
                f"  - name: {_safe_yaml_str(name)}",
                "    type: hysteria2",
                f"    server: {_safe_yaml_str(n['server'])}",
                f"    port: {int(n['port'])}",
                f"    password: {_safe_yaml_str(n['credential'])}",
                f"    sni: {_safe_yaml_str(sni)}",
                "    client-fingerprint: chrome",
                f"    skip-cert-verify: {insecure}",
            ]
            if n.get("obfs") and n.get("obfs_password"):
                lines.append(f"    obfs: {_safe_yaml_str(n['obfs'])}")
                lines.append(f"    obfs-password: {_safe_yaml_str(n['obfs_password'])}")
            if n.get("fingerprint"):
                lines.append(f"    fingerprint: {_safe_yaml_str(n['fingerprint'])}")
            blocks.append("\n".join(lines))
        elif proto == "vless":
            net = n.get("network") or "tcp"
            fp = n.get("fp") or "chrome"
            lines = [
                f"  - name: {_safe_yaml_str(name)}",
                "    type: vless",
                f"    server: {_safe_yaml_str(n['server'])}",
                f"    port: {int(n['port'])}",
                f"    uuid: {_safe_yaml_str(n['credential'])}",
                f"    tls: {'true' if n.get('tls', True) else 'false'}",
                f"    network: {net}",
                f"    servername: {_safe_yaml_str(sni)}",
                f"    client-fingerprint: {_safe_yaml_str(fp)}",
                f"    skip-cert-verify: {insecure}",
            ]
            if n.get("flow"):
                lines.append(f"    flow: {_safe_yaml_str(n['flow'])}")
            if n.get("reality_pbk"):
                lines.append("    reality-opts:")
                lines.append(f"      public-key: {_safe_yaml_str(n['reality_pbk'])}")
                if n.get("reality_sid"):
                    lines.append(f"      short-id: {_safe_yaml_str(n['reality_sid'])}")
            if net == "ws":
                lines.append("    ws-opts:")
                lines.append(f"      path: {_safe_yaml_str(n.get('ws_path') or '/')}")
                if n.get("ws_host"):
                    lines.append("      headers:")
                    lines.append(f"        Host: {_safe_yaml_str(n['ws_host'])}")
            elif net == "grpc" and n.get("grpc_service"):
                lines.append("    grpc-opts:")
                lines.append(f"      grpc-service-name: {_safe_yaml_str(n['grpc_service'])}")
            blocks.append("\n".join(lines))
        elif proto == "trojan":
            net = n.get("network") or "tcp"
            fp = n.get("fp") or "chrome"
            lines = [
                f"  - name: {_safe_yaml_str(name)}",
                "    type: trojan",
                f"    server: {_safe_yaml_str(n['server'])}",
                f"    port: {int(n['port'])}",
                f"    password: {_safe_yaml_str(n['credential'])}",
                f"    sni: {_safe_yaml_str(sni)}",
                f"    client-fingerprint: {_safe_yaml_str(fp)}",
                f"    skip-cert-verify: {insecure}",
            ]
            if net != "tcp":
                lines.append(f"    network: {net}")
            if net == "ws":
                lines.append("    ws-opts:")
                lines.append(f"      path: {_safe_yaml_str(n.get('ws_path') or '/')}")
                if n.get("ws_host"):
                    lines.append("      headers:")
                    lines.append(f"        Host: {_safe_yaml_str(n['ws_host'])}")
            elif net == "grpc" and n.get("grpc_service"):
                lines.append("    grpc-opts:")
                lines.append(f"      grpc-service-name: {_safe_yaml_str(n['grpc_service'])}")
            blocks.append("\n".join(lines))
        elif proto == "ss":
            lines = [
                f"  - name: {_safe_yaml_str(name)}",
                "    type: ss",
                f"    server: {_safe_yaml_str(n['server'])}",
                f"    port: {int(n['port'])}",
                f"    cipher: {_safe_yaml_str(n.get('cipher') or 'aes-256-gcm')}",
                f"    password: {_safe_yaml_str(n['credential'])}",
                "    udp: true",
            ]
            blocks.append("\n".join(lines))
    return "\n".join(blocks) + "\n"


def _summarize_nodes_redacted(nodes: list[dict], source_kind: str) -> dict:
    summaries = []
    country = ""
    for n in nodes:
        if not country and n.get("inferred_country"):
            country = n["inferred_country"]
        summaries.append({
            "protocol": n.get("protocol", ""),
            "port": int(n.get("port") or 0),
            "host_hint": _mask_host(n.get("server") or ""),
            "display_name": str(n.get("display_name") or n.get("name") or "")[:40],
            "has_sni": bool(n.get("sni")),
            "has_reality": bool(n.get("reality_pbk")),
            "network": n.get("network") or "tcp",
            "inferred_country": n.get("inferred_country") or "",
        })
    return {
        "status": "ok",
        "source_kind": source_kind,
        "node_count": len(summaries),
        "expected_country": country or "US",
        "nodes": summaries,
    }


def parse_node_input(text: str, draft: dict | None = None, *, include_internal: bool = False) -> dict:
    """Parse proxy links, Base64 subscriptions, Clash YAML, or natural text.

    When include_internal=False (default for HTTP API), NEVER returns credentials or full hosts.
    """
    raw = (text or "").strip()
    if not raw and not draft:
        return {"status": "none", "node_count": 0, "nodes": [], "missing": ["server", "credential"]}

    # 1. Direct share URIs in text
    uris = URI_RE.findall(raw)
    source_kind = "uri"
    if not uris and len(raw) >= 24 and "\n" not in raw.strip() and " " not in raw.strip():
        decoded = _b64_decode_loose(raw)
        if decoded:
            b64_uris = URI_RE.findall(decoded)
            if b64_uris:
                uris = b64_uris
                source_kind = "base64-subscription"

    if uris:
        parsed_nodes: list[dict] = []
        for uri in uris[:12]:
            node = _parse_single_uri(uri, len(parsed_nodes))
            if node:
                parsed_nodes.append(node)
        if parsed_nodes:
            res = _summarize_nodes_redacted(parsed_nodes, source_kind)
            if include_internal:
                res["_nodes"] = parsed_nodes
                res["_nodes_yaml"] = render_nodes_yaml(parsed_nodes)
            return res

    # 2. Clash / mihomo YAML snippet
    yaml_res = _parse_yaml_proxies_block(raw)
    if yaml_res:
        yaml_nodes, clean_yaml = yaml_res
        res = _summarize_nodes_redacted(yaml_nodes, "clash-yaml")
        if include_internal:
            res["_nodes"] = yaml_nodes
            res["_nodes_yaml"] = clean_yaml
        return res

    # 3. Natural language / key-value slot filling
    fields = _parse_conversational_fields(raw, draft=draft)
    has_server = bool(fields.get("server"))
    has_cred = bool(fields.get("credential"))
    if has_server and has_cred:
        proto = fields.get("protocol") or "hysteria2"
        port = _parse_port(fields.get("port"), 443) or 443
        node = {
            "protocol": proto,
            "name": f"vps-primary-{'hy2' if proto == 'hysteria2' else proto}",
            "display_name": f"{proto.upper()} #{1}",
            "server": fields["server"],
            "port": port,
            "credential": fields["credential"],
            "sni": fields.get("sni") or ("" if proto == "ss" else fields["server"]),
            "cipher": fields.get("cipher") or "aes-256-gcm",
            "network": "udp" if proto == "hysteria2" else "tcp",
            "inferred_country": fields.get("inferred_country") or "",
        }
        res = _summarize_nodes_redacted([node], "conversational")
        if include_internal:
            res["_nodes"] = [node]
            res["_nodes_yaml"] = render_nodes_yaml([node])
        return res

    if has_server or has_cred or fields.get("protocol") or fields.get("port"):
        missing = []
        if not has_server:
            missing.append("server")
        if not has_cred:
            missing.append("credential")
        out = {
            "status": "incomplete",
            "node_count": 0,
            "nodes": [],
            "missing": missing,
            "draft_redacted": {
                "protocol": fields.get("protocol") or "hysteria2",
                "port": _parse_port(fields.get("port"), 443) or 443,
                "host_hint": _mask_host(fields["server"]) if has_server else "",
                "has_server": has_server,
                "has_credential": has_cred,
                "expected_country": fields.get("inferred_country") or "",
            },
        }
        return out

    return {"status": "none", "node_count": 0, "nodes": [], "missing": ["server", "credential"]}


def _detect_remote_desktop_apps() -> list[str]:
    found: list[str] = []
    if MAC:
        checks = {
            "sunlogin": ("/Applications/SunloginClient.app", "/Applications/AweSun.app"),
            "todesk": ("/Applications/ToDesk.app",),
            "rustdesk": ("/Applications/RustDesk.app",),
        }
        for key, paths in checks.items():
            if any(Path(p).exists() for p in paths):
                found.append(key)
    elif WIN:
        pf = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        pf86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        la = Path(os.environ.get("LOCALAPPDATA", ""))
        checks = {
            "sunlogin": (pf / "Oray/SunLogin", pf86 / "Oray/SunLogin"),
            "todesk": (pf / "ToDesk", pf86 / "ToDesk"),
            "rustdesk": (pf / "RustDesk", la / "RustDesk"),
        }
        for key, paths in checks.items():
            if any(p.exists() for p in paths):
                found.append(key)
    else:
        checks = {
            "sunlogin": ("sunloginclient", "awesun"),
            "todesk": ("todesk",),
            "rustdesk": ("rustdesk",),
        }
        for key, bins in checks.items():
            if any(shutil.which(b) for b in bins):
                found.append(key)
    return found


def _local_import_candidates(config_path: Path) -> list[dict]:
    """Scan well-known local mihomo/Clash config paths. Returns internal path + safe metadata."""
    home = Path.home()
    raw_cands: list[tuple[str, Path]] = []
    if MAC:
        raw_cands = [
            ("mihomo-split", home / ".config/mihomo-split/config.yaml"),
            ("mihomo", home / ".config/mihomo/config.yaml"),
            ("clash-verge", home / "Library/Application Support/io.github.clash-verge-rev.clash-verge-rev/clash-verge.yaml"),
            ("clash", home / ".config/clash/config.yaml"),
        ]
    elif WIN:
        la = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData/Local")))
        roam = Path(os.environ.get("APPDATA", str(home / "AppData/Roaming")))
        raw_cands = [
            ("mihomo-split", Path(r"C:\ProgramData\mihomo-split\config.yaml")),
            ("wnk-mihomo", la / "workstation-net-kit/mihomo/config.yaml"),
            ("clash-verge", roam / "io.github.clash-verge-rev.clash-verge-rev/clash-verge.yaml"),
            ("mihomo", home / ".config/mihomo/config.yaml"),
        ]
    else:
        raw_cands = [
            ("mihomo-split", home / ".config/mihomo-split/config.yaml"),
            ("mihomo", home / ".config/mihomo/config.yaml"),
            ("clash-verge", home / ".local/share/io.github.clash-verge-rev.clash-verge-rev/clash-verge.yaml"),
            ("clash", home / ".config/clash/config.yaml"),
        ]

    imp_mod = _load_sibling("wnk_import", "wnk-import.py")
    seen: set[Path] = set()
    out: list[dict] = []
    for label, p in raw_cands:
        try:
            rp = p.resolve()
            if rp in seen or not p.is_file() or p.is_symlink():
                continue
            seen.add(rp)
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            if "REPLACE_WITH_" in txt or "203.0.113." in txt or "198.51.100." in txt:
                continue
            parsed = imp_mod.split_mihomo_sections(txt)
            if "proxies" not in parsed["sections"]:
                continue
            node_count = sum(1 for ln in parsed["sections"]["proxies"] if re.match(r"^\s*-\s*name\s*:", ln))
            if node_count <= 0:
                continue
            port_s = parsed["scalars"].get("mixed-port", "")
            out.append({
                "id": f"cand-{len(out)}",
                "label": label,
                "node_count": node_count,
                "mixed_port": int(port_s) if port_s.isdigit() else 7897,
                "_path": p,
            })
        except OSError:
            continue
    return out


def _user_mihomo_bin_path() -> Path:
    if WIN:
        la = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        return la / "workstation-net-kit/mihomo/mihomo.exe"
    return Path.home() / ".local/bin/mihomo"


def _user_mihomo_config_path() -> Path:
    if WIN:
        la = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        return la / "workstation-net-kit/mihomo/config.yaml"
    return Path.home() / ".config/mihomo-split/config.yaml"


def _dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".wnk-write-{os.getpid()}.tmp"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def inspect_environment(config_path: Path, state_dir: Path) -> dict:
    """Inspect local setup readiness and return strictly sanitized metadata for the Setup Agent UI."""
    env_mod = _load_sibling("wnk_env", "wnk-env.py")
    ui_mod = _load_sibling("wnk_ui", "wnk-ui.py")
    verify_mod = _load_sibling("wnk_verify", "wnk-verify.py")

    cfg_p = Path(config_path).expanduser()
    os_norm = _norm_os()
    arch = _norm_arch()
    cfg = None
    cfg_corrupted = False
    if cfg_p.is_file():
        try:
            loaded = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                cfg = loaded
            else:
                cfg_corrupted = True
        except (OSError, ValueError):
            cfg_corrupted = True

    doctor = env_mod.run_doctor(cfg_p)
    by_id = {it["id"]: it for it in (doctor.get("items") or [])}
    verify_rep = verify_mod.run_verify(cfg, offline=True, live=False) if isinstance(cfg, dict) else None
    issues = (verify_rep or {}).get("issues") or []
    blocking_codes = [i["code"] for i in issues if i.get("blocking")]
    warning_codes = [i["code"] for i in issues if not i.get("blocking")]

    mh_bin = env_mod._find_mihomo_bin()
    mh_state = (verify_rep or {}).get("mihomo") or {}
    mixed_port = int((cfg or {}).get("proxy", {}).get("mixed_port", 7897))
    port_up = bool(mh_state.get("listening")) if verify_rep is not None else verify_mod.tcp_listening("127.0.0.1", mixed_port, timeout=0.6)

    cands = _local_import_candidates(cfg_p)
    safe_cands = [
        {"id": c["id"], "label": c["label"], "node_count": c["node_count"], "mixed_port": c["mixed_port"]}
        for c in cands
    ]

    detected_rd = _detect_remote_desktop_apps()
    current_rd = ((cfg or {}).get("remote_desktop_bypass") or {}).get("preset") if cfg else (detected_rd[0] if detected_rd else "none")
    current_router = ((cfg or {}).get("proxy") or {}).get("per_app_router") if cfg else ("system-proxy" if not LINUX else "none")
    current_country = ((cfg or {}).get("proxy") or {}).get("expected_country") or "US"
    ts_enabled = bool(((cfg or {}).get("tailscale") or {}).get("enabled", False)) if cfg else False

    vps_item = by_id.get("vps_nodes") or {}
    vps_ready = bool(vps_item.get("ready"))
    vps_info = env_mod._inspect_vps_nodes(cfg, cfg_p.parent)

    fuse = ui_mod.read_fuse_summary(str(state_dir))
    brew_ok = bool(shutil.which("brew")) if MAC else False
    winget_ok = bool(shutil.which("winget")) if WIN else False

    return {
        "ok": True,
        "platform": os_norm,
        "arch": arch,
        "macos_major": _macos_major(),
        "configured": cfg is not None,
        "config_corrupted": cfg_corrupted,
        "can_apply_os_proxy": os_norm in ("darwin", "windows"),
        "can_auto_install_mihomo": True,
        "has_brew": brew_ok,
        "has_winget": winget_ok,
        "mihomo": {
            "installed": bool(mh_bin),
            "listening": port_up,
            "controller_ok": bool(mh_state.get("controller_ok")),
            "port": mixed_port,
        },
        "vps": {
            "ready": vps_ready,
            "status": vps_info.get("status", "missing"),
            "node_count": int(vps_info.get("node_count") or 0),
        },
        "tailscale": {
            "installed": bool((by_id.get("tailscale") or {}).get("installed")),
            "enabled": ts_enabled,
            "ready": bool((by_id.get("tailscale") or {}).get("ready")),
        },
        "per_app_router": {
            "kind": (by_id.get("per_app_router") or {}).get("component", "none"),
            "configured": current_router,
            "installed": bool((by_id.get("per_app_router") or {}).get("installed")),
            "ready": bool((by_id.get("per_app_router") or {}).get("ready")),
        },
        "remote_desktop": {
            "detected": detected_rd,
            "current": current_rd or "none",
        },
        "expected_country": current_country,
        "import_candidates": safe_cands,
        "fuse": fuse,
        "verify": {
            "ok": bool((verify_rep or {}).get("ok")),
            "blocking_codes": blocking_codes,
            "warning_codes": warning_codes,
        },
    }


def _apply_profile_fields(cfg: dict, profile: str | None, remote_desktop: str | None, expected_country: str | None) -> dict:
    os_norm = _norm_os()
    cfg.setdefault("machine", {})["os"] = os_norm
    proxy = cfg.setdefault("proxy", {})

    if profile == "simple":
        proxy["per_app_router"] = "system-proxy" if os_norm in ("darwin", "windows") else "none"
        cfg.setdefault("tailscale", {})["enabled"] = False
        cfg["tailscale"]["forbid_exit_node"] = True
    elif profile == "full":
        if os_norm == "darwin":
            proxy["per_app_router"] = "antify" if _macos_major() >= 14 or Path("/Applications/Antify.app").is_dir() else "system-proxy"
        elif os_norm == "windows":
            proxy["per_app_router"] = "proxybridge"
        else:
            proxy["per_app_router"] = "none"
        cfg.setdefault("tailscale", {})["enabled"] = True
        cfg["tailscale"]["forbid_exit_node"] = True

    if remote_desktop is not None:
        rd_key = str(remote_desktop).strip().lower()
        if rd_key not in REMOTE_DESKTOP_PRESETS:
            raise ValueError("invalid remote_desktop preset")
        doms, procs = REMOTE_DESKTOP_PRESETS[rd_key]
        cfg["remote_desktop_bypass"] = {
            "enabled": rd_key != "none",
            "preset": rd_key,
            "domains": list(doms),
            "processes": list(procs),
        }

    if expected_country:
        cc = str(expected_country).strip().upper()
        if not re.fullmatch(r"[A-Z]{2}", cc):
            raise ValueError("expected_country must be two letters")
        proxy["expected_country"] = cc

    if WIN:
        cur_raw = str(proxy.get("config_path") or "").strip()
        cur_p = Path(cur_raw).expanduser() if cur_raw else None
        if not cur_raw or (
            cur_p == Path(r"C:\ProgramData\mihomo-split\config.yaml")
            and not cur_p.is_file()
            and not (cur_p.parent.is_dir() and os.access(cur_p.parent, os.W_OK))
        ):
            proxy["config_path"] = str(_user_mihomo_config_path())
    return cfg


def save_agent_setup(payload: dict, config_path: Path) -> dict:
    """Atomically initialize/update profile + nodes (from raw text, structured node, or local import candidate)."""
    env_mod = _load_sibling("wnk_env", "wnk-env.py")
    render_mod = _load_sibling("wnk_render", "wnk-render.py")
    imp_mod = _load_sibling("wnk_import", "wnk-import.py")

    cfg_p = Path(config_path).expanduser()
    approved = env_mod.setup_file_plan(cfg_p)
    if not isinstance(payload.get("revision"), str) or payload["revision"] != approved["revision"]:
        raise env_mod.SetupChanged()

    profile = payload.get("profile")
    if profile is not None and profile not in ("simple", "full", "keep"):
        raise ValueError("invalid profile")
    remote_desktop = payload.get("remote_desktop")
    expected_country = payload.get("expected_country")
    candidate_id = payload.get("import_candidate_id")
    raw_nodes = payload.get("raw_nodes")

    if approved["files"]["machine"] == "create":
        cfg = env_mod._default_machine()
    else:
        cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
    if not isinstance(cfg, dict):
        raise ValueError("invalid machine config")

    targets = env_mod._setup_targets(cfg_p)
    nodes_path = targets["nodes"]
    overlay_dict = None
    nodes_yaml: str | None = None
    node_count = 0

    if candidate_id:
        cands = _local_import_candidates(cfg_p)
        match = next((c for c in cands if c["id"] == str(candidate_id)), None)
        if not match:
            raise ValueError("unknown import candidate")
        src_p = match["_path"]
        raw_txt = src_p.read_text(encoding="utf-8-sig")
        parsed = imp_mod.split_mihomo_sections(raw_txt)
        if "proxies" not in parsed["sections"]:
            raise ValueError("candidate missing proxies")
        nodes_yaml = "\n".join(parsed["sections"]["proxies"]).rstrip() + "\n"
        node_count = sum(1 for ln in parsed["sections"]["proxies"] if re.match(r"^\s*-\s*name\s*:", ln))
        scalars = parsed["scalars"]
        proxy = cfg.setdefault("proxy", {})
        if scalars.get("mixed-port", "").isdigit():
            proxy["mixed_port"] = int(scalars["mixed-port"])
        if scalars.get("socks-port", "").isdigit():
            proxy["socks_port"] = int(scalars["socks-port"])
        if "external-controller" in scalars:
            proxy["controller"] = imp_mod._clean_unquoted(scalars["external-controller"])
        if "secret" in scalars and imp_mod._clean_unquoted(scalars["secret"]):
            proxy["controller_secret"] = imp_mod._clean_unquoted(scalars["secret"])
        elif not proxy.get("controller_secret") or "REPLACE_WITH_" in str(proxy.get("controller_secret")):
            proxy["controller_secret"] = secrets.token_hex(16)
        if match["label"] in ("mihomo-split", "wnk-mihomo"):
            proxy["config_path"] = str(src_p)
        else:
            proxy["config_path"] = str(_user_mihomo_config_path())
        if not expected_country:
            expected_country = proxy.get("expected_country") or "US"
    elif isinstance(raw_nodes, str) and raw_nodes.strip():
        parsed = parse_node_input(raw_nodes, include_internal=True)
        if parsed["status"] != "ok" or not parsed.get("_nodes_yaml"):
            raise ValueError("could not parse node input")
        nodes_yaml = parsed["_nodes_yaml"]
        node_count = int(parsed["node_count"])
        if not expected_country:
            expected_country = parsed.get("expected_country") or "US"
    else:
        # Profile-only update (keep existing nodes file if present, or placeholder if none yet)
        if nodes_path.is_file():
            nodes_yaml = nodes_path.read_text(encoding="utf-8-sig")
            node_count = sum(1 for ln in nodes_yaml.splitlines() if re.match(r"^\s*-\s*name\s*:", ln))
        else:
            nodes_yaml = render_mod.DEFAULT_NODES_YAML
            node_count = 0

    _apply_profile_fields(
        cfg,
        None if profile == "keep" else profile,
        remote_desktop,
        expected_country,
    )
    cfg.setdefault("proxy", {})["nodes_file"] = str(nodes_path)

    rendered = render_mod.render_mihomo_yaml(cfg, nodes_yaml=nodes_yaml, overlay=overlay_dict)
    env_mod._publish_setup(
        cfg_p,
        {
            "nodes": nodes_yaml,
            "rendered": rendered,
            "machine": json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
        },
        approved,
    )
    return {
        "ok": True,
        "node_count": node_count,
        "expected_country": cfg["proxy"].get("expected_country", "US"),
        "remote_desktop": (cfg.get("remote_desktop_bypass") or {}).get("preset", "none"),
        "per_app_router": cfg["proxy"].get("per_app_router", "none"),
    }


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_DOWNLOAD_HOSTS:
            raise urllib.error.URLError("blocked redirect host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_allowlisted_bytes(url: str, timeout: float = 30.0, max_bytes: int = MAX_DOWNLOAD_BYTES) -> bytes:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_DOWNLOAD_HOSTS:
        raise ValueError("disallowed download host")
    opener = urllib.request.build_opener(_AllowlistedRedirectHandler())
    req = urllib.request.Request(url, headers={"User-Agent": "workstation-net-kit-setup-agent/0.7"})
    with opener.open(req, timeout=timeout) as resp:
        buf = bytearray()
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > max_bytes:
                raise ValueError("download exceeded size limit")
        return bytes(buf)


def _select_mihomo_asset(assets: list[dict], os_norm: str, arch: str) -> dict | None:
    ext = ".zip" if os_norm == "windows" else ".gz"
    prefix = f"mihomo-{os_norm}-{arch}-"
    compat_prefix = f"mihomo-{os_norm}-{arch}-compatible-"
    preferred = []
    fallback = []
    for asset in assets:
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if not name.endswith(ext) or not url.startswith("https://"):
            continue
        if "alpha" in name.lower() or "go120" in name.lower() or "cgo" in name.lower():
            continue
        if name.startswith(compat_prefix):
            preferred.append(asset)
        elif name.startswith(prefix) and not any(tag in name for tag in ("-v1-", "-v2-", "-v3-")):
            fallback.append(asset)
    if preferred:
        return preferred[0]
    if fallback:
        return fallback[0]
    for asset in assets:
        name = str(asset.get("name") or "")
        if name.startswith(prefix) and name.endswith(ext):
            return asset
    return None


def install_mihomo_official(config_path: Path, fetcher=_fetch_allowlisted_bytes) -> dict:
    """Install official MetaCubeX/mihomo binary via Homebrew (macOS if available) or GitHub Releases."""
    env_mod = _load_sibling("wnk_env", "wnk-env.py")
    os_norm = _norm_os()
    arch = _norm_arch()

    existing = env_mod._find_mihomo_bin()
    if existing:
        return {"ok": True, "method": "existing", "installed": True}

    if os_norm == "darwin" and shutil.which("brew"):
        res = env_mod.run_install("mihomo", dry_run=False, config_path=config_path)
        if res.get("ok"):
            return {"ok": True, "method": "homebrew", "installed": True}

    try:
        meta_raw = fetcher("https://api.github.com/repos/MetaCubeX/mihomo/releases/latest", timeout=15.0, max_bytes=2 * 1024 * 1024)
        release = json.loads(meta_raw.decode("utf-8"))
        assets = release.get("assets") or []
        asset = _select_mihomo_asset(assets, os_norm, arch)
        if not asset:
            return {"ok": False, "reason": "no_matching_asset"}
        blob = fetcher(asset["browser_download_url"], timeout=60.0, max_bytes=MAX_DOWNLOAD_BYTES)
        digest = str(asset.get("digest") or "")
        if digest.startswith("sha256:"):
            expected_hex = digest.split(":", 1)[1].strip().lower()
            actual_hex = hashlib.sha256(blob).hexdigest().lower()
            if actual_hex != expected_hex:
                return {"ok": False, "reason": "checksum_mismatch"}

        target = _user_mihomo_bin_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        stage_fd, stage_name = tempfile.mkstemp(prefix=".mihomo-", dir=target.parent)
        stage_path = Path(stage_name)
        try:
            if str(asset.get("name") or "").endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                    exe_members = [m for m in zf.infolist() if m.filename.lower().endswith(".exe") and ".." not in m.filename and not m.filename.startswith("/")]
                    if not exe_members:
                        os.close(stage_fd)
                        return {"ok": False, "reason": "archive_empty"}
                    info = exe_members[0]
                    if info.file_size > MAX_EXTRACT_BYTES:
                        os.close(stage_fd)
                        return {"ok": False, "reason": "archive_oversize"}
                    data = zf.read(info)
            else:
                with gzip.GzipFile(fileobj=io.BytesIO(blob)) as gz:
                    data = gz.read(MAX_EXTRACT_BYTES + 1)
                    if len(data) > MAX_EXTRACT_BYTES:
                        os.close(stage_fd)
                        return {"ok": False, "reason": "archive_oversize"}
            with os.fdopen(stage_fd, "wb") as out:
                out.write(data)
            if not WIN:
                os.chmod(stage_path, 0o755)
            os.replace(stage_path, target)
        finally:
            stage_path.unlink(missing_ok=True)

        chk = subprocess.run(
            [str(target), "-v"],
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        if chk.returncode != 0:
            return {"ok": False, "reason": "binary_verify_failed"}
        return {"ok": True, "method": "github-release", "installed": True, "version_tag": str(release.get("tag_name") or "")}
    except Exception:
        return {"ok": False, "reason": "download_unavailable"}


def _reload_mihomo_controller(ctrl: str, secret: str, live_cfg: Path) -> bool:
    url = f"http://{ctrl}/configs?force=true"
    body = json.dumps({"path": str(live_cfg)}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, data=body, headers=headers, method="PUT")
    try:
        with opener.open(req, timeout=4.0) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _stop_managed_mihomo(pid_file: Path) -> None:
    if not pid_file.is_file():
        return
    try:
        meta = json.loads(pid_file.read_text(encoding="utf-8-sig"))
        pid = int(meta.get("pid") or 0)
        if pid <= 0:
            return
        safe_mod = _load_sibling("wnk_safe_apply", "wnk-safe-apply.py")
        if not safe_mod._pid_alive(pid):
            pid_file.unlink(missing_ok=True)
            return
        if WIN:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=5, creationflags=NO_WINDOW)
        else:
            os.kill(pid, 15)
            time.sleep(0.35)
    except Exception:
        pass
    finally:
        pid_file.unlink(missing_ok=True)


def deploy_and_start_mihomo(config_path: Path, state_dir: Path) -> dict:
    """Validate rendered mihomo-config.yaml with `mihomo -t`, deploy atomically, and start/reload service."""
    env_mod = _load_sibling("wnk_env", "wnk-env.py")
    render_mod = _load_sibling("wnk_render", "wnk-render.py")
    verify_mod = _load_sibling("wnk_verify", "wnk-verify.py")
    device_mod = _load_sibling("wnk_device", "wnk-device.py")

    cfg_p = Path(config_path).expanduser()
    if not cfg_p.is_file():
        return {"ok": False, "reason": "missing_machine_config"}
    cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
    mh_bin = env_mod._find_mihomo_bin()
    if not mh_bin:
        return {"ok": False, "reason": "missing_mihomo"}

    targets = env_mod._setup_targets(cfg_p)
    rendered_path = targets["rendered"]
    nodes_path = targets["nodes"]
    if not rendered_path.is_file():
        if not nodes_path.is_file():
            return {"ok": False, "reason": "missing_nodes"}
        nodes_yaml = nodes_path.read_text(encoding="utf-8-sig")
        rendered_txt = render_mod.render_mihomo_yaml(cfg, nodes_yaml=nodes_yaml)
        rendered_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        rendered_path.write_text(rendered_txt, encoding="utf-8")
        if not WIN:
            os.chmod(rendered_path, 0o600)

    # 1. Validate with `mihomo -t -f <rendered>`
    test_res = subprocess.run(
        [mh_bin, "-t", "-f", str(rendered_path)],
        capture_output=True,
        text=True,
        timeout=15,
        stdin=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    )
    if test_res.returncode != 0:
        return {"ok": False, "reason": "config_invalid"}

    # 2. Choose writable live config destination
    proxy = cfg.setdefault("proxy", {})
    live_cfg = Path(str(proxy.get("config_path") or _user_mihomo_config_path())).expanduser()
    if not _dir_writable(live_cfg.parent):
        live_cfg = _user_mihomo_config_path()
        if not _dir_writable(live_cfg.parent):
            return {"ok": False, "reason": "config_dir_unwritable"}
        proxy["config_path"] = str(live_cfg)
        tmp_cfg = cfg_p.with_suffix(".json.tmp")
        tmp_cfg.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not WIN:
            os.chmod(tmp_cfg, 0o600)
        os.replace(tmp_cfg, cfg_p)

    # 3. Backup previous live config & write new config atomically
    rendered_bytes = rendered_path.read_bytes()
    if live_cfg.is_file():
        with contextlib.suppress(OSError):
            bak = live_cfg.with_name(live_cfg.name + ".bak")
            bak.write_bytes(live_cfg.read_bytes())
            if not WIN:
                os.chmod(bak, 0o600)
    tmp_live = live_cfg.parent / f".wnk-live-{os.getpid()}.tmp"
    try:
        tmp_live.write_bytes(rendered_bytes)
        if not WIN:
            os.chmod(tmp_live, 0o600)
        os.replace(tmp_live, live_cfg)
    finally:
        tmp_live.unlink(missing_ok=True)

    # 4. Reload running mihomo, start OS service, or launch detached managed user process
    port = int(proxy.get("mixed_port", 7897))
    ctrl = str(proxy.get("controller") or "127.0.0.1:9090")
    secret = str(proxy.get("controller_secret") or "")
    pid_file = Path(state_dir).expanduser() / "mihomo-managed.pid"
    method = "managed"

    if verify_mod.tcp_listening("127.0.0.1", port, timeout=0.6) and verify_mod.is_loopback_ctrl(ctrl):
        if _reload_mihomo_controller(ctrl, secret, live_cfg):
            method = "reloaded"
        else:
            # If we own a managed process, restart it cleanly; otherwise leave foreign service untouched.
            if pid_file.is_file():
                _stop_managed_mihomo(pid_file)
            else:
                return {"ok": True, "listening": True, "controller_ok": False, "port": port, "method": "existing_running"}

    if method != "reloaded":
        svc_cmd = device_mod.service_start(_norm_os(), _load_sibling("wnk_safe_apply", "wnk-safe-apply.py").run_cmd)
        if svc_cmd:
            rc = subprocess.run(svc_cmd, capture_output=True, timeout=10, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).returncode
            if rc == 0:
                method = "service"
        if method != "service":
            _stop_managed_mihomo(pid_file)
            pid_file.parent.mkdir(parents=True, exist_ok=True)
            kw = {"creationflags": DETACHED} if WIN else {"start_new_session": True}
            proc = subprocess.Popen(
                [mh_bin, "-d", str(live_cfg.parent), "-f", str(live_cfg)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **kw,
            )
            pid_file.write_text(json.dumps({"pid": proc.pid, "started_at": int(time.time())}), encoding="utf-8")
            method = "managed"

    # Wait up to 4.5s for port + controller readiness
    deadline = time.time() + 4.5
    listening = False
    ctrl_ok = False
    while time.time() < deadline:
        listening = verify_mod.tcp_listening("127.0.0.1", port, timeout=0.4)
        if listening:
            live = verify_mod.check_mihomo_live(cfg, None)
            ctrl_ok = bool(live.get("controller_ok"))
            if ctrl_ok:
                break
        time.sleep(0.25)

    return {
        "ok": bool(listening),
        "listening": listening,
        "controller_ok": ctrl_ok,
        "port": port,
        "method": method,
    }


def apply_proxy_from_ui(config_path: Path, state_dir: Path, fuse_secs: int = 60, *, runner=None, plat: str | None = None, spawn_watcher=None) -> tuple[dict, tuple[str, str] | None]:
    """Arm 60s rollback-fuse system proxy apply from the local loopback UI.

    Returns (public_response, server_secret_tuple_or_None). Never puts fuse token in public_response.
    """
    safe_mod = _load_sibling("wnk_safe_apply", "wnk-safe-apply.py")
    cfg_p = Path(config_path).expanduser()
    st_d = Path(state_dir).expanduser()
    if not cfg_p.is_file():
        return {"ok": False, "reason": "missing_machine_config"}, None

    fuse_val = max(20, min(120, int(fuse_secs)))
    apply_conn = "ui-apply:" + secrets.token_hex(8)
    old_conn = os.environ.get("WNK_CONN_ID")
    os.environ["WNK_CONN_ID"] = apply_conn
    buf = io.StringIO()
    err = io.StringIO()
    try:
        kwargs = {}
        if runner is not None:
            kwargs["runner"] = runner
        if plat is not None:
            kwargs["plat"] = plat
        if spawn_watcher is not None:
            kwargs["spawn_watcher"] = spawn_watcher
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = safe_mod.main(
                ["apply", "--config", str(cfg_p), "--state-dir", str(st_d), "--fuse", str(fuse_val)],
                **kwargs,
            )
    finally:
        if old_conn is None:
            os.environ.pop("WNK_CONN_ID", None)
        else:
            os.environ["WNK_CONN_ID"] = old_conn

    if rc != 0:
        err_txt = err.getvalue().lower()
        reason = "port_not_listening" if "not listening" in err_txt else ("fuse_busy" if "refusing apply" in err_txt else "apply_failed")
        return {"ok": False, "reason": reason}, None

    try:
        parsed = json.loads(buf.getvalue().strip())
    except ValueError:
        return {"ok": False, "reason": "apply_failed"}, None

    if parsed.get("status") == "noop":
        return {"ok": True, "status": "linux_manual", "platform": parsed.get("platform", "linux")}, None

    fuse_token = str(parsed.get("token") or "")
    if not fuse_token:
        return {"ok": False, "reason": "apply_failed"}, None

    return {
        "ok": True,
        "status": "armed",
        "fuse_secs": fuse_val,
    }, (fuse_token, apply_conn)


def confirm_proxy_from_ui(config_path: Path, state_dir: Path, fuse_token: str, *, runner=None, plat: str | None = None) -> dict:
    """Confirm an armed UI fuse ONLY when local offline checks have zero blocking issues."""
    safe_mod = _load_sibling("wnk_safe_apply", "wnk-safe-apply.py")
    verify_mod = _load_sibling("wnk_verify", "wnk-verify.py")
    cfg_p = Path(config_path).expanduser()
    st_d = Path(state_dir).expanduser()

    if not cfg_p.is_file():
        return {"ok": False, "reason": "missing_machine_config"}
    cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
    rep = verify_mod.run_verify(cfg, offline=True, live=False)
    if not rep.get("ok"):
        return {"ok": False, "reason": "blocked", "blocking_count": int(rep.get("blocking_count") or 1)}

    confirm_conn = "ui-confirm:" + secrets.token_hex(8)
    old_conn = os.environ.get("WNK_CONN_ID")
    os.environ["WNK_CONN_ID"] = confirm_conn
    buf = io.StringIO()
    err = io.StringIO()
    try:
        kwargs = {}
        if runner is not None:
            kwargs["runner"] = runner
        if plat is not None:
            kwargs["plat"] = plat
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = safe_mod.main(
                ["confirm", "--token", fuse_token, "--state-dir", str(st_d)],
                **kwargs,
            )
    finally:
        if old_conn is None:
            os.environ.pop("WNK_CONN_ID", None)
        else:
            os.environ["WNK_CONN_ID"] = old_conn

    if rc != 0:
        return {"ok": False, "reason": "confirm_failed"}
    return {"ok": True, "status": "confirmed"}


def rollback_proxy_from_ui(state_dir: Path, *, runner=None, plat: str | None = None) -> dict:
    safe_mod = _load_sibling("wnk_safe_apply", "wnk-safe-apply.py")
    st_d = Path(state_dir).expanduser()
    buf = io.StringIO()
    err = io.StringIO()
    kwargs = {}
    if runner is not None:
        kwargs["runner"] = runner
    if plat is not None:
        kwargs["plat"] = plat
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        rc = safe_mod.main(["rollback", "--state-dir", str(st_d)], **kwargs)
    if rc != 0:
        return {"ok": False, "reason": "rollback_failed"}
    return {"ok": True, "status": "rolled_back"}

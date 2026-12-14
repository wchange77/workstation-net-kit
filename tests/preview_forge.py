"""Make an offline comparison with the MIT player from workstation-net-kit's Ubuntu branch.

Use only a trusted, locally owned model. The default build does not read any user model.
"""
import argparse
from base64 import b64encode
import hashlib
import json
from pathlib import Path
import re

from preview_widget import ROOT, UI, comparison_frame

# The linked entry point uses only named imports. Never inline arbitrary JS from a model folder.
# Source: workstation-net-kit c3b997df49dcfd50eb7aac7cf3f55e4e423b2772, ui/k2d.
MODULES = ("LICENSE-live2d-forge.txt", "head3d_k2d.js", "webgpu_renderer.js",
           "hair_inertia_k2d.js", "acting_director.js", "keyshape_k2d.js",
           "engine.js", "k2d_stage_player.js")
PLAYER_SHA256 = "d04d42619e6859aaf01d165b7ffd99d39ed83aea3ab41bc590c567f2576216bd"


def player_source(directory):
    entries = []
    for name in MODULES:
        src = directory / name
        if src.is_symlink() or not src.is_file() or src.stat().st_size > 150_000:
            raise ValueError("incomplete Forge player revision")
        entries.append(src.read_text(encoding="utf-8"))
    if hashlib.sha256("\0".join(entries).encode()).hexdigest() != PLAYER_SHA256:
        raise ValueError("unexpected Forge player revision; use ui/k2d from c3b997d")
    parts = ["/*\n" + entries[0] + "*/"]
    for code in entries[1:]:
        names = re.findall(r"^export (?:async )?(?:function|class|const) (\w+)", code, re.M)
        body = re.sub(r"^import \{[^}]+\} from '\./[^']+';\n", "", code, flags=re.M)
        body = re.sub(r"^export ", "", body, flags=re.M)
        public = "{" + ",".join(names) + "}"
        parts.append(f"const {public}=(()=>{{\n{body}\nreturn {public};\n}})();")
    return "\n".join(parts)


def local_asset(path, suffix, magic):
    if not path:
        return ""
    if (path.suffix.lower() != suffix or path.is_symlink() or not path.is_file()
            or not 8 < path.stat().st_size <= 32 * 1024 * 1024):
        raise ValueError("unsupported local asset")
    raw = path.read_bytes()
    if not raw.startswith(magic):
        raise ValueError("invalid asset header")
    if suffix == ".k2d":
        size = int.from_bytes(raw[4:8], "little")
        if not 0 < size < min(len(raw)-8, 8 * 1024 * 1024):
            raise ValueError("invalid K2D manifest size")
        model = json.loads(raw[8:8+size].decode("utf-8"))
        if not isinstance(model, dict) or not isinstance(model.get("layers"), list) or not model["layers"]:
            raise ValueError("missing model layers")
    return b64encode(raw).decode("ascii")


def build_forge(runtime, model=None, poster=None, poster_box=None):
    if poster_box is not None and (not poster or len(poster_box) != 4 or
            any(type(v) is not int or v < 0 or v > 8192 for v in poster_box) or min(poster_box[2:]) < 1):
        raise ValueError("poster box requires a PNG and four valid model-space coordinates")
    model_data = local_asset(model, ".k2d", b"K2D1")
    if poster and not model_data:
        raise ValueError("a poster requires a model")
    poster_data = local_asset(poster, ".png", b"\x89PNG\r\n\x1a\n")
    frame = json.dumps(comparison_frame(), ensure_ascii=False).replace("<", "\\u003c")
    base = ROOT / "tests"
    controls = "\n".join((UI / name).read_text(encoding="utf-8")
                         for name in ("ward-clips.js", "ward-motion.js"))
    return ((base / "forge.html").read_text(encoding="utf-8")
            .replace("<!--PLAYER-->", player_source(runtime))
            .replace("<!--CONTROLS-->", controls)
            .replace("<!--STAGE-->", (base / "forge-stage.js").read_text(encoding="utf-8"))
            .replace("<!--MODEL-->", model_data)
            .replace("<!--POSTER-->", poster_data)
            .replace("/*POSTER_BOX*/null", json.dumps(poster_box))
            .replace("<!--SAMPLE-->", frame))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True, help="Pinned ui/k2d folder, separate from user models")
    parser.add_argument("--model", type=Path, help="Explicitly embed one trusted .k2d in the private local HTML")
    parser.add_argument("--poster", type=Path, help="Optional local PNG for browsers without WebGPU")
    parser.add_argument("--poster-box", nargs=4, type=int, metavar=("X", "Y", "W", "H"),
                        help="Placement of a trimmed portrait in source model pixels")
    parser.add_argument("output", type=Path)
    opt = parser.parse_args()
    if opt.output.suffix.lower() != ".html" or any((p / ".git").exists() for p in opt.output.resolve().parents):
        parser.error("use a new .html file outside Git worktrees")
    page = build_forge(opt.runtime, opt.model, opt.poster, opt.poster_box)
    with opt.output.open("x", encoding="utf-8") as out:
        out.write(page)

"""Check a local K2D1 WebP texture table without loading a player or printing paths."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct


def inspect(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or not 8 < path.stat().st_size <= 64 << 20:
        raise ValueError("Expected an ordinary K2D1 file up to 64 MiB")
    raw = path.read_bytes()
    magic, n = struct.unpack_from("<4sI", raw)
    if magic != b"K2D1" or not 0 < n <= min(len(raw)-8, 8 << 20):
        raise ValueError("Invalid K2D1 header size")
    header = raw[8:8+n].decode("utf-8")
    data = json.loads(header)
    if not isinstance(data, dict) or re.search(r"https?://|file:|[a-z]:\\|/(?:home|Users|tmp)/",
                                             json.dumps(data, ensure_ascii=False), re.I):
        raise ValueError("Invalid manifest or external path")
    size, layers = data.get("size"), data.get("layers")
    if not isinstance(size, list) or len(size) != 2 or not all(type(x) is int and 0 < x <= 16384 for x in size):
        raise ValueError("Invalid canvas")
    if not isinstance(layers, list) or not layers:
        raise ValueError("No texture layers")
    start = 8 + n
    for layer in layers:
        if not isinstance(layer, dict) or layer.get("mime") != "image/webp":
            raise ValueError("Expected embedded WebP layers")
        off, length = layer.get("off"), layer.get("len")
        if type(off) is not int or type(length) is not int or off != start-8-n or length < 12 or start+length > len(raw):
            raise ValueError("Non-contiguous or truncated texture")
        tag, count, format_id = struct.unpack_from("<4sI4s", raw, start)
        if (tag, count+8, format_id) != (b"RIFF", length, b"WEBP"):
            raise ValueError("Invalid WebP framing")
        start += length
    if start != len(raw):
        raise ValueError("Unexpected trailing bytes")
    mouth = data.get("p2lMouth", {})
    meshes = mouth.get("meshes") if isinstance(mouth, dict) else None
    return {"canvas": size, "layers": len(layers),
            "mouth_meshes": len(meshes) if isinstance(meshes, (dict, list)) else 0,
            "sha256": hashlib.sha256(raw).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    try:
        print(json.dumps(inspect(parser.parse_args().file)))
    except (OSError, ValueError, RecursionError, struct.error):
        parser.exit(1, "K2D1 check failed: inspect the local file and texture table.\n")

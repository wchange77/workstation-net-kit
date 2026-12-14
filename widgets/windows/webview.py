"""Stage the pinned x64 WebView2 SDK with its notices. Never download at run time."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from urllib.request import urlopen
from zipfile import ZipFile

VERSION = "1.0.3351.48"
DIGEST = "ad98e9d951361e62b6edc137273ec1787242c5c28539c1a101f98a1e07d060f9"
NAME = "microsoft.web.webview2"
NUPKG = f"{NAME}.{VERSION}.nupkg"
FILES = ("lib/net462/Microsoft.Web.WebView2.Core.dll", "lib/net462/Microsoft.Web.WebView2.Wpf.dll",
         "runtimes/win-x64/native/WebView2Loader.dll", "LICENSE.txt", "NOTICE.txt")


def stage(dest: Path, restore: bool = False) -> bool:
    cache = Path(os.environ.get("NUGET_PACKAGES") or Path.home()/".nuget/packages") / NAME / VERSION / NUPKG
    supplied = os.environ.get("WNK_WEBVIEW2_PACKAGE")
    package = Path(supplied) if supplied else cache
    if supplied or package.is_file():
        data = package.read_bytes()
    elif restore:
        with urlopen(f"https://api.nuget.org/v3-flatcontainer/{NAME}/{VERSION}/{NUPKG}", timeout=25) as r:
            data = r.read(32 << 20)
    else:
        return False
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError("WebView2 SDK package checksum mismatch")
    with ZipFile(BytesIO(data)) as archive:
        for item in FILES:
            leaf = "WebView2-" + item if item.endswith(".txt") else Path(item).name
            target = dest / leaf
            if target.is_symlink():
                raise ValueError("Expected an ordinary build output")
            target.write_bytes(archive.read(item))
    return True


if __name__ == "__main__":
    if stage(Path(sys.argv[1]), "--restore" in sys.argv[2:]):
        print("WARD_WEBVIEW")
    elif os.environ.get("WNK_REQUIRE_INSIDE") == "1":
        raise SystemExit("Supply WNK_WEBVIEW2_PACKAGE or request -RestoreWebView")

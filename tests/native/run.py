"""Run platform UI checks against synthetic children in a fresh directory only."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
WIDGETS = HERE.parents[1] / "widgets"


def fixture(root: Path) -> dict:
    home, temp = root / "home", root / "tmp"
    for folder in (home, temp, root / "bin"):
        folder.mkdir(mode=0o700)
    for script in ("wnk-env.py", "wnk-fleet-probe.py", "wnk-ui.py", "wnk-dock.py"):
        shutil.copyfile(HERE / "fixture_probe.py", root / "bin" / script)
    (root / "widgets").mkdir(mode=0o700)
    if sys.platform != "darwin" and not os.environ.get("WNK_TEST_TEXT_ONLY"):
        dest = root / "widgets/linux" if sys.platform.startswith("linux") else root
        dest.mkdir(exist_ok=True)
        surface = runpy.run_path(str(WIDGETS / "surface/build.py"))["build"](dest)
        if surface is None and os.environ.get("WNK_REQUIRE_3D") == "1":
            raise RuntimeError("3D controls not built")
    for asset in ("ward-pin.png", "ward-poses.png"):
        shutil.copyfile(WIDGETS / asset, root / "widgets" / asset)
    (root / "fixture-only").touch(exist_ok=False)
    (root / "prefs.json").write_text('{"previous_appearance":"keep-me"}', encoding="utf-8")
    env = os.environ.copy()
    for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "CFFIXED_USER_HOME",
                "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        env[key] = str(home)
    if sys.platform == "win32":
        # WebView2 needs distinct, writable Local and Roaming folders.
        for key, leaf in (("LOCALAPPDATA", "Local"), ("APPDATA", "Roaming")):
            path = home / "AppData" / leaf
            path.mkdir(parents=True, mode=0o700)
            env[key] = str(path)
    env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp)+os.sep, NO_AT_BRIDGE="1",
               PYTHONDONTWRITEBYTECODE="1", WNK_CONFIG=str(root / "fixture.json"), WNK_REPO_DIR=str(root),
               WNK_FLEET=str(root / "fleet.json"), WNK_TEST_CODE=str(WIDGETS.parent))
    return env


def check(root: Path, idle: bool, mac_view: bool = False, preview: bool = False) -> None:
    binary = root / "smoke"
    cache = root.parent / "module-cache"
    if mac_view:
        # The distributable .app must work after being moved to another Mac.
        import plistlib
        contents = root / "Smoke.app/Contents"
        binary = contents / "MacOS/smoke"
        binary.parent.mkdir(parents=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "smoke",
            "CFBundleIdentifier": "dev.workstation-net-kit.view-test", "CFBundlePackageType": "APPL"}))
        root = contents / "Resources/kit"
        root.mkdir(parents=True)
    env = fixture(root)
    if mac_view:
        env.pop("WNK_REPO_DIR")
    command = []
    if sys.platform == "win32":
        flags = ["/define:WARD_SMOKE"]
        if preview:
            flags.append("/define:WARD_PREVIEW")
        if runpy.run_path(str(WIDGETS / "windows/webview.py"))["stage"](root):
            root.with_name(root.name + ".webview").mkdir()
            flags.extend(["/define:WARD_WEBVIEW", "/platform:x64", "/reference:Microsoft.Web.WebView2.Core.dll",
                          "/reference:Microsoft.Web.WebView2.Wpf.dll"])
        elif env.get("WNK_REQUIRE_INSIDE") == "1":
            raise RuntimeError("WebView2 SDK missing")
        env["WNK_TEST_PREVIEW"] = "1" if preview else "0"
        fw = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
        refs = ("WPF/PresentationFramework", "WPF/PresentationCore", "WPF/WindowsBase", "System.Xaml",
                "System.Windows.Forms", "System.Drawing", "System.Web.Extensions")
        subprocess.run([fw / "csc.exe", *flags, "/nologo", "/optimize+", "/target:exe", "/main:WindowsSmoke",
                        "/utf8output", "/out:Smoke.exe", *[f"/reference:{fw / ref}.dll" for ref in refs],
                        WIDGETS / "windows/WardWidget.cs", WIDGETS / "windows/TidePanel.cs",
                        WIDGETS / "windows/InsidePanel.cs", HERE / "WindowsSmoke.cs"],
                       env=env, cwd=root, check=True, timeout=60)
        command = [root / "Smoke.exe", root, sys.executable]
    elif sys.platform.startswith("linux"):
        command = ["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp",
                   sys.executable, "-B", HERE / "gtk_smoke.py", WIDGETS / "linux/ward_widget.py"]
    elif sys.platform == "darwin":
        # Compile the exact same source, excluding the live entry point and preference writes.
        entry = HERE / ("MacViewSmoke.swift" if mac_view else "MacSmoke.swift")
        surface = WIDGETS / "surface/ward_surface"
        obj = root / "ward_surface.o"
        subprocess.run(["xcrun", "clang", "-std=c11", "-O2", "-c", surface.with_suffix(".c"), "-o", obj],
                       env=env, cwd=root, check=True, timeout=60)
        subprocess.run(["xcrun", "swiftc", "-D", "WARD_SMOKE", "-module-cache-path", cache,
                        "-import-objc-header", surface.with_suffix(".h"), obj, WIDGETS / "macos/TidePanel.swift",
                        "-parse-as-library", "-framework", "AppKit", "-framework", "SwiftUI", "-framework", "WebKit",
                        WIDGETS / "macos/InsidePanel.swift", WIDGETS / "macos/WardWidget.swift", entry, "-o", binary],
                       env=env, cwd=root, check=True, timeout=240)
        command = [binary]
    else:
        raise SystemExit("This platform has no native smoke test.")
    if idle:
        command.append("--idle")
    subprocess.run(command, env=env, cwd=root, check=True, timeout=360 if idle else 85)
    if not idle and sys.platform != "darwin":
        prefs = json.loads((root / "prefs.json").read_text(encoding="utf-8-sig"))
        if prefs.get("previous_appearance") != "keep-me" or prefs.get("header_actor") != 1:
            raise RuntimeError("avatar change lost a preference or failed to persist")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new directory under an existing test-data folder")
    parser.add_argument("--idle", action="store_true", help="Measure five minutes of process CPU instead")
    parser.add_argument("--preview", action="store_true", help="Windows: exercise the isolated trial build")
    args = parser.parse_args()
    # CWD follows the real parent; use the same normalized path in HOME and the
    # fixture checks, but do not follow a pre-existing output symlink.
    root = args.output.parent.resolve(strict=True) / args.output.name
    try:
        root.mkdir(mode=0o700)
    except FileExistsError:
        parser.error("Use a new directory; existing files will not be overwritten.")
    if args.preview:
        if sys.platform != "win32":
            parser.error("Preview builds require Windows")
        check(root, args.idle, preview=True)
    elif sys.platform == "darwin":
        if not args.idle:
            (root / "model").mkdir(mode=0o700)
            check(root / "model", False)
        (root / "views").mkdir(mode=0o700)
        check(root / "views", args.idle, mac_view=True)
    else:
        check(root, args.idle)


if __name__ == "__main__":
    main()

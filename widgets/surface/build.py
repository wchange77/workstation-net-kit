"""Build the dependency-free optical surface with the local C compiler, if present."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().with_name("ward_surface.c")


def build(dest: Path) -> Path | None:
    dest = dest.resolve(strict=True)
    if sys.platform == "win32":
        name = "WardSurface.dll"
    elif sys.platform == "darwin":
        name = "libWardSurface.dylib"
    else:
        name = "libWardSurface.so"
    out = dest / name
    if out.is_symlink():
        raise ValueError("expected an ordinary build output")
    if sys.platform == "win32":
        vs = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
        if not vs.is_file():
            return None
        base = subprocess.check_output(
            [vs, "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
             "-property", "installationPath", "-utf8"], encoding="utf-8").strip()
        tools = Path(base) / "VC/Auxiliary/Build/vcvars64.bat"
        if not base or not tools.is_file():
            return None
        env = dict(os.environ, WNK_VC_TOOLS=str(tools), WNK_SURFACE_SRC=str(SOURCE),
                   WNK_SURFACE_OUT=str(dest), VSCMD_SKIP_SENDTELEMETRY="1")
        cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
        # Compiler child processes may retain their working directory briefly.
        # Do not give them a lock on the caller's temporary test directory.
        subprocess.run([cmd, "/d", "/v:off", "/c", "compile.cmd"],
                       env=env, cwd=SOURCE.parent, check=True, timeout=90)
    else:
        cc = shutil.which("cc")
        if not cc:
            return None
        link = "-dynamiclib" if sys.platform == "darwin" else "-shared"
        subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-fPIC", link,
                        SOURCE, "-o", out, "-lm"], cwd=dest, check=True, timeout=60)
    if not out.is_file() or not out.stat().st_size:
        raise RuntimeError("missing surface output")
    return out


if __name__ == "__main__":
    output = build(Path(sys.argv[1]))
    print(output.name if output else "No C compiler: using text controls without optical effects.")

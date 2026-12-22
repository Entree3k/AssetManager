"""Build a release of Asset Manager for this platform.

    python scripts/build.py            engine sidecar + desktop app, copied to release/
    python scripts/build.py --engine   engine sidecar only

1. PyInstaller freezes engine.py into a single `assetmanager-engine` binary and
   places it where Tauri expects sidecars: app/src-tauri/binaries/
   assetmanager-engine-<target triple>[.exe].
2. `tauri build` compiles the Rust shell and Svelte UI and bundles the engine
   beside the app executable (see app/src-tauri/tauri.bundle.json).
3. The app, its sidecars and the installers are copied into release/.

YouTube needs a JavaScript runtime for yt-dlp. To ship one with the app, put
Deno at app/src-tauri/binaries/deno-<target triple>[.exe] before building;
otherwise the app uses Deno or Node.js from the user's PATH.

Requires: pip install -r requirements.txt -r requirements-dev.txt, Node, Rust.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
TAURI = APP / "src-tauri"
BINARIES = TAURI / "binaries"
RELEASE = ROOT / "release"
EXE = ".exe" if sys.platform == "win32" else ""


def target_triple() -> str:
    out = subprocess.run(["rustc", "-vV"], capture_output=True, text=True, check=True).stdout
    return next(line.split(":", 1)[1].strip() for line in out.splitlines() if line.startswith("host:"))


def build_engine() -> Path:
    work = ROOT / "build" / "engine"
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
        "--name", "assetmanager-engine",
        "--distpath", str(work / "dist"), "--workpath", str(work / "tmp"), "--specpath", str(work),
        # Loaded lazily or by plugin discovery, so PyInstaller can't see them.
        "--collect-submodules", "yt_dlp", "--collect-submodules", "plexapi",
        "--collect-submodules", "keyring.backends",
        # YouTube challenge solver scripts (JS files read at runtime).
        "--collect-all", "yt_dlp_ejs",
        "--hidden-import", "PIL.Image",
        # The engine has no GUI; keep desktop toolkits other packages mention out of it.
        *[arg for mod in ("PyQt5", "PyQt6", "PySide2", "PySide6", "tkinter", "matplotlib", "IPython",
                                   "numpy", "pandas", "scipy", "cv2", "torch", "tensorflow", "pytest")
          for arg in ("--exclude-module", mod)],
        str(ROOT / "engine.py"),
    ], check=True, cwd=ROOT)
    built = work / "dist" / f"assetmanager-engine{EXE}"
    BINARIES.mkdir(parents=True, exist_ok=True)
    target = BINARIES / f"assetmanager-engine-{target_triple()}{EXE}"
    shutil.copy2(built, target)
    print(f"engine -> {target}")
    return target


def sidecars() -> list[str]:
    """externalBin entries: the engine, plus Deno when one was placed in binaries/."""
    bins = json.loads((TAURI / "tauri.bundle.json").read_text(encoding="utf-8"))["bundle"]["externalBin"]
    if (BINARIES / f"deno-{target_triple()}{EXE}").is_file():
        bins.append("binaries/deno")
        print("bundling Deno for YouTube")
    else:
        print("no bundled Deno (binaries/deno-<triple>) — the app will use Deno/Node.js from PATH")
    return bins


def build_app() -> None:
    npm = "npm.cmd" if sys.platform == "win32" else "npm"
    subprocess.run([npm, "install"], check=True, cwd=APP)
    config = ROOT / "build" / "tauri.release.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"bundle": {"externalBin": sidecars()}}), encoding="utf-8")
    subprocess.run([npm, "run", "tauri", "build", "--", "--config", str(config)], check=True, cwd=APP)
    print(f"installers -> {TAURI / 'target' / 'release' / 'bundle'}")


def copy_release() -> None:
    """Copy (never move) everything needed to run the app into release/."""
    built = TAURI / "target" / "release"
    if RELEASE.exists():
        shutil.rmtree(RELEASE)
    RELEASE.mkdir(parents=True)
    for name in (f"asset-manager{EXE}", f"assetmanager-engine{EXE}", f"deno{EXE}"):
        if (built / name).is_file():
            shutil.copy2(built / name, RELEASE / name)
    installers = RELEASE / "installers"
    for pattern in ("bundle/nsis/*.exe", "bundle/msi/*.msi", "bundle/dmg/*.dmg",
                    "bundle/deb/*.deb", "bundle/appimage/*.AppImage", "bundle/rpm/*.rpm"):
        for path in built.glob(pattern):
            installers.mkdir(exist_ok=True)
            shutil.copy2(path, installers / path.name)
    print(f"release -> {RELEASE}")
    for path in sorted(RELEASE.rglob("*")):
        if path.is_file():
            print(f"  {path.relative_to(RELEASE)}  ({path.stat().st_size / 1e6:.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engine", action="store_true", help="only build the engine sidecar")
    args = parser.parse_args()
    build_engine()
    if not args.engine:
        build_app()
        copy_release()


if __name__ == "__main__":
    main()

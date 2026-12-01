"""Build a portable Windows release:  dist/ERFightTimeline-<version>-win64.zip

    python build_exe.py                      # bundles the ffmpeg.exe found on PATH
    python build_exe.py --ffmpeg C:\\path\\to\\ffmpeg.exe
    python build_exe.py --no-ffmpeg          # smaller zip; users install ffmpeg themselves

Needs: pip install pyinstaller numpy
Output folder layout (what users unzip):
    ERFightTimeline/
      ERFightTimeline.exe      double-click = GUI; drop clips on it = CLI reports
      _internal/            Python runtime + numpy + web UI (don't touch)
      ffmpeg/ffmpeg.exe     bundled ffmpeg (separate program, its own licence)
      README.txt
    data/ and hud_config.json are created next to the .exe on first use.
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "ERFightTimeline"
# Not used at runtime; leaving them out keeps the download small.
#  numpy: test-only. ssl/_hashlib: pull in OpenSSL (7 MB); urllib/http only talk plain http to 127.0.0.1.
EXCLUDE = ["tkinter", "pytest", "numpy", "ssl", "_ssl", "_hashlib", "lzma", "_lzma", "bz2", "_bz2",
           "unittest", "pydoc", "xmlrpc", "sqlite3", "_sqlite3", "multiprocessing", "asyncio", "_zstd",
           "compression.zstd"]


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--ffmpeg", help="path to ffmpeg.exe to bundle (default: the one on PATH)")
    g.add_argument("--no-ffmpeg", action="store_true")
    a = ap.parse_args()

    sys.path.insert(0, ROOT)
    from erhp import __version__

    ffmpeg = None
    if not a.no_ffmpeg:
        ffmpeg = a.ffmpeg or shutil.which("ffmpeg")
        if not ffmpeg or not os.path.isfile(ffmpeg):
            sys.exit("ffmpeg.exe not found. Pass --ffmpeg PATH or --no-ffmpeg.")

    build, dist = os.path.join(ROOT, "build"), os.path.join(ROOT, "dist")
    app = os.path.join(dist, NAME)
    sep = ";" if os.name == "nt" else ":"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--console",
           "--name", NAME, "--distpath", dist, "--workpath", os.path.join(build, "work"),
           "--specpath", build,
           "--add-data", os.path.join(ROOT, "erhp", "web") + sep + "erhp/web",
           *[a for m in EXCLUDE for a in ("--exclude-module", m)],
           os.path.join(ROOT, "er_hp_timeline.py")]
    print("Running PyInstaller ...")
    subprocess.run(cmd, check=True, cwd=ROOT)

    shutil.copy(os.path.join(ROOT, "README.txt"), os.path.join(app, "README.txt"))
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(app, "LICENSE.txt"))
    if ffmpeg:
        fdir = os.path.join(app, "ffmpeg")
        os.makedirs(fdir, exist_ok=True)
        print("Bundling", ffmpeg)
        shutil.copy(ffmpeg, os.path.join(fdir, "ffmpeg.exe"))
        lic = os.path.join(os.path.dirname(os.path.dirname(ffmpeg)), "LICENSE")
        if os.path.isfile(lic):
            shutil.copy(lic, os.path.join(fdir, "LICENSE.txt"))
        with open(os.path.join(fdir, "ABOUT_FFMPEG.txt"), "w", encoding="utf-8") as fh:
            fh.write("ffmpeg.exe is FFmpeg (https://ffmpeg.org), a separate program used to decode video.\n"
                     "It is distributed under its own licence (see LICENSE.txt; GPL for 'full'/'essentials' builds).\n"
                     "Source code: https://github.com/FFmpeg/FFmpeg  Windows builds: https://www.gyan.dev/ffmpeg/builds/\n"
                     "ER Fight Timeline only runs it as an external process.\n")

    zip_base = os.path.join(dist, f"{NAME}-{__version__}-win64" + ("" if ffmpeg else "-lite"))
    print("Zipping ...")
    shutil.make_archive(zip_base, "zip", dist, NAME)
    mb = os.path.getsize(zip_base + ".zip") / 1e6
    print(f"Done: {zip_base}.zip ({mb:.0f} MB)")


if __name__ == "__main__":
    main()

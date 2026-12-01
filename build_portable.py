"""Build the official Windows release:  dist/ERFightTimeline-<version>-win64.zip

    python build_portable.py

The zip contains the official *embeddable* Python from python.org (every .exe/.dll/.pyd is
signed by the Python Software Foundation) plus this tool's source. Windows 11 Smart App
Control blocks unsigned programs (a PyInstaller .exe) AND scripts from the internet (a .bat
launcher: "Dangerous file extension from the web"), but lets signed programs run. So the
launcher is python.org's signed python.exe renamed to "ER Fight Timeline.exe"; renaming
keeps the signature valid. runtime/sitecustomize.py starts the tool when Python runs
under that name (erhp/launcher.py). Users unzip and double-click; no extra steps.
(build_exe.py still makes a PyInstaller .exe, for if the project ever gets a certificate.)

Layout of the zip:
    ERFightTimeline/
      ER Fight Timeline.exe    double-click = GUI; drop clips on it = reports
      python3XX.dll python3.dll vcruntime140*.dll python3XX._pth   (must sit next to the exe)
      runtime/                 the rest of the embeddable Python (unchanged) + sitecustomize.py
      erhp/                    the tool (plain source)
      README.txt  LICENSE.txt
    data/, ffmpeg/ and hud_config.json are created next to the .exe on first use.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "ERFightTimeline"
EXE = "ER Fight Timeline.exe"  # python.org's signed python.exe, renamed (see erhp/launcher.py)

# Pinned python.org embeddable package. To update: new version + SHA-256 from
# https://www.python.org/downloads/ (the release page lists it next to the file).
PY_VERSION = "3.15.2"
PY_URL = f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"
PY_SHA256 = "d012f3aa29cf07436dae8aea1fec0fd195c2612a0b059b1f915ae0afb9ad1f62"
# Parts of the embeddable package the tool never uses (all downloads go through Windows curl).
PY_DROP = {"sqlite3.dll", "_sqlite3.pyd", "libssl-3.dll", "_ssl.pyd",
           "pythonw.exe", "python3t.dll"}  # no-console exe and free-threaded stub: unused


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def get_python(cache_dir):
    """Download (once) and verify the pinned embeddable Python zip."""
    os.makedirs(cache_dir, exist_ok=True)
    z = os.path.join(cache_dir, os.path.basename(PY_URL))
    if not os.path.exists(z) or sha256(z) != PY_SHA256:
        print("Downloading", PY_URL)
        subprocess.run(["curl.exe" if os.name == "nt" else "curl", "-L", "--fail", "-s", "-S", "-o", z, PY_URL],
                       check=True)
    got = sha256(z)
    if got != PY_SHA256:
        os.remove(z)
        sys.exit(f"Python download failed the SHA-256 check ({got}); not building.")
    return z


def main():
    sys.path.insert(0, ROOT)
    from erhp import __version__

    build, dist = os.path.join(ROOT, "build"), os.path.join(ROOT, "dist")
    stage = os.path.join(build, "portable")
    app = os.path.join(stage, NAME)
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(app)

    # Layout: the launcher .exe and the few DLLs Windows must find next to it at the top,
    # everything else of Python in runtime\. No file content is changed, so every
    # signature stays valid; only python.exe is renamed.
    pyzip = get_python(os.path.join(build, "cache"))
    runtime = os.path.join(app, "runtime")
    os.makedirs(runtime)
    with zipfile.ZipFile(pyzip) as z:
        names = [os.path.basename(m) for m in z.namelist() if not m.endswith("/")]
        dll = next(n for n in names if n.startswith("python3") and n.endswith(".dll") and n != "python3.dll")
        stem = dll[:-4]  # e.g. python315
        top = {dll, "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"}
        for m in z.namelist():
            n = os.path.basename(m)
            if not n or n in PY_DROP or n.endswith("._pth"):
                continue
            if n == "python.exe":
                dest = os.path.join(app, EXE)
            elif n in top:
                dest = os.path.join(app, n)
            elif n == "LICENSE.txt":
                dest = os.path.join(runtime, "PYTHON_LICENSE.txt")
            else:
                dest = os.path.join(runtime, n)
            with z.open(m) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
    # sys.path: stdlib zip + runtime (extension modules, sitecustomize) + top folder (erhp).
    # "import site" makes Python run runtime\sitecustomize.py, which starts the tool.
    with open(os.path.join(app, stem + "._pth"), "w", encoding="ascii", newline="\r\n") as fh:
        fh.write(f"runtime\\{stem}.zip\nruntime\n.\nimport site\n")
    shutil.copy(os.path.join(ROOT, "packaging", "sitecustomize.py"), runtime)

    shutil.copytree(os.path.join(ROOT, "erhp"), os.path.join(app, "erhp"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy(os.path.join(ROOT, "README.txt"), app)
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(app, "LICENSE.txt"))

    # smoke test: the launcher starts the tool (not Python's prompt) and it can import everything
    env = dict(os.environ, ERFT_EXTRA_ARGS="--help")
    r = subprocess.run([os.path.join(app, EXE)], cwd=app, env=env, capture_output=True, text=True,
                       timeout=60, stdin=subprocess.DEVNULL)
    if r.returncode != 0 or "usage:" not in r.stdout:
        sys.exit("launcher smoke test failed:\n" + r.stdout + r.stderr)
    for d, _, _ in list(os.walk(app)):
        shutil.rmtree(os.path.join(d, "__pycache__"), ignore_errors=True)
    for f in ("data", "hud_config.json"):  # nothing the smoke test may have created
        p = os.path.join(app, f)
        shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else (os.path.exists(p) and os.remove(p))

    os.makedirs(dist, exist_ok=True)
    zip_base = os.path.join(dist, f"{NAME}-{__version__}-win64")
    shutil.make_archive(zip_base, "zip", stage, NAME)
    print(f"Done: {zip_base}.zip ({os.path.getsize(zip_base + '.zip') / 1e6:.1f} MB), Python {PY_VERSION}")


if __name__ == "__main__":
    main()

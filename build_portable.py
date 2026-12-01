"""Build the official Windows release:  dist/ERFightTimeline-<version>-win64.zip

    python build_portable.py

The zip contains the official *embeddable* Python from python.org (every .exe/.dll/.pyd is
signed by the Python Software Foundation) plus this tool's source. Windows 11 Smart App
Control blocks unsigned programs such as a PyInstaller .exe, but lets signed Python run, so
this works without a code-signing certificate. Users unzip and double-click
"Start ER Fight Timeline.bat". (build_exe.py still makes a single .exe, for if the project
ever gets a code-signing certificate.)

Layout of the zip:
    ERFightTimeline/
      Start ER Fight Timeline.bat   double-click = GUI; drop clips on it = reports
      python/                       python.org embeddable Python (signed), unmodified except
                                    for one '..' line in pythonXY._pth so it finds erhp/
      erhp/  er_hp_timeline.py      the tool (plain source)
      README.txt  LICENSE.txt
    data/, ffmpeg/ and hud_config.json are created next to the .bat on first use.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "ERFightTimeline"

# Pinned python.org embeddable package. To update: new version + SHA-256 from
# https://www.python.org/downloads/ (the release page lists it next to the file).
PY_VERSION = "3.15.2"
PY_URL = f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"
PY_SHA256 = "d012f3aa29cf07436dae8aea1fec0fd195c2612a0b059b1f915ae0afb9ad1f62"
# Parts of the embeddable package the tool never uses (all downloads go through Windows curl).
PY_DROP = {"sqlite3.dll", "_sqlite3.pyd", "libssl-3.dll", "_ssl.pyd"}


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

    pyzip = get_python(os.path.join(build, "cache"))
    pydir = os.path.join(app, "python")
    with zipfile.ZipFile(pyzip) as z:
        for m in z.namelist():
            if os.path.basename(m) not in PY_DROP:
                z.extract(m, pydir)
    pth = [f for f in os.listdir(pydir) if f.endswith("._pth")]
    if len(pth) != 1:
        sys.exit("unexpected embeddable layout: no single ._pth file")
    with open(os.path.join(pydir, pth[0]), "a", encoding="ascii") as fh:
        fh.write("\n# ER Fight Timeline: the tool's code is one folder up\n..\n")

    shutil.copytree(os.path.join(ROOT, "erhp"), os.path.join(app, "erhp"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy(os.path.join(ROOT, "er_hp_timeline.py"), app)
    shutil.copy(os.path.join(ROOT, "README.txt"), app)
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(app, "LICENSE.txt"))
    bat = "Start ER Fight Timeline.bat"  # cmd.exe needs CRLF line endings
    with open(os.path.join(ROOT, "packaging", bat), encoding="ascii") as fh:
        lines = fh.read().splitlines()
    with open(os.path.join(app, bat), "w", encoding="ascii", newline="\r\n") as fh:
        fh.write("\n".join(lines) + "\n")

    # smoke test: the bundled Python can import the tool and its server
    r = subprocess.run([os.path.join(pydir, "python.exe"), "-c",
                        "import erhp.server, erhp.cli, erhp.ffmpeg_setup; print(erhp.__version__)"],
                       cwd=app, capture_output=True, text=True)
    if r.returncode != 0 or r.stdout.strip() != __version__:
        sys.exit("bundled Python could not import the tool:\n" + r.stderr)
    shutil.rmtree(os.path.join(app, "erhp", "__pycache__"), ignore_errors=True)
    for d, _, _ in os.walk(os.path.join(app, "erhp")):
        shutil.rmtree(os.path.join(d, "__pycache__"), ignore_errors=True)

    os.makedirs(dist, exist_ok=True)
    zip_base = os.path.join(dist, f"{NAME}-{__version__}-win64")
    shutil.make_archive(zip_base, "zip", stage, NAME)
    print(f"Done: {zip_base}.zip ({os.path.getsize(zip_base + '.zip') / 1e6:.1f} MB), Python {PY_VERSION}")


if __name__ == "__main__":
    main()

"""One-time ffmpeg download for the lite release (only when the user asks for it).

- Pinned version and SHA-256 fingerprints (from GitHub's release API), so a changed or
  tampered file is rejected. Source: Gyan's official Windows builds, the same ones
  `winget install Gyan.FFmpeg` uses.
- Downloads with Windows' own curl.exe (Windows 10 1803+), so the .exe doesn't need to
  bundle OpenSSL. Unpacks with Windows' own tar.exe (.7z on Windows 11), falling back to
  the larger .zip (Python's zipfile) where tar can't read 7z.
- Installs into <app folder>/ffmpeg/ (or %LOCALAPPDATA%/ERFightTimeline/ffmpeg if the app
  folder is read-only). Nothing system-wide changes.
"""
import hashlib
import os
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile

from . import paths

VERSION = "9.1"
_BASE = f"https://github.com/GyanD/codexffmpeg/releases/download/{VERSION}/ffmpeg-{VERSION}-essentials_build"
_INNER = f"ffmpeg-{VERSION}-essentials_build"   # top folder inside the archives
SOURCES = [
    {"kind": "7z", "url": _BASE + ".7z", "bytes": 36_700_000,
     "sha256": "835b9a733445ba7a56a37a26cf7bde84e2f3ce7da2a8ec984276bb2abb1b922c"},
    {"kind": "zip", "url": _BASE + ".zip", "bytes": 119_500_000,
     "sha256": "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"},
]
SOURCE_PAGE = "https://github.com/GyanD/codexffmpeg/releases/tag/" + VERSION
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class InstallError(RuntimeError):
    pass


def install_dir():
    d = os.path.join(paths.APP_DIR, "ffmpeg")
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".write_test")
        open(probe, "w").close()
        os.remove(probe)
        return d
    except OSError:
        return os.path.join(paths.USER_DIR, "ffmpeg")


def download_mb():
    """Size of the download we'd actually use on this PC, in MB (for the prompt)."""
    src = SOURCES[0] if _tar_reads_7z() else SOURCES[1]
    return round(src["bytes"] / 1e6)


def _tool(name):
    """Windows' own curl.exe / tar.exe first (System32), so a different tar on PATH
    (e.g. Git's GNU tar, which can't read .7z) is never picked by accident."""
    sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", name)
    if os.name == "nt" and os.path.isfile(sysdir):
        return sysdir
    return shutil.which(name)


def _tar_reads_7z():
    tar = _tool("tar.exe" if os.name == "nt" else "tar")
    if not tar:
        return False
    try:
        out = subprocess.run([tar, "--version"], capture_output=True, creationflags=_NO_WINDOW).stdout.decode()
    except OSError:
        return False
    # 7z needs libarchive with liblzma (Windows 11's tar has it, early Windows 10's doesn't)
    return "libarchive" in out and "liblzma" in out


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url, dest, expected_bytes, progress, should_stop):
    curl = _tool("curl.exe" if os.name == "nt" else "curl")
    if not curl:
        raise InstallError("curl.exe not found (needs Windows 10 1803 or newer).")
    p = subprocess.Popen([curl, "-L", "--fail", "--silent", "--show-error", "--retry", "2",
                          "-o", dest, url], stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
    while p.poll() is None:
        if should_stop and should_stop():
            p.kill()
            raise InstallError("cancelled")
        if progress and os.path.exists(dest):
            progress("downloading", min(0.99, os.path.getsize(dest) / float(expected_bytes)))
        time.sleep(0.25)
    if p.returncode != 0:
        err = p.stderr.read().decode(errors="replace").strip()
        raise InstallError("download failed: " + (err or f"curl exit {p.returncode}"))


def _extract(kind, archive, workdir):
    """Return paths of (ffmpeg.exe, LICENSE) extracted from the archive."""
    members = [f"{_INNER}/bin/ffmpeg.exe", f"{_INNER}/LICENSE"]
    if kind == "zip":
        with zipfile.ZipFile(archive) as z:
            for m in members:
                z.extract(m, workdir)
    else:
        tar = _tool("tar.exe" if os.name == "nt" else "tar")
        r = subprocess.run([tar, "-xf", archive, "-C", workdir] + members,
                           capture_output=True, creationflags=_NO_WINDOW)
        if r.returncode != 0:
            raise InstallError("could not unpack .7z: " + r.stderr.decode(errors="replace").strip())
    exe = os.path.join(workdir, *members[0].split("/"))
    lic = os.path.join(workdir, *members[1].split("/"))
    if not os.path.isfile(exe):
        raise InstallError("ffmpeg.exe missing from the archive")
    return exe, lic


def install(progress=None, should_stop=None, sources=None, dest_dir=None, check_runs=True):
    """Download, verify, unpack. progress(stage, frac) is called along the way.
    Returns the path of the installed ffmpeg.exe."""
    sources = sources or SOURCES
    dest_dir = dest_dir or install_dir()
    os.makedirs(dest_dir, exist_ok=True)
    last_err = None
    for src in sources:
        if src["kind"] == "7z" and not _tar_reads_7z():
            continue
        work = tempfile.mkdtemp(prefix="erhp_ffmpeg_", dir=dest_dir)
        try:
            archive = os.path.join(work, "download." + src["kind"])
            if progress:
                progress("downloading", 0.0)
            _download(src["url"], archive, src["bytes"], progress, should_stop)
            if progress:
                progress("verifying", None)
            got = sha256_file(archive)
            if got != src["sha256"]:
                raise InstallError("downloaded file failed the integrity check (SHA-256 mismatch); not installed")
            if progress:
                progress("unpacking", None)
            exe, lic = _extract(src["kind"], archive, work)
            target = os.path.join(dest_dir, "ffmpeg.exe")
            shutil.move(exe, target + ".new")
            os.replace(target + ".new", target)
            if os.path.isfile(lic):
                shutil.copy(lic, os.path.join(dest_dir, "LICENSE.txt"))
            with open(os.path.join(dest_dir, "ABOUT_FFMPEG.txt"), "w", encoding="utf-8") as fh:
                fh.write(f"FFmpeg {VERSION} essentials build by Gyan Doshi, downloaded from\n{src['url']}\n"
                         f"SHA-256 {src['sha256']} (verified)\nSource code: https://github.com/FFmpeg/FFmpeg\n"
                         "Licence: see LICENSE.txt. ER Fight Timeline only runs it as a separate program.\n")
            if check_runs:
                r = subprocess.run([target, "-version"], capture_output=True, creationflags=_NO_WINDOW)
                if r.returncode != 0:
                    raise InstallError("installed ffmpeg.exe does not run")
            paths.use_bundled_ffmpeg()
            return target
        except InstallError as e:
            last_err = e
            if str(e) == "cancelled" or "integrity" in str(e):
                raise
        finally:
            shutil.rmtree(work, ignore_errors=True)
    raise last_err or InstallError("no usable download source")


class Installer:
    """Background install with pollable state, for the GUI."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"stage": "idle", "progress": None, "error": None}
        self._thread = None

    def status(self):
        with self.lock:
            return dict(self.state)

    def start(self):
        with self.lock:
            if self._thread and self._thread.is_alive():
                return False
            self.state = {"stage": "starting", "progress": 0.0, "error": None}
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            return True

    def _set(self, stage, frac):
        with self.lock:
            self.state.update(stage=stage, progress=frac)

    def _run(self):
        try:
            install(progress=self._set)
            self._set("done", 1.0)
        except Exception as e:
            with self.lock:
                self.state.update(stage="error", error=str(e) or e.__class__.__name__)

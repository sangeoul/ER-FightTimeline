"""Where things live, both from source and as a PyInstaller-built .exe.

APP_DIR   folder of the .exe (frozen) or the project root (source)
USER_DIR  where hud_config.json and data/ go: APP_DIR if writable (portable zip),
          else %LOCALAPPDATA%\\ERFightTimeline (e.g. installed under Program Files)
"""
import os
import sys

FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _writable(d):
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".erhp_write_test")
        with open(probe, "w") as fh:
            fh.write("x")
        os.remove(probe)
        return True
    except OSError:
        return False


def _user_dir():
    if not FROZEN or _writable(APP_DIR):
        return APP_DIR
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "ERFightTimeline")
    os.makedirs(d, exist_ok=True)
    return d


USER_DIR = _user_dir()


def use_bundled_ffmpeg():
    """Put <APP_DIR>/ffmpeg/ (or <USER_DIR>/ffmpeg/) first on PATH if an ffmpeg.exe is there
    (bundled in the full zip, or downloaded by ffmpeg_setup)."""
    for d in dict.fromkeys([os.path.join(APP_DIR, "ffmpeg"), os.path.join(USER_DIR, "ffmpeg")]):
        if os.path.isfile(os.path.join(d, "ffmpeg.exe")) or os.path.isfile(os.path.join(d, "ffmpeg")):
            if d not in os.environ.get("PATH", "").split(os.pathsep):
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
            return d
    return None

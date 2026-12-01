"""Start the tool from "ER Fight Timeline.exe" in the Windows release.

That .exe is python.org's signed python.exe, renamed (renaming keeps the Python Software
Foundation signature valid, so Windows 11 Smart App Control lets it run even when the
files came from the internet). Python itself would open its interactive prompt, so the
release's runtime/sitecustomize.py calls run() during start-up when the program name is
"ER Fight Timeline": double-click = GUI, clips dropped on it = HTML/CSV reports.
"""
import os
import sys

EXE_STEM = "ER Fight Timeline"


def wanted():
    """True when started as the release launcher (not as a normal python.exe)."""
    exe = os.path.splitext(os.path.basename(sys.executable or ""))[0]
    return exe.lower() == EXE_STEM.lower()


def run():
    args = list(getattr(sys, "orig_argv", sys.argv)[1:])
    # Python treats a first argument as a script path; for us they're dropped clips.
    # ERFT_EXTRA_ARGS lets tests add options (python.exe itself would reject "--flags").
    extra = os.environ.get("ERFT_EXTRA_ARGS", "").split()
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW(EXE_STEM)
    except Exception:
        pass
    code = 1
    try:
        from .cli import main
        code = main(extra + args) or 0
    except KeyboardInterrupt:
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if e.code not in (None, 0) and not isinstance(e.code, int):
            print(e.code)
    except Exception as e:
        print("ERROR:", e)
    if args or code:  # clips dropped (or an error): keep the window open to read it
        try:
            input("\nPress Enter to close...")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)  # we're inside Python's start-up; leave before it opens a prompt

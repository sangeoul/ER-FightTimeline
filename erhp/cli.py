"""Command-line interface. Console output stays ASCII (Korean-locale Windows consoles)."""
import argparse
import os
import sys

from . import config as config_mod
from . import fights
from .paths import FROZEN, use_bundled_ffmpeg
from .core import FFmpegMissing, analyse, calibration_png, need_ffmpeg, read_hp, session_summary
from .report import write_csv, write_html


def main(argv=None):
    ap = argparse.ArgumentParser(description="Offline HP timeline for Eternal Return clips")
    ap.add_argument("clips", nargs="*")
    ap.add_argument("--fps", type=float, default=15)
    ap.add_argument("--names", default=None, help='e.g. "Lenox,Irem,Katja" (you, top mate, bottom mate)')
    ap.add_argument("--calibrate", action="store_true", help="save <clip>_calib.png with the boxes drawn")
    ap.add_argument("--config", default=None, help="HUD config JSON (default: hud_config.json)")
    ap.add_argument("--gui", action="store_true", help="start the local web GUI")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    use_bundled_ffmpeg()

    if a.gui or not a.clips:
        if not a.gui and not a.clips:
            ap.print_usage()
            print("No clips given - starting the GUI. (Use --help for CLI options.)")
        from .server import serve
        return serve(a.host, a.port, open_browser=not a.no_browser, config_path=a.config)

    if not FROZEN:
        return _run_cli(a)
    # .exe with clips dropped on it: keep the console open so the output can be read
    try:
        return _run_cli(a)
    except SystemExit as e:
        if e.code not in (None, 0):
            print(e.code)
        return 1
    except Exception as e:
        print("ERROR:", e)
        return 1
    finally:
        try:
            input("\nPress Enter to close...")
        except EOFError:
            pass


def _offer_ffmpeg_download():
    """Ask on the console; download only on an explicit yes. Returns True if ffmpeg is now usable."""
    from . import ffmpeg_setup
    if os.name != "nt" or not sys.stdin or not sys.stdin.isatty():
        return False
    print(f"ffmpeg (the free program that reads video files) is not installed.")
    print(f"Download ffmpeg {ffmpeg_setup.VERSION} (about {ffmpeg_setup.download_mb()} MB, one time) from")
    print(f"  {ffmpeg_setup.SOURCE_PAGE}")
    print("It is checked against a built-in fingerprint and kept in this app's folder.")
    try:
        ans = input("Download now? [y/N] ").strip().lower()
    except EOFError:
        return False
    if ans not in ("y", "yes"):
        return False
    last = [None]

    def show(stage, frac):
        msg = f"  {stage} {int(frac * 100)}%" if frac is not None else f"  {stage}..."
        if msg != last[0]:
            print("\r" + msg.ljust(30), end="", flush=True)
            last[0] = msg
    try:
        ffmpeg_setup.install(progress=show)
    except ffmpeg_setup.InstallError as e:
        print(f"\nDownload failed: {e}")
        return False
    print("\nffmpeg installed.")
    return True


def _run_cli(a):
    try:
        need_ffmpeg()
    except FFmpegMissing as e:
        if not _offer_ffmpeg_download():
            sys.exit(str(e).replace("Use the 'Download ffmpeg' button at the top of the page",
                                    "Start the GUI to download it"))
    cfg = config_mod.load(a.config)
    names = config_mod.normalise_names(a.names) if a.names else cfg["names"]
    all_m = []
    for clip in a.clips:
        base = os.path.splitext(clip)[0]
        if a.calibrate:
            calibration_png(clip, cfg, base + "_calib.png")
            print("Saved", base + "_calib.png - each red box should sit on an HP bar, yellow on your portrait.")
            continue
        print("Reading", clip, "...")
        faces, info = [], {}
        rows, reds = read_hp(clip, a.fps, cfg, faces_out=faces, info=info)
        g = info["geometry"]
        if g.get("crop"):
            c = g["crop"]
            print(f"  black bars removed: game area {c[0]}x{c[1]} at ({c[2]},{c[3]}) of {g['src'][0]}x{g['src'][1]}")
        if g.get("hud_scale") not in (None, 1, 1.0):
            print(f"  game area is not 16:9: HUD scale {g['hud_scale']}, measured at {g['size'][0]}x{g['size'][1]}")
        m = analyse(rows, reds, a.fps, cfg)
        if m["hud_warning"]:
            print(f"  WARNING: HP bars found in only {m['hud_seen_pct']}% of frames - results are not reliable.")
            print("           Check the resolution/UI scale or run --calibrate.")
        all_m.append(m)
        write_csv(base + "_hp.csv", rows, names)
        if not m["hud_warning"]:
            frow = fights.row(os.path.basename(clip), fights.fmt_time(os.path.getmtime(clip)), m)
            fights.write(base + "_fight.csv", [frow])
            log = os.path.join(os.path.dirname(os.path.abspath(clip)), "fights.csv")
            try:
                fights.append(log, [frow])
                print("  fight row added to:", log)
            except OSError:
                print("  could not update", log, "(open in Excel?) - row saved in", base + "_fight.csv")
        out = write_html(base + "_hp.html", os.path.basename(clip), rows, m, names, cfg, faces or None)
        print("  deaths:", ", ".join(f"{names[k]} {tt:.1f}s" for tt, k in m["deaths"]) or "none")
        if m["peel_flag"]:
            print(f"  FLAG: teammate died first while you were at {m['my_hp_at_first_mate_death']}%")
        print("  report:", out)
    if len(all_m) > 1:
        s = session_summary(all_m)
        print("Session summary:")
        print(f"  clips: {s['clips']}, with a teammate death: {s['clips_with_teammate_death']}")
        print(f"  peel flags (mate died first while you >=50%): {s['peel_flags']}"
              + (f" ({s['peel_flag_pct']}%)" if s["peel_flag_pct"] is not None else ""))
        print(f"  avg fight start -> first teammate death: {s['avg_start_to_first_death']}s")
    return 0

"""Pixel-colour HP measurement and tank metrics. No AI, no network."""
import os
import re
import shutil
import subprocess
import tempfile

import statistics

from . import layout

_NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # don't flash console windows from the GUI


class FFmpegMissing(RuntimeError):
    pass


class Cancelled(RuntimeError):
    pass


def need_ffmpeg():
    if shutil.which("ffmpeg") is None:
        raise FFmpegMissing("ffmpeg is not installed. Use the 'Download ffmpeg' button at the top of the page "
                            "(or run: winget install Gyan.FFmpeg), then click Re-analyse.")


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, creationflags=_NO_WINDOW, **kw)


# ---------------------------------------------------------------- measurement

class Frame:
    """One decoded RGB24 frame as raw bytes. Pure Python on purpose: we only ever read a few
    thousand pixels per frame, so numpy (26 MB in the .exe) isn't worth shipping."""
    __slots__ = ("buf", "w", "h")

    def __init__(self, buf, w, h):
        self.buf, self.w, self.h = buf, w, h

    def row(self, y, x0, x1):
        """Bytes of pixels x0..x1 (inclusive) on row y: r, g, b, r, g, b, ..."""
        i = (y * self.w + x0) * 3
        return self.buf[i:i + (x1 - x0 + 1) * 3]

    def region(self, x0, x1, y0, y1):
        """Raw RGB bytes of the half-open box [x0, x1) x [y0, y1)."""
        return b"".join(self.row(y, x0, x1 - 1) for y in range(y0, y1))


def _green(r, g, b):
    return g > 100 and g > r + 40 and g > b + 40


TRACK_MAX = 50        # the empty part of an HP bar is near-black (dead teammate: 99% of pixels < 50)
GREEN_BAR_VALID = 0.5  # teammate bar: green + dark track must cover this much, else hidden.
# Measured: alive ~0.96, just died (reddish empty track) 0.69, KILL flash 0.00-0.03, pop-up 0.03.
DARK_ROW_VALID = 0.6   # my bar, per edge row (leaves room for the grey damage trail and small icons)


def fill(frame, x0, x1, rows, mode, dark_max=30):
    """Fraction 0..1 of an HP bar that is filled, read from one Frame.
    Returns None when the bar is covered by something (KILL flash, pop-up, effect), i.e. its
    pixels are neither green fill nor the dark empty track: the caller keeps the last value.
    A real empty bar is dark, so it still reads 0."""
    n = x1 - x0 + 1
    if mode == "green":
        segs = [frame.row(y, x0, x1) for y in range(rows[0], rows[-1] + 1)]
        good = 0
        for s in segs:
            for j in range(0, 3 * n, 3):
                r, g, b = s[j], s[j + 1], s[j + 2]
                if _green(r, g, b) or max(r, g, b) < TRACK_MAX:
                    good += 1
        if good < GREEN_BAR_VALID * n * len(segs):
            return None
        # rightmost column where at least half the rows are green
        need = len(segs) / 2.0
        for i in range(n - 1, -1, -1):
            j = 3 * i
            if sum(1 for s in segs if _green(s[j], s[j + 1], s[j + 2])) >= need:
                return (i + 1) / n
        return 0.0
    # "dark" (my bar): the HP text overlay corrupts the middle rows, so read the edge rows only.
    # Fill = the continuous run of fill-coloured pixels from the left end (gaps <= 2 px allowed),
    # which handles three things seen in real clips:
    #  - buff icons over the bar's left end (Lenox2): the run may start a few px in;
    #  - the dark-green trail of recently lost HP (Lenox2, r < ~0.5 g) right after the fill:
    #    it breaks the run, so it isn't counted as HP;
    #  - a dim olive fill edge (Lenox1, r > ~0.6 g) that IS HP;
    #  - the mouse cursor over the bar (Eleven1): white/grey pixels are skipped, not a stop.
    vals = []
    start_zone = max(4, n // 7)
    for y in rows:
        s = frame.row(y, x0, x1)
        px = [(s[j], s[j + 1], s[j + 2]) for j in range(0, 3 * n, 3)]
        fillp = [_my_fill(*p) for p in px]
        if sum(1 for i in range(n) if fillp[i] or max(px[i]) < TRACK_MAX) < DARK_ROW_VALID * n:
            continue  # this row is covered (flash, pop-up)
        first = None
        for i in range(n):
            if fillp[i]:
                first = i
                break
            if i >= start_zone and not _neutral(*px[i]):
                break
        if first is None:
            vals.append(0.0)
            continue
        end, gap = first, 0
        for i in range(first, n):
            if fillp[i]:
                end, gap = i, 0
            elif _neutral(*px[i]):
                continue  # mouse cursor / white flash on the bar: unknown, neither fill nor end
            else:
                gap += 1
                if gap > 2:
                    break
        vals.append((end + 1) / n)
    return min(vals) if vals else None


def _my_fill(r, g, b):
    """Pixel of my HP bar's fill: bright green / yellow-green, or the dim olive edge.
    Not the dark-green 'recent damage' trail (r < 0.55 g and g < 100), not the dark track."""
    return (g >= 100 and g > b + 40) or (g >= 60 and r >= 0.55 * g and g > b + 20)


def _neutral(r, g, b):
    """Light, unsaturated pixel: the mouse cursor (white body, grey anti-aliased edge) or a
    white flash. Never part of the fill, the dark track or the dark-green damage trail."""
    return min(r, g, b) >= 90 and max(r, g, b) - min(r, g, b) <= 45


def portrait_red(frame, portrait):
    """mean(R) - mean(G) over the portrait box."""
    r = g = 0
    for y in range(portrait["y0"], portrait["y1"]):
        s = frame.row(y, portrait["x0"], portrait["x1"] - 1)
        r += sum(s[0::3])
        g += sum(s[1::3])
    n = (portrait["y1"] - portrait["y0"]) * (portrait["x1"] - portrait["x0"])
    return (r - g) / float(n)


def measure_frame(frame, cfg):
    """All bar fills (in %, or None if that bar is covered) + portrait redness for one frame."""
    hp = []
    for b in cfg["bars"]:
        v = fill(frame, b["x0"], b["x1"], b["rows"], b["mode"])
        hp.append(None if v is None else round(v * 100, 1))
    return hp, portrait_red(frame, cfg["my_portrait"])


# ---------------------------------------------------------------- decoding

def probe_duration(path):
    """Clip length in seconds, or None if it can't be determined."""
    if shutil.which("ffprobe"):
        r = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                  "-of", "default=nw=1:nk=1", path])
        try:
            return float(r.stdout.decode().strip())
        except ValueError:
            pass
    r = _run(["ffmpeg", "-hide_banner", "-i", path])
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr.decode(errors="replace"))
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return None


def probe_size(path):
    """(width, height) of the first video stream, or None."""
    r = _run(["ffmpeg", "-hide_banner", "-i", path])
    m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})\b", r.stderr.decode(errors="replace"))
    return (int(m.group(1)), int(m.group(2))) if m else None


def pick_crop(w, h, cw, ch, cx, cy):
    """Accept a cropdetect result only if it removes real, centred bars around the game.
    Guards against dark game scenes or compression noise being mistaken for bars."""
    if (cw, ch) == (w, h) or cw <= 0 or ch <= 0:
        return None
    if w - cw < 0.02 * w and h - ch < 0.02 * h:  # trims under 2%: noise, ignore
        return None
    left, right, top, bottom = cx, w - cw - cx, cy, h - ch - cy
    if abs(left - right) > max(4, 0.01 * w) or abs(top - bottom) > max(4, 0.01 * h):
        return None  # off-centre "bars" are dark scenery, not padding
    if not 1.2 <= cw / ch <= 4.0:
        return None
    return (cw, ch, cx, cy)


def detect_crop(path, size=None, seconds=60):
    """Find black bars around the game picture (letterbox, pillarbox, or a window in a
    bigger canvas). Returns (w, h, x, y) of the game area, or None."""
    size = size or probe_size(path)
    if not size:
        return None
    # reset=0 -> union of non-black content over the sampled frames, so a dark scene can't shrink it
    r = _run(["ffmpeg", "-hide_banner", "-t", str(seconds), "-i", path,
              "-vf", "fps=2,cropdetect=limit=24:round=2:reset=0", "-an", "-f", "null", "-"])
    found = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr.decode(errors="replace"))
    if not found:
        return None
    return pick_crop(size[0], size[1], *map(int, found[-1]))


def detect_geometry(path):
    """Game area + decode size for this clip (see layout.py)."""
    size = probe_size(path)
    return layout.geometry(size, detect_crop(path, size))


def _vf(geom, fps=None):
    crop = geom.get("crop")
    w, h = geom["size"]
    parts = [f"crop={crop[0]}:{crop[1]}:{crop[2]}:{crop[3]}"] if crop else []
    if fps:
        parts.append(f"fps={fps}")
    parts.append(f"scale={w}:{h}")
    return ",".join(parts)


def iter_frames(path, fps, geom=None):
    """Yield (index, frame) for the clip decoded at `fps`, cropped to the game area and
    scaled so the HUD is at reference size (geom['size'])."""
    geom = geom or layout.DEFAULT
    w, h = geom["size"]
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-vf", _vf(geom, fps),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    err = tempfile.TemporaryFile()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, creationflags=_NO_WINDOW)
    n, i = w * h * 3, 0
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n:
                break
            yield i, Frame(buf, w, h)
            i += 1
    finally:
        if p.poll() is None:
            p.kill()
        p.stdout.close()
        p.wait()
        err.seek(0)
        msg = err.read().decode(errors="replace").strip()
        err.close()
    if i == 0:
        raise RuntimeError(f"No frames decoded from {os.path.basename(path)}" + (f": {msg}" if msg else ""))


def png_bytes(rgb, w, h):
    """Encode raw RGB24 bytes (w x h) as PNG (stdlib only, no Pillow)."""
    import struct
    import zlib
    stride = w * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(h))
    chunk = lambda tag, data: (struct.pack(">I", len(data)) + tag + data
                               + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def crop_faces(frame, cfg):
    """PNG bytes of each character portrait (me, mate1, mate2). cfg must be placed for this frame."""
    return [png_bytes(frame.region(f["x0"], f["x1"], f["y0"], f["y1"]), f["x1"] - f["x0"], f["y1"] - f["y0"])
            for f in cfg["faces"]]


def read_hp(path, fps, cfg, progress=None, should_stop=None, faces_out=None, geometry="auto", info=None):
    """Decode a clip and return (rows, reds).
    rows = [[t_s, me%, mate1%, mate2%], ...], reds = portrait red-minus-green per frame.
    progress(frac 0..1 or None) is called every ~0.5s of clip; should_stop() aborts with Cancelled.
    If faces_out is a list, it is filled with 3 portrait PNGs taken at cfg['face_at_s'].
    geometry: "auto" (find game area + HUD scale) or a dict from layout.geometry().
    If info is a dict it receives {"geometry": ...}. cfg is in 1280x720 reference coordinates."""
    need_ffmpeg()
    geom = detect_geometry(path) if geometry == "auto" else (geometry or layout.DEFAULT)
    if info is not None:
        info["geometry"] = geom
    pcfg = layout.place(cfg, *geom["size"])
    total = None
    if progress:
        dur = probe_duration(path)
        total = int(dur * fps) if dur else None
    rows, reds = [], []
    step = max(1, int(fps / 2))
    face_i = int(cfg.get("face_at_s", 0.5) * fps)
    last = None  # last frame with the HUD visible (fallback for portraits)
    held = [0.0, 0.0, 0.0]  # last reading per bar, used while a bar is covered
    for i, f in iter_frames(path, fps, geom):
        hp, red = measure_frame(f, pcfg)
        # a covered bar (None) keeps its last reading; a KILL flash is not a death
        hp = [held[k] if v is None else v for k, v in enumerate(hp)]
        held = hp
        visible = any(v > 0 for v in hp)
        if visible:
            last = f
            # portraits: first HUD-visible frame at/after face_at_s (skips black/fade-in frames)
            if faces_out is not None and not faces_out and i >= face_i:
                faces_out[:] = crop_faces(f, pcfg)
        rows.append([round(i / fps, 3)] + hp)
        reds.append(red)
        if i % step == 0:
            if should_stop and should_stop():
                raise Cancelled()
            if progress:
                progress(min(0.99, i / total) if total else None)
    if faces_out is not None and not faces_out and last is not None:  # clip shorter than face_at_s
        faces_out[:] = crop_faces(last, pcfg)
    return rows, reds


def grab_frame_png(path, t, geom=None):
    """One frame at time t (seconds) at the clip's decode size, as PNG bytes."""
    need_ffmpeg()
    r = _run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, float(t)):.3f}", "-i", path,
              "-frames:v", "1", "-vf", _vf(geom or layout.DEFAULT), "-f", "image2pipe", "-vcodec", "png", "-"])
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("could not extract frame: " + r.stderr.decode(errors="replace").strip())
    return r.stdout


def grab_frame_rgb(path, t, geom=None):
    need_ffmpeg()
    geom = geom or layout.DEFAULT
    w, h = geom["size"]
    r = _run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, float(t)):.3f}", "-i", path,
              "-frames:v", "1", "-vf", _vf(geom), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    if r.returncode != 0 or len(r.stdout) < w * h * 3:
        raise RuntimeError("could not extract frame: " + r.stderr.decode(errors="replace").strip())
    return Frame(r.stdout[:w * h * 3], w, h)


def calibration_png(path, cfg, out_png, t=1.0):
    """Save a frame with the configured boxes drawn (CLI --calibrate)."""
    geom = detect_geometry(path)
    pc = layout.place(cfg, *geom["size"])
    boxes = [f"drawbox=x={b['x0']}:y={b['rows'][0] - 2}:w={b['x1'] - b['x0'] + 1}:"
             f"h={b['rows'][-1] - b['rows'][0] + 5}:color=red@0.9:t=1" for b in pc["bars"]]
    p = pc["my_portrait"]
    boxes.append(f"drawbox=x={p['x0']}:y={p['y0']}:w={p['x1'] - p['x0']}:h={p['y1'] - p['y0']}:color=yellow@0.9:t=1")
    for p in pc["faces"]:
        boxes.append(f"drawbox=x={p['x0']}:y={p['y0']}:w={p['x1'] - p['x0']}:h={p['y1'] - p['y0']}:color=cyan@0.9:t=1")
    r = _run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", path, "-frames:v", "1",
              "-vf", _vf(geom) + "," + ",".join(boxes), out_png])
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="replace").strip())
    return out_png


# ---------------------------------------------------------------- metrics

def hud_start(rows):
    """Index of the first frame where any HP bar is visible, or None.
    Leading black / loading / fade-in frames read as 'every bar at 0' and must not count
    as deaths, a fight start, or the downed-detection baseline."""
    return next((i for i, r in enumerate(rows) if any(v > 0 for v in r[1:])), None)


def me_below_50(rows, deaths, fps):
    """Seconds my bar was under 50% while I was still up: from the first HUD frame until I'm
    downed/dead (or the clip ends). rows may include leading no-HUD frames; they're skipped."""
    s = hud_start(rows) or 0
    my_down = next((t for t, k in deaths if k == 0), None)
    n = sum(1 for r in rows[s:] if (my_down is None or r[0] < my_down) and r[1] < 50)
    return round(n / float(fps), 1)


def analyse(rows, reds, fps, cfg):
    """Tank metrics for one clip. deaths = [(t_s, player_index)], 0 = me.
    Times stay clip times; frames before the HUD first appears are ignored."""
    s = hud_start(rows)
    all_rows = rows
    if s:
        rows, reds = rows[s:], reds[s:]
    t = [r[0] for r in rows]
    cols = list(zip(*[r[1:] for r in rows]))
    hold = max(1, int(cfg["dead_hold_s"] * fps))
    deaths = []
    base = float(statistics.median(reds[:max(1, int(fps))]))
    down = [r - base > cfg["downed_jump"] for r in reds]
    for i in range(len(down) - hold + 1):
        if all(down[i:i + hold]):
            deaths.append((t[i], 0))
            break
    for k, series in enumerate(cols):
        if k == 0 and deaths:
            continue
        for i in range(len(series) - hold + 1):
            if all(v == 0 for v in series[i:i + hold]) and (i == 0 or series[i - 1] > 0):
                deaths.append((t[i], k))
                break
    deaths.sort()
    start = next((t[i] for i in range(len(t)) if min(c[i] for c in cols) < cfg["fight_start_pct"]), None)
    m = {"fight_start": start, "deaths": deaths, "my_min": min(cols[0]), "my_end": cols[0][-1],
         "my_hp_at_first_mate_death": None, "start_to_first_death": None,
         "frames": len(all_rows), "fps": fps, "duration": all_rows[-1][0],
         "hud_start": t[0] if s is not None else None}
    first_mate = next((d for d in deaths if d[1] != 0), None)
    if first_mate:
        i = t.index(first_mate[0])
        m["my_hp_at_first_mate_death"] = cols[0][i]
        m["start_to_first_death"] = round(first_mate[0] - start, 2) if start is not None else None
    m["first_to_die"] = deaths[0][1] if deaths else None
    m["me_below_50_s"] = me_below_50(rows, deaths, fps)
    m["peel_flag"] = bool(m["first_to_die"] not in (None, 0)
                          and m["my_hp_at_first_mate_death"] is not None
                          and m["my_hp_at_first_mate_death"] >= 50)
    # HUD sanity check: in a real clip at least one bar reads > 0 almost all the time
    # (your bar stays ~10% even while downed). If not, the boxes aren't on the bars.
    seen = 0.0 if s is None else sum(1 for r in rows if any(v > 0 for v in r[1:])) / len(rows)
    m["hud_seen_pct"] = round(100 * seen, 1)
    m["hud_warning"] = seen < HUD_MIN_SEEN
    if m["hud_warning"]:
        m["peel_flag"] = False
    return m


HUD_MIN_SEEN = 0.5


def session_summary(metrics_list):
    """Aggregate tank metrics over many clips. Clips whose HUD wasn't found are left out."""
    skipped = sum(1 for m in metrics_list if m.get("hud_warning"))
    metrics_list = [m for m in metrics_list if not m.get("hud_warning")]
    n = len(metrics_list)
    with_mate_death = [m for m in metrics_list if any(k != 0 for _, k in m["deaths"])]
    peel = [m for m in metrics_list if m.get("peel_flag")]
    s2d = [m["start_to_first_death"] for m in metrics_list if m.get("start_to_first_death") is not None]
    hp_at = [m["my_hp_at_first_mate_death"] for m in metrics_list
             if m.get("my_hp_at_first_mate_death") is not None]
    first = [m["first_to_die"] for m in metrics_list if m.get("first_to_die") is not None]
    avg = lambda xs: round(sum(xs) / len(xs), 2) if xs else None
    pct = lambda a, b: round(100.0 * a / b, 1) if b else None
    return {
        "clips": n,
        "skipped_hud_warning": skipped,
        "clips_with_teammate_death": len(with_mate_death),
        "peel_flags": len(peel),
        "peel_flag_pct": pct(len(peel), len(with_mate_death)),
        "avg_start_to_first_death": avg(s2d),
        "avg_my_hp_at_first_mate_death": avg(hp_at),
        "first_to_die_counts": [first.count(k) for k in range(3)],
        "avg_my_min": avg([m["my_min"] for m in metrics_list]) if metrics_list else None,
    }

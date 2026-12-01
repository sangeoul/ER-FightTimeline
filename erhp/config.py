"""HUD geometry + thresholds, loaded from a JSON file instead of hard-coded constants.

Lookup order for the config file:
  1. explicit path passed to load()/save()
  2. env var ERHP_CONFIG
  3. hud_config.json in the project root (next to er_hp_timeline.py)
Missing file -> DEFAULT_CONFIG.
"""
import copy
import json
import os

W, H = 1280, 720  # every frame is scaled to this before measuring

from .paths import USER_DIR as ROOT  # project root from source; next to the .exe when frozen
DEFAULT_PATH = os.path.join(ROOT, "hud_config.json")

# Coordinates are at 1280x720.
#  mode "dark":  big bar with HP text on it -> fill ends where the dark empty track starts; edge rows only
#  mode "green": small plain bar -> rightmost column where >=50% of rows are green
DEFAULT_CONFIG = {
    "version": 1,
    "bars": [
        {"name": "me", "x0": 441, "x1": 619, "rows": [694, 701], "mode": "dark"},
        {"name": "mate1", "x0": 1057, "x1": 1080, "rows": [615, 616, 617], "mode": "green"},
        {"name": "mate2", "x0": 1057, "x1": 1080, "rows": [684, 685], "mode": "green"},
    ],
    # Your portrait turns red when downed (your HP bar does NOT drop to 0 while downed)
    "my_portrait": {"x0": 360, "x1": 410, "y0": 655, "y1": 705},
    # Character portraits cropped for the chart/legend (me, mate1 top, mate2 bottom). Display only.
    "faces": [
        # square, centred on the face (eyes ~ centre); mate crops stop just above their HP bar
        {"x0": 359, "x1": 411, "y0": 656, "y1": 708},
        {"x0": 1054, "x1": 1084, "y0": 583, "y1": 613},
        {"x0": 1054, "x1": 1084, "y0": 652, "y1": 682},
    ],
    "face_at_s": 0.5,        # clip time the portraits are taken from
    "downed_jump": 50,       # red-minus-green rise vs the clip's first second
    "dead_hold_s": 1.0,      # bar at 0 (or portrait red) this long = death
    "fight_start_pct": 95,   # first moment any bar < this = fight start
    "names": ["You", "Teammate 1", "Teammate 2"],
}


def config_path(path=None):
    return path or os.environ.get("ERHP_CONFIG") or DEFAULT_PATH


def default():
    return copy.deepcopy(DEFAULT_CONFIG)


def validate(cfg):
    """Return a cleaned copy of cfg or raise ValueError with a readable message."""
    if not isinstance(cfg, dict):
        raise ValueError("config must be an object")
    out = default()
    bars = cfg.get("bars", out["bars"])
    if not isinstance(bars, list) or len(bars) != 3:
        raise ValueError("bars must be a list of exactly 3 bars (me, mate1, mate2)")
    clean = []
    for i, b in enumerate(bars):
        try:
            x0, x1 = int(b["x0"]), int(b["x1"])
            rows = sorted({int(r) for r in b["rows"]})
            mode = str(b.get("mode", "green"))
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"bar {i}: needs integer x0, x1 and a list of rows")
        if mode not in ("dark", "green"):
            raise ValueError(f"bar {i}: mode must be 'dark' or 'green'")
        if not (0 <= x0 < x1 < W):
            raise ValueError(f"bar {i}: need 0 <= x0 < x1 < {W}")
        if mode == "dark" and x1 - x0 < 8:
            raise ValueError(f"bar {i}: dark bars must be at least 8 px wide")
        if not rows or not all(0 <= r < H for r in rows):
            raise ValueError(f"bar {i}: rows must be within 0..{H - 1}")
        if mode == "green" and rows[-1] - rows[0] > 40:
            raise ValueError(f"bar {i}: green bar spans more than 40 rows, probably a typo")
        clean.append({"name": str(b.get("name", out["bars"][i]["name"])),
                      "x0": x0, "x1": x1, "rows": rows, "mode": mode})
    out["bars"] = clean
    out["my_portrait"] = _box(cfg.get("my_portrait", out["my_portrait"]), "my_portrait")
    faces = cfg.get("faces", out["faces"])
    if not isinstance(faces, list) or len(faces) != 3:
        raise ValueError("faces must be a list of exactly 3 boxes (me, mate1, mate2)")
    out["faces"] = [_box(f, f"face {i}") for i, f in enumerate(faces)]
    for key, lo, hi in (("downed_jump", 1, 255), ("dead_hold_s", 0.1, 10), ("fight_start_pct", 1, 100),
                        ("face_at_s", 0, 600)):
        try:
            v = float(cfg.get(key, out[key]))
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a number")
        if not lo <= v <= hi:
            raise ValueError(f"{key} must be between {lo} and {hi}")
        out[key] = v
    names = cfg.get("names", out["names"])
    if isinstance(names, list):
        out["names"] = normalise_names(names)
    return out


def _box(p, label):
    try:
        p = {k: int(p[k]) for k in ("x0", "x1", "y0", "y1")}
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"{label} needs integer x0, x1, y0, y1")
    if not (0 <= p["x0"] < p["x1"] <= W and 0 <= p["y0"] < p["y1"] <= H):
        raise ValueError(f"{label} box is outside the 1280x720 frame")
    return p


def normalise_names(names):
    if isinstance(names, str):
        names = names.split(",")
    names = [str(s).strip()[:40] for s in names if str(s).strip()][:3]
    return names + DEFAULT_CONFIG["names"][len(names):]


def load(path=None):
    p = config_path(path)
    if not os.path.exists(p):
        return default()
    with open(p, encoding="utf-8") as fh:
        return validate(json.load(fh))


def save(cfg, path=None):
    cfg = validate(cfg)
    p = config_path(path)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2)
    os.replace(tmp, p)
    return cfg

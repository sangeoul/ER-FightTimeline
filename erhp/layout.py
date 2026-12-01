"""HUD layout for any game aspect ratio.

Measured on ER clips (16:9, 16:10, 5:4): the HUD is scaled by
    s = min(game_width / 1280, game_height / 720)
and pinned to the bottom-centre (your bar, your portrait) or bottom-right (teammates).

So instead of scaling every clip to 1280x720 we decode the game area at a size where
s == 1 exactly:  16:9 -> 1280x720 (unchanged), 16:10 -> 1280x800, 5:4 -> 1280x1024,
21:9 -> ~1706x720. At that size every HUD element has its reference (1280x720) size and
only its position shifts, so config coordinates stay in 1280x720 reference space.
"""
import copy

REF_W, REF_H = 1280, 720
BOTTOM_CENTER, BOTTOM_RIGHT = "bottom-center", "bottom-right"
BAR_ANCHORS = (BOTTOM_CENTER, BOTTOM_RIGHT, BOTTOM_RIGHT)    # me, mate1, mate2
FACE_ANCHORS = (BOTTOM_CENTER, BOTTOM_RIGHT, BOTTOM_RIGHT)
PORTRAIT_ANCHOR = BOTTOM_CENTER


def _even(v):
    return max(2, int(round(v / 2.0)) * 2)


def target_size(cw, ch):
    """Decode size for a game area of cw x ch so that the HUD scale is exactly 1."""
    a = cw / float(ch)
    if a >= REF_W / REF_H:
        return _even(REF_H * a), REF_H
    return REF_W, _even(REF_W / a)


def offsets(w, h):
    """Pixel shift of each anchor between the reference 1280x720 layout and a w x h frame."""
    dy = h - REF_H
    return {BOTTOM_CENTER: (w // 2 - REF_W // 2, dy), BOTTOM_RIGHT: (w - REF_W, dy)}


def place(cfg, w, h):
    """Copy of cfg with every box moved into a w x h frame (decoded at HUD scale 1)."""
    if (w, h) == (REF_W, REF_H):
        return cfg
    off = offsets(w, h)
    out = copy.deepcopy(cfg)
    for b, a in zip(out["bars"], BAR_ANCHORS):
        dx, dy = off[a]
        b["x0"] += dx; b["x1"] += dx
        b["rows"] = [r + dy for r in b["rows"]]
    for f, a in zip(out["faces"], FACE_ANCHORS):
        _shift(f, *off[a])
    _shift(out["my_portrait"], *off[PORTRAIT_ANCHOR])
    return out


def _shift(box, dx, dy):
    box["x0"] += dx; box["x1"] += dx; box["y0"] += dy; box["y1"] += dy


def geometry(src, crop):
    """src = (w, h) of the video, crop = (cw, ch, cx, cy) of the game area or None."""
    cw, ch = (crop[0], crop[1]) if crop else (src or (REF_W, REF_H))
    w, h = target_size(cw, ch)
    # hud_scale: HUD size relative to a 16:9 game of the same height (16:10 -> 0.9, 5:4 -> 0.7, wide -> 1)
    return {"src": list(src) if src else None, "crop": list(crop) if crop else None,
            "size": [w, h], "hud_scale": round(min(1.0, (cw / float(ch)) / (REF_W / REF_H)), 3)}


DEFAULT = {"src": None, "crop": None, "size": [REF_W, REF_H], "hud_scale": None}


def legacy(job):
    """Geometry for jobs analysed before layouts existed (always 1280x720)."""
    if job.get("geometry"):
        return job["geometry"]
    return {"src": job.get("src_size"), "crop": job.get("crop"), "size": [REF_W, REF_H], "hud_scale": None}

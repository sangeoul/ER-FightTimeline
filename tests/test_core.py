"""Unit tests on synthetic frames - no clips or ffmpeg needed. (numpy is used only here, to draw frames.)"""
import numpy as np
import pytest

from erhp import config
from erhp.config import H, W
from erhp.core import Frame, analyse, fill as _fill, measure_frame as _measure, session_summary


def _F(a):
    return a if isinstance(a, Frame) else Frame(np.ascontiguousarray(a, np.uint8).tobytes(), a.shape[1], a.shape[0])


def fill(f, *a, **k):
    return _fill(_F(f), *a, **k)


def measure_frame(f, cfg):
    return _measure(_F(f), cfg)

CFG = config.default()
GREEN = (40, 200, 60)
DARK = (10, 10, 10)


def frame_with(hp_me=1.0, hp1=1.0, hp2=1.0, portrait=(80, 80, 80)):
    f = np.zeros((H, W, 3), np.uint8)
    for b, frac in zip(CFG["bars"], (hp_me, hp1, hp2)):
        x0, x1 = b["x0"], b["x1"]
        cut = x0 + int(round((x1 - x0 + 1) * frac))
        for y in range(b["rows"][0], b["rows"][-1] + 1):
            f[y, x0:x1 + 1] = DARK
            f[y, x0:cut] = GREEN
    p = CFG["my_portrait"]
    f[p["y0"]:p["y1"], p["x0"]:p["x1"]] = portrait
    return f


@pytest.mark.parametrize("frac", [1.0, 0.62, 0.57, 0.1])
def test_dark_bar_fill(frac):
    b = CFG["bars"][0]
    got = fill(frame_with(hp_me=frac), b["x0"], b["x1"], b["rows"], b["mode"])
    assert abs(got - frac) < 0.01


def test_dark_bar_ignores_text_in_middle_rows():
    f = frame_with(hp_me=0.62)
    f[696:700, 441:619] = (230, 230, 230)  # white "1912 / 3348" text across middle rows
    b = CFG["bars"][0]
    assert abs(fill(f, b["x0"], b["x1"], b["rows"], b["mode"]) - 0.62) < 0.01


def test_dark_bar_zero_when_left_end_not_green():
    b = CFG["bars"][0]
    assert fill(frame_with(hp_me=0.0), b["x0"], b["x1"], b["rows"], b["mode"]) == 0.0


def test_dark_bar_icon_over_left_end():
    """A buff icon over the first pixels of the top row must not zero my bar (Lenox2)."""
    f = frame_with(hp_me=0.20)
    b = CFG["bars"][0]
    f[b["rows"][0], b["x0"]:b["x0"] + 5] = (150, 120, 200)  # purple-ish icon pixels
    assert abs(fill(f, b["x0"], b["x1"], b["rows"], b["mode"]) - 0.20) < 0.01


def test_dark_bar_ignores_damage_trail():
    """Dark-green 'recently lost HP' trail after the fill is not HP (Lenox2: 20% shown, trail to 30%)."""
    f = frame_with(hp_me=0.20)
    b = CFG["bars"][0]
    a = b["x0"] + int(round((b["x1"] - b["x0"] + 1) * 0.20))
    for y in range(b["rows"][0], b["rows"][-1] + 1):
        f[y, a:a + 18] = (42, 87, 18)
    assert abs(fill(f, b["x0"], b["x1"], b["rows"], b["mode"]) - 0.20) < 0.01


def test_dark_bar_olive_edge_is_hp():
    """Dim olive pixels at the fill edge are still HP (Lenox1)."""
    f = frame_with(hp_me=0.50)
    b = CFG["bars"][0]
    a = b["x0"] + int(round((b["x1"] - b["x0"] + 1) * 0.50))
    for y in range(b["rows"][0], b["rows"][-1] + 1):
        f[y, a:a + 8] = (74, 97, 40)
    assert abs(fill(f, b["x0"], b["x1"], b["rows"], b["mode"]) - (0.50 + 8 / 179)) < 0.01


@pytest.mark.parametrize("where", [0.0, 0.05, 0.35, 0.60])
def test_dark_bar_mouse_cursor(where):
    """The mouse cursor over my bar (white body + grey edge, ~15 px) must not cut the fill short
    (Eleven1: 99.4% read as 3.9% at 38.87s, 66.5% as 35.2% at 64.27s)."""
    f = frame_with(hp_me=0.70)
    b = CFG["bars"][0]
    a = b["x0"] + int(round((b["x1"] - b["x0"] + 1) * where))
    for y in b["rows"]:
        f[y, a] = (157, 164, 160)
        f[y, a + 1:a + 14] = (235, 242, 238)
        f[y, a + 14] = (107, 118, 98)
    assert abs(fill(f, b["x0"], b["x1"], b["rows"], b["mode"]) - 0.70) < 0.01


def test_covered_bars_read_none_but_empty_reads_zero():
    """KILL flash / pop-up over a bar -> None (unknown), real empty bar -> 0."""
    b = CFG["bars"][2]
    f = frame_with(hp2=0.5)
    for y in range(b["rows"][0], b["rows"][-1] + 1):
        f[y, b["x0"]:b["x1"] + 1] = (120, 185, 224)  # KILL flash colour
    assert fill(f, b["x0"], b["x1"], b["rows"], b["mode"]) is None
    assert fill(frame_with(hp2=0.0), b["x0"], b["x1"], b["rows"], b["mode"]) == 0.0
    me = CFG["bars"][0]
    g = frame_with(hp_me=0.5)
    for y in me["rows"]:
        g[y, me["x0"]:me["x1"] + 1] = (130, 220, 230)
    assert fill(g, me["x0"], me["x1"], me["rows"], me["mode"]) is None


@pytest.mark.parametrize("frac", [1.0, 0.5, 0.0])
def test_green_bar_fill(frac):
    b = CFG["bars"][1]
    got = fill(frame_with(hp1=frac), b["x0"], b["x1"], b["rows"], b["mode"])
    assert abs(got - frac) <= 1 / 24 + 1e-9


def _clip(fps=10):
    """10s synthetic clip: fight at 2s, mate2 dies 4s, me downed at 6s."""
    rows, reds = [], []
    for i in range(int(10 * fps)):
        t = i / fps
        me = 100 if t < 2 else 70
        m2 = 100 if t < 2 else (40 if t < 4 else 0)
        f = frame_with(me / 100, 1.0, m2 / 100, portrait=(200, 60, 60) if t >= 6 else (80, 80, 80))
        hp, red = measure_frame(f, CFG)
        rows.append([round(t, 3)] + hp)
        reds.append(red)
    return rows, reds


def test_analyse_deaths_and_metrics():
    rows, reds = _clip()
    m = analyse(rows, reds, 10, CFG)
    assert [k for _, k in m["deaths"]] == [2, 0]
    assert m["deaths"][0][0] == pytest.approx(4.0, abs=0.11)
    assert m["deaths"][1][0] == pytest.approx(6.0, abs=0.11)
    assert m["fight_start"] == pytest.approx(2.0, abs=0.11)
    assert m["start_to_first_death"] == pytest.approx(2.0, abs=0.2)
    assert m["my_hp_at_first_mate_death"] == pytest.approx(70, abs=2)
    assert m["peel_flag"] is True
    assert m["first_to_die"] == 2


def test_session_summary():
    rows, reds = _clip()
    m1 = analyse(rows, reds, 10, CFG)
    m2 = dict(m1, deaths=[], peel_flag=False, start_to_first_death=None,
              my_hp_at_first_mate_death=None, first_to_die=None)
    s = session_summary([m1, m2])
    assert s["clips"] == 2
    assert s["clips_with_teammate_death"] == 1
    assert s["peel_flag_pct"] == 100.0
    assert s["first_to_die_counts"] == [0, 0, 1]


def test_faces_png_and_report():
    import struct
    import zlib
    from erhp.core import crop_faces
    from erhp.report import report_html
    f = frame_with()
    fb = CFG["faces"][1]
    f[fb["y0"]:fb["y1"], fb["x0"]:fb["x1"]] = (200, 120, 90)
    faces = crop_faces(_F(f), CFG)
    assert len(faces) == 3 and all(p.startswith(b"\x89PNG") for p in faces)
    w, h = struct.unpack(">II", faces[1][16:24])
    assert (w, h) == (fb["x1"] - fb["x0"], fb["y1"] - fb["y0"])
    idat = faces[1][41:-12]  # sig(8)+IHDR(25)+len/tag(8) ... crc(4)+IEND(12)
    raw = zlib.decompress(idat[:-4])
    assert raw[1:4] == bytes((200, 120, 90))
    rows, reds = _clip()
    m = analyse(rows, reds, 10, CFG)
    page = report_html("x.mp4", rows, m, CFG["names"], CFG, faces)
    assert page.count("data:image/png;base64,") >= 3 + len(m["deaths"])


def test_pick_crop_accepts_only_real_bars():
    from erhp.core import pick_crop
    assert pick_crop(1280, 800, 1280, 720, 0, 40) == (1280, 720, 0, 40)        # 16:10 letterbox
    assert pick_crop(2560, 1080, 1920, 1080, 320, 0) == (1920, 1080, 320, 0)  # 21:9 pillarbox
    assert pick_crop(1280, 800, 1280, 800, 0, 0) is None                       # nothing to remove
    assert pick_crop(1920, 1200, 1728, 1080, 96, 60) == (1728, 1080, 96, 60)  # 16:10 window in a canvas
    assert pick_crop(1280, 1024, 900, 720, 190, 152) == (900, 720, 190, 152)  # 5:4 window in a canvas
    assert pick_crop(1280, 720, 1100, 720, 0, 0) is None                       # one-sided = dark scenery
    assert pick_crop(1280, 720, 1270, 714, 4, 2) is None                       # <2% trim = noise


def test_layout_matches_measured_hud():
    """Positions measured on real 16:10 (1728x1080) and 5:4 (900x720) clips, converted to the
    decode size (HUD scale 1). Mate1 bar left edge / top row."""
    from erhp import layout
    assert layout.target_size(1920, 1080) == (1280, 720)
    assert layout.target_size(1728, 1080) == (1280, 800)
    assert layout.target_size(900, 720) == (1280, 1024)
    assert layout.target_size(2560, 1080) == (1706, 720)
    assert layout.place(CFG, 1280, 720) is CFG
    for (w, h), mate1_x0_y in (((1280, 800), (951 / 0.9, 625 / 0.9)), ((1280, 1024), (743 / 0.703, 646 / 0.703))):
        p = layout.place(CFG, w, h)
        assert p["bars"][1]["x0"] == pytest.approx(mate1_x0_y[0], abs=3)
        assert p["bars"][1]["rows"][0] == pytest.approx(mate1_x0_y[1], abs=3)
        assert p["bars"][0]["x0"] - CFG["bars"][0]["x0"] == 0          # bottom-centre: x unchanged at width 1280
        assert p["bars"][0]["rows"][0] - CFG["bars"][0]["rows"][0] == h - 720


def test_leading_black_frames_are_ignored():
    """2s of black before the clip: no deaths/fight start at 0, baseline from real HUD frames."""
    rows, reds = _clip()
    shift = 20  # 2s at 10fps
    black_rows = [[round(i / 10, 3), 0.0, 0.0, 0.0] for i in range(shift)]
    moved = [[round(r[0] + 2.0, 3)] + r[1:] for r in rows]
    # a red-haired portrait: baseline R-G ~85 while alive; black frames read 0
    red_alive = [85.0 + (r - reds[0]) for r in reds]
    m = analyse(black_rows + moved, [0.0] * shift + red_alive, 10, CFG)
    assert m["hud_start"] == pytest.approx(2.0)
    assert [k for _, k in m["deaths"]] == [2, 0]
    assert m["deaths"][0][0] == pytest.approx(6.0, abs=0.11)
    assert m["fight_start"] == pytest.approx(4.0, abs=0.11)
    assert m["my_min"] == pytest.approx(70, abs=2)
    assert not m["hud_warning"]


def test_hud_warning():
    rows, reds = _clip()
    assert analyse(rows, reds, 10, CFG)["hud_warning"] is False
    blank = [[r[0], 0.0, 0.0, 0.0] for r in rows]
    m = analyse(blank, reds, 10, CFG)
    assert m["hud_warning"] is True and m["hud_seen_pct"] == 0 and m["peel_flag"] is False
    s = session_summary([m, analyse(rows, reds, 10, CFG)])
    assert s["clips"] == 1 and s["skipped_hud_warning"] == 1


def test_launcher_only_triggers_for_release_exe(monkeypatch):
    from erhp import launcher
    monkeypatch.setattr("sys.executable", r"C:\x\ER Fight Timeline.exe")
    assert launcher.wanted()
    monkeypatch.setattr("sys.executable", r"C:\Python315\python.exe")
    assert not launcher.wanted()


def test_config_validation(tmp_path):
    p = tmp_path / "hud.json"
    saved = config.save(config.default(), str(p))
    assert config.load(str(p)) == saved
    bad = config.default()
    bad["bars"][0]["x1"] = 5000
    with pytest.raises(ValueError):
        config.validate(bad)
    with pytest.raises(ValueError):
        config.validate({"bars": []})
    assert config.normalise_names("A, B") == ["A", "B", "Teammate 2"]

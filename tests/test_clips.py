"""Ground-truth tests on the user's recordings in test_clips/ (skipped if absent or no ffmpeg).
Tolerances: my HP +-2 pts vs on-screen text, death times +-0.5s."""
import os
import shutil

import pytest

from erhp import config
from erhp.core import analyse, read_hp

CLIPS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "test_clips")
CFG = config.default()

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not on PATH")
_cache = {}


def run(name, fps):
    path = os.path.join(CLIPS, name)
    if not os.path.exists(path):
        pytest.skip(f"{name} not in test_clips/")
    if name not in _cache:
        rows, reds = read_hp(path, fps, CFG)
        _cache[name] = rows, analyse(rows, reds, fps, CFG)
    return _cache[name]


def at(rows, t, col):
    return min(rows, key=lambda r: abs(r[0] - t))[col]


def death(m, k):
    return next((t for t, kk in m["deaths"] if kk == k), None)


def test_lenox1():
    rows, m = run("Lenox1.mp4", 15)
    assert at(rows, 0.0, 1) >= 98
    assert at(rows, 8.5, 1) == pytest.approx(57.0, abs=2)
    assert at(rows, 8.6, 1) == pytest.approx(57.1, abs=2)
    assert at(rows, 9.5, 1) == pytest.approx(62.0, abs=2)
    assert death(m, 2) == pytest.approx(9.7, abs=0.5)
    assert death(m, 1) == pytest.approx(11.4, abs=0.5)
    assert death(m, 0) is None
    assert m["my_min"] == pytest.approx(57, abs=2)
    assert m["fight_start"] == pytest.approx(3.9, abs=0.5)
    assert m["peel_flag"]


@pytest.mark.parametrize("vf", [
    "pad=1280:800:0:40:black",     # 16:9 game in a 16:10 frame (bars top/bottom)
    "pad=1680:720:200:0:black",    # 16:9 game in a 21:9 frame (bars left/right)
    "scale=1920:1080",             # higher resolution
    "scale=854:480",               # lower resolution
])
def test_lenox1_variants(vf, tmp_path):
    import subprocess
    src = os.path.join(CLIPS, "Lenox1.mp4")
    if not os.path.exists(src):
        pytest.skip("Lenox1.mp4 not in test_clips/")
    out = str(tmp_path / "v.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", vf, "-c:v", "libx264",
                    "-crf", "18", "-preset", "veryfast", "-an", out], check=True)
    info = {}
    rows, reds = read_hp(out, 15, CFG, info=info)
    m = analyse(rows, reds, 15, CFG)
    assert not m["hud_warning"]
    assert at(rows, 8.5, 1) == pytest.approx(57.0, abs=2)
    assert at(rows, 9.5, 1) == pytest.approx(62.0, abs=2)
    assert death(m, 2) == pytest.approx(9.7, abs=0.5)
    assert death(m, 1) == pytest.approx(11.4, abs=0.5)
    assert (info["geometry"]["crop"] is not None) == vf.startswith("pad")


# Other aspect ratios. Truth = on-screen HP text at 5.0s.
@pytest.mark.parametrize("name, my_hp, size, hud_scale", [
    ("Res_2560x1440.mp4", 1214 / 1724 * 100, [1280, 720], 1.0),     # 16:9, 1440p
    ("Res_1920x1200.mp4", 1528 / 1724 * 100, [1280, 800], 0.9),     # 16:10 window in a canvas
    ("Res_1280x1024.mp4", 1492 / 1548 * 100, [1280, 1024], 0.703),  # 5:4 window in a canvas
    ("Res_2560x1080.mp4", 1096 / 1284 * 100, [1706, 720], 1.0),     # 21:9 native
])
def test_aspect_ratios(name, my_hp, size, hud_scale):
    path = os.path.join(CLIPS, name)
    if not os.path.exists(path):
        pytest.skip(f"{name} not in test_clips/")
    info = {}
    rows, reds = read_hp(path, 10, CFG, info=info)
    m = analyse(rows, reds, 10, CFG)
    g = info["geometry"]
    assert g["size"] == size and g["hud_scale"] == pytest.approx(hud_scale, abs=0.01)
    assert m["hud_seen_pct"] > 95 and not m["hud_warning"]
    assert at(rows, 5.0, 1) == pytest.approx(my_hp, abs=2)


def test_black_frames_at_start(tmp_path):
    """Lenox1 with 2s of black in front: same results shifted by 2s, real portraits."""
    import subprocess
    from erhp.core import crop_faces  # noqa: F401  (portraits come from read_hp)
    src = os.path.join(CLIPS, "Lenox1.mp4")
    if not os.path.exists(src):
        pytest.skip("Lenox1.mp4 not in test_clips/")
    out = str(tmp_path / "black.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex",
                    "color=black:s=1280x720:r=15:d=2,format=yuv420p,setsar=1[b];"
                    "[0:v]fps=15,format=yuv420p,setsar=1[v];[b][v]concat=n=2:v=1:a=0",
                    "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", out], check=True)
    faces = []
    rows, reds = read_hp(out, 15, CFG, faces_out=faces)
    m = analyse(rows, reds, 15, CFG)
    assert m["hud_start"] == pytest.approx(2.0, abs=0.2)
    assert death(m, 2) == pytest.approx(11.7, abs=0.5)
    assert death(m, 1) == pytest.approx(13.4, abs=0.5)
    assert death(m, 0) is None
    assert m["fight_start"] == pytest.approx(5.9, abs=0.5)
    assert m["my_min"] == pytest.approx(57, abs=2)
    assert all(len(f) > 500 for f in faces)  # a black 52x52 PNG is ~90 bytes


def test_lenox1_fight_row():
    """Auto columns of the user's example row for Lenox1."""
    from erhp import fights
    rows, m = run("Lenox1.mp4", 15)
    r = fights.row("Lenox1.mp4", "2026-11-29 00:02", m)
    assert r["fight_start_s"] == "3.9" and r["first_to_die"] == "mate2" and r["first_death_s"] == "9.7"
    assert float(r["me_hp_at_first_mate_death"]) == pytest.approx(62, abs=2)
    assert float(r["start_to_first_death_s"]) == pytest.approx(5.8, abs=0.5)
    assert float(r["me_min_hp"]) == pytest.approx(57, abs=2)
    assert r["me_time_below_50_s"] == "0.0" and r["me_downed_or_dead_s"] == ""
    assert r["mate1_dead_s"] == "11.4" and r["mate2_dead_s"] == "9.7"
    assert r["ours_dead"] == "2" and r["peel_flag"] == "1"


def test_gui_fight_log_roundtrip(tmp_path):
    """Upload -> analyse -> set manual fields -> fights.csv on disk + download endpoints."""
    import http.client, json, threading, time
    from erhp.server import make_server
    src = os.path.join(CLIPS, "Lenox1.mp4")
    if not os.path.exists(src):
        pytest.skip("Lenox1.mp4 not in test_clips/")
    s = make_server("127.0.0.1", 0, config_path=str(tmp_path / "hud.json"), data_dir=str(tmp_path / "data"))
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def req(method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=60)
        c.request(method, path, body=json.dumps(body).encode() if isinstance(body, dict) else body)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data
    try:
        code, data = req("POST", "/api/jobs?name=Lenox1.mp4&fps=15&mtime=1795910520000",
                         open(src, "rb").read())
        jid = json.loads(data)["id"]
        for _ in range(120):
            if json.loads(req("GET", f"/api/jobs/{jid}")[1])["status"] == "done":
                break
            time.sleep(0.25)
        code, _ = req("PATCH", f"/api/jobs/{jid}", {"fight": {"my_char": "Lenox", "build": "hybrid",
                                                               "result": "lost", "notes": "chased 로뽀"}})
        assert code == 200
        assert req("PATCH", f"/api/jobs/{jid}", {"fight": {"build": "glass cannon"}})[0] == 400
        disk = open(tmp_path / "data" / "fights.csv", encoding="utf-8-sig").read().splitlines()
        assert len(disk) == 2 and disk[1].startswith("Lenox1.mp4,") and disk[1].endswith(",Lenox,hybrid,,lost,,chased 로뽀")
        one = req("GET", f"/api/jobs/{jid}/fight.csv")[1].decode("utf-8-sig").splitlines()
        assert one[1] == disk[1]
        assert req("GET", "/api/fights.csv")[1].decode("utf-8-sig").splitlines() == disk
        req("DELETE", f"/api/jobs/{jid}")
        assert open(tmp_path / "data" / "fights.csv", encoding="utf-8-sig").read().splitlines() == [disk[0]]
    finally:
        s.shutdown()
        s.server_close()


def test_lenox1_no_false_crop():
    rows, m = run("Lenox1.mp4", 15)
    from erhp.core import detect_geometry
    g = detect_geometry(os.path.join(CLIPS, "Lenox1.mp4"))
    assert g["crop"] is None and g["size"] == [1280, 720]


def test_lenox2_overlays():
    """Buff icon over my bar's left end, dark-green damage trail, and KILL flashes over the
    teammate bars. User: only mate1 died; me and mate2 survived."""
    rows, m = run("Lenox2.mp4", 15)
    for t, hp in ((71.5, 768 / 3824), (72.6, 773 / 3824), (75.5, 1277 / 3982), (129.5, 1405 / 3982)):
        assert at(rows, t, 1) == pytest.approx(hp * 100, abs=2), t
    assert death(m, 0) is None
    assert death(m, 2) is None
    assert death(m, 1) == pytest.approx(108.7, abs=0.5)
    assert at(rows, 137.0, 3) > 10  # KILL flash on mate2 at 136.5-138: keep last value, not 0


def test_eleven1_mouse_cursor():
    """Mouse cursor over my bar for one frame each at 38.87s and 64.27s (user: HP didn't drop)."""
    rows, m = run("Eleven1.mp4", 15)
    assert at(rows, 38.867, 1) > 95
    assert at(rows, 64.267, 1) == pytest.approx(2796 / 4175 * 100, abs=2)
    assert m["my_min"] > 45
    assert death(m, 0) is None


def test_estelle2():
    rows, m = run("Estelle2.mp4", 15)
    assert death(m, 0) == pytest.approx(13.0, abs=0.5)
    assert death(m, 2) == pytest.approx(16.6, abs=0.5)


def test_estelle3():
    """Starts with ~0.73s of black frames."""
    rows, m = run("Estelle3.mp4", 15)
    assert m["hud_start"] == pytest.approx(0.73, abs=0.15)
    # mate2 is already at 91.7% on the first HUD frame, so the fight "starts" there, not at 0.0
    assert m["fight_start"] == pytest.approx(m["hud_start"])
    assert death(m, 1) == pytest.approx(15.3, abs=0.5)
    assert death(m, 2) == pytest.approx(17.9, abs=0.5)
    assert death(m, 0) == pytest.approx(17.9, abs=0.5)


def test_estelle1():
    rows, m = run("Estelle1.mp4", 8)
    assert death(m, 1) == pytest.approx(18.3, abs=0.5)
    assert death(m, 0) == pytest.approx(41.0, abs=0.5)
    assert death(m, 2) == pytest.approx(47.0, abs=0.5)

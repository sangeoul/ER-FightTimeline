"""fights.csv rows."""
import csv
import io

import pytest

from erhp import fights


M = {  # analyse() output shape, Lenox1-like
    "fight_start": 3.9, "deaths": [(9.667, 2), (11.4, 1)], "my_min": 57.0, "my_end": 74.0,
    "my_hp_at_first_mate_death": 62.0, "start_to_first_death": 5.77, "me_below_50_s": 0.0,
    "peel_flag": True,
}


def test_row_matches_spec_order_and_format():
    r = fights.row("Lenox1.mp4", "2026-11-29 00:02", M,
                   {"my_char": "Lenox", "build": "hybrid", "engaged_by": "mate", "result": "lost",
                    "enemies_killed": "1", "notes": "chased 로뽀 after"})
    line = fights.csv_text([r], header=False).strip()
    # the user's example row (they quoted notes; the csv module quotes only when needed)
    assert line == 'Lenox1.mp4,2026-11-29 00:02,3.9,mate2,9.7,62,5.8,57,74,0.0,,11.4,9.7,2,1,Lenox,hybrid,mate,lost,1,chased 로뽀 after'
    header = fights.csv_text([]).strip().split(",")
    assert header == fights.COLUMNS and len(header) == 21


def test_no_deaths_and_blanks():
    m = dict(M, deaths=[], my_hp_at_first_mate_death=None, start_to_first_death=None, peel_flag=False)
    r = fights.row("x.mp4", "", m)
    assert r["first_to_die"] == "none" and r["first_death_s"] == "" and r["ours_dead"] == "0"
    assert r["me_downed_or_dead_s"] == "" and r["mate1_dead_s"] == "" and r["peel_flag"] == "0"
    assert all(r[k] == "" for k in fights.MANUAL)


def test_me_died_first():
    r = fights.row("x.mp4", "", dict(M, deaths=[(5.0, 0), (6.0, 1)], peel_flag=False))
    assert r["first_to_die"] == "me" and r["me_downed_or_dead_s"] == "5.0" and r["ours_dead"] == "2"


def test_manual_validation():
    assert fights.clean_manual({"build": "tank", "notes": "line one\nline  two", "x": "ignored"}) == \
        {"build": "tank", "notes": "line one line two"}
    assert fights.clean_manual({"result": ""}) == {"result": ""}  # clearing is allowed
    with pytest.raises(ValueError):
        fights.clean_manual({"engaged_by": "someone"})


def test_notes_with_commas_are_quoted(tmp_path):
    r = fights.row("a,b.mp4", "", M, {"notes": 'said "go", then left'})
    p = tmp_path / "f.csv"
    fights.write(str(p), [r])
    back = list(csv.DictReader(io.StringIO(p.read_text(encoding="utf-8-sig"))))
    assert back[0]["clip_file"] == "a,b.mp4" and back[0]["notes"] == 'said "go", then left'


def test_append_writes_header_once(tmp_path):
    p = str(tmp_path / "fights.csv")
    fights.append(p, [fights.row("a.mp4", "", M)])
    fights.append(p, [fights.row("b.mp4", "", M)])
    lines = open(p, encoding="utf-8-sig").read().strip().split("\n")
    assert lines[0].startswith("clip_file,") and len(lines) == 3

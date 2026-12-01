"""fights.csv: one row per clip (= one fight), auto fields from the analysis + manual fields.

Columns are fixed and ordered; append new ones only at the end so old logs stay readable.
"""
import csv
import io
import os
import time

AUTO = ["clip_file", "recorded_at", "fight_start_s", "first_to_die", "first_death_s",
        "me_hp_at_first_mate_death", "start_to_first_death_s", "me_min_hp", "me_end_hp",
        "me_time_below_50_s", "me_downed_or_dead_s", "mate1_dead_s", "mate2_dead_s",
        "ours_dead", "peel_flag"]
MANUAL = ["my_char", "build", "engaged_by", "result", "enemies_killed", "notes"]
COLUMNS = AUTO + MANUAL

CHOICES = {
    "build": ["tank", "hybrid", "damage"],
    "engaged_by": ["me", "mate", "enemy", "third-party"],
    "result": ["won", "lost", "traded"],
    "enemies_killed": ["0", "1", "2", "3"],
}
WHO = ["me", "mate1", "mate2"]


def clean_manual(d):
    """Validate the manual fields from the GUI. Unknown keys are ignored; '' clears a field."""
    out = {}
    for k in MANUAL:
        if k not in d or d[k] is None:
            continue
        v = " ".join(str(d[k]).split())  # one line, collapsed whitespace
        if k in CHOICES and v and v not in CHOICES[k]:
            raise ValueError(f"{k} must be one of: {', '.join(CHOICES[k])}")
        out[k] = v[:200] if k == "notes" else v[:40]
    return out


def fmt_time(epoch):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(epoch)) if epoch else ""


def _num(v):
    """62.0 -> '62', 57.5 -> '57.5', None -> ''."""
    if v is None:
        return ""
    v = round(float(v), 1)
    return str(int(v)) if v == int(v) else str(v)


def _sec(v):
    """Seconds always with one decimal: 0 -> '0.0', 9.667 -> '9.7', None -> ''."""
    return "" if v is None else f"{float(v):.1f}"


def row(clip_file, recorded_at, m, manual=None):
    """One fights.csv row (dict) from analyse() metrics + manual fields."""
    deaths = {k: t for t, k in m["deaths"]}
    first = m["deaths"][0] if m["deaths"] else None
    r = {
        "clip_file": clip_file,
        "recorded_at": recorded_at or "",
        "fight_start_s": _sec(m.get("fight_start")),
        "first_to_die": WHO[first[1]] if first else "none",
        "first_death_s": _sec(first[0]) if first else "",
        "me_hp_at_first_mate_death": _num(m.get("my_hp_at_first_mate_death")),
        "start_to_first_death_s": _sec(m.get("start_to_first_death")),
        "me_min_hp": _num(m.get("my_min")),
        "me_end_hp": _num(m.get("my_end")),
        "me_time_below_50_s": _sec(m.get("me_below_50_s")),
        "me_downed_or_dead_s": _sec(deaths.get(0)),
        "mate1_dead_s": _sec(deaths.get(1)),
        "mate2_dead_s": _sec(deaths.get(2)),
        "ours_dead": str(len(m["deaths"])),
        "peel_flag": "1" if m.get("peel_flag") else "0",
    }
    for k in MANUAL:
        r[k] = (manual or {}).get(k, "")
    return r


def csv_text(rows, header=True):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n", extrasaction="ignore")
    if header:
        w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def write(path, rows):
    """Write the whole log (utf-8-sig so Excel shows Korean notes correctly). Atomic."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(csv_text(rows))
    os.replace(tmp, path)
    return path


def append(path, rows):
    """CLI: append rows, writing the header only when the file is new."""
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as fh:
        fh.write(csv_text(rows, header=new))
    return path

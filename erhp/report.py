"""Static outputs: <clip>_hp.csv and a self-contained <clip>_hp.html (inline SVG, no CDN)."""
import csv
import html
import io

COLORS = ["#2a78d6", "#e8883a", "#3aa76d"]


def csv_text(rows, names):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["t_s"] + list(names))
    w.writerows(rows)
    return buf.getvalue()


def write_csv(path, rows, names):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        fh.write(csv_text(rows, names))
    return path


def _face(uri, x, y, size, color):
    """Circular portrait with a coloured ring (SVG)."""
    r = size / 2
    return (f'<image href="{uri}" x="{x}" y="{y}" width="{size}" height="{size}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#fc)"/>'
            f'<circle cx="{x + r}" cy="{y + r}" r="{r}" fill="none" stroke="{color}" stroke-width="2"/>')


def svg_chart(rows, names, deaths, faces=None):
    """faces: optional list of 3 PNG byte strings (character portraits)."""
    uris = [data_uri(f) for f in faces] if faces else None
    w, h, pl, pr, pt, pb = 900, 360, 48, 16, (40 if uris else 16), 36
    t_max = rows[-1][0] or 1
    X = lambda t: pl + (w - pl - pr) * t / t_max
    Y = lambda v: pt + (h - pt - pb) * (1 - v / 100)
    out = [f'<svg viewBox="0 0 {w} {h + 34}" width="100%" xmlns="http://www.w3.org/2000/svg" '
           f'font-family="sans-serif" font-size="12">',
           '<defs><clipPath id="fc" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".5"/></clipPath></defs>']
    for v in (0, 25, 50, 75, 100):
        out.append(f'<line x1="{pl}" x2="{w-pr}" y1="{Y(v)}" y2="{Y(v)}" stroke="#ddd"/>'
                   f'<text x="{pl-6}" y="{Y(v)+4}" text-anchor="end" fill="#666">{v}%</text>')
    step = max(1, round(t_max / 10))
    for s in range(0, int(t_max) + 1, step):
        out.append(f'<text x="{X(s)}" y="{h-12}" text-anchor="middle" fill="#666">{s}s</text>')
    last_end = -1e9
    for i, (tt, k) in enumerate(deaths):
        out.append(f'<line x1="{X(tt)}" x2="{X(tt)}" y1="{pt}" y2="{h-pb}" stroke="{COLORS[k]}" stroke-dasharray="4 3"/>')
        if uris:
            fx = max(X(tt) - 14, last_end + 6)  # don't let close deaths overlap
            last_end = fx + 28 + 54
            out.append(_face(uris[k], fx, 6, 28, COLORS[k]) +
                       f'<text x="{fx+31}" y="{24}" fill="{COLORS[k]}">✕ {tt:.1f}s</text>')
        else:
            out.append(f'<text x="{X(tt)+3}" y="{pt+12+14*i}" fill="{COLORS[k]}">✕ {html.escape(names[k])}</text>')
    for k in (2, 1, 0):  # you drawn last (on top) and thicker than teammates
        pts = " ".join(f"{X(r[0]):.1f},{Y(r[k+1]):.1f}" for r in rows)
        out.append(f'<polyline points="{pts}" fill="none" stroke="{COLORS[k]}" '
                   f'stroke-width="{3.5 if k == 0 else 2}" stroke-linejoin="round"/>')
    lx = pl + 8
    for k in range(3):
        if uris:
            out.append(_face(uris[k], lx, h + 4, 22, COLORS[k]))
            tx = lx + 28
        else:
            out.append(f'<rect x="{lx}" y="{h+8}" width="10" height="10" fill="{COLORS[k]}"/>')
            tx = lx + 14
        out.append(f'<text x="{tx}" y="{h+19}">{html.escape(names[k])}</text>')
        lx = tx + 8 * len(names[k]) + 28
    out.append("</svg>")
    return "\n".join(out)


def data_uri(png):
    import base64
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def report_html(title, rows, m, names, cfg, faces=None):
    fmt = lambda v, suf="": "—" if v is None else f"{v}{suf}"
    death_txt = ", ".join(f"{names[k]} at {tt:.1f}s" for tt, k in m["deaths"]) or "none"
    death_txt += "  (yours = downed or dead; teammates = HP bar at 0)"
    flag = ""
    if m.get("hud_warning"):
        flag = (f"<p class='flag'>⚠ HP bars were found in only {m.get('hud_seen_pct')}% of frames, so these "
                "numbers are not reliable. The recording's resolution or UI scale probably doesn't match "
                "the HUD layout; check it in Calibrate.</p>")
    elif m.get("peel_flag"):
        flag = ("<p class='flag'>⚑ A teammate died first while you were at "
                f"{m['my_hp_at_first_mate_death']}% — review your peel/positioning in the seconds before.</p>")
    first = html.escape(names[m["first_to_die"]]) if m["first_to_die"] is not None else "—"
    fight_start = "—" if m["fight_start"] is None else f"{m['fight_start']:.1f}s"
    return f"""<!doctype html><meta charset="utf-8"><title>HP timeline — {html.escape(title)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:960px;margin:24px auto;padding:0 12px;color:#222;background:#fff}}
table{{border-collapse:collapse}}td{{padding:4px 12px;border-bottom:1px solid #eee}}.flag{{background:#fff4e5;padding:8px 12px;border-left:4px solid #e8883a}}</style>
<h2>HP timeline — {html.escape(title)}</h2>
{svg_chart(rows, names, m["deaths"], faces)}
{flag}
<h3>Tank metrics</h3><table>
<tr><td>Fight start (first HP &lt; {cfg['fight_start_pct']:g}%)</td><td>{fight_start}</td></tr>
<tr><td>Deaths (in order)</td><td>{html.escape(death_txt)}</td></tr>
<tr><td>First to die</td><td>{first}</td></tr>
<tr><td>Your HP when first teammate died</td><td>{fmt(m.get('my_hp_at_first_mate_death'), '%')}</td></tr>
<tr><td>Fight start → first teammate death</td><td>{fmt(m.get('start_to_first_death'), 's')}</td></tr>
<tr><td>Your minimum HP</td><td>{m['my_min']}%</td></tr>
<tr><td>Your HP at end of clip</td><td>{m['my_end']}%</td></tr>
</table>
<p style="color:#888;font-size:12px">{len(rows)} frames at {m['fps']:g} fps. Your bar ±~1.5%; teammate bars are 24px wide, so ±~4%.</p>"""


def write_html(path, title, rows, m, names, cfg, faces=None):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(report_html(title, rows, m, names, cfg, faces))
    return path

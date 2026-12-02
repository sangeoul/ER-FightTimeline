# ER Fight Timeline — handoff for Claude Code

## What this project is
An **offline, no-AI** tool that reads Eternal Return (ER) gameplay clips and measures team HP over time by pixel colour, to give a **tank player** objective feedback. Tank mistakes rarely cause instant deaths; they show up as "my carry died first while I was healthy". This tool turns that into numbers.

- User: ER tank main (Mai, Lenox), Gold, Asia server, patch 13.x. Prefers concise, direct, peer-level communication.
- Hard constraints: runs fully offline, **no AI/API calls at runtime**, Windows is the primary OS, Python 3.8+, minimal dependencies (stdlib only + ffmpeg on PATH or bundled). Keep the CLI working when adding features.

## Current state (v2: package + local web GUI)
Files:
- `er_hp_timeline.py`: thin CLI entry. `python er_hp_timeline.py clip.mp4 [--names "A,B,C"] [--fps 15] [--calibrate] [--config f.json]`; no clips or `--gui` starts the GUI
- `erhp/core.py` measurement + `analyse()` + `session_summary()`; `erhp/config.py` HUD config (JSON, `hud_config.json`, env `ERHP_CONFIG`) replacing hard-coded `BARS`; `erhp/report.py` CSV/HTML; `erhp/cli.py`
- `erhp/server.py`: stdlib ThreadingHTTPServer, upload -> job -> single worker thread; jobs persisted in `data/jobs/<id>/` (env `ERHP_DATA`). Binds 127.0.0.1, rejects foreign Host headers. Designed to be hostable later (uploads not paths, JSON state) but has no auth/per-user data yet.
- `erhp/web/` index.html/app.js/app.css: vanilla JS, no CDN. Chart synced to `<video>` (server supports Range), calibration canvas with draggable boxes + live measure.
- `tests/`: synthetic unit + API tests; `test_clips.py` ground truth (skips without clips/ffmpeg)
- `run_hp_timeline.bat` (drag-and-drop CLI), `run_gui.bat`, `pyproject.toml` (`erhp` console script)

Pipeline: ffmpeg decodes at `--fps` (default 15) and scales to **1280×720** → raw RGB frames over a pipe → numpy reads HP-bar fill per frame → `<clip>_hp.csv` + `<clip>_hp.html` (self-contained inline-SVG chart + metrics table, no CDN).

### HUD geometry (at 1280×720, default UI scale)
| Element | x range | rows (y) | Method |
|---|---|---|---|
| My HP bar (has "1912 / 3348" text on it) | 441–619 | 694, 701 (edge rows only) | `dark`: fill = continuous run of fill pixels (`_my_fill`: bright green/yellow-green, or dim olive with r ≥ 0.55·g) starting in the first 1/7 of the bar, gaps ≤ 2 px allowed; min over rows. Row ignored if covered (<60% fill/dark track) |
| Teammate 1 bar (top portrait, bottom-right) | 1057–1080 | 615–617 | `green`: rightmost column where ≥50% rows are green (g>100, g>r+40, g>b+40); bar = hidden (None) if green + dark track (<50) < 50% of pixels |
| Teammate 2 bar (bottom portrait) | 1057–1080 | 684–685 | `green` |
| Chart portraits (display only, `faces` in config) | me 356–412; mates 1050–1090 | me 644–700; mate1 579–611; mate2 648–680 | cropped at `face_at_s` (0.5s), saved as `face{k}.png` per job, embedded as data URIs in the HTML report. User decided: no teammate-name recognition. |
| My portrait (downed detection) | 360–410 | 655–705 | mean(R)−mean(G); **downed** if it rises > 50 above the median of the first second, held ≥1s |

### Metrics (per clip)
1. Death order, and my HP % when the first teammate died (flag if ≥50% and a teammate died first → "check peel")
2. Fight start = first frame any bar < 95%
3. Fight start → first teammate death (seconds)
4. My min HP and HP at end of clip
Death = bar at 0 held ≥1s (teammates); for me, downed-portrait OR bar at 0.

## Lessons learned (don't repeat these)
- **The HP text overlay corrupts middle rows of my bar.** Anti-aliased white text adds greenish/grey pixels past the true fill. Use only edge rows (694, 701) and the dark-run method. (The green method on middle rows read 52.5% when the truth was 62.0%.)
- **Downed ≠ HP 0.** While downed, my bar freezes around 10–14% and slowly drains. The portrait turns red instead (R−G jumps ~+93).
- **Portrait colour depends on character art** (red-haired Hyunwoo has R−G ≈ 85 at baseline). Always use a jump vs the clip's own baseline, never an absolute threshold.
- Teammates' downed state is **not** detected yet. Their portrait signal is weak and character-dependent.
- Teammate bars are only 24px wide → ~4% resolution.
- Windows console (Korean locale) may choke on non-ASCII in `print`. Keep console output ASCII; write files as UTF-8 (CSV as utf-8-sig for Excel).
- Resolution: any 16:9 source works (tested 480p–4K re-encodes of Lenox1, low bitrate too). Black bars broke everything silently (all bars 0, fake deaths at 0.0s) → now `detect_crop()` (ffmpeg cropdetect, reset=0 union, accepted only if result is 16:9 and trims ≥2%). An 8% HUD zoom/shrink (≈ different UI scale) gives 0% HUD found → `hud_warning` (bars >0 in <50% of frames), excluded from session summary. Aspect ratios (erhp/layout.py), measured on user clips: HUD scale s = min(W/1280, H/720) of the game area; your bar/portrait anchored bottom-centre, teammates/faces bottom-right. We decode the game area at the size where s == 1 (16:10 → 1280x800, 5:4 → 1280x1024, 21:9 → ~1706x720), so config stays in 1280x720 reference coords and boxes only translate. Crop accepts any aspect if bars are centred (symmetric). Verified vs on-screen HP: 2560x1440, 1920x1200 (16:10 window), 1280x1024 (5:4 window). Native 21:9 (2560x1080 re-render) verified too: decoded at 1706x720, HP 85.5 vs on-screen 85.4. (First 2560x1080 render was squeezed into 16:9: a recording error, not supported.) ER has NO separate UI-size setting (user confirmed): UI size always follows resolution, so the layout rule is complete.
- numpy removed from runtime (2026-11-30): `core.Frame` wraps raw RGB bytes; pure-Python reads were as fast (1.83s vs 1.94s on a 638-frame clip) with identical output. numpy is test-only. Release: `build_exe.py` (PyInstaller onedir + bundled ffmpeg.exe in `ffmpeg/`, `--no-ffmpeg` for a lite zip). Python part ≈7 MB zipped; bundled Gyan *full* ffmpeg ≈88 MB of the 95 MB full zip.
- **Official release = portable zip from `build_portable.py` (decided 2026-12-01).** Windows 11 Smart App Control (enforcing on the user's PC) blocks (a) the unsigned PyInstaller .exe outright (no "Run anyway") and (b) any .bat/.cmd/script carrying Mark-of-the-Web when shell-launched ("Dangerous file extension from the web"; a .bat started from a console is NOT checked, so test with Start-Process/double-click, never cmd /c). Fix: the launcher is python.org's PSF-signed python.exe renamed to "ER Fight Timeline.exe" (signature stays valid); `._pth` has `import site`, and `runtime/sitecustomize.py` (from packaging/) calls `erhp/launcher.py` when sys.executable is named that, so double-click = GUI, dropped clips = reports. Embeddable Python pinned 3.15.2 + SHA-256. Verified with every file MOTW-marked + Start-Process: 0 blocks, GUI, analysis, drag-drop. `ERFT_EXTRA_ARGS` env var passes test-only flags (python.exe rejects --options). User priority for the public release: zero extra steps for players. `build_exe.py` kept only for a future code-signed build.
- (Superseded) Publish the LITE zip (decided 2026-11-30). If ffmpeg is missing, the GUI (and CLI, interactively) offers a user-confirmed one-time download: `erhp/ffmpeg_setup.py`, pinned ffmpeg 9.1 essentials from github.com/GyanD/codexffmpeg with SHA-256 from GitHub's release API; Windows curl.exe + tar.exe (.7z 36.7 MB, falls back to .zip 119.5 MB if tar lacks 7z); installs to <app>/ffmpeg/. Real download verified end to end (≈10 s, Lenox1 correct, restart reuses it). To bump ffmpeg: update VERSION + both sha256 values.
- Leading black/fade-in frames (Estelle3 starts with 0.73s black): every bar reads 0 there. Before the fix this gave black portraits, fight start 0.0, a downed baseline of 0 (false "downed" for red-haired chars), and with ≥1s of black, everyone "dead" at 0.0. Now `analyse()` ignores frames before `hud_start()` (first frame with any bar > 0) and portraits come from the first HUD-visible frame at/after `face_at_s`.
- **Overlays on the bars (Lenox2, 2026-12-02).** (1) A buff icon over the first ~5 px of my bar's top row zeroed it (old rule "left end must be green") → false "me dead" at 72.4s. (2) Right after damage, a dark-green "recently lost HP" trail (≈(42,87,18), r < 0.5·g) follows the fill; the old dark-run method counted it (read 30% vs on-screen 20%). But Lenox1's real fill edge is dim olive (≈(74,97,40), r > 0.6·g), so a strict "green" test under-reads (53 vs 57). `_my_fill` separates them by r/g. (3) A "KILL" flash (white/blue glow, ~1.6s) covers a teammate's portrait+bar → bar read 0 → false death. Now `fill()` returns None when a bar is covered (neither fill nor dark track) and `read_hp` holds the last value. A just-dead teammate's track is reddish-dark (69% < 50), flash/pop-up 0–3%. Lenox2 truth: only mate1 died (~108.7s); me 20.1/20.2/32.1/35.3% at 71.5/72.6/75.5/129.5s.
- **Mouse cursor over my bar (Eleven1, 2026-12-02).** The white/grey cursor (~15 px) on the edge rows broke the fill run (99.4% read 3.9% for one frame). `_neutral` pixels (min channel >= 90, spread <= 45) are skipped: neither fill nor run end. If the cursor sits exactly on the fill edge, that frame under-reads by up to the cursor width.
- Validate timestamps against what's on screen. An earlier contact-sheet label bug doubled times.

## Ground truth for tests
Ask the user to put their clips in `test_clips/` (not in the repo; they're the user's recordings). All are 1280×720.

| Clip | Facts (clip seconds) |
|---|---|
| Lenox1.mp4 (15fps, 16.5s) | On-screen my HP: 8.5s = 1908/3348 (57.0%), 8.6s = 1912/3348 (57.1%), 9.5s = 2075/3348 (62.0%), 0s = full. Deaths: mate2 (Katja) 9.7s, mate1 (Irem) 11.4s. Me alive, min ≈57%. Fight start ≈3.9s |
| Estelle2.mp4 (15fps, 18.5s) | Me downed 13.0s (bar stays ~10–13%). mate2 dead 16.6s. mate1 downed ~12–16s (NOT detected by v1 = known gap) |
| Estelle3.mp4 (15fps, 20.5s) | mate1 (Hyunwoo) dead 15.3s, mate2 (Lenore) 17.9s, me 17.9s (bar to 0) |
| Estelle1.mp4 (8fps, 48s) | mate1 dead 18.3s (revives ~45s), me dead 41.0s, mate2 ~47.0s |
| Lenox2.mp4 (15fps, ~140s) | Only mate1 dies (~108.7s). Me alive: 768/3824 @71.5, 773/3824 @72.6 (icon over bar), 1277/3982 @75.5, 1405/3982 @129.5. mate2 alive; KILL flash over her bar 136.5–138.1s |
| Eleven1.mp4 (15fps, 87.8s) | Cursor over my bar at 38.87s (truly 99.4%) and 64.27s (2796/4175 = 67.0%). Only mate1 dies (57.9s, back ~71s). Me alive, min ≈52% |

Tolerances: my HP ±2 pts vs on-screen text; death times ±0.5s.
First task in Claude Code: add `pytest` tests for the above, then refactor freely.

## fights.csv (erhp/fights.py)
One row per finished clip, 21 fixed columns (15 auto + 6 manual: my_char, build, engaged_by, result, enemies_killed, notes); spec and example row came from the user. Manual fields live in job["fight"] (PATCH /api/jobs/<id> {"fight": {...}}, validated against CHOICES). `data/fights.csv` is regenerated on every change (sorted by recorded time; utf-8-sig for Excel/Korean); recorded_at = original file's lastModified sent by the browser at upload. Seconds columns always 1 decimal, HP columns drop ".0" (matches the user's example). Only append new columns at the END. Clips with hud_warning are excluded.

## Requested next: local web GUI
- Runs locally and offline (e.g. FastAPI/Flask, or a single local page served by Python). **No CDN assets**; bundle any JS.
- Drag-and-drop clips, progress bar, interactive chart (hover for HP values, death markers), metrics table, a calibration view showing the frame with bar boxes overlaid and editable coordinates (saved to a config file instead of hard-coded `BARS`).
- Batch mode: a session summary across many clips (e.g. % of fights where a teammate died first while I was ≥50%, average start→first-death).

## Backlog ideas (feasible without AI)
- **Teammate downed / revive detection.** Revive = bar returns from 0; Day 1–2 deaths show a revive countdown on the portrait.
- **Multiple deaths per player** per clip (v1 only records the first).
- **Auto-calibration for other UI scales/aspect ratios** via template matching on HUD anchors (portrait frame, skill bar).
- **My skill casts:** detect when each skill icon (Q/W/E/R) on my skill bar goes onto cooldown (darkens / shows a number) → cast timestamps → "CC conversion" metric (did any bar change within 3s after my CC?).
- **Game clock OCR** (offline Tesseract) to map clip time to game time; day/night.
- **Enemy target panel** (top-left) HP when an enemy is selected.
- Export to a per-game log CSV for long-term tracking.

## Definition of done for each feature
Tests pass on the ground-truth clips, the CLI still works, it runs offline on Windows, and the README is updated.

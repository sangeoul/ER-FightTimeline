ER Fight Timeline — offline, no AI, no tokens
==========================================

What it does
  Reads your team's HP bars from an Eternal Return clip and gives you:
    - an interactive HP chart synced to the video (local web GUI), or
    <clip>_hp.html  chart + tank metrics (open in a browser, works offline)
    <clip>_hp.csv   HP % per frame (You, Teammate 1, Teammate 2)
  plus a session summary across many clips (how often a teammate died first
  while you were at 50%+ HP, average fight start -> first teammate death).

Easiest: the Windows download (no Python needed)
  ERFightTimeline-<version>-win64-lite.zip  (about 7 MB) - recommended
  Unzip anywhere, double-click ERFightTimeline.exe (opens the GUI in your browser),
  or drag clips onto it for the HTML/CSV reports.
  The tool needs ffmpeg (a free program that reads video files). If it isn't on
  your PC, the page shows a "Download ffmpeg" button: a one-time ~37 MB download
  of ffmpeg 9.1 from its official release page (github.com/GyanD/codexffmpeg),
  checked against a built-in SHA-256 fingerprint and stored in an ffmpeg folder
  next to the .exe. Nothing downloads unless you click. After that it works
  fully offline. Or install it yourself:  winget install Gyan.FFmpeg Results are stored in a data
  folder next to the .exe. Windows SmartScreen may warn the first time because
  the .exe isn't code-signed: "More info" -> "Run anyway".

From source (Windows)
  1. Install Python 3.8+ from python.org (tick "Add Python to PATH"),
     or:  winget install Python.Python.3.12
  2. Install ffmpeg:        winget install Gyan.FFmpeg
  Then open a NEW Command Prompt so the PATH changes apply.
  No Python packages are needed to run it.

Web GUI (recommended)
  Double-click run_gui.bat   (or: python er_hp_timeline.py --gui)
  Your browser opens at http://127.0.0.1:8765/ . Everything runs on your PC;
  nothing is sent anywhere. Close the console window to stop it.

  Clips tab
    - Drop clips (or click the box). Set FPS and names first if you like
      (names = You, top teammate, bottom teammate).
    - Click a finished clip: hover the chart for HP values, click it to jump the
      video there. Shaded area = fight start -> first teammate death.
    - Character portraits are cut from the HUD (at 0.5s into the clip) and shown on
      the player cards, legend, tooltip and death markers - no name recognition
      needed. Type names on the cards if you want them.
    - "check peel" badge = a teammate died first while you were at 50%+.
    - Tick/untick clips to choose what goes into the session summary.
    - CSV / HTML report download the same files the command line makes.
  Calibrate tab
    - Shows a frame with the HUD boxes drawn on it. Drag a box or type
      coordinates; "Measure this frame" shows what each bar reads with your
      unsaved boxes. "Save config" writes hud_config.json.
    - Re-analyse clips afterwards to apply new settings.
  Fight log (fights.csv)
    One row per clip. The tool fills the auto columns (fight start, first to
    die, your HP when the first teammate died, time below 50%, deaths, peel
    flag...). On each clip's page, the "Fight log" box has your manual fields:
    character, build (tank/hybrid/damage), engaged by (me/mate/enemy/
    third-party), result (won/lost/traded), enemies killed (0-3), notes.
    Changes save immediately. The full log is kept at data\fights.csv next to
    the program (oldest recording first); download it with the "fights.csv"
    button under the clip list, or one clip's row with "Fight CSV".
    recorded_at = the video file's date. Clips flagged "HUD not found" are left
    out. Deleting a clip removes its row; "Remove video" keeps it.
    Close fights.csv in Excel before changing fields, or it can't be updated.
    Command line: writes <clip>_fight.csv and appends to fights.csv in the
    clip's folder (manual columns blank).

  Theme: the button top-right cycles Auto (follows Windows) / Dark / Light.

  What is stored (data\jobs\<id>\ next to the program, never sent anywhere):
    clip.mp4   a full copy of the uploaded video (the browser can't hand over the
               original's location, so it must be copied). Needed for playback,
               Calibrate and Re-analyse. This is what takes space.
    job.json   HP per frame, metrics, names, settings used (tens of KB)
    face0-2.png  the three portraits (a few KB)
  Your original recordings are never touched.
  To clean up:
    x on a clip / Delete   removes that clip and its results
    Remove video           deletes only clip.mp4, keeps chart + metrics
    Free space             same, for every finished clip
    Delete all             removes everything
  (Or close the GUI and delete the data folder.)

  Options: --port 8765, --no-browser, --host 0.0.0.0 (LAN access, no login —
  only on a network you trust).

Command line
  Drag one or more clips onto run_hp_timeline.bat, or:
    python er_hp_timeline.py clip.mp4
    python er_hp_timeline.py clip.mp4 --names "Lenox,Irem,Katja"
    python er_hp_timeline.py clip1.mp4 clip2.mp4 --fps 10     (prints a session summary)
  Teammate 1 = top portrait (bottom-right), Teammate 2 = bottom portrait.

If numbers look wrong
  Use the GUI's Calibrate tab, or:
    python er_hp_timeline.py clip.mp4 --calibrate
  Saves clip_calib.png with red boxes on the HP bars and a yellow box on your
  portrait. Coordinates are in hud_config.json (created when you save in the GUI;
  delete it to go back to defaults). --config path.json uses another file.

Recording tips
  Any resolution (720p to 4K) and these game aspect ratios are supported:
  16:9, 16:10, 21:9, 5:4 (tested). Black bars or a black canvas around the game
  window are removed automatically, and the HUD layout is adjusted for the
  game's aspect ratio (ER's UI size always follows the resolution).
  10–15 fps is plenty.
  Not supported: stretched/squeezed recordings (e.g. a 21:9 game squeezed
  into a 16:9 picture). Those clips get a
  "HUD not found" warning and are left out of the session summary instead of
  producing wrong numbers.

Known limits
  - Your downed state is detected (portrait turns red). Teammates' downed state is not;
    their death is detected when their HP bar hits 0.
  - Only the first death per player per clip is recorded.
  - Teammate bars are tiny (24 px at 720p), so their HP moves in ~4% steps.
  - Enemy HP is not tracked.

Developers
  pip install -e .[test]   then   pytest      (numpy is used by the tests only)
  Build the Windows release:  pip install pyinstaller  then
    python build_exe.py --no-ffmpeg     (lite zip, the one to publish)
    python build_exe.py                 (also bundles the ffmpeg.exe on PATH)
  The pinned ffmpeg download (version, URLs, SHA-256) is in erhp\ffmpeg_setup.py.
  Output: dist\ERFightTimeline-<version>-win64[-lite].zip
  Ground-truth tests use clips in test_clips\ (Lenox1.mp4, Estelle1-3.mp4) and
  are skipped if those files or ffmpeg are missing.
  Layout: erhp\core.py (measurement + metrics), erhp\config.py (HUD config),
  erhp\report.py (CSV/HTML), erhp\server.py (GUI API, stdlib only),
  erhp\web\ (front end, no CDN), erhp\cli.py.

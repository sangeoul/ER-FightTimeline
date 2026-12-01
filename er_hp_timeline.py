#!/usr/bin/env python3
"""
ER Fight Timeline - offline, no AI.
Reads your team's HP bars from an Eternal Return clip by pixel colour and writes:
  <clip>_hp.csv    HP % per frame for you + 2 teammates
  <clip>_hp.html   chart + tank metrics (open in any browser, works offline)

Needs: Python 3.8+ and ffmpeg on PATH (no Python packages).

Usage:
  python er_hp_timeline.py                         # no clips -> local web GUI
  python er_hp_timeline.py --gui
  python er_hp_timeline.py clip.mp4 [more clips...]
  python er_hp_timeline.py clip.mp4 --names "Lenox,Irem,Katja" --fps 15
  python er_hp_timeline.py clip.mp4 --calibrate    # saves clip_calib.png with the bar boxes drawn

HUD coordinates live in hud_config.json (edit them in the GUI's Calibrate tab).
"""
import sys

from erhp.cli import main

if __name__ == "__main__":
    sys.exit(main())

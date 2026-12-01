# Runs at start-up of the bundled Python in the Windows release (see erhp/launcher.py).
# If this Python was started as "ER Fight Timeline.exe", start the tool instead of the
# interactive prompt. Started any other way, it does nothing.
import os
import sys

if os.path.splitext(os.path.basename(sys.executable or ""))[0].lower() == "er fight timeline":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from erhp import launcher
    launcher.run()

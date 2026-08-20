#!/usr/bin/env python3
"""
srt_viewer.py  –  DJI Air 3S SRT Flight Log Viewer
Entry point.

Build commands
source .venv/bin/activate
.venv/bin/pyinstaller --clean --noconfirm "DJI SRT Viewer.spec"
cp -r "dist/DJI SRT Viewer.app" /Applications/
"""

import os
import sys
import importlib

# Ensure Homebrew binaries (ffmpeg, etc.) are on PATH when launched
# from Spotlight or Finder, which inherit a minimal environment.
for _p in ('/opt/homebrew/bin', '/usr/local/bin'):
    if _p not in os.environ.get('PATH', '') and os.path.isdir(_p):
        os.environ['PATH'] = _p + ':' + os.environ.get('PATH', '')

import tkinter as tk
try:
    _tkdnd_mod = importlib.import_module('tkinterdnd2')
    TkinterDnD = getattr(_tkdnd_mod, 'TkinterDnD', None)
except Exception:
    TkinterDnD = None

from config import Config
from controller import Controller
from gui import GUI


def _initial_srt_paths(argv):
    paths = []
    for arg in argv[1:]:
        if not arg:
            continue
        if os.path.isfile(arg) and arg.lower().endswith('.srt'):
            paths.append(arg)
    return paths


def main():
    config     = Config()
    controller = Controller(config)
    initial_paths = _initial_srt_paths(sys.argv)

    if TkinterDnD is not None:
        try:
            root = TkinterDnD.Tk()
        except Exception:
            root = tk.Tk()
    else:
        root = tk.Tk()
    gui = GUI(root, config, controller)

    if initial_paths:
        root.after(0, lambda: gui.open_external_files(*initial_paths))

    root.mainloop()


if __name__ == '__main__':
    main()

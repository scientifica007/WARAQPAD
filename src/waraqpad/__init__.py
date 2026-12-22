"""Native, offline sticky notes for GNU/Linux."""
import sys
import time

STARTED_AT = time.monotonic()

APP_ID = "io.github.scientifica007.WaraqPad"
VERSION = "1.0.0"


def main():
    import argparse
    from .paths import Paths, erase

    parser = argparse.ArgumentParser(prog="waraqpad")
    parser.add_argument("--version", action="version", version=f"WARAQPAD {VERSION}")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--new", action="store_true", help="create a note")
    modes.add_argument("--manager", action="store_true", help="show the notes manager")
    modes.add_argument("--background", action="store_true", help="restore visible notes and reminders")
    modes.add_argument("--erase-data", action="store_true", help="remove local data with confirmation")
    args = parser.parse_args()
    paths = Paths()
    if args.erase_data:
        return erase(paths)

    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Adw", "1")
    from .app import WaraqPad
    return WaraqPad(paths).run(sys.argv)

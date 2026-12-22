"""Launch the actual DEB from a private tree on the disposable Wayland session."""
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import time

root = Path(os.environ["WARAQ_TEST_PROFILE"])
assert root == Path.home() and root != Path("/") and os.environ["WAYLAND_DISPLAY"] == "wayland-waraq-test"
assert all(root in Path(os.environ[k]).parents for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"))
prefix = root / "staged"
version = Path("packaging/changelog").read_text().split()[1].strip("()")
deb = Path("dist") / f"waraqpad_{version}_all.deb"
assert subprocess.check_output(["dpkg-deb", "-f", deb, "Version"], text=True).strip() == version
subprocess.run(["dpkg-deb", "-x", deb, prefix], check=True)
os.environ["XDG_DATA_DIRS"] = str(prefix / "usr/share") + ":/usr/share"
os.environ["PATH"] = str(prefix / "usr/bin") + ":" + os.environ["PATH"]
sys.path.insert(0, str(prefix / "usr/share/waraqpad"))
from waraqpad import APP_ID, VERSION
from waraqpad.paths import Paths
from waraqpad.store import Store

assert VERSION == version.replace("~", "-")
paths = Paths()
paths.save({"language": "ar"})
db = Store(paths.db)
db.create(title="Synthetic", body="WARAQ_TEST_NEVER_NOTIFY", reminder=int(time.time()) - 120)
db.create(title="Hidden", state="hidden")
db.close()
program = prefix / "usr/bin/waraqpad"
monitor = subprocess.Popen(["dbus-monitor", "--session",
                           "type='method_call',interface='org.gtk.Notifications'",
                           "type='method_call',interface='org.freedesktop.Notifications'"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
time.sleep(.15)
trace = root / "sockets.log"
app = subprocess.Popen(["strace", "-f", "-qq", "-o", trace, "-e", "trace=socket,connect",
                        program, "--background"])
bus = ["gdbus", "call", "--session", "--dest", APP_ID, "--object-path",
       "/" + APP_ID.replace(".", "/")]


def action(name, params="[]"):
    subprocess.run(bus + ["--method", "org.gtk.Actions.Activate", name, params, "{}"],
                   check=True, timeout=3, stdout=subprocess.PIPE)


def inspect_db():
    db = sqlite3.connect(paths.db.as_uri() + "?mode=ro", uri=True)
    try:
        return list(db.execute("SELECT state, reminder FROM notes ORDER BY id"))
    finally:
        db.close()


try:
    time.sleep(2)
    assert app.poll() is None
    for mode in ("--manager", "--new"):
        subprocess.run([program, mode], check=True, timeout=5)
    assert [n[0] for n in inspect_db()] == ["visible", "hidden", "visible"]
    action("snooze", "[<int64 1>]")
    time.sleep(.4)
    assert inspect_db()[0][1] > time.time() + 580
    action("quit")
    assert app.wait(timeout=5) == 0
finally:
    if app.poll() is None:
        app.terminate()
    monitor.terminate()
    calls = monitor.communicate(timeout=3)[0]
assert b"AddNotification" in calls or b"member=Notify" in calls, "no GNOME notification request"
assert b"WARAQ_TEST_NEVER_NOTIFY" not in calls and b"Synthetic" not in calls
sockets = trace.read_text()
assert "AF_UNIX" in sockets
inet = [line for line in sockets.splitlines() if re.search(r'AF_INET6?\b', line)]
print("inet socket/connect calls", len(inet), "unix", sockets.count("AF_UNIX"))
assert not inet, "Internet-family socket used"
print("PASS packaged launch, missed alert, content-free D-Bus notification request,"
      " snooze, single instance, no IP sockets")
# A normal restart under the same XDG root must remain running with visible notes.
process = subprocess.Popen([program])
time.sleep(1)
assert process.poll() is None
assert len(inspect_db()) == 3
process.send_signal(signal.SIGTERM)
assert process.wait(timeout=5) == 0
print("PASS restart and signal shutdown")

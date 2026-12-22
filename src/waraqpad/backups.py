"""Optional verified snapshots. Retention applies to automatic copies alone."""
from datetime import datetime
import re

INTERVALS = ("off", "daily", "weekly")
AUTOMATIC = re.compile(r"waraqpad-auto-(\d{8}-\d{6}-\d{6})\.sqlite3")
STAMP = "%Y%m%d-%H%M%S-%f"


def automatic(store, folder, settings, now=None):
    interval = settings.get("backup", "off")
    if interval not in ("daily", "weekly"):
        return False
    keep = settings.get("retention", 7)
    if type(keep) is not int or not 1 <= keep <= 30 or folder.is_symlink():
        raise ValueError("Invalid automatic backup settings")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    copies = []
    for path in folder.iterdir():
        match = AUTOMATIC.fullmatch(path.name)
        if match and not path.is_symlink() and path.is_file():
            try:
                date = datetime.strptime(match[1], STAMP)
            except ValueError:
                continue
            copies.append((date, path))
    copies.sort(reverse=True)
    now = now or datetime.now()
    days = 1 if interval == "daily" else 7
    # A clock correction must not suppress backups until a future-dated
    # snapshot becomes current. A second copy on the same day is unnecessary.
    if any(0 <= (now.date() - stamp.date()).days < days for stamp, _ in copies):
        return False
    # Store.backup validates and syncs every snapshot before publishing.
    store.backup(folder / f"waraqpad-auto-{now.strftime(STAMP)}.sqlite3")
    for _, path in copies[keep - 1:]:
        path.unlink(missing_ok=True)
    return True

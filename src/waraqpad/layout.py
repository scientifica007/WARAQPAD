"""Pure note layout decisions. Ratios always refer to the text pane."""
from .i18n import _


def layouts():
    return {
        "smart": _("Smart layout"),
        "classic": _("Classic"),
        "split": _("Adjustable split"),
        "tasks": _("Tasks only"),
        "text": _("Text only"),
        "right": _("Tasks on the right"),
        "left": _("Tasks on the left"),
    }


def task_orders():
    return {
        "manual": _("Manual order"),
        "status": _("Pending first"),
        "priority": _("Priority"),
        "due": _("Due date"),
    }


def ordered(tasks, sort, hide_done):
    """A stable projection that shares each original task, including duplicates."""
    visible = [t for t in tasks if not (hide_done and t["done"])]
    key = {
        "manual": None,
        "status": lambda t: t["done"],
        "priority": lambda t: -t["priority"],
        "due": lambda t: t["due"] or "9999-99-99",
    }[sort]
    if key:
        visible.sort(key=key)
    return visible


def plan(mode, ratio, width, chars, lines, count, rtl=False):
    """Return effective mode and text share. Never overwrite a saved narrow layout."""
    if mode == "tasks":
        return "tasks", 0
    if not count or mode == "text":
        return "text", 100
    if mode == "smart":
        if not chars:
            return "split", 12
        side = width >= 640
        if count >= 5 and chars < 160 and lines <= 3:
            share = 33 if side else 24
        elif count <= 2 and (chars > 240 or lines > 5):
            share = 66 if side else 72
        else:
            share = 45 if count >= 4 else 58
        return (("left" if rtl else "right") if side else "split"), share
    if mode in ("right", "left") and width < 470:
        return "split", ratio
    return mode, ratio

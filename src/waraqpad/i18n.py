"""Use compiled gettext catalogs. A checkout can also load source catalogs."""
import gettext
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
_catalog = gettext.NullTranslations()


def configure(preference):
    global _catalog
    code = preference
    if code == "system":
        locale = next((os.environ[k] for k in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")
                       if os.environ.get(k)), "en")
        code = locale[:2].lower()
    if code not in ("ar", "fr"):
        code = "en"
    _catalog = gettext.translation("waraqpad", ROOT.parent / "locale", [code], fallback=True)
    source = ROOT.parent / "translations" / (code + ".po")
    if ROOT.name == "src" and source.is_file():
        from io import BytesIO
        from babel.messages import mofile, pofile
        with source.open("rb") as stream:
            compiled = BytesIO()
            mofile.write_mo(compiled, pofile.read_po(stream))
            compiled.seek(0)
            _catalog = gettext.GNUTranslations(compiled)
    return code


def _(message):
    return _catalog.gettext(message)

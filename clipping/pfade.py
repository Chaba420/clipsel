"""Wo das Programm Einstellungen und Zwischendaten ablegt."""
from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path

ORDNERNAME = "clipsel"
FRUEHER = "clippingtool"  # so hieß das Programm, bevor es einen Namen hatte
_log = logging.getLogger(__name__)
_WINDOWS = sys.platform == "win32"
# Was in Dateinamen kein Unicode ist, wie `os.fsencode`: unter Linux einzelne Bytes, unter Windows halbe Emoji, die beim Kürzen übrig blieben
HALBE_ZEICHEN = "surrogatepass" if _WINDOWS else "surrogateescape"
_FEST = ("APPDATA", "AppData/Roaming") if _WINDOWS else ("XDG_CONFIG_HOME", ".config")  # wandert mit dem Konto
_LOKAL = ("LOCALAPPDATA", "AppData/Local") if _WINDOWS else ("XDG_CACHE_HOME", ".cache")  # bleibt auf diesem Computer


def _basis(variable: str, ersatz: str) -> Path:
    eigen = os.environ.get("CLIPSEL_ORDNER")  # für Tests: alles in einen Ordner
    if eigen:
        return Path(eigen) / Path(ersatz).name
    return Path(os.environ.get(variable) or Path.home() / ersatz) / ORDNERNAME


def einstellungsdatei() -> Path:
    return _basis(*_FEST) / "einstellungen.json"


def sterne() -> Path:
    return _basis(*_FEST) / "sterne.json"  # nicht zu den Zwischendaten: Die löscht mancher, und Sterne kommen nicht von selbst wieder


def puffer() -> Path:
    return _basis(*_LOKAL) / "puffer"


def vorschau() -> Path:
    return _basis(*_LOKAL) / "vorschau"


def klein() -> Path:
    return _basis(*_LOKAL) / "klein"  # nicht im Clip-Ordner: Dort hielte man die kleinen Fassungen für Doppel


def webdaten() -> Path:
    return _basis(*_LOKAL) / "web"


def fensterlage() -> Path:
    return _basis(*_LOKAL) / "fenster.json"  # nicht bei den Einstellungen: Auf einem anderen Computer stehen andere Bildschirme


def protokoll() -> Path:
    return _basis(*_LOKAL) / "programm.log"


def videos() -> Path:
    """Der Videos-Ordner des Nutzers; unter Windows kann er verschoben sein, etwa nach OneDrive oder D:."""
    if _WINDOWS:
        from .windows.dialoge import videoordner

        return videoordner() or Path.home() / "Videos"
    return Path.home() / "Videos"


def schuetze() -> None:
    """Nur für das eigene Konto: Vorschaubilder und kleine Fassungen zeigen den Bildschirm. Unter Windows sind die Ordner des Kontos das schon."""
    if _WINDOWS:
        return
    for ordner in {_basis(*_FEST), _basis(*_LOKAL)}:
        try:
            ordner.mkdir(mode=0o700, parents=True, exist_ok=True)
            ordner.chmod(0o700)  # es gibt ihn vielleicht schon länger
        except OSError:
            _log.warning("%s ließ sich nicht für andere Konten sperren", ordner)  # manche Dateisysteme kennen keine Rechte


def lege_clipordner(ordner: Path) -> None:
    """Legt den Ordner für Clips an, nur für das eigene Konto. Einen vorhandenen lässt es, wie er ist: Über seine Rechte hat der Nutzer entschieden."""
    if _WINDOWS:
        ordner.mkdir(parents=True, exist_ok=True)  # die Rechte erbt er dort vom Konto
    else:
        ordner.mkdir(mode=0o700, parents=True, exist_ok=True)


def uebernimm_fruehere() -> None:
    """Holt einmal die Einstellungen aus der Zeit vor der Umbenennung; die alte Datei bleibt liegen."""
    neu = einstellungsdatei()
    alt = neu.parent.with_name(FRUEHER) / neu.name
    if os.environ.get("CLIPSEL_ORDNER") or neu.exists() or not alt.is_file():
        return
    try:
        neu.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(alt, neu)
    except OSError:
        pass  # dann gelten die Vorgaben

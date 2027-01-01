"""Clips umbenennen: prüft den neuen Namen und überschreibt nie eine andere Datei. Dazu der Satz nach dem Löschen."""
from __future__ import annotations

import errno
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Callable, Sequence, TypeVar

from .sprache import Satz, t

_log = logging.getLogger(__name__)
_T = TypeVar("_T")
_WINDOWS = sys.platform == "win32"
VERBOTEN = re.compile(r'[\\/:*?"<>|]')
UNSICHTBAR = re.compile("[\0-\x1f\x7f\ud800-\udfff]")  # Steuerzeichen und halbe Zeichen
_GERAETE = re.compile(r"(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[0-9¹²³]) *(\..*)?", re.IGNORECASE)
_LAENGSTER = 255  # Dateiname mit Endung: Bytes unter Linux (manchmal weniger, `_laengster`), UTF-16-Einheiten unter Windows
_LAENGSTER_PFAD = 259  # darüber kommen viele Windows-Programme nicht mehr an die Datei
_BELEGT = (32, 33)  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
GEDULD = 3.0  # Sekunden; die Seite gibt ein Video erst kurz nach dem Schließen frei, auch Virenscanner halten Dateien fest

OFFEN = Satz("Der Clip ist gerade in einem Programm geöffnet. Schließe ihn dort und versuche es noch einmal.")
WEG = Satz("Der Clip ist nicht mehr da.")
ZU_LANG = Satz("Der Name ist zu lang.")


class Hindernis(Exception):
    """Trägt den Satz für den Nutzer, schon übersetzt; der Clip ist dann unverändert."""


class Abgelehnt(Hindernis):
    """Der Nutzer hat eine Rückfrage des Systems verneint."""


def bilanz(weg: Sequence[str], endgueltig: int, geblieben: Sequence[tuple[str, str]]) -> str:
    """Ein Satz nach dem Löschen: Namen der gelöschten Clips, wie viele davon endgültig, und (Name, Grund) der übrigen."""
    n, alle = len(weg), len(weg) + len(geblieben)
    if alle == 1:
        if not weg:
            return geblieben[0][1]
        return t("„{name}“ ist endgültig gelöscht", name=weg[0]) if endgueltig else t("„{name}“ liegt im Papierkorb", name=weg[0])
    if not geblieben:
        if not endgueltig:
            return t("{n} Clips liegen im Papierkorb", n=n)
        if endgueltig == n:
            return t("{n} Clips sind endgültig gelöscht", n=n)
        return t("{n} Clips sind gelöscht, {endgueltig} davon endgültig", n=n, endgueltig=endgueltig)
    name, grund = geblieben[0]
    if not weg:
        return t("Kein Clip wurde gelöscht. „{name}“: {grund}", name=name, grund=grund)
    if not endgueltig:
        satz = t("1 von {alle} Clips liegt im Papierkorb.", alle=alle) if n == 1 else t("{n} von {alle} Clips liegen im Papierkorb.", n=n, alle=alle)
    elif endgueltig == n:
        satz = t("1 von {alle} Clips ist endgültig gelöscht.", alle=alle) if n == 1 else t("{n} von {alle} Clips sind endgültig gelöscht.", n=n, alle=alle)
    else:
        satz = t("{n} von {alle} Clips sind gelöscht, {endgueltig} davon endgültig.", n=n, alle=alle, endgueltig=endgueltig)
    if len(geblieben) == 1:
        return satz + " " + t("„{name}“ ist noch da: {grund}", name=name, grund=grund)
    return satz + " " + t("{n} sind noch da, etwa „{name}“: {grund}", n=len(geblieben), name=name, grund=grund)


def pruefe_name(name: str) -> None:
    """Dieselben Regeln auf jedem System: Clips wandern oft auf einen Windows-Rechner oder einen USB-Stick."""
    if not name.strip():
        raise Hindernis(t("Der Name darf nicht leer sein."))
    if VERBOTEN.search(name):
        raise Hindernis(t('Diese Zeichen gehen in Dateinamen nicht: \\ / : * ? " < > |'))
    if UNSICHTBAR.search(name):
        raise Hindernis(t("Der Name enthält unsichtbare Zeichen, die in Dateinamen nicht gehen."))
    if name.startswith(".") or name.endswith("."):
        raise Hindernis(t("Der Name darf nicht mit einem Punkt beginnen oder enden."))
    if name != name.strip():
        raise Hindernis(t("Der Name darf nicht mit einem Leerzeichen beginnen oder enden."))
    if _GERAETE.fullmatch(name):
        raise Hindernis(t("„{name}“ ist unter Windows für Geräte reserviert. Bitte einen anderen Namen wählen.", name=name))


def _laengster(ordner: Path) -> int:
    """So lang darf ein Dateiname dort sein. Ein verschlüsselter Heimordner (eCryptfs) erlaubt nur 143 Bytes."""
    if _WINDOWS:
        return _LAENGSTER
    for ort in (ordner, *ordner.parents):
        try:
            laengster = os.pathconf(ort, "PC_NAME_MAX")
        except FileNotFoundError:
            continue  # den Ordner gibt es noch nicht
        except (OSError, ValueError):
            break
        return min(laengster, _LAENGSTER) if laengster > 0 else _LAENGSTER
    return _LAENGSTER


def _zu_lang(ziel: Path, laengster: int = 0) -> bool:
    """`laengster`: das Ergebnis von `_laengster`, wenn es schon bekannt ist."""
    laengster = laengster or _laengster(ziel.parent)
    if _WINDOWS:
        laenge = [len(t.encode("utf-16-le", "surrogatepass")) // 2 for t in (ziel.name, str(ziel))]
        return laenge[0] > laengster or laenge[1] > _LAENGSTER_PFAD
    return len(os.fsencode(ziel.name)) > laengster


def kuerze(ordner: Path, stamm: str, anhang: str = "") -> str:
    """Kürzt den Namen so weit, dass Anhang, Zähler, Endung und die Zwischendatei dahinter noch passen."""
    laengster = _laengster(ordner)
    while len(stamm) > 1 and _zu_lang(ordner / f".{stamm}{anhang} (999).webm.teil", laengster):
        stamm = stamm[:-1]
    return stamm.rstrip(" .") + anhang


def geduldig(f: Callable[[], _T]) -> _T:
    """Versucht es unter Windows eine Weile, solange ein anderes Programm die Datei festhält."""
    ende = time.monotonic() + GEDULD
    while True:
        try:
            return f()
        except OSError as fehler:
            if getattr(fehler, "winerror", None) not in _BELEGT:
                raise
            if time.monotonic() >= ende:
                raise Hindernis(t(OFFEN)) from None
        time.sleep(0.1)


def _verschiebe(alt: Path, neu: Path) -> None:
    """Gibt der Datei den neuen Namen; FileExistsError, wenn er vergeben ist, auch wenn das eben erst geschah."""
    if _WINDOWS:
        os.rename(alt, neu)  # überschreibt dort nie, eine andere Groß- und Kleinschreibung geht
        return
    if alt.name.casefold() == neu.name.casefold() and neu.name not in os.listdir(neu.parent) and os.path.lexists(neu):
        os.rename(alt, neu)  # USB-Stick ohne Groß- und Kleinschreibung: der neue Name ist dieselbe Datei
        return
    try:
        os.link(alt, neu, follow_symlinks=False)  # scheitert, wenn es die Datei schon gibt; rename würde sie ersetzen
    except FileExistsError:
        raise
    except OSError:  # Dateisystem ohne harte Links
        os.close(os.open(neu, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))  # Namen sichern
        try:
            os.replace(alt, neu)
        except OSError:
            neu.unlink(missing_ok=True)
            raise
        return
    try:
        alt.unlink()
    except OSError:
        neu.unlink(missing_ok=True)
        raise


def _satz(fehler: OSError) -> str:
    if isinstance(fehler, FileNotFoundError):
        return t(WEG)
    if fehler.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return t("Der Clip darf hier nicht umbenannt werden.")
    if fehler.errno == errno.ENAMETOOLONG:
        return t(ZU_LANG)
    return t("Das Umbenennen ist nicht gelungen.")


def benenne_um(pfad: Path, name: str) -> Path:
    """Neuer Name ohne Endung, die bleibt; gibt den neuen Pfad zurück oder wirft Hindernis. Kann kurz warten."""
    if pfad.suffix and name.lower().endswith(pfad.suffix.lower()) and name != pfad.stem:
        name = name[:-len(pfad.suffix)]  # mitgetippt
    pruefe_name(name)
    neu = pfad.with_name(name + pfad.suffix)
    if neu.name == pfad.name:
        return pfad
    if _zu_lang(neu):
        raise Hindernis(t(ZU_LANG))
    try:
        geduldig(lambda: _verschiebe(pfad, neu))
    except FileExistsError:
        raise Hindernis(t("Es gibt schon einen Clip „{name}“.", name=neu.name)) from None
    except OSError as fehler:
        _log.exception("Umbenennen gescheitert")
        raise Hindernis(_satz(fehler)) from None
    return neu

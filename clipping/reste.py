"""Räumt Zwischendateien weg, die nach einem Absturz oder Stromausfall liegen geblieben sind. Fertige Clips fasst es nie an."""
from __future__ import annotations

import logging
import os
import re
import shutil
import stat
import uuid
from pathlib import Path

ALT = 3600.0  # Sekunden ohne Änderung; jüngere Dateien könnten noch in Arbeit sein
EIGENE = re.compile(r"\.[0-9a-f]{32}\.teil")  # so heißen Zwischendateien und Arbeitsordner beim Umwandeln
_VOM_MOTOR = re.compile(r"\..*\d{4}-\d\d-\d\d.*\.teil")  # sein Name ist der des Clips, und darin steht immer das Datum
# Namen, mit denen dieses Programm gerade arbeitet. Auch lange unverändert sind sie kein Rest: Der erste Durchgang für eine Höchstgröße
# schreibt woandershin, und nach dem Ruhezustand sieht jede Datei alt aus
in_arbeit: set[str] = set()
_log = logging.getLogger(__name__)


def raeume(ordner: Path, versteckt: bool = True) -> int:
    """Löscht in `ordner` alte Zwischendateien von Clipsel und gibt ihre Zahl zurück. Wirft nie.

    `versteckt`: nur Namen, wie Clipsel sie vergibt, denn neben Clips und Videos können auch fremde Dateien liegen."""
    weg = 0
    try:
        mit_namen = [e for e in os.scandir(ordner) if e.name.endswith(".teil")
                     and (not versteckt or EIGENE.fullmatch(e.name) or _VOM_MOTOR.fullmatch(e.name)) and e.name not in in_arbeit]
        jetzt = _uhr(ordner) if mit_namen else 0.0
    except OSError:
        return 0
    for eintrag in mit_namen:
        try:
            s = os.lstat(eintrag.path)
            if jetzt - _juengste(Path(eintrag.path), s) >= ALT:
                weg += _loesche(Path(eintrag.path), s)
        except OSError as fehler:
            _log.info("Zwischendatei bleibt liegen: %s", fehler)
    if weg:
        _log.info("%s alte Zwischendateien entfernt", weg)
    return weg


def _uhr(ordner: Path) -> float:
    """Die Zeit, die das Laufwerk jetzt einer Datei gibt. Bei einem Netzlaufwerk ist das die Uhr des anderen Rechners, und nach der
    eigenen könnte eine eben geschriebene Datei Stunden alt aussehen."""
    probe = ordner / f".{uuid.uuid4().hex}.teil"
    try:
        probe.touch(exist_ok=False)
        return os.lstat(probe).st_mtime
    finally:
        probe.unlink(missing_ok=True)


def _juengste(pfad: Path, s: os.stat_result) -> float:
    """In einem Arbeitsordner zählt die zuletzt geänderte Datei, denn er selbst ändert sich beim Schreiben darin nicht."""
    zeiten = [s.st_mtime]
    if stat.S_ISDIR(s.st_mode):
        zeiten += [os.lstat(e.path).st_mtime for e in os.scandir(pfad)]  # nicht `e.stat`: Windows nennt dort für offene Dateien alte Zeiten
    return max(zeiten)


def _loesche(pfad: Path, s: os.stat_result) -> int:
    if stat.S_ISREG(s.st_mode):
        pfad.unlink()
    elif stat.S_ISDIR(s.st_mode) and EIGENE.fullmatch(pfad.name):
        shutil.rmtree(pfad)
    else:
        return 0
    return 1

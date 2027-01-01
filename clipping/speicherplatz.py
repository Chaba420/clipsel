"""Freier Platz bei den Clips und beim Puffer, mit einer Warnung, bevor er ausgeht, und ob das Laufwerk der Clips überhaupt da ist."""
from __future__ import annotations

import errno
import logging
import os
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, NamedTuple, Optional

from .pfade import lege_clipordner
from .sprache import t, zahl

GB = 1024 ** 3
WENIG = 5 * GB  # darunter wird gewarnt; unter 2 GB (MINDEST_FREI in motor.py) gibt es keine lange Aufnahme mehr
GENUG = 8 * GB  # erst darüber zählt ein neuer Engpass wieder als neu
RUHIG, EILIG = 300.0, 10.0  # Sekunden zwischen zwei Blicken, ohne und mit laufender Aufnahme
_fragen: dict[tuple[Path, bool], tuple[threading.Thread, float]] = {}  # je Ordner und Art die letzte Frage und wann sie begann
_sperre = threading.Lock()
_log = logging.getLogger(__name__)


class Platz(NamedTuple):
    laufwerk: Any  # gleich, wenn zwei Ordner auf demselben Datenträger liegen
    frei: int


def lies(ordner: Path) -> Optional[Platz]:
    """Ein Ordner, den es noch nicht gibt, liegt dort, wo sein nächster vorhandener Elternordner ist. None: nicht zu erfahren."""
    for ort in (ordner, *ordner.parents):
        try:
            if ort.is_dir():
                return Platz(os.stat(ort).st_dev, shutil.disk_usage(ort).free)
        except OSError:
            return None
    return None


def antwortet(ordner: Path, geduld: float, schreibend: bool = False) -> bool:
    """Sagt das Laufwerk binnen `geduld` Sekunden überhaupt etwas, und sei es ein Fehler? Ein Netzlaufwerk kann Minuten schweigen.

    Je Ordner hängt höchstens ein Thread. Solange er das tut, kommt die nächste Antwort sofort. `schreibend`: Es zählt erst, wenn
    sich dort auch etwas anlegen lässt oder das Laufwerk es ablehnt."""
    art = ordner, schreibend
    with _sperre:
        frage, begonnen = _fragen.get(art, (None, 0.0))
        if frage is None or not frage.is_alive():
            frage = threading.Thread(target=_probiere if schreibend else lies, args=(ordner,), name="laufwerk", daemon=True)
            begonnen = time.monotonic()
            _fragen[art] = frage, begonnen
            frage.start()
    frage.join(max(0.0, begonnen + geduld - time.monotonic()))
    return not frage.is_alive()


def kennung(ordner: Path) -> str:
    """Woran das Laufwerk wiederzuerkennen ist, auf dem `ordner` liegt oder angelegt würde; leer: nicht zu erfahren."""
    for ort in (ordner, *ordner.parents):
        try:
            if not ort.is_dir():
                continue
            if sys.platform == "win32":
                return f"{os.stat(ort).st_dev:x}"  # die Seriennummer; der Buchstabe kann inzwischen einem anderen Stick gehören
            ort = ort.resolve()
            return str(next(o for o in (ort, *ort.parents) if os.path.ismount(o)))  # die Gerätenummer wechselt bei jedem Anstecken
        except (OSError, RuntimeError, StopIteration):
            return ""
    return ""


def fehlt(ordner: Path, gesehen: str) -> bool:
    """Ist das Laufwerk weg, auf dem der Clip-Ordner bisher lag (`gesehen`, aus `kennung`)?

    Ihn dann einfach anzulegen, legte die Clips still auf ein anderes, unter Linux auf die Systemplatte. Ein Ordner, in dem etwas liegt,
    gilt immer: Vielleicht ist er umgezogen. Leer kann er der Einhängepunkt des fehlenden Laufwerks sein."""
    hier = kennung(ordner) if gesehen else ""
    if hier == gesehen:
        return False
    if sys.platform != "win32" and hier and Path(hier).is_relative_to(gesehen):
        return False  # hier kam ein Laufwerk dazu; fehlte eines, läge der Ordner jetzt weiter oben
    try:
        with os.scandir(ordner) as inhalt:
            return next(inhalt, None) is None
    except OSError:
        return True


def verlange(ordner: Path, gesehen: str, geduld: float) -> None:
    """Wirft OSError, wenn das Laufwerk des Clip-Ordners schweigt oder fehlt."""
    if not antwortet(ordner, geduld) or fehlt(ordner, gesehen):
        raise OSError(errno.ENODEV, os.strerror(errno.ENODEV), str(ordner))


def beschreibbar(ordner: Path) -> bool:
    """Lässt sich dort jetzt etwas ablegen? Die Probe heißt wie eine Zwischendatei, `reste` räumt sie notfalls weg."""
    try:
        lege_clipordner(ordner)
    except OSError:
        return False
    return _probiere(ordner)


def _probiere(ordner: Path) -> bool:
    probe = ordner / f".{uuid.uuid4().hex}.teil"
    try:
        probe.touch(exist_ok=False)
    except OSError:
        return False
    try:
        probe.unlink()
    except OSError:
        pass  # unter Windows hält sie gerade jemand fest
    return True


def groesse(ordner: Path) -> int:
    """Bytes in allen Unterordnern des Puffers; was gerade verschwindet oder umzieht, zählt nicht."""
    summe = 0
    try:
        unter = [e for e in os.scandir(ordner) if e.is_dir()]
    except OSError:
        return 0
    for lauf in unter:
        try:
            with os.scandir(lauf) as stuecke:
                for s in stuecke:
                    try:
                        summe += s.stat().st_size  # unter Windows ohne weitere Fragen an den Datenträger
                    except OSError:
                        continue
        except OSError:
            continue
    return summe


def in_gb(menge: int) -> str:
    return f"{zahl(menge / GB)} GB"


def warnung(clips: Optional[Platz], puffer: Optional[Platz], aufnahme: int = 0) -> tuple[set[Any], str]:
    """(knappe Datenträger, Satz dazu). `aufnahme`: Bytes der laufenden Aufnahme, sie brauchen am Ende noch einmal Platz bei den Clips."""
    knapp, saetze = set(), []
    zusammen = clips is not None and puffer is not None and clips.laufwerk == puffer.laufwerk
    if clips is not None and clips.frei - aufnahme < WENIG:
        knapp.add(clips.laufwerk)
        if aufnahme and clips.frei >= WENIG:
            saetze.append(t("Wenig Speicherplatz: Bei deinen Clips sind noch {frei} frei, die laufende Aufnahme braucht davon "
                            "schon {aufnahme}. Beende sie bald.", frei=in_gb(clips.frei), aufnahme=in_gb(aufnahme)))
        elif zusammen:
            saetze.append(t("Wenig Speicherplatz: Bei deinen Clips sind nur noch {frei} frei. Unter 2 GB gibt es keine langen Aufnahmen mehr.",
                            frei=in_gb(clips.frei)))
        else:
            saetze.append(t("Wenig Speicherplatz: Bei deinen Clips sind nur noch {frei} frei. Ist der Datenträger voll, "
                            "lässt sich nichts mehr speichern.", frei=in_gb(clips.frei)))
    if puffer is not None and not zusammen and puffer.frei < WENIG:
        knapp.add(puffer.laufwerk)
        saetze.append(t("Wenig Speicherplatz: Auf dem Datenträger des Puffers sind nur noch {frei} frei. "
                        "Unter 2 GB gibt es keine langen Aufnahmen mehr.", frei=in_gb(puffer.frei)))
    return knapp, " ".join(saetze)


class Platzwache:
    """Ein eigener Thread: Ein schlafendes oder entferntes Laufwerk lässt sich mit der Antwort Zeit, darauf darf niemand warten."""

    def __init__(self, clips: Callable[[], Path], puffer: Path, melde: Callable[[dict[str, Any], str], None], gewarnt: bool = False) -> None:
        """`melde(Stand für die Seite, Warnung oder "")` kommt aus dem Thread. `gewarnt`: Ein früherer Lauf hat schon Bescheid gesagt."""
        self._clips = clips
        self._puffer = puffer
        self._melde = melde
        self._frueher = gewarnt
        self._gewarnt: set[Any] = set()
        self._los = threading.Event()
        self._ende = False
        self.nimmt_auf = False
        self._thread = threading.Thread(target=self._lauf, name="speicherplatz", daemon=True)

    def starte(self) -> None:
        self._thread.start()

    def schau(self) -> None:
        """Jetzt gleich, etwa nach einem neuen Clip oder in den Einstellungen."""
        self._los.set()

    def setze_aufnahme(self, an: bool) -> None:
        if an != self.nimmt_auf:
            self.nimmt_auf = an
            self.schau()

    def beende(self) -> None:
        self._ende = True
        self._los.set()

    def _lauf(self) -> None:
        while not self._ende:
            self._los.clear()
            try:
                stand, text = self.pruefe()
                if not self._ende:
                    self._melde(stand, text)
            except Exception:  # ohne Warnung geht es weiter, ohne Wache auch
                _log.exception("Freier Speicherplatz nicht feststellbar")
            self._los.wait(EILIG if self.nimmt_auf else RUHIG)

    def pruefe(self) -> tuple[dict[str, Any], str]:
        ordner = self._clips()
        clips, puffer = lies(ordner), lies(self._puffer)
        knapp, text = warnung(clips, puffer, groesse(self._puffer) if self.nimmt_auf else 0)
        if self._frueher:  # derselbe Engpass wie beim letzten Mal
            self._gewarnt |= knapp
            self._frueher = False
        neu = knapp - self._gewarnt
        da = [p for p in (clips, puffer) if p]
        self._gewarnt = self._gewarnt - {p.laufwerk for p in da if p.frei > GENUG} | knapp  # wieder genug: der nächste Engpass ist ein neuer
        getrennt = puffer is not None and (clips is None or clips.laufwerk != puffer.laufwerk)
        stand = {"frei": clips.frei if clips else None, "wenig": clips is not None and clips.frei < WENIG,
                 "puffer_frei": puffer.frei if puffer and getrennt and puffer.frei < WENIG else None, "gewarnt": any(p.laufwerk in self._gewarnt for p in da)}
        try:
            with os.scandir(ordner) as inhalt:
                if next(inhalt, None) is not None:  # leer könnte es der Einhängepunkt eines fehlenden Laufwerks sein
                    stand["gesehen"] = [str(ordner), kennung(ordner)]
        except OSError:
            pass
        return stand, text if neu else ""

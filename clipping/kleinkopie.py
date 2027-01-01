"""„Klein kopieren“: legt einen Clip in die Zwischenablage, der unter der eingestellten Größe bleibt. Außer `vergiss` nur im Hauptthread.

Ist er zu groß, entsteht nebenher eine kleinere Fassung. Die Zwischenablage kennt nur den Pfad, die Datei muss also liegen bleiben. Deshalb
hat sie einen eigenen Ordner bei den Zwischendaten, je Fassung ein Fach darin. Aufgeräumt wird nur dort, Clips fasst hier niemand an.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import stat
import time
from pathlib import Path
from typing import Any, Callable, Optional

from . import verwalten
from .einstellungen import Einstellungen
from .pfade import HALBE_ZEICHEN
from .reste import EIGENE
from .sprache import Satz, t
from .umwandler import GROESSE, Auftrag, Umwandler

BESCHAEFTIGT = ("wartet", "laeuft")
FRISCH = 3600.0  # Sekunden seit dem letzten Kopieren; so lange bleibt jede Fassung, ein Chat liest die Datei oft erst beim Absenden
BLEIBT = 3 * 86400.0  # danach geht sie, nur die zuletzt kopierte nie: Sie kann noch in der Zwischenablage stehen
PLATZ = 1_000_000_000  # Bytes für alle zusammen, von den frischen abgesehen
_FACH = re.compile(r"[0-9a-f]{24}")
_CLIP = 16  # so viele Zeichen vom Namen eines Fachs stehen für den Clip und die Grenze, die übrigen für den Namen der Datei darin
_WEITERE = re.compile(r" \(\d+\)(?=\.mp4$)")  # so weicht der Umwandler aus, wenn es den Namen schon gibt
_log = logging.getLogger(__name__)


def _pruefsumme(text: str, laenge: int) -> str:
    return hashlib.sha256(text.encode("utf-8", HALBE_ZEICHEN)).hexdigest()[:laenge]


def _marke(s: os.stat_result, mb: int, zeichen: bool) -> str:
    """Ohne den Namen: Auch nach dem Umbenennen soll zu finden sein, was von diesem Clip stammt. `zeichen`: mit Wasserzeichen."""
    return _pruefsumme(f"{s.st_size}\0{s.st_mtime_ns}\0{mb}" + ("\0wasserzeichen" if zeichen else ""), _CLIP)


def _von_hier(fach: Path, name: str) -> bool:
    """Ist diese Datei darin hier entstanden? Ein Schnittprogramm, in das jemand die kleine Fassung einfügt, speichert oft daneben."""
    return EIGENE.fullmatch(name) is not None or _pruefsumme(_WEITERE.sub("", name), 24 - _CLIP) == fach.name[_CLIP:]


def _echt(fach: Path) -> bool:
    """Ein Ordner und kein Verweis woandershin. Verbindungen unter Windows („Junctions“) sehen für `is_dir` wie Ordner aus."""
    try:
        s = os.lstat(fach)
    except OSError:
        return False
    return stat.S_ISDIR(s.st_mode) and not getattr(s, "st_file_attributes", 0) & 0x400  # FILE_ATTRIBUTE_REPARSE_POINT


def _heil(datei: Path) -> bool:
    """Nach einem Stromausfall kann die Größe stimmen und der Inhalt trotzdem fehlen: Das Ende besteht dann aus Nullen. Geprüft wird nur
    der Aufbau der MP4-Datei, das dauert keinen Augenblick."""
    try:
        with open(datei, "rb") as f:
            ende, stelle, teile = f.seek(0, os.SEEK_END), 0, []
            while stelle < ende:
                f.seek(stelle)
                kopf = f.read(16)
                laenge = int.from_bytes(kopf[:4], "big")
                if laenge == 1:
                    laenge = int.from_bytes(kopf[8:], "big")
                if len(kopf) < 8 or laenge < 8:
                    return False
                teile.append(kopf[4:8])
                stelle += laenge
            f.seek(max(0, ende - 4096))
            return stelle == ende and teile[:1] == [b"ftyp"] and {b"moov", b"mdat"} <= set(teile) and any(f.read())
    except OSError:
        return False


class Kleinkopie:
    def __init__(self, umwandler: Umwandler, ordner: Path, einstellungen: Einstellungen, ablage: Any, sende: Callable[[dict], None],
                 toast: Callable[[str], None], fenster: Callable[[str, Path], None]) -> None:
        self._umwandler = umwandler
        self._ordner = ordner
        self._einstellungen = einstellungen
        self._ablage = ablage
        self._sende = sende
        self._toast = toast
        self._fenster = fenster  # (Satz, um welchen Clip es geht), für alle, die inzwischen woanders sind
        self._lauf: Optional[dict[str, Any]] = None  # die Fassung, die entsteht, scheiterte oder auf das Kopieren wartet
        self._zaehler = 0
        self._verwaist: tuple[str, Optional[Path]] = "", None  # (Auftrag, Fach), dessen Clip während des Rechnens gelöscht wurde

    def kopiere(self, pfad: Path) -> bool:
        """`pfad` ist ein Clip aus dem Clip-Ordner, das hat der Aufrufer geprüft. False, wenn er sich nicht mehr lesen lässt;
        was dann zu sagen ist, weiß der Aufrufer."""
        try:
            s = pfad.stat()
        except OSError:
            return False
        mb, zeichen, lauf = self._einstellungen["klein_groesse"], self._einstellungen["wasserzeichen"], self._lauf
        if s.st_size <= mb * 1_000_000 and not zeichen:
            ok = self._ablage.lege([pfad])
            self._toast(t("Schon klein genug. In die Zwischenablage kopiert") if ok else t("Kopieren ging nicht"))
            return True
        fertig, marke = self._finde(pfad, s, mb, zeichen), (pfad, s.st_size, s.st_mtime_ns, mb, zeichen)
        if lauf and lauf["zustand"] == "fertig" and lauf["marke"] == marke and lauf["ergebnis"].is_file():
            fertig = lauf["ergebnis"]  # nach einem Umbenennen findet `_finde` sie nicht mehr
        if fertig:
            if not self._lege(fertig):
                self._toast(t("Kopieren ging nicht"))
                return True
            if lauf and lauf["zustand"] not in BESCHAEFTIGT and lauf["marke"][0] == pfad:
                self._setze(None)
            self._toast(t("Kleine Fassung in die Zwischenablage kopiert"))
        elif lauf and lauf["zustand"] in BESCHAEFTIGT and (lauf["marke"] == marke or lauf["marke"][0] != pfad):
            self._toast(t("Dieser Clip wird schon verkleinert.") if lauf["marke"][0] == pfad else t("Es wird noch ein anderer Clip verkleinert."))
        else:
            if lauf and lauf["zustand"] in BESCHAEFTIGT:
                self._umwandler.brich_ab(lauf["auftrag"])  # derselbe Clip, aber inzwischen gilt eine andere Einstellung
            self._verkleinere(pfad, s, mb, zeichen)
        return True

    def _verkleinere(self, pfad: Path, s: os.stat_result, mb: int, zeichen: bool) -> None:
        fach = self._ort(pfad, s, mb, zeichen).parent
        self._leere(fach)  # ein halber oder beschädigter Rest von früher
        self._zaehler += 1
        auftrag = Auftrag(id=f"k{self._zaehler}", quelle=pfad, ordner=fach, stamm=verwalten.kuerze(fach, pfad.stem), format="mp4",
                          qualitaet="beste", groesse=mb, wasserzeichen=zeichen, mit_egal=False)
        self._setze({"auftrag": auftrag.id, "marke": (pfad, s.st_size, s.st_mtime_ns, mb, zeichen), "fach": fach, "zustand": "wartet", "anteil": 0.0,
                     "text": "", "ergebnis": None, "vorher": self._ablage.stand()})
        self._umwandler.starte(auftrag, vorn=True)  # darauf wartet jemand, auf die Liste der Seite „Umwandeln“ meist nicht

    def ereignis(self, art: str, daten: dict[str, Any]) -> None:
        """Meldungen des Umwandlers; fremde und die von abgebrochenen Aufträgen zählen nicht."""
        lauf = self._lauf
        if not lauf or lauf["auftrag"] != daten["id"]:
            if self._verwaist[0] == daten["id"] and self._verwaist[1] and art != "laeuft":
                self._leere(self._verwaist[1])
            return
        if art == "laeuft":
            self._setze({**lauf, "zustand": "laeuft", "anteil": daten["anteil"]})
        elif art == "gescheitert":
            self._setze({**lauf, "zustand": "fehler", "anteil": 0.0, "text": daten["text"]})
            self._fenster(t(daten["text"]), lauf["marke"][0])
        elif art == "abgebrochen":
            self._setze(None)
        elif art == "fertig":
            self._fertig(lauf, Path(daten["pfad"]))

    def _fertig(self, lauf: dict[str, Any], ergebnis: Path) -> None:
        pfad = lauf["marke"][0]
        name, anderes = pfad.stem, self._ablage.stand() != lauf["vorher"]
        if not anderes and self._lege(ergebnis):
            self._setze(None)
            satz = t("Kleine Fassung in die Zwischenablage kopiert")
            self._toast(satz)
            self._fenster(satz, pfad)
        else:
            text = Satz("„{name}“ ist jetzt klein genug. Du hast inzwischen etwas anderes kopiert.", name=name) if anderes \
                else Satz("„{name}“ ist jetzt klein genug, aber das Kopieren ging nicht.", name=name)
            self._setze({**lauf, "zustand": "fertig", "anteil": 1.0, "ergebnis": ergebnis, "text": text})
            self._fenster(t("Die kleine Fassung ist fertig. Kopieren kannst du sie in Clipsel."), pfad)
        self.raeume()

    def brich_ab(self) -> None:
        """Bricht ab, was läuft, und blendet aus, was stehen geblieben ist."""
        lauf = self._lauf
        if lauf and lauf["zustand"] in BESCHAEFTIGT:
            self._umwandler.brich_ab(lauf["auftrag"])
            self._toast(t("Abgebrochen"))
        self._setze(None)  # sofort: Wird sie jetzt noch fertig, soll sie trotzdem nicht in die Zwischenablage

    # ---- Umbenannte und gelöschte Clips ----

    def in_arbeit(self, pfad: Path) -> bool:
        return self._lauf is not None and self._lauf["zustand"] in BESCHAEFTIGT and self._lauf["marke"][0] == pfad

    def laufende(self) -> list[str]:
        """Der Satz zur Fassung, die gerade entsteht oder wartet, sonst nichts."""
        lauf = self._lauf
        if not lauf or lauf["zustand"] not in BESCHAEFTIGT:
            return []
        return [t("Die kleine Fassung von „{name}“ entsteht noch.", name=lauf["marke"][0].stem)]

    def umbenannt(self, alt: Path, neu: Path) -> None:
        if self._lauf and self._lauf["marke"][0] == alt:
            self._setze({**self._lauf, "marke": (neu, *self._lauf["marke"][1:])})

    def geloescht(self, pfad: Path) -> None:
        lauf = self._lauf
        if not lauf or lauf["marke"][0] != pfad:
            return
        if lauf["zustand"] in BESCHAEFTIGT:  # angefangen, während der Clip schon auf den Papierkorb wartete
            self._verwaist = lauf["auftrag"], lauf["fach"]
            self._umwandler.brich_ab(lauf["auftrag"])
        else:
            self._vergiss(lauf["fach"])
        self._setze(None)

    def vergiss(self, pfad: Path, s: os.stat_result) -> None:
        """Von einem gelöschten Clip soll keine kleine Fassung bleiben, außer sie steht gerade in der Zwischenablage. Läuft in jedem Thread;
        `s` stammt von vor dem Löschen."""
        marken = {_marke(s, mb, zeichen) for mb in filter(None, GROESSE) for zeichen in (False, True)}
        for fach in self._faecher():
            if fach.name[:_CLIP] in marken:
                self._vergiss(fach)

    def _vergiss(self, fach: Path) -> None:
        if not self._in_ablage(fach):
            self._leere(fach)

    # ---- Ablage ----

    def _ort(self, pfad: Path, s: os.stat_result, mb: int, zeichen: bool) -> Path:
        """Wo die kleine Fassung liegt. Sie heißt wie der Clip, denn ihr Name ist beim Empfänger zu sehen."""
        name = verwalten.kuerze(self._ordner / ("0" * 24), pfad.stem) + ".mp4"
        return self._ordner / (_marke(s, mb, zeichen) + _pruefsumme(name, 24 - _CLIP)) / name

    def _finde(self, pfad: Path, s: os.stat_result, mb: int, zeichen: bool) -> Optional[Path]:
        datei = self._ort(pfad, s, mb, zeichen)
        try:
            return datei if 0 < datei.stat().st_size <= mb * 1_000_000 and _heil(datei) else None
        except OSError:
            return None

    def _faecher(self) -> list[Path]:
        try:
            return [Path(e.path) for e in os.scandir(self._ordner) if _FACH.fullmatch(e.name) and _echt(Path(e.path))]
        except OSError:
            return []  # es gab noch keine

    def _fassungen(self, fach: Path) -> list[Path]:
        try:
            return [Path(e.path) for e in os.scandir(fach) if e.name.endswith(".mp4") and _von_hier(fach, e.name)]
        except OSError:
            return []

    def _in_ablage(self, fach: Path) -> bool:
        return any(self._ablage.enthaelt(p) for p in self._fassungen(fach))

    def _lege(self, datei: Path) -> bool:
        try:
            os.utime(datei)  # `raeume` zählt vom letzten Kopieren an
        except OSError:
            pass  # hält sie gerade jemand fest, zählt eben das vorige Mal
        return bool(self._ablage.lege([datei]))

    def raeume(self) -> None:
        """Löscht alte Fassungen. Wirft nie."""
        faecher: list[tuple[float, int, Path]] = []
        laeuft = self._lauf["fach"] if self._lauf else None
        for fach in self._faecher():
            try:
                fertige = [p.stat() for p in self._fassungen(fach)]
            except OSError:
                continue
            if fertige:
                faecher.append((max(s.st_mtime for s in fertige), sum(s.st_size for s in fertige), fach))
            elif fach != laeuft:
                self._leere(fach)  # nach einem Abbruch oder Absturz
        summe, jetzt = 0, time.time()
        for nummer, (zeit, groesse, fach) in enumerate(sorted(faecher, reverse=True)):
            summe += groesse
            alter = abs(jetzt - zeit)  # auch nach einer zurückgestellten Uhr bleibt nichts ewig
            if nummer and fach != laeuft and alter >= FRISCH and (alter >= BLEIBT or summe > PLATZ) and not self._in_ablage(fach):
                self._leere(fach)

    def _leere(self, fach: Path) -> None:
        """Nur, was hier entstanden sein kann; liegt noch etwas anderes darin, bleiben es und das Fach."""
        if fach == self._einstellungen.ordner() or not _echt(fach):
            return
        try:
            for e in list(os.scandir(fach)):
                if e.is_file(follow_symlinks=False) and _von_hier(fach, e.name):
                    os.unlink(e.path)
            fach.rmdir()
        except FileNotFoundError:
            pass
        except OSError as fehler:  # unter Windows etwa, solange ein Chat sie noch hochlädt
            _log.info("Kleine Fassung bleibt liegen: %s", fehler)

    # ---- Auskunft ----

    def _setze(self, lauf: Optional[dict[str, Any]]) -> None:
        self._lauf = lauf
        self.sende()

    def sende(self) -> None:
        k = self._lauf
        self._sende({"typ": "stand", "klein": k and {"pfad": str(k["marke"][0]), "name": k["marke"][0].stem, "zustand": k["zustand"],
                                                     "anteil": k["anteil"], "text": t(k["text"])}})

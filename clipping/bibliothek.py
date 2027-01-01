"""Clips im Speicherordner auflisten, mit Dauer und Vorschaubild. Löscht und ändert nie einen Clip."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Collection, Optional

from . import hdr, reste, tonspuren
from .aufnahme import entferne
from .pfade import HALBE_ZEICHEN
from .prozess import NUR_MEDIEN, OHNE_FENSTER, ohne_beginn
from .sprache import Satz, t
from .sterne import Sterne, marke as sternmarke

ENDUNGEN = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
MONATE = (Satz("Januar"), Satz("Februar"), Satz("März"), Satz("April"), Satz("Mai"), Satz("Juni"), Satz("Juli"), Satz("August"),
          Satz("September"), Satz("Oktober"), Satz("November"), Satz("Dezember"))
BILD_BLEIBT = 30 * 86400.0  # Sekunden; so lange bleiben Bilder von Clips, die nicht im Ordner liegen, etwa nach einem Wechsel des Ordners
NOCH_EINMAL = 30.0  # Sekunden, bis eine unlesbare Datei wieder versucht wird; vielleicht hielt sie nur gerade jemand fest. Danach jedes Mal doppelt so lang
MERKT_SICH = 20_000  # so viele Dauern bleiben höchstens gespeichert
# Für das Vorschaubild genügt das Schlüsselbild vor der Mitte: weniger als die halbe Zeit
_NUR_SCHLUESSELBILD = ["-noaccurate_seek", "-skip_frame", "nokey", "-threads", "1"]


def wann(zeit: float, jetzt: Optional[datetime] = None) -> str:
    try:
        d, heute = datetime.fromtimestamp(zeit), (jetzt or datetime.now()).date()
    except (OSError, OverflowError, ValueError):  # Windows kennt keine Zeit vor 1970, und so steht sie in mancher kopierten Datei
        return t("Datum unbekannt")
    uhr = f"{d:%H:%M}"
    if d.date() == heute:
        return t("Heute, {uhr}", uhr=uhr)
    if d.date() == heute - timedelta(days=1):
        return t("Gestern, {uhr}", uhr=uhr)
    if d.year == heute.year:
        return t("{tag}. {monat}, {uhr}", tag=d.day, monat=MONATE[d.month - 1], uhr=uhr)
    return t("{tag}. {monat} {jahr}, {uhr}", tag=d.day, monat=MONATE[d.month - 1], jahr=d.year, uhr=uhr)


# Dauer in Sekunden; liegen Computerton und Mikrofon auch einzeln darin? gibt es eine Tonspur? Bilder je Sekunde, bei wechselnder Rate im
# Mittel (0: nennt die Datei nicht, None: noch nicht gelesen, aus einer Fassung ohne diese Angabe)
Angaben = tuple[float, bool, bool, Optional[float]]
RATEN = "fps"  # unter diesem Namen stehen sie in der Datei neben den Dauern; eine ältere Fassung überliest das


def _bildrate(text: str) -> float:
    """„30000/1001“ oder „60/1“, wie FFprobe es nennt; 0, wenn nichts Brauchbares darin steht."""
    try:
        zaehler, _, nenner = text.partition("/")
        rate = float(zaehler) / float(nenner or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0
    return round(rate, 5) if 0 < rate <= 1000 else 0.0


def _aus_ffmpeg(pfad: Path) -> Optional[Angaben]:
    """Angaben zu einem Video aus dem, was `ffmpeg -i` über die Datei schreibt."""
    try:
        aus = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", *NUR_MEDIEN, "-i", f"file:{pfad}"], capture_output=True, timeout=10,
                             stdin=subprocess.DEVNULL, **OHNE_FENSTER).stderr.decode("utf-8", "replace").replace("\r\n", "\n")
    except (OSError, subprocess.TimeoutExpired):
        return None
    dauer = re.search(r"^  Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)(?:, start: (-?[\d.]+))?", aus, re.M)
    video = re.search(r"^ +Stream #0:\d+.*?: Video: (?!.*\(attached pic\)).*", aus, re.M)
    if not dauer or not video:
        return None
    toene: list[set[str]] = []
    ist_ton = False
    for zeile in aus.split("\n"):  # `splitlines` trennte auch an Zeichen, die in Metadaten stehen können
        if zeile.startswith("  Stream #"):  # genau zwei Leerzeichen, Metadaten sind tiefer eingerückt
            ist_ton = ": Audio: " in zeile
            if ist_ton:
                toene.append(set())
        name = re.match(r" {6}(?: {2})?(?:title|handler_name) *: (.*)", zeile, re.I)  # FFmpeg 7.1.6 rückt weiter ein als andere
        if ist_ton and name:
            toene[-1].add(name[1].strip())
    ende = int(dauer[1]) * 3600 + int(dauer[2]) * 60 + float(dauer[3])
    fps = re.search(r"([\d.]+) fps", video[0])
    rate = float(fps[1]) if fps else 0.0
    for ganz in (24, 30, 48, 60, 120):  # FFmpeg rundet auf zwei Stellen, das läge nach zehn Minuten schon daneben
        if abs(rate - ganz / 1.001) < 0.006:
            rate = round(ganz / 1.001, 5)
    matroska = re.search(r"^Input #0, matroska", aus, re.M) is not None
    return ohne_beginn(ende, float(dauer[4] or 0), "matroska" if matroska else ""), tonspuren.sind_einzeln(toene), bool(toene), rate


def zaehlt(pfad: Path) -> bool:
    """Gehört eine Datei mit diesem Namen in die Übersicht?"""
    return pfad.suffix.lower() in ENDUNGEN and not pfad.name.startswith(".")


def _marke(pfad: Path, s: os.stat_result) -> str:
    return hashlib.sha256(f"{pfad}\0{s.st_size}\0{s.st_mtime_ns}".encode("utf-8", HALBE_ZEICHEN)).hexdigest()[:24]


class Bibliothek:
    """Dauern überleben das Programmende, sonst müsste FFmpeg bei jedem Start jeden Clip lesen. Gespeichert sind nur Prüfsummen."""

    def __init__(self, vorschau: Path, sterne: Optional[Path] = None) -> None:
        self.vorschau = vorschau
        self.sterne = Sterne(sterne or vorschau.with_name("sterne.json"))
        self._datei = vorschau.with_name(vorschau.name + ".json")
        self._sperre = threading.Lock()
        self._dauer = self._lade_dauern()
        self._neu = False  # etwas in `_dauer` ist noch nicht gespeichert
        self._unlesbar: dict[str, tuple[float, float]] = {}  # Marke -> (monotonic des letzten Versuchs, Pause danach in `NOCH_EINMAL`)

    def _lade_dauern(self) -> dict[str, Angaben]:
        """Eine bloße Zahl ist die Dauer eines Clips mit Ton, so stand es schon immer da; `[Dauer, true]` hat einzelne Tonspuren,
        `[Dauer, false]` keine."""
        try:
            roh = json.loads(self._datei.read_text("utf-8"))
        except (OSError, ValueError, RecursionError):
            return {}
        if not isinstance(roh, dict):
            return {}
        alle = {m: (d[0], d[1], d[1]) if isinstance(d, list) and len(d) == 2 and isinstance(d[1], bool) else (d, False, True) for m, d in roh.items()}
        raten = roh.get(RATEN)
        raten = {m: float(r) for m, r in raten.items() if type(r) in (int, float) and 0 <= r <= 1000} if isinstance(raten, dict) else {}
        return {m: (float(d), einzeln, ton, raten.get(m)) for m, (d, einzeln, ton) in alle.items() if type(d) in (int, float) and 0 <= d < 1e9}

    def speichere_dauern(self) -> None:
        with self._sperre:
            if not self._neu:
                return
            self._neu = False
            bleiben = list(self._dauer.items())[-MERKT_SICH:]
        dauern: dict[str, Any] = {m: [d, einzeln] if einzeln or not ton else d for m, (d, einzeln, ton, _) in bleiben}
        dauern[RATEN] = {m: rate for m, (*_, rate) in bleiben if rate is not None}
        teil = self._datei.with_suffix(".teil")
        try:
            self._datei.parent.mkdir(parents=True, exist_ok=True)
            teil.write_text(json.dumps(dauern), "utf-8")
            os.replace(teil, self._datei)
        except OSError:
            pass  # dann liest der nächste Start sie noch einmal

    def _bekannt(self, marke: str) -> Optional[Angaben]:
        with self._sperre:
            return self._dauer.get(marke)

    def angaben(self, pfad: Path) -> Optional[Angaben]:
        """Nur, was schon bekannt ist."""
        try:
            return self._bekannt(_marke(pfad, pfad.stat()))
        except OSError:
            return None

    def lies(self, pfad: Path, mit_rate: bool = False) -> bool:
        """Liest die Angaben zu einem Clip, wenn sie noch fehlen; das dauert einen Moment. `mit_rate`: auch, wenn nur die Bildrate fehlt.
        True, wenn etwas dazukam."""
        try:
            marke = _marke(pfad, pfad.stat())
        except OSError:
            return False
        bekannt = self._bekannt(marke)
        if bekannt is not None and not (mit_rate and bekannt[3] is None):
            return False
        angaben = self._lies_angaben(pfad)
        with self._sperre:
            if angaben is None and bekannt is not None:
                return False
            if angaben is None:
                # Wächst die Pause nicht, ist bei Hunderten die erste schon wieder dran, bevor die letzte gelesen ist, und das endet nie
                self._unlesbar[marke] = time.monotonic(), self._unlesbar.get(marke, (0.0, 0.5))[1] * 2
            else:
                self._dauer[marke] = angaben
                self._neu = True
            return angaben is not None

    def eintrag(self, pfad: Path) -> Optional[dict[str, Any]]:
        """Daten eines Clips samt Vorschaubild; None, wenn die Datei verschwunden oder kein lesbares Video ist."""
        self.lies(pfad)
        self.bild(pfad)
        try:
            return self._eintrag(pfad, pfad.stat())
        except OSError:
            return None

    def bild(self, pfad: Path) -> Optional[str]:
        """Adresse des Vorschaubilds, das hier bei Bedarf entsteht; None, wenn es keines gibt."""
        try:
            marke = _marke(pfad, pfad.stat())
        except OSError:
            return None
        angaben, bild = self._bekannt(marke), self.vorschau / f"{marke}.jpg"
        if angaben is None:
            return None
        if not bild.exists():
            self._mach_bild(pfad, angaben[0], bild)
        return bild.as_uri() if bild.exists() else None

    def _eintrag(self, pfad: Path, s: os.stat_result, bilder: Optional[Collection[str]] = None) -> Optional[dict[str, Any]]:
        """Nur, was schon bekannt ist. `bilder`: die Namen im Vorschauordner, damit nicht jeder Clip einzeln nachsieht."""
        marke = _marke(pfad, s)
        angaben, bild = self._bekannt(marke), self.vorschau / f"{marke}.jpg"
        if angaben is None:
            return None
        da = bild.exists() if bilder is None else bild.name in bilder
        return {"pfad": str(pfad), "name": pfad.stem, "dauer": angaben[0], "einzeln": angaben[1], "ton": angaben[2], "fps": angaben[3] or None, "zeit": s.st_mtime, "wann": wann(s.st_mtime),
                "bytes": s.st_size, "adresse": pfad.as_uri(), "bild": bild.as_uri() if da else None,
                "stern": self.sterne.hat(sternmarke(pfad.name, s.st_size))}

    def setze_stern(self, pfad: Path, an: bool) -> bool:
        """False, wenn es sich nicht speichern ließ."""
        try:
            return self.sterne.setze(sternmarke(pfad.name, pfad.stat().st_size), an)
        except OSError:
            return False

    def umbenannt(self, alt: Path, neu: Path) -> None:
        """Der Stern geht mit, Dauer und Vorschaubild auch, sonst müsste FFmpeg den Clip noch einmal lesen."""
        try:
            s = neu.stat()
            self.sterne.umbenannt(sternmarke(alt.name, s.st_size), sternmarke(neu.name, s.st_size))
            von, nach = _marke(alt, s), _marke(neu, s)
            with self._sperre:
                if von in self._dauer:
                    self._dauer[nach] = self._dauer.pop(von)
                    self._neu = True
            os.replace(self.vorschau / f"{von}.jpg", self.vorschau / f"{nach}.jpg")
        except OSError:
            pass  # dann entsteht beides neu

    def vergiss(self, pfad: Path, s: os.stat_result) -> None:
        """Von einem gelöschten Clip sollen weder Vorschaubild noch Stern bleiben; `s` stammt von vor dem Löschen."""
        self.sterne.vergiss(sternmarke(pfad.name, s.st_size))
        marke = _marke(pfad, s)
        with self._sperre:
            self._neu = self._dauer.pop(marke, None) is not None or self._neu
        try:
            (self.vorschau / f"{marke}.jpg").unlink(missing_ok=True)
        except OSError:
            pass

    def raeume(self, ordner: Path) -> None:
        """Entfernt Zwischendateien und die Vorschaubilder von Clips, die jemand im Dateimanager gelöscht hat."""
        reste.raeume(ordner)
        reste.raeume(self.vorschau, versteckt=False)
        try:
            marken = {_marke(p, p.stat()) for p in ordner.iterdir() if zaehlt(p)}
            if not marken:
                return  # vielleicht ist nur das Laufwerk nicht da
            for bild in self.vorschau.glob("*.jpg"):
                if bild.stem not in marken and time.time() - bild.stat().st_mtime >= BILD_BLEIBT:
                    bild.unlink()
        except OSError:
            pass  # beim nächsten Start wieder

    @staticmethod
    def _lies_angaben(pfad: Path) -> Optional[Angaben]:
        if sys.platform == "win32":  # dort liegt kein ffprobe bei, es wäre noch einmal so groß wie FFmpeg
            return _aus_ffmpeg(pfad)
        befehl = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,avg_frame_rate:stream_tags:format=duration,start_time,format_name", "-of", "json", *NUR_MEDIEN, f"file:{pfad}"]
        try:
            aus = json.loads(subprocess.run(befehl, capture_output=True, timeout=10, stdin=subprocess.DEVNULL).stdout.decode("utf-8", "replace"))
            spuren = aus["streams"]
            if not any(s.get("codec_type") == "video" for s in spuren):
                return None
            toene = [{str(w) for n, w in s.get("tags", {}).items() if n.lower() in ("title", "handler_name")} for s in spuren if s.get("codec_type") == "audio"]
            kopf = aus["format"]
            rate = next(filter(None, (_bildrate(s.get("avg_frame_rate", "")) for s in spuren if s.get("codec_type") == "video")), 0.0)
            return ohne_beginn(float(kopf["duration"]), float(kopf.get("start_time", 0)), kopf.get("format_name", "")), tonspuren.sind_einzeln(toene), bool(toene), rate
        except (OSError, subprocess.TimeoutExpired, KeyError, ValueError):
            return None

    def _mach_bild(self, pfad: Path, dauer: float, bild: Path) -> None:
        try:
            self.vorschau.mkdir(parents=True, exist_ok=True)
        except OSError:
            return  # ohne Vorschauordner gibt es kein Bild, die Liste bleibt
        teil = bild.with_suffix(f".{threading.get_ident()}.teil")

        def mache(filter_: str) -> str:
            """Was FFmpeg über die Videospur sagt; leer, wenn es kein Bild gab."""
            for schnell in (_NUR_SCHLUESSELBILD, []):  # der zweite Weg, wenn um die Stelle keines zu finden ist
                befehl = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", f"{dauer / 2:.2f}", *schnell, *NUR_MEDIEN, "-i", f"file:{pfad}",
                          "-frames:v", "1", "-vf", filter_, "-f", "image2", "-c:v", "mjpeg", "-update", "1", str(teil)]
                lauf = subprocess.run(befehl, capture_output=True, timeout=15, stdin=subprocess.DEVNULL, **OHNE_FENSTER)
                if lauf.returncode == 0 and teil.exists() and teil.stat().st_size:
                    break
            else:
                return ""
            os.replace(teil, bild)
            spur = re.search(r"^ +Stream #0:\d+.*?: Video: (?!.*\(attached pic\)).*", lauf.stderr.decode("utf-8", "replace"), re.M)
            return spur[0] if spur else ""
        try:
            sdr = hdr.filter_dazu(mache("scale=640:-2"))
            if sdr:  # scheitert die Anpassung, bleibt das blasse Bild
                mache(f"scale=640:-2,{sdr}")
        except (OSError, subprocess.TimeoutExpired):
            pass  # ohne Bild zeigt die Übersicht eine leere Fläche
        finally:
            entferne(teil)  # wirft nie: Hält ein Virenscanner sie fest, käme sonst der ganze Clip nicht in die Liste

    def uebersicht(self, ordner: Path) -> tuple[list[dict[str, Any]], list[Path]]:
        """(alle Clips mit bekannter Dauer, die noch ungelesenen Dateien), je die neuesten zuerst, schon einmal unlesbare danach. Startet nie FFmpeg."""
        try:
            namen = [p for p in ordner.iterdir() if zaehlt(p)]
        except OSError:
            return [], []
        try:
            bilder = set(os.listdir(self.vorschau))
        except OSError:
            bilder = set()
        clips, offen, jetzt = [], [], time.monotonic()
        for pfad in namen:
            try:
                s = pfad.stat()  # nicht über scandir: Windows nennt dort für frisch verlinkte Dateien alte Größen
            except OSError:
                continue
            if not stat.S_ISREG(s.st_mode):
                continue
            clip = self._eintrag(pfad, s, bilder)
            if clip:
                clips.append(clip)
            else:
                zuletzt, pause = self._unlesbar.get(_marke(pfad, s), (0.0, 0.0))
                if jetzt - zuletzt >= NOCH_EINMAL * pause:
                    offen.append((not pause, s.st_mtime, pfad))
        clips.sort(key=lambda c: c["zeit"], reverse=True)
        return clips, [p for *_, p in sorted(offen, key=lambda o: o[:2], reverse=True)]

    def liste(self, ordner: Path) -> list[dict[str, Any]]:
        """Alles auf einmal, mit allen Vorschaubildern, für Tests und `tools/bildschirmfoto.py`; das kann lange dauern."""
        for pfad in self.uebersicht(ordner)[1]:
            self.lies(pfad)
        for clip in self.uebersicht(ordner)[0]:
            self.bild(Path(clip["pfad"]))
        self.speichere_dauern()
        return self.uebersicht(ordner)[0]

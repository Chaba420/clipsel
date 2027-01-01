"""Wandelt Dateien mit FFmpeg um und schneidet sie: ein Arbeits-Thread, ein Auftrag nach dem anderen."""
from __future__ import annotations

import errno
import functools
import itertools
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

from . import aufnahme, ebenen, hdr, reste, tonspuren, verbinden, wasserzeichen
from .pfade import lege_clipordner
from .prozess import NUR_MEDIEN as _QUELLE, NEBENHER, beende_hart, mit_uns, ohne_beginn, probiere
from .sprache import Satz

VIDEO = ("mp4", "mkv", "webm", "mov", "avi", "gif")
TON = ("mp3", "m4a", "opus", "ogg", "flac", "wav")
QUALITAET = ("klein", "mittel", "beste")
AUSSCHNITT = ("original", "quadrat", "hochkant", "klassisch")
GROESSE = (0, 10, 20, 50)  # Höchstgröße in MB (je 1.000.000 Byte), 0 = egal
# AVI und GIF bräuchten für dieselbe Größe ein viel schlechteres Bild, reiner Ton ist fast immer klein genug
MIT_GROESSE = ("mp4", "mkv", "webm", "mov")
TEMPO = (0.5, 1, 1.5, 2)
MEISTE_STUECKE = 20  # die Seite rechnet in bearbeiten.js mit derselben Zahl; der Befehl bleibt damit unter Windows kurz genug

_VERHAELTNIS = {"quadrat": (1, 1), "hochkant": (9, 16), "klassisch": (4, 3)}
_MUXER = {"mkv": "matroska", "m4a": "ipod", "opus": "opus", "ogg": "ogg"}
# Werte je Format in der Reihenfolge von QUALITAET
_X264 = (("veryfast", "28"), ("veryfast", "23"), ("medium", "18"))
_NVENC = (("p4", "30"), ("p5", "24"), ("p6", "19"))
# Güte je Bild wie bei _NVENC. Ohne B-Bilder: ihre Zeitstempel sind bei wechselnder Bildrate nicht auf jeder Karte verlässlich
_AMF = (("balanced", "30"), ("balanced", "25"), ("quality", "20"))
_QSV = (("fast", "29"), ("medium", "24"), ("slow", "19"))
_ANDERE_KARTEN = ("amf", "qsv")
_GESUCHT = _ANDERE_KARTEN if sys.platform == "win32" else ()  # ohne NVENC gilt die erste, die ihre Probe besteht
_VP9 = (("40", "4"), ("32", "4"), ("24", "3"))
_MPEG4 = ("8", "5", "2")
_GIF = ((360, 10), (480, 15), (720, 24))  # Breite, Bildrate
_TONRATE = {"aac": ("96k", "160k", "256k"), "mp3": ("128k", "192k", "320k"), "opus": ("64k", "128k", "192k")}
_VORBIS = ("3", "5", "8")
# Ausgabe für einen Durchgang, der erst am Schluss etwas schreibt: Sonst nennt FFmpeg bis dahin keinen Fortschritt. Sie steht vorn, denn
# `frame` zählt nur die erste, und die Zeit bleibt ab FFmpeg 7 stehen, solange irgendeine Ausgabe noch nichts hat
_ZAEHLT = ["-map", "[zaehlt]", "-f", "null", "-"]
_ZAEHLT_JE_S = 5
_ZAEHLER = f"fps={_ZAEHLT_JE_S}:round=up[zaehlt]"  # „up“: Ein Clip aus einem einzigen Bild ergäbe sonst keines, und FFmpeg scheitert daran
_KOPIE = {"mp4": ("h264", "aac"), "mov": ("h264", "aac"), "mkv": ("h264", "aac"), "webm": ("vp9", "opus"),
          "avi": ("mpeg4", "mp3"), "gif": ("gif", None), "mp3": (None, "mp3"), "m4a": (None, "aac"),
          "opus": (None, "opus"), "ogg": (None, "vorbis"), "flac": (None, "flac"), "wav": (None, "pcm_s16le")}
_TOLERANZ = 0.02  # Sekunden; die Seite kennt die Dauer nicht auf die Stelle genau wie FFmpeg
_WAV_BIS = 4_290_000_000  # Bytes
_TAKT = 0.25
_GELESEN = 0.1  # Anteil am Balken, bis beim Zusammenfügen alle Clips gelesen sind
_NEU_SUCHEN = 300.0  # Sekunden nach einer erfolglosen Suche nach einer Grafikkarte
_STILLSTAND = 60.0  # Sekunden ohne Fortschritt, nach denen AMF oder Quick Sync als gescheitert gilt

# Mehrere Stücke
_SPRUNG = 10.0  # Sekunden; eine längere Lücke wird übersprungen statt dekodiert
_MEISTE_EINGABEN = 4  # jede Eingabe hat einen eigenen Decoder, der bei großen Bildern viel Arbeitsspeicher braucht
_BLENDE = 0.005  # Sekunden; ohne sie knackt der Ton an der Schnittstelle
_WEICH = 0.5  # Sekunden; so lange blendet `Auftrag.blende` ein und aus, bei kurzen Ergebnissen je höchstens ein Drittel
# Millisekunden, um die `atempo` den Ton zu früh ausgibt (gemessen). Alles, was das Tempo eines Stücks mal das des ganzen Clips ergeben kann
_ATEMPO_FRUEH = {0.25: 70, 0.5: 20, 0.75: 14, 1.5: 7, 2: 5, 2.25: 9, 3: 9, 4: 8}
_ATEMPO_KURZ = 0.05  # Sekunden der Quelle; so viel behält `atempo` am Ende höchstens für sich
_RAND = 0.05  # Sekunden; um so viel ist der Ton oft länger als das Bild, ohne dass es auffällt
# FFmpeg nennt die Bildrate mit zwei Stellen. Nur bei Kinofilmen ist das zu ungenau: Alle vier Minuten ruckelte das Bild ein paar Sekunden lang
_GENAUE_RATE = {"23.98": 24000 / 1001, "47.95": 48000 / 1001}
_ZURUECK = (2.0, 10.0, 60.0, math.inf)  # Sekunden; so weit vorn sucht `_suche` nacheinander, wenn es kein Paket findet
_WEIT = 1e6  # Sekunden; hinter dem Ende jeder Datei
_LETZTE = 12  # Bilder; mehr als x264 und NVENC mit B-Bildern je umsortieren
_SPIEL = 0.0006  # Sekunden; Matroska rundet Bildzeiten auf Millisekunden
_MEISTE_BILDER = 1000.0  # je Sekunde; liegen drei Bilder ganz dicht beieinander, nennt eine Datei auch 90.000, und jede feste Rate füllte sie auf

# Höchstgröße
_RESERVE = 0.995  # ein Ergebnis gilt nur bis zu diesem Teil der Grenze als passend
_ANVISIERT = {"nvenc": 0.93, "amf": 0.9, "qsv": 0.9, "cpu": 0.97}  # zwei Durchgänge treffen genauer als die Grafikkarte
_MINDESTRATE = 100_000  # Bit je Sekunde für alles zusammen; die Seite rechnet in kern.js mit demselben Wert
_BEDARF_720P60 = 2_400_000  # ab hier sieht ein Spiel in H.264 bei 1280x720 und 60 Bildern ordentlich aus
_SEITEN = (1440, 1080, 720, 540, 480, 360, 240)  # kürzere Bildseite
_QMIN = 4  # so weit darf ein Bild unter die Stufe der Qualität: Einfaches füllt die Grenze nicht sinnlos auf
# (Gesamtrate ab, Tonrate); darüber gilt die Rate der Qualität
_TONSTUFEN = ((1_500_000, 128_000), (700_000, 96_000), (300_000, 64_000), (150_000, 48_000), (0, 32_000))

_FEHLT = Satz("Die Datei ist nicht mehr da.")
_UNLESBAR = Satz("Diese Datei lässt sich nicht lesen.")
_NUR_TON = Satz("Diese Datei enthält nur Ton. Bitte ein Tonformat wählen.")
_KEIN_TON = Satz("Dieses Video hat keinen Ton.")
_AUSSERHALB = Satz("Der gewählte Abschnitt liegt außerhalb der Datei.")
_OHNE_BILD = Satz("Im gewählten Abschnitt gibt es kein Bild.")
_OHNE_TON = Satz("Im gewählten Abschnitt gibt es keinen Ton.")
_LESERECHT = Satz("Die Datei darf nicht gelesen werden.")
_VOLL = Satz("Der Datenträger ist voll.")
_SCHREIBRECHT = Satz("In diesem Ordner darf nicht geschrieben werden.")
_NAME = Satz("Der Dateiname ist zu lang.")
_OHNE_FFMPEG = Satz("FFmpeg wurde nicht gefunden.")
_SONST = Satz("Das Umwandeln ist nicht gelungen.")
_KEIN_BILD = Satz("Das Bild ließ sich nicht speichern.")
_OHNE_LAENGE = Satz("Die Länge dieser Datei ist unbekannt. Eine Höchstgröße geht hier nicht.")
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Auftrag:
    id: str
    quelle: Path
    ordner: Path
    stamm: str
    format: str
    qualitaet: str = "mittel"
    anfang: float = 0.0
    ende: Optional[float] = None
    ausschnitt: str = "original"
    lautstaerke: int = 100
    groesse: int = 0
    stuecke: tuple[tuple[float, float], ...] = ()  # ersetzt `anfang` und `ende`: mehrere Stücke, zeitlich geordnet
    tempo: float = 1.0
    lage: float = 0.5  # wo der Ausschnitt sitzt: 0 ganz links oder oben, 1 ganz rechts oder unten
    blende: bool = False  # Bild und Ton am Anfang und Ende des Ergebnisses weich ein- und ausblenden
    stimmen: Optional[tuple[int, int]] = None  # Computerton und Mikrofon einzeln, 0 bis 150; nur bei Clips mit einzelnen Tonspuren, ersetzt `lautstaerke`
    quellen: tuple[Path, ...] = ()  # mehrere Clips in dieser Folge zu einem MP4; `quelle` ist dann der erste, sonst zählt nur `groesse`
    wasserzeichen: bool = False  # „made with Clipsel“ unten links in jedes Bild; zählt nur für Videos, die groß genug dafür sind
    # Je Stück (Tempo, Lautstärke in Prozent, Zoom als (x, y, Faktor) oder None); leer oder so viele wie Stücke. Zählt zusätzlich zu
    # `tempo` und `lautstaerke`, die für den ganzen Clip gelten
    eigen: tuple[tuple[float, int, Optional[tuple[float, float, float]]], ...] = ()
    texte: tuple["ebenen.Text", ...] = ()  # fertig gemalte Texte über dem Bild, Zeiten in der Quelle; Tonformate übergehen sie
    mit_egal: bool = True  # Lässt sich dort, wo der Auftrag herkommt, die Höchstgröße „Egal“ wählen? Nur für die Sätze, wenn es nicht passt


def eigen_geht(tempo: Any, laut: Any, zoom: Any) -> bool:
    """Ist das ein erlaubter Eintrag für `Auftrag.eigen`? Zahlen müssen es schon sein."""
    return (tempo in TEMPO and 0 <= laut <= 150 and laut % 5 == 0
            and (zoom is None or len(zoom) == 3 and 0 <= zoom[0] <= 1 and 0 <= zoom[1] <= 1 and 1 < zoom[2] <= 4))


@dataclass(frozen=True)
class _Plan:
    """Womit ein Versuch in die Höchstgröße passen soll."""
    menge: float  # Bildpunkte je Sekunde
    breite: int
    hoehe: int
    fps: Optional[float]  # None: Bildrate bleibt
    bild: int  # Bit je Sekunde
    ton: int


class _Scheitern(Exception):
    """Trägt den Satz für den Nutzer, noch deutsch: Der Text kann lange in der Liste stehen und wird erst beim Zeigen übersetzt."""


class _Abgebrochen(Exception):
    pass


class _TonFehlt(Exception):
    """FFmpeg gibt auf, weil die Tonspur im gewählten Abschnitt leer ist; das Bild geht ohne sie."""


class _ZuGross(Exception):
    """Die Grenze ist schon vor dem Ende erreicht; trägt die hochgerechnete Größe in Byte und den Fortschritt bis dahin."""

    def __init__(self, geschaetzt: float, anteil: float) -> None:
        super().__init__()
        self.geschaetzt, self.anteil = geschaetzt, anteil


def _flags() -> int:
    """Windows: kein aufblitzendes Konsolenfenster und das Spiel geht vor."""
    if sys.platform != "win32":
        return 0
    return subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS


def _frage(argumente: list[str], offen: tuple[int, ...] = ()) -> str:
    lauf = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin"] + argumente, capture_output=True, timeout=60,
                          creationflags=_flags(), pass_fds=offen)
    return lauf.stderr.decode("utf-8", "replace").replace("\r\n", "\n")


def _sekunden(text: str) -> float:
    h, m, s = text.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _kanaele(anordnung: str) -> int:
    """Zahl der Kanäle aus FFmpegs Namen dafür: „stereo“, „5.1(side)“, „2 channels (SL+SR)“, „ambisonic 1“ …"""
    zahl = re.match(r"(\d+) channels|ambisonic (\d+)|(\d+(?:\.\d+)+)", anordnung)
    if not zahl:
        return {"mono": 1, "hexagonal": 6, "octagonal": 8, "cube": 8, "hexadecagonal": 16}.get(anordnung, 4 if anordnung.startswith("quad") else 2)
    return int(zahl[1]) if zahl[1] else (int(zahl[2]) + 1) ** 2 if zahl[2] else sum(map(int, zahl[3].split(".")))


def _rate(name: str, rest: str) -> float:
    """„fps“, „tbr“ oder „tbn“ aus FFmpegs Zeile zur Videospur; 0: steht nicht da. „90k tbr“ passt nicht und sagt auch nichts."""
    wert = re.search(rf"([\d.]+) {name}\b", rest)
    return _GENAUE_RATE.get(wert[1], float(wert[1])) if wert else 0.0


def _plaetze(anzahl: int) -> str:
    """Filter, der den Kanälen der Reihe nach übliche Plätze gibt: Mit „SL+SR“ oder ganz ohne Angabe nimmt FFmpeg sie sonst nicht an."""
    paare = "FL+FR BL+BR SL+SR FLC+FRC TFL+TFR TBL+TBR WL+WR SDL+SDR TSL+TSR BFL+BFR DL+DR".split()
    return "channelmap=channel_layout=" + "+".join(paare[:anzahl // 2] + ["FC"] * (anzahl % 2))


def _mischung(anordnung: str) -> str:
    """Filter auf Stereo für alles, was FFmpeg nicht selbst mischen kann; sonst leer. Jeder Kanal außer dem Bass bleibt zu hören."""
    anzahl, namen = _kanaele(anordnung), re.search(r"channels \((.+)\)", anordnung)
    if anordnung == "binaural":
        return _plaetze(2)
    if anordnung.startswith("ambisonic"):  # nach links und rechts gerichtet: der ganze Raum und, was sich davon links und rechts unterscheidet
        return "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0-0.5*c1"
    if not namen:
        if " channels" not in anordnung or anzahl <= 8:
            return ""
        gleich = "+".join(f"{1 / math.sqrt(anzahl):.3f}*c{n}" for n in range(anzahl))  # niemand weiß, was wohin gehört
        return f"pan=stereo|c0={gleich}|c1={gleich}"
    if anzahl < 2:
        return ""
    # „FLC“ und „FRC“ liegen links und rechts von der Mitte, alle anderen sagen es am Ende
    seiten = {n: {"FLC": "L", "FRC": "R"}.get(name, name[-1]) for n, name in enumerate(namen[1].split("+")) if not name.startswith("LFE")}
    if not seiten:
        seiten = {0: ""}
    if len({s for s in seiten.values() if s in "LR"}) < 2 and not any(s not in "LR" for s in seiten.values()):
        seiten = dict.fromkeys(seiten, "")  # sonst bliebe eine Seite still
    vorn = {n for n, name in enumerate(namen[1].split("+")) if name in ("FL", "FR")}
    spuren = [{n: 1.0 if n in vorn else 0.707 for n, s in seiten.items() if s != fremd} for fremd in "RL"]
    laut = max(max(spur.values()) for spur in spuren)
    return _plaetze(anzahl) + ",pan=stereo" + "".join(f"|c{i}=" + "+".join(f"{w / laut:.3f}*c{n}" for n, w in spur.items()) for i, spur in enumerate(spuren))


def _untersuche(pfad: Path, offen: tuple[int, ...] = ()) -> Optional[dict[str, Any]]:
    """Liest die Angaben aus `ffmpeg -i` (unter Windows liegt kein ffprobe bei)."""
    eingabe = _QUELLE + ["-i", f"file:{pfad}"]
    try:
        if "\n" in str(pfad) and not offen:  # FFmpeg nennt den Namen: Nach dem Umbruch könnte darin eine erfundene Spur stehen
            with open(pfad, "rb") as datei:
                return _untersuche(Path(f"/dev/fd/{datei.fileno()}"), (datei.fileno(),))
        text = _frage(eingabe, offen)
        if not re.search(r"^Input #0, ", text, re.M):
            return None
        video: Optional[dict[str, Any]] = None
        ton: Optional[dict[str, Any]] = None
        strom: Optional[dict[str, Any]] = None
        toene: list[dict[str, Any]] = []
        for zeile in text.split("\n"):  # `splitlines` trennte auch an Zeichen, die in Metadaten stehen können
            # genau zwei Leerzeichen: Metadaten sind tiefer eingerückt und können so keine Spur vortäuschen
            kopf = re.match(r"  Stream #0:(\d+).*?: (Video|Audio): (\w+)(.*)", zeile)
            if kopf:
                strom = {"index": int(kopf[1]), "codec": kopf[3], "rest": kopf[4], "drehung": 0, "namen": set()}
                if kopf[2] == "Audio":
                    ton = ton or strom
                    toene.append(strom)
                elif "(attached pic)" not in kopf[4]:
                    video = video or strom
            elif zeile.startswith("  Stream #"):
                strom = None
            elif strom is not None:
                drehung = re.match(r" {6}.*rotation of (-?[\d.]+) degrees", zeile)
                if drehung:
                    strom["drehung"] = round(float(drehung[1]))
                name = re.match(r" {6}(?: {2})?(?:title|handler_name) *: (.*)", zeile, re.I)  # FFmpeg 7.1.6 rückt weiter ein
                if name:
                    strom["namen"].add(name[1].strip())
        if video is None and ton is None:
            return None
        treffer = re.search(r"^  Duration: (\d+:\d+:[\d.]+)(?:, start: (-?[\d.]+))?", text, re.M)
        if treffer:
            matroska = re.search(r"^Input #0, matroska", text, re.M) is not None
            dauer = ohne_beginn(_sekunden(treffer[1]), float(treffer[2] or 0), "matroska" if matroska else "")
        else:
            dauer = _suche_dauer(pfad, eingabe, video, ton, offen)
        anordnung = re.search(r" Hz, ([^,(]+(?:\([^)]*\))?)", ton["rest"]) if ton else None
        spuren = anordnung[1].strip() if anordnung else ""
        hertz = re.search(r"\b(\d+) Hz", ton["rest"]) if ton else None
        misch = _mischung(spuren)
        info: dict[str, Any] = {"art": "video" if video else "ton", "dauer": dauer, "breite": 0, "hoehe": 0,
                                "ton": ton is not None, "video_codec": video and video["codec"],
                                "ton_codec": ton and ton["codec"], "video_index": video and video["index"],
                                "ton_index": ton and ton["index"], "drehung": 0, "sar": 1.0, "fps": 0.0,
                                "yuv420p": False, "tbr": 0.0, "tbn": 0.0, "wechselnd": False, "hdr": "", "farbe": ("", ""),
                                "kanaele": _kanaele(spuren) if ton else 0, "misch": misch, "abtastrate": int(hertz[1]) if hertz else 48000,
                                "namenlos": re.fullmatch(r"(9|1\d|2[0-3]) channels", spuren) is not None,  # ab 24 fehlen `_plaetze` die Namen
                                "mono": re.match(r"(mono|1 channels)\b", spuren) is not None,
                                "surround": ton is not None and (misch != "" or re.match(r"(mono|stereo|downmix|[12] channels)\b", spuren) is None),
                                "vor_video": "", "vor_ton": "", "eingaben": 1, "einzeln": None, "einzelrate": 0, "pakete": {},
                                "strom": re.search(r"^Input #0, mpeg", text, re.M) is not None}  # Transport- oder Programmstrom
        if tonspuren.sind_einzeln([s["namen"] for s in toene]):
            raten = [re.search(r", (\d+) kb/s", s["rest"]) for s in toene[1:]]
            info["einzeln"] = toene[1]["index"], toene[2]["index"]
            info["einzelrate"] = sum(int(r[1]) * 1000 for r in raten if r)
        if video:
            rest = video["rest"]
            mass = re.search(r", (\d+)x(\d+)(?=[ ,\[]|$)", rest)
            if not mass:
                return None
            breite, hoehe = int(mass[1]), int(mass[2])
            sar = re.search(r"\bSAR (\d+):(\d+)", rest)
            if sar and int(sar[1]) and int(sar[2]):
                info["sar"] = int(sar[1]) / int(sar[2])
            if video["drehung"] % 180 == 90:
                breite, hoehe = hoehe, breite
                info["sar"] = 1 / info["sar"]
            info.update(breite=breite, hoehe=hoehe, drehung=video["drehung"], fps=_rate("fps", rest), tbr=_rate("tbr", rest), tbn=_rate("tbn", rest),
                        yuv420p=re.search(r", yuv420p[(,]", rest) is not None, hdr=hdr.filter_dazu(rest))
            info["wechselnd"] = 0 < info["fps"] < _bildrate(info) * 0.998
            farbe = re.search(r", \w+(?:\((?:(tv|pc)\b(?:, )?)?(\w+)?[^()]*\))?, \d+x\d+", rest)
            if farbe:
                info["farbe"] = (farbe[1] or "", farbe[2] or "")
        return info
    except (OSError, ValueError, subprocess.TimeoutExpired):
        _log.exception("Datei nicht lesbar: %s", pfad)
        return None


def _suche_dauer(pfad: Path, eingabe: list[str], video: Optional[dict[str, Any]], ton: Optional[dict[str, Any]], offen: tuple[int, ...]) -> float:
    """Länge einer Datei, die sie im Kopf nicht nennt, etwa aus dem Browser oder nach einem Absturz des Aufnahmeprogramms; 0: unbekannt."""
    # Ein Sprung weit hinter das Ende landet beim letzten Schlüsselbild. Ganz lesen dauert bei vielen Gigabyte Minuten
    beginn, dauer = time.monotonic(), 0.0
    for art, spur in (("video", video), ("ton", ton)):
        zeiten = sorted(_paketzeiten(pfad, {f"{art}_index": spur["index"], "strom": False}, _WEIT, _WEIT, art) or []) if spur else []
        if zeiten:  # das letzte Paket dauert so lange wie das davor
            dauer = max(dauer, zeiten[-1] + min(0.1, zeiten[-1] - zeiten[-2] if len(zeiten) > 1 else 0.0))
    if dauer > 0 or time.monotonic() - beginn > 50:  # so langsam wäre auch das Lesen am Stück
        return dauer
    try:
        zeiten = re.findall(r"time=(\d+:\d+:[\d.]+)", _frage(eingabe + ["-c", "copy", "-f", "null", "-"], offen))
    except subprocess.TimeoutExpired:
        return 0.0  # lesbar ist sie trotzdem
    return _sekunden(zeiten[-1]) if zeiten else 0.0


def lies(pfad: Path) -> Optional[dict[str, Any]]:
    info = _untersuche(pfad)
    felder = ("art", "dauer", "breite", "hoehe", "ton", "video_codec", "ton_codec")
    return info and {f: info[f] for f in felder}


def _ab(zeit: float) -> list[str]:
    """Sprung vor einer Eingabe. Am Anfang keiner: Auch „-ss 0“ springt, und das erste Bild eines Transportstroms kann dabei fehlen."""
    return ["-ss", f"{zeit:.6f}"] if zeit > 0 else []


def _hdr_filter(quelle: Path, info: dict[str, Any], ab: float) -> str:
    """Die Anpassung an SDR, wenn sie mit dieser Datei und diesem FFmpeg geht. Sonst leer: lieber blass als gar nicht."""
    if not info["hdr"]:
        return ""
    befehl = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"] + _ab(ab) + _QUELLE + [
        "-i", f"file:{quelle}", "-map", f"0:{info['video_index']}", "-vf", info["hdr"], "-frames:v", "1", "-f", "null", "-"]
    try:
        lauf = subprocess.run(befehl, capture_output=True, timeout=60, creationflags=_flags())
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if lauf.returncode != 0:
        _log.warning("HDR lässt sich nicht anpassen: %s", lauf.stderr[-300:].decode("utf-8", "replace").strip())
        return ""
    return info["hdr"]


def _zaehlt_grob(info: dict[str, Any]) -> bool:
    """AVI kennt nur ganze Bilder als Zeit, GIF nur Hundertstel."""
    return 0 < info.get("tbn", 0) < 1000


def _paketzeiten(quelle: Path, info: dict[str, Any], ab: float, dauer: float, spur: str) -> Optional[list[float]]:
    """Anzeigezeiten der Pakete einer Spur, vom Schlüsselbild vor `ab` an und `dauer` Sekunden weiter; None, wenn FFmpeg scheitert."""
    if _zaehlt_grob(info):  # Nach einem Sprung zwischen zwei Bilder rundet FFmpeg die Zeiten: lieber genau auf eines springen
        davor = math.floor(ab * info["tbn"] + 1e-3) / info["tbn"]
        ab, dauer = davor, dauer + ab - davor
    befehl = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"] + _ab(ab) + _QUELLE + [
        "-i", f"file:{quelle}", "-map", f"0:{info[f'{spur}_index']}", "-c", "copy", "-copypriorss", "1", "-t", f"{dauer:.6f}", "-f", "framecrc", "-"]
    if info["strom"]:  # siehe `_mitlesen`
        befehl += ["-map", "0:v?", "-map", "0:a?", "-c", "copy", "-t", f"{dauer:.6f}", "-f", "null", "-"]
    try:
        text = subprocess.run(befehl, capture_output=True, timeout=60, creationflags=_flags()).stdout.decode("ascii", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    takt = re.search(r"^#tb 0: (\d+)/(\d+)", text, re.M)
    if not takt:
        return None
    # FFmpeg zählt ab `ab`; die dritte Spalte ist die Anzeigezeit
    return [ab + int(z) * int(takt[1]) / int(takt[2]) for z in re.findall(r"^0, *-?\w+, *(-?\d+),", text, re.M)]


def _pakete(quelle: Path, info: dict[str, Any], ab: float, dauer: float, spur: str) -> Optional[list[float]]:
    """`_paketzeiten`, aber je Auftrag dieselbe Frage nur einmal: Jede startet ein eigenes FFmpeg, und vor einem Schnitt war es die Hälfte."""
    bekannt = info.setdefault("pakete", {})  # gehört zu dieser Datei; auch die Kopien von `info` teilen es sich
    zeiten = bekannt.get((ab, dauer, spur))
    if zeiten is None:
        zeiten = bekannt[ab, dauer, spur] = _paketzeiten(quelle, info, ab, dauer, spur)
    return zeiten


@functools.cache
def _vergisst_zeiten() -> bool:
    """FFmpeg 6 und älter. Ohne Nummer ist es selbst gebaut und damit neuer."""
    try:
        lauf = subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=15, stdin=subprocess.DEVNULL, creationflags=_flags())
    except (OSError, subprocess.TimeoutExpired):
        return False
    fassung = re.match(rb"ffmpeg version n?(\d)\.", lauf.stdout)
    return fassung is not None and int(fassung[1]) < 7


def _mitlesen(info: dict[str, Any], bild: bool, eingaben: int = 1) -> str:
    """Filter, die in einem Transportstrom auch die andere Spur lesen und verwerfen. FFmpeg 6 vergisst sonst nach einem Sprung, dass die
    Zeiten darin nicht bei null beginnen, und liegt oft 1,4 Sekunden daneben. Neuere brauchen das nicht: 7.1 stürzt daran oft ab oder verfälscht die Farben eines GIF."""
    if not info["strom"] or info["art"] != "video" or not info["ton"] or not _vergisst_zeiten():
        return ""
    return "".join(f"[{g}:{info['ton_index']}]anullsink;" if bild else f"[{g}:{info['video_index']}]nullsink;" for g in range(eingaben))


def _suche(quelle: Path, info: dict[str, Any], zeit: float, spur: str = "video") -> Optional[tuple[float, float]]:
    """(Stelle, von der an FFmpeg lesen muss, Zeit des letzten Pakets bis `zeit`). None: Bis dahin gibt es keines, oder es ließ sich
    nicht finden."""
    # In einem Transportstrom springt FFmpeg nicht zum Schlüsselbild davor, und alles bis zum nächsten fehlt: dann weiter vorn suchen
    for zurueck in (0.0,) + _ZURUECK:
        ab = max(0.0, zeit - zurueck)
        zeiten = _pakete(quelle, info, ab, zeit - ab + 0.1, spur)
        davor = [z for z in zeiten or [] if z <= zeit + _SPIEL]
        if davor and ab > 0 and zeiten[0] > zeit + _SPIEL:
            continue  # das Schlüsselbild kommt erst danach: Bilder davor hängen auch vom vorigen ab und ließen sich nicht dekodieren
        if davor or zeiten is None or ab <= 0:
            return (ab, max(0.0, max(davor))) if davor else None
    return None


def _zuletzt_da(quelle: Path, info: dict[str, Any], zeit: float, spur: str = "video") -> Optional[float]:
    gefunden = _suche(quelle, info, zeit, spur)
    return gefunden and gefunden[1]


def _sprung(quelle: Path, info: dict[str, Any], zeit: float) -> float:
    """Wohin FFmpeg springen muss, damit das Bild bei `zeit` dabei ist: fast immer genau dorthin, in einem Transportstrom weiter vor."""
    gefunden = _suche(quelle, info, zeit) if zeit > 0 else None
    return gefunden[0] if gefunden else zeit


def _sichtbar_seit(quelle: Path, info: dict[str, Any], zeit: float) -> float:
    """Zeit des Bildes, das bei `zeit` zu sehen ist: Bei variabler Bildrate kann es lange vorher gekommen sein."""
    da = _zuletzt_da(quelle, info, zeit)
    return zeit if da is None else da


def _beginnt_spaeter(quelle: Path, info: dict[str, Any], zeit: float) -> bool:
    """Kommt das erste Bild der Datei erst nach `zeit`? Ein paar Hundertstel zählen nicht, so viel Vorlauf hat oft der Ton."""
    return _zuletzt_da(quelle, info, zeit + _RAND) is None and _pakete(quelle, info, 0.0, zeit + _RAND, "video") == []


def _steht(quelle: Path, info: dict[str, Any], zeit: float) -> bool:
    """Ist um `zeit` länger dasselbe Bild zu sehen? Das gibt es nur bei variabler Bildrate. Auch wenn es eben erst kam: Als erstes fehlte
    es bis zum nächsten, und als letztes behielte es seine ganze Dauer, und das Ergebnis würde um sie zu lang."""
    if zeit - _sichtbar_seit(quelle, info, zeit) > 1.5 / _bildrate(info):
        return True
    danach = max(0.1, 2 / _bildrate(info))
    zeiten = _pakete(quelle, info, zeit, danach, "video") if zeit + danach < info["dauer"] else None
    return zeiten is not None and all(z < zeit + _SPIEL for z in zeiten)


def _lueckig(quelle: Path, info: dict[str, Any], ende: float) -> bool:
    """Liegen die letzten Bilder vor `ende` weiter auseinander als sonst? Eine Lücke mitten im Clip, etwa an der Naht nach einer
    Unterbrechung, zählt nicht."""
    ab = max(0.0, ende - max(0.5, 2 * _LETZTE / _bildrate(info)))
    zeiten = _pakete(quelle, info, ab, ende - ab, "video")
    letzte = sorted(z for z in zeiten or [] if z < ende)[-_LETZTE:]
    takt = 1.5 / _bildrate(info)
    return len(letzte) < _LETZTE or ende - letzte[-1] > max(_RAND, takt) + takt or any(b - a > takt for a, b in zip(letzte, letzte[1:]))


def _bild_endet_frueh(quelle: Path, info: dict[str, Any]) -> bool:
    """Läuft der Ton am Ende der Datei ohne Bild weiter? Gefragt sind die Pakete: Die Dauer im Kopf kann falsch sein."""
    if not info["ton"] or not info["dauer"]:
        return False
    takt = 1 / _bildrate(info)
    bild = _sichtbar_seit(quelle, info, info["dauer"]) + takt
    return info["dauer"] - bild > max(_RAND, takt / 2) and (_zuletzt_da(quelle, info, info["dauer"], "ton") or 0.0) > bild


def _gruppen(stuecke: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """Teilt die Stücke an den längsten Lücken auf mehrere Eingaben auf."""
    luecken = sorted(((stuecke[i][0] - stuecke[i - 1][1], i) for i in range(1, len(stuecke))), reverse=True)
    grenzen = sorted(i for luecke, i in luecken[:_MEISTE_EINGABEN - 1] if luecke > _SPRUNG)
    return [stuecke[von:bis] for von, bis in zip([0] + grenzen, grenzen + [len(stuecke)])]


def _atempo(tempo: float) -> str:
    """`atempo` verträgt 0,5 bis 2; darüber ließe es Ton aus, statt ihn zu raffen."""
    teile = []
    while not 0.5 <= tempo <= 2:
        teile.append(0.5 if tempo < 1 else 1.5 if tempo < 3 else 2)
        tempo /= teile[-1]
    return ",".join(f"atempo={t:g}" for t in teile + [tempo])


def _vorlauf(tempo: float) -> float:
    """So viele Sekunden der Quelle muss der Ton früher anfangen, damit er hinter `atempo` zum Bild passt."""
    return _ATEMPO_FRUEH[tempo] / 1000 * tempo if tempo != 1 else 0.0


def _tonstueck(von: float, bis: float, erstes: bool, letztes: bool, tempo: float = 1, laut: int = 100) -> str:
    """Filter für den Ton eines Stücks. Lücken und ein zu kurzer Ton werden mit Stille gefüllt, damit er genau so lang ist wie sein Bild."""
    dauer, fehlt = (bis - von) / tempo, 0.0
    if tempo != 1:  # Vorn und hinten etwas mehr nehmen, sonst stünde an jeder Naht eine hörbare Lücke. Was vor dem Anfang fehlt, bleibt Stille
        fehlt = max(0.0, _vorlauf(tempo) - von)
        von, bis = von - _vorlauf(tempo) + fehlt, bis + _ATEMPO_KURZ
    laenge = bis - von
    kette = [f"atrim={von:.6f}:{bis:.6f}", f"asetpts=PTS-{von:.6f}/TB", "aresample=async=1:first_pts=0",
             f"apad=whole_dur={laenge:.6f}", "asetpts=N/SR/TB",  # ganz ohne Ton gibt `apad` der Stille keine Zeit, daran scheitert `concat`
             f"atrim=end={laenge:.6f}"]
    if tempo != 1:  # nicht mit `adelay`: Davon kämen in FFmpeg 9 höchstens 2048 Abtastwerte Stille an, und der ganze Ton läge zu früh
        kette += [_atempo(tempo)] + ([f"asetpts=PTS+{fehlt / tempo:.6f}/TB,aresample=async=1:first_pts=0"] if fehlt else []) + [f"apad=whole_dur={dauer:.6f}", f"atrim=end={dauer:.6f}"]
    if laut != 100:
        kette.append(f"volume={laut / 100:g}")
    if not erstes:
        kette.append(f"afade=d={_BLENDE}")
    if not letztes:
        kette.append(f"afade=t=out:st={dauer - _BLENDE:.6f}:d={_BLENDE}")
    return ",".join(kette)


def _tonquelle(a: Auftrag, info: dict[str, Any], eingabe: int = 0) -> str:
    """Anfang der Filterkette für den Ton: die erste Spur, oder mit `a.stimmen` Computerton und Mikrofon neu gemischt."""
    if not a.stimmen:
        return f"[{eingabe}:{info['ton_index']}]"
    ketten = []
    for index, laut in zip(info["einzeln"], a.stimmen):
        if laut:
            # `amix` sieht nur auf die Zeiten seines ersten Eingangs: Lücken müssen vorher gefüllt sein, sonst verrutschte die eine Spur
            # gegen die andere
            ketten.append(f"[{eingabe}:{index}]aresample=async=1:min_hard_comp=0.01:first_pts=0,volume={laut / 100:g}")
    grenze = "alimiter=limit=0.95:level=0,"
    if len(ketten) == 1:
        return ketten[0] + "," + (grenze if max(a.stimmen) > 100 else "")
    namen = [f"[e{eingabe}{i}]" for i in range(2)]
    return ";".join(k + n for k, n in zip(ketten, namen)) + f";{''.join(namen)}amix=inputs=2:normalize=0,{grenze}"


def _bildrate(info: dict[str, Any]) -> float:
    """Feste Rate, die jedes Bild trifft. Bei variabler ist „fps“ nur ein Mittelwert; „tbr“ trifft die kürzesten Abstände, ist aber
    manchmal unsinnig groß. Unter zehn Bildern je Sekunde zählt ein Vielfaches, sonst läge jeder Schnitt weit daneben."""
    fps, tbr = min(info["fps"], _MEISTE_BILDER), info["tbr"]
    rate = tbr if tbr and fps * 0.99 <= tbr <= max(60.0, fps) * 1.01 else max(60.0, fps)
    return rate * math.ceil(10 / rate)


def _fuege(a: Auftrag, info: dict[str, Any], stuecke: list[tuple[float, float]], pruefe: Callable[[], None] = lambda: None) -> tuple[list[str], dict[str, Any]]:
    """(Eingaben, Angaben mit den Filtern davor) für mehrere Stücke, ein anderes Tempo, Eigenes je Stück, die Blende oder ein stehendes Bild am Rand.
    Bild und Ton bekommen ihre neue Zeit unabhängig voneinander, jedes Stück fängt in beiden genau an derselben Stelle an.
    `pruefe` wirft nach „Abbrechen“: In einer großen Datei ohne Verzeichnis dauert das Suchen vor jedem Stück lange."""
    gruppen, eingabe, bild, ton, nummer, ziel = _gruppen(stuecke), [], [], [], 0, 0.0
    zuletzt = 0.0
    mit_bild = a.format in VIDEO
    eigen = [(a.tempo * tempo, laut, zoom) for tempo, laut, zoom in a.eigen or ((1, 100, None),) * len(stuecke)]
    rate, zooms = _bildrate(info), []
    fps = min(rate * max(tempo for tempo, _, _ in eigen), max(60.0, rate))
    grob = _zaehlt_grob(info)
    for g, gruppe in enumerate(gruppen):
        ab, spaet = [], False
        # das erste Bild eines Stücks ist das, was dort schon zu sehen war, sonst stünde bis zum nächsten noch das vorige Stück
        for von, bis in gruppe:
            pruefe()
            bildzeit = _sichtbar_seit(a.quelle, info, von) if mit_bild and von > 0 else von
            ab.append(bildzeit if bildzeit >= zuletzt else von)  # es steht schon seit dem vorigen Stück
            zuletzt = bis
            spaet = spaet or info["art"] == "video" and _beginnt_spaeter(a.quelle, info, von)
        null = 0.0 if spaet else max(0.0, ab[0] - _SPIEL)  # Vor dem ersten Bild springt FFmpeg erst zu ihm, und der Ton bis dahin fehlte
        null = max(0.0, null - _vorlauf(eigen[nummer][0]))
        if grob:  # aus demselben Grund wie in `_paketzeiten`, sonst fehlte das erste Bild
            null = max(0.0, ab[0] - math.ceil((ab[0] - null) * info["tbn"]) / info["tbn"])
        null = _sprung(a.quelle, info, null) if mit_bild else null
        mehr = _ATEMPO_KURZ if eigen[nummer + len(gruppe) - 1][0] != 1 else 0
        eingabe += _ab(null) + ["-t", f"{gruppe[-1][1] + mehr - null:.6f}"] + _QUELLE + ["-i", f"file:{a.quelle}"]
        wann, zeit = [], []
        ton.append(_tonquelle(a, info, g) + (_plaetze(info["kanaele"]) + "," if info["namenlos"] else "")
                   + f"asplit={len(gruppe)}" + "".join(f"[s{nummer + i}]" for i in range(len(gruppe))))
        for i, (von, bis) in enumerate(gruppe):
            (tempo, laut, zoom), von, bis = eigen[nummer], von - null, bis - null
            erstes, danach = f"{max(0.0, ab[i] - null - _SPIEL):.6f}", f"{bis - _SPIEL:.6f}"
            wann.append(f"gte(t,{erstes})*lt(t,{danach})")
            # hinten offen: `setpts` rechnet auch das Ende des Stroms um, und danach richtet sich das letzte Bild
            drin = f"gte(T,{erstes})" + (f"*lt(T,{danach})" if i < len(gruppe) - 1 else "")
            zeit.append(f"{drin}*((max(T,{von:.6f})-{von:.6f})/{tempo:g}+{ziel:.6f})")
            ton.append(f"[s{nummer}]{_tonstueck(von, bis, nummer == 0, nummer == len(stuecke) - 1, tempo, laut)}[t{nummer}]")
            beginn, ziel, nummer = ziel, ziel + (bis - von) / tempo, nummer + 1
            if zoom:  # in Bildern gezählt und gerundet wie `fps`, sonst zeigte an der Naht ein Bild noch den falschen Ausschnitt
                zooms.append((*(math.floor(round(z, 6) * fps + 0.5) for z in (beginn, ziel)), zoom))
        bild.append(f"[{g}:{info['video_index']}]select='{'+'.join(wann)}',{'settb=AVTB,' if grob or any(z for _, _, z in eigen) else ''}"
                    f"setpts='round(({'+'.join(zeit)})/TB)'")
    dauer = ziel
    neu = {**info, "eingaben": len(gruppen), "zooms": zooms, "raffung": sum(bis - von for von, bis in stuecke) / dauer}
    # Immer eine feste Rate. Ohne `fps` rundet FFmpeg weiter auf die Bildrate der Quelle: Es lässt Bilder weg, oder jedes Stück bringt eins
    # zu viel mit, und das Bild hinkt dem Ton nach. Die Blende braucht auch dort Bilder, wo die Quelle nur ein stehendes hat. Und in FFmpeg 7.1
    # haben Bilder hinter `setpts` keine Dauer mehr: Das letzte wäre in einer MP4-Datei null Sekunden lang und nie zu sehen.
    neu["fps"], neu["wechselnd"] = fps, False
    # `interleave` meldet als Ende die Zeit des letzten Bildes, und eines von vor dem Anfang endet, wo es beginnt: `fps` ließe es weg
    bild[-1] += "," + verbinden.noch_ein_bild(neu["fps"])
    neu["vor_video"] = bild[0] + ","
    if len(gruppen) > 1:
        neu["vor_video"] = ";".join(f"{b}[g{g}]" for g, b in enumerate(bild)) + ";" + "".join(f"[g{g}]" for g in range(len(gruppen))) \
            + f"interleave=n={len(gruppen)},"
    # das letzte Bild steht bis zum genauen Ende; „pass“ rettet ein einziges aus einer Quelle ohne Bildrate
    neu["vor_video"] += f"fps={neu['fps']:g}:eof_action=pass,tpad=stop=-1:stop_mode=clone,trim=end={dauer - _SPIEL:.6f},"
    neu["vor_ton"] = ";".join(ton) + ";" + "".join(f"[t{i}]" for i in range(nummer)) + f"concat=n={nummer}:v=0:a=1,"
    if mit_bild:
        neu["vor_video"] = _mitlesen(info, True, len(gruppen)) + neu["vor_video"]
    else:
        neu["vor_ton"] = _mitlesen(info, False, len(gruppen)) + neu["vor_ton"]
    if a.blende:
        neu["blende"] = dauer  # das Bild blendet `_bildfilter` ganz am Schluss, erst dort steht die Bildrate fest
        weich = _blendzeit(dauer)
        neu["vor_ton"] += f"afade=d={weich:.6f},afade=t=out:st={dauer - weich:.6f}:d={weich:.6f},"
    return eingabe, neu


def _blendzeit(dauer: float) -> float:
    return min(_WEICH, dauer / 3)


def _ein_graph(argumente: list[str]) -> list[str]:
    """Fasst alle Filter für Bild und Ton zu einem Graphen zusammen, auch „-map 0:1 -af …“ und auch über mehrere Ausgaben hinweg. Mit
    zweien an derselben Eingabe bleibt FFmpeg 8.0 manchmal stehen, wenn eine Spur vor der anderen fertig ist."""
    ketten, rest, i = [], [], 0
    while i < len(argumente):
        if argumente[i] == "-filter_complex":
            ketten.append(argumente[i + 1])
            i += 2
        elif argumente[i] == "-map" and argumente[i + 2:i + 3] in (["-vf"], ["-af"]):
            name = f"[aus{len(ketten)}]"
            ketten.append(f"[{argumente[i + 1]}]{argumente[i + 3]}{name}")
            rest += ["-map", name]
            i += 4
        else:
            rest.append(argumente[i])
            i += 1
    if len(ketten) < 2:
        return argumente
    stelle = rest.index("-map")  # hinter den Eingaben
    return rest[:stelle] + ["-filter_complex", ";".join(ketten)] + rest[stelle:]


def _mit_zeichen(info: dict[str, Any], eingabe: list[str]) -> tuple[list[str], dict[str, Any]]:
    """(Eingaben, Angaben), mit denen `_bildfilter` das Wasserzeichen einsetzt. Es ist die letzte Eingabe, und zwei lassen sich nur in einem
    ganzen Graphen mischen, deshalb steht vor den Filtern immer eine Spur."""
    return eingabe + wasserzeichen.EINGABE, {**info, "zeichen": info["eingaben"], "eingaben": info["eingaben"] + 1,
                                             "vor_video": info["vor_video"] or f"[0:{info['video_index']}]"}


@contextmanager
def _mit_texten(a: Auftrag, info: dict[str, Any], eingabe: list[str]) -> Iterator[tuple[list[str], dict[str, Any]]]:
    """(Eingaben, Angaben), mit denen `_bildfilter` die Texte einsetzt. Ihre Bilder liegen so lange in einem eigenen Ordner neben dem Ergebnis."""
    if not a.texte:
        yield eingabe, info
        return
    ordner = a.ordner / f".{uuid.uuid4().hex}.teil"
    reste.in_arbeit.add(ordner.name)
    try:
        ordner.mkdir(mode=0o700)  # Die Texte gehen andere Konten nichts an, auch wenn der Clip-Ordner offen ist
        for n, text in enumerate(a.texte):
            (ordner / f"{n}.png").write_bytes(text.bild)
            eingabe = eingabe + ebenen.eingabe(ordner / f"{n}.png")
        yield eingabe, {**info, "texte": info["eingaben"], "eingaben": info["eingaben"] + len(a.texte),
                        "vor_video": info["vor_video"] or f"[0:{info['video_index']}]"}
    finally:
        if ordner.exists():
            _entferne_ordner(ordner)
        reste.in_arbeit.discard(ordner.name)


def _spur(info: dict[str, Any], art: str, teil: list[str]) -> list[str]:
    """Wählt die Spur „video“ oder „ton“ für die Ausgabe; vor den Filtern in `teil` stehen die der Stücke und des Tempos."""
    if art == "ton" and info["einzeln"]:
        teil = teil + ["-metadata:s:a:0", "title=", "-metadata:s:a:0", "handler_name="]  # im Ergebnis ist es eine Spur wie jede andere
    if not info[f"vor_{art}"]:
        return ["-map", f"0:{info[f'{art}_index']}"] + teil
    kette = "null" if art == "video" else "anull"
    if teil[:1] in (["-vf"], ["-af"]):
        kette, teil = teil[1], teil[2:]
    return ["-filter_complex", f"{info[f'vor_{art}']}{kette}[{art}]", "-map", f"[{art}]"] + teil


def _zuschnitt(a: Auftrag, info: dict[str, Any]) -> tuple[list[str], int, int]:
    """Filter bis zum gewählten Ausschnitt und dessen Maß in geraden Zahlen."""
    breite, hoehe, kette = info["breite"], info["hoehe"], []
    if abs(info["sar"] - 1) > 0.001:  # erst quadratische Bildpunkte, sonst stimmt kein Ausschnitt
        breite = max(2, round(breite * info["sar"] / 2) * 2)
        kette.append(f"scale={breite}:{hoehe},setsar=1")
    ziel = breite, hoehe
    if a.ausschnitt in _VERHAELTNIS:
        x, y = _VERHAELTNIS[a.ausschnitt]
        ziel = min(breite, hoehe * x // y), min(hoehe, breite * y // x)
    gerade = (max(2, ziel[0] // 2 * 2), max(2, ziel[1] // 2 * 2))
    # Platz zum Verschieben gibt es nur in einer Richtung; die Seite rechnet in bearbeiten.js genauso
    frei, achse = max((breite - gerade[0], "x"), (hoehe - gerade[1], "y"), key=lambda f: f[0])
    # Ohne Lageangabe schneidet crop mittig. Gerade Stellen, weil sich zwei Bildpunkte einen Farbwert teilen
    verschoben = a.ausschnitt in _VERHAELTNIS and a.lage != 0.5 and frei >= 2
    kette.append(f"crop={gerade[0]}:{gerade[1]}" + (f":{achse}={round(frei // 2 * a.lage) * 2}" if verschoben else ""))
    return kette, gerade[0], gerade[1]


def _vergroessert(zooms: list[tuple[int, int, tuple[float, float, float]]], breite: int, hoehe: int, fps: float) -> str:
    """Filter für den Zoom je Stück: (erstes Bild, Bild danach, (x, y, Faktor)). Der Punkt x, y bleibt stehen wie bei `transform-origin` in der
    Vorschau, das Maß bleibt. `zoompan` zählt die Bilder selbst und braucht deshalb eine feste Bildrate."""
    faktor, x, y = ("+".join(f"{wert:g}*gte(in,{ab})*lt(in,{bis})" for ab, bis, wert in werte) for werte in (
        [(ab, bis, z[2] - 1) for ab, bis, z in zooms], [(ab, bis, z[0]) for ab, bis, z in zooms], [(ab, bis, z[1]) for ab, bis, z in zooms]))
    return f"zoompan=z='1+{faktor}':x='iw*(1-1/zoom)*({x})':y='ih*(1-1/zoom)*({y})':d=1:fps={fps:g}:s={breite}x{hoehe}"


def _rahmen(a: Auftrag, teile: list[verbinden.Teil]) -> tuple[int, int]:
    """Bildmaß beim Zusammenfügen."""
    return verbinden.rahmen([(b, h, t.laenge) for t in teile for _, b, h in [_zuschnitt(a, t.info)]])


def _fps(rate: float, info: dict[str, Any]) -> str:
    """Filter für eine feste Bildrate. Er rundet am Ende, und von ein bis drei Bildern bliebe bei kleiner Rate keines; dann zählt
    auch ein angefangenes."""
    return f"fps={rate:g}" + (":eof_action=pass" if 0 < info.get("laenge", 0) * rate < 2 else "")


def _avi_rate(info: dict[str, Any]) -> float:
    """AVI kennt keine wechselnde Bildrate, und der Mittelwert ließe aus, was sich bewegt, sobald das Bild sonst viel steht."""
    return min(_bildrate(info) if info["wechselnd"] else info["fps"] or 30, 60)


def _bildfilter(a: Auftrag, info: dict[str, Any], plan: Optional[_Plan] = None) -> list[str]:
    kette, breite, hoehe = _zuschnitt(a, info)
    if info.get("bis") and info["bis"] > 1.5 / _bildrate(info):  # von noch weniger bliebe nichts
        kette.insert(0, f"trim=end={info['bis'] - _SPIEL:.6f}")
    sdr = [info["hdr"]] if info.get("hdr") else []  # erst nach dem Verkleinern, das Anpassen kostet je Bildpunkt viel
    if info.get("zooms"):
        kette += sdr + ["format=yuv420p", _vergroessert(info["zooms"], breite, hoehe, info["fps"])]  # mehr als 8 Bit kann `zoompan` nicht
        sdr = []
    rate = plan and plan.fps or info["fps"]
    if plan:
        if plan.fps:
            kette.append(_fps(plan.fps, info))
        if (plan.breite, plan.hoehe) != (breite, hoehe):
            kette.append(f"scale={plan.breite}:{plan.hoehe}")
        breite, hoehe = plan.breite, plan.hoehe
        kette += sdr + ["format=yuv420p"]
    elif a.format == "gif":
        grenze, rate = _GIF[QUALITAET.index(a.qualitaet)]
        ziel = min(grenze, breite)
        if a.qualitaet == "klein" and hoehe * ziel / breite > 720:
            ziel = int(breite * 720 / hoehe)
        kette += [_fps(rate, info), f"scale={ziel}:-1:flags=lanczos"] + sdr
        breite, hoehe = ziel, round(hoehe * ziel / breite)
    else:
        if a.qualitaet == "klein" and hoehe > 720:
            kette.append("scale=-2:720")
            breite, hoehe = round(breite * 720 / hoehe / 2) * 2, 720
        if a.format == "avi":
            rate = _avi_rate(info)
            kette.append(_fps(rate, info))  # mit „-r“ allein käme das Bild bis zu zwei Bilder später als der Ton
        kette += sdr + ["format=yuv420p"]
    fade = []
    if info.get("blende"):
        dauer, weich = info["blende"], _blendzeit(info["blende"])
        if a.format == "gif":
            kette.append("format=rgb24")  # sonst nimmt FFmpeg ein Format mit Deckkraft, und `fade` macht durchsichtig statt schwarz
        elif info["farbe"][0] == "pc":
            kette.insert(-1, "scale=out_range=tv")  # `fade` hält sonst 16 für Schwarz, ein dunkles Grau
        # schon das letzte Bild ist ganz schwarz; es beginnt bis zu anderthalb Bilder vor dem Ende, weil `fps` rundet. In ganzen
        # Bildern gerechnet, sonst rundet `fade` Beginn und Länge jeweils auf und wird nicht fertig
        spiel = 1.501 if rate == info["fps"] else 2.501  # eine kleinere Bildrate rundet ein zweites Mal
        schwarz = max(0, math.ceil(dauer * rate - spiel))
        anzahl = max(1, min(schwarz, math.floor(weich * rate)))
        fade.append(f"fade=d={weich:.6f},fade=t=out:st={max(0, schwarz - anzahl) / rate:.6f}:d={anzahl / rate:.6f}")
    if info.get("texte"):  # unter dem Wasserzeichen
        kette[-1] += ebenen.filter_dazu(a.texte, info["texte"], breite, hoehe, a.format == "gif", "bt709" if info.get("hdr") else info["farbe"][1])
    if info.get("zeichen"):  # erst hier steht das Maß fest, und blenden soll es mit dem Bild
        kette[-1] += wasserzeichen.filter_dazu(info["zeichen"], breite, hoehe, a.format == "gif")
    return kette + fade


def _stufen(breite: int, hoehe: int, fps: float) -> list[tuple[int, int, float]]:
    """Maße und Bildraten vom Original abwärts: erst kleiner, ab 720p auch weniger Bilder."""
    kurz, voll = min(breite, hoehe), min(fps, 60.0)
    seiten = [kurz] + [s for s in _SEITEN if s < kurz]
    stufen: list[tuple[int, int, float]] = []
    for s in seiten:
        mass = [max(2, round(x * s / kurz / 2) * 2) for x in (breite, hoehe)]
        raten = ([voll] if s >= 720 or s == kurz else []) + ([30.0] if s <= 720 else []) + ([15.0] if s == seiten[-1] else [])
        for rate in raten:
            stufe = (mass[0], mass[1], min(rate, voll))
            if stufe not in stufen:
                stufen.append(stufe)
    return stufen


def _bedarf(breite: int, hoehe: int, fps: float, format: str) -> float:
    """Bitrate, unter der ein Spiel sichtbar zerfällt. Mehr Bildpunkte und Bilder ähneln sich, der Bedarf wächst langsamer."""
    h264 = _BEDARF_720P60 * (breite * hoehe / (1280 * 720)) ** 0.75 * (fps / 60) ** 0.7
    return h264 * (0.7 if format == "webm" else 1.0)


def _plane(a: Auftrag, info: dict[str, Any], rate: float, quellrate: float,
           hoechstens: float = math.inf) -> _Plan:
    """Teilt `rate` (Bit je Sekunde) auf Ton und Bild auf und sucht die größte Stufe, die damit noch gut aussieht und nicht
    mehr als `hoechstens` Bildpunkte je Sekunde hat."""
    ton = 0
    if info["ton"] and a.lautstaerke > 0:
        codec = "opus" if a.format == "webm" else "aac"
        ton = int(_TONRATE[codec][QUALITAET.index(a.qualitaet)][:-1]) * 1000
        if rate < 4_000_000:
            ton = min(ton, next(t for grenze, t in _TONSTUFEN if rate >= grenze))
    _, breite, hoehe = _zuschnitt(a, info)
    if a.qualitaet == "klein" and hoehe > 720:
        breite, hoehe = max(2, round(breite * 720 / hoehe / 2) * 2), 720
    quellfps = info["fps"] or 60.0
    stufen = _stufen(breite, hoehe, quellfps)
    for nummer, (b, h, fps) in enumerate(stufen):
        bild = max(20_000, rate - ton - 3000 - 160 * fps)  # Rest: Verzeichnis der Datei, je Bild und je Tonpaket
        noetig = _bedarf(b, h, fps, a.format) * (0.6 if nummer == len(stufen) - 2 else 1.0)  # 15 Bilder sind das letzte Mittel
        # Kam schon die Quelle mit so wenig aus, braucht sie auch jetzt nicht kleiner zu werden
        if b * h * fps <= hoechstens and (bild >= noetig or (nummer == 0 and bild >= quellrate)):
            break
    return _Plan(b * h * fps, b, h, fps if fps < quellfps * 0.95 else None, int(bild), ton)


def _zu_lang(mb: int, mit_egal: bool = True) -> Satz:
    # Wortgleich in kern.js, dort steht der Satz schon vor dem Start
    minuten = mb * 8_000_000 // _MINDESTRATE // 60
    if mb < GROESSE[-1]:
        return Satz("Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide kürzer oder wähle eine größere Grenze.",
                    mb=mb, minuten=minuten)
    if not mit_egal:
        return Satz("Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide den Clip vorher kürzer.", mb=mb, minuten=minuten)
    return Satz("Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide kürzer oder wähle „Egal“.",
                mb=mb, minuten=minuten)


def _zu_schwierig(mb: int, mit_egal: bool = True) -> Satz:
    if mb < GROESSE[-1]:
        return Satz("Das Bild passt auch stark verkleinert nicht in {mb} MB. Schneide kürzer oder wähle eine größere Grenze.", mb=mb)
    if not mit_egal:
        return Satz("Das Bild passt auch stark verkleinert nicht in {mb} MB. Schneide den Clip vorher kürzer.", mb=mb)
    return Satz("Das Bild passt auch stark verkleinert nicht in {mb} MB. Schneide kürzer oder wähle „Egal“.", mb=mb)


def _tonteil(a: Auftrag, info: dict[str, Any], rate: int = 0) -> list[str]:
    """`rate` in Bit je Sekunde ersetzt die Rate der Qualität."""
    stufe = QUALITAET.index(a.qualitaet)
    # MP3 und Co. können kein Surround; bei sehr kleiner Rate klingt eine Spur besser als zwei
    ganz = a.format == "wav" or a.format == "flac" and info["kanaele"] <= 8  # mehr fasst FLAC nicht
    mischt = info["surround"] and not ganz
    filter_ = [f"atrim=end={info['bis']:.6f}"] if info.get("bis") else []
    if a.format == "avi" and not info["vor_ton"]:
        # AVI kennt keinen späteren Beginn, der Ton käme sonst vor dem Bild. Und eine Spur ganz ohne Ton können Abspieler nicht lesen
        filter_.append("aresample=async=1:first_pts=0,apad=whole_dur=0.1,asetpts=N/SR/TB")
    if mischt:  # Zusammen sind die Kanäle bis zu 2,4-mal so laut wie erlaubt: als Kommazahlen mischen, danach begrenzen
        filter_ += ["aformat=sample_fmts=fltp", info["misch"]] if info["misch"] else ["aresample=internal_sample_fmt=fltp", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
    if a.lautstaerke != 100:
        filter_.append(f"volume={a.lautstaerke / 100}")
    if a.lautstaerke > 100 or mischt or any(laut > 100 for _, laut, _ in a.eigen):
        filter_.append("alimiter=limit=0.95:level=0")
    if a.format not in ("flac", "wav"):
        if rate and rate <= 48_000 and not info["mono"]:
            filter_.append("pan=mono|c0=0.5*c0+0.5*c1")  # FFmpeg selbst nähme je 0,71, das übersteuert
        filter_.append("aformat=channel_layouts=mono|stereo")
    teil = ["-af", ",".join(filter_)] if filter_ else []
    if a.format in ("mp4", "mkv", "mov", "m4a"):
        return teil + ["-c:a", "aac", "-b:a", str(rate or _TONRATE["aac"][stufe])]
    if a.format in ("webm", "opus"):
        return teil + ["-c:a", "libopus", "-b:a", str(rate or _TONRATE["opus"][stufe])]
    if a.format in ("avi", "mp3"):
        # AVI fasst je Block nur so viel, wie zu üblichen Abtastraten passt. Sonst zählt jeder Block doppelt, und der Ton zerfällt
        return teil + ["-c:a", "libmp3lame", "-b:a", _TONRATE["mp3"][stufe]] + (["-ar", "48000"] if a.format == "avi" else [])
    if a.format == "ogg":
        return teil + ["-c:a", "libvorbis", "-q:a", _VORBIS[stufe]]
    if a.format == "flac":
        return teil + ["-c:a", "flac"]
    # Ab 4 GB stimmt die Länge in einer gewöhnlichen WAV-Datei nicht mehr, FFmpeg meldet das nicht als Fehler. Nur dann RF64: Das kennt nicht jeder
    gross = info.get("laenge", 0) * info["abtastrate"] * info["kanaele"] * 2 > _WAV_BIS
    return teil + ["-c:a", "pcm_s16le"] + (["-rf64", "always"] if gross else [])


def _andere_karte(karte: str, stufe: int, plan: Optional[_Plan] = None) -> list[str]:
    """Encoder und Güte für AMF (AMD) oder Quick Sync (Intel); mit `plan` zählt die Bitrate, wie in `_videoteil_begrenzt`."""
    rate = ["-b:v", str(plan.bild), "-maxrate", str(plan.bild * 3 // 2), "-bufsize", str(plan.bild * 2)] if plan else []
    if karte == "amf":
        quality, qp = _AMF[stufe]
        teil = ["-c:v", "h264_amf", "-usage", "transcoding", "-quality", quality]
        teil += ["-rc", "vbr_peak"] if plan else ["-rc", "cqp", "-qp_i", qp, "-qp_p", qp]
    else:
        preset, qp = _QSV[stufe]
        teil = ["-c:v", "h264_qsv", "-preset", preset]
        teil += [] if plan else ["-global_quality", qp]
    return teil + rate + (["-qmin", str(int(qp) - _QMIN)] if plan else []) + ["-bf", "0"]


def grafikkarte_da() -> bool:
    """Gibt es hier einen Encoder der Grafikkarte? Probiert ihn aus, dauert also."""
    return aufnahme.nvenc_da() or any(map(_karte_taugt, _GESUCHT))


def _karte_taugt(karte: str) -> bool:
    """Kodiert ein paar Bilder auf beide Arten, wie sie nachher gebraucht werden."""
    for plan in (None, _Plan(0, 640, 360, None, 1_000_000, 0)):
        befehl = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=0.5",
                  "-vf", "format=yuv420p"] + _andere_karte(karte, 1, plan) + ["-f", "null", "-"]
        try:
            lauf = probiere(befehl, 15, NEBENHER)
        except (OSError, subprocess.TimeoutExpired) as fehler:
            _log.info("%s geht nicht: %s", karte, fehler)
            return False
        if lauf.returncode != 0:
            _log.info("%s geht nicht: %s", karte, lauf.stderr[-300:].decode("utf-8", "replace").strip())
            return False
    return True


def _ohne_b(info: dict[str, Any], plan: Optional[_Plan] = None) -> list[str]:
    """Bei wechselnder Bildrate keine B-Bilder: Stehen am Ende einzelne Bilder lange (`_lueckig`), rechnet FFmpeg die Länge für MP4 sonst
    nach der Reihenfolge des Dekodierens aus, und die letzten Bilder fehlen. Sonst bleiben sie, ohne sie wird die Datei ein Fünftel größer."""
    return ["-bf", "0"] if info.get("wechselnd") and not (plan and plan.fps) else []


def _videoteil(a: Auftrag, info: dict[str, Any], karte: str) -> list[str]:
    """`karte`: „nvenc“, „amf“, „qsv“ oder leer für den Prozessor."""
    stufe = QUALITAET.index(a.qualitaet)
    teil = ["-vf", ",".join(_bildfilter(a, info))]
    if a.format == "webm":
        crf, tempo = _VP9[stufe]
        teil += ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", crf, "-deadline", "good", "-cpu-used", tempo, "-row-mt", "1"]
    elif a.format == "avi":
        teil += ["-c:v", "mpeg4", "-q:v", _MPEG4[stufe], "-r", str(_avi_rate(info))]
    elif karte in _ANDERE_KARTEN:
        teil += _andere_karte(karte, stufe)
    elif karte:
        preset, cq = _NVENC[stufe]
        teil += ["-c:v", "h264_nvenc", "-preset", preset, "-rc", "vbr", "-cq", cq, "-b:v", "0"] + _ohne_b(info)
    else:
        preset, crf = _X264[stufe]
        teil += ["-c:v", "libx264", "-preset", preset, "-crf", crf] + _ohne_b(info)
    if a.format != "avi":
        teil += ["-fps_mode", "vfr"]  # sonst verdoppelt FFmpeg bei variabler Rate massenhaft Bilder
    return teil


def _videoteil_begrenzt(a: Auftrag, info: dict[str, Any], plan: _Plan, karte: str) -> list[str]:
    """Feste mittlere Bitrate; die Qualität ist nur noch die Obergrenze, damit Einfaches kleiner bleibt."""
    stufe = QUALITAET.index(a.qualitaet)
    teil = ["-vf", ",".join(_bildfilter(a, info, plan)), "-fps_mode", "vfr"]
    if a.format == "webm":
        crf, tempo = _VP9[stufe]
        return teil + ["-c:v", "libvpx-vp9", "-b:v", str(plan.bild), "-crf", crf, "-deadline", "good", "-cpu-used", tempo,
                       "-row-mt", "1"]
    if karte in _ANDERE_KARTEN:
        return teil + _andere_karte(karte, stufe, plan)
    if karte:
        preset, cq = _NVENC[stufe]
        return teil + ["-c:v", "h264_nvenc", "-preset", preset, "-rc", "vbr", "-multipass", "fullres", "-spatial-aq", "1",
                       "-b:v", str(plan.bild), "-maxrate", str(plan.bild * 3 // 2), "-bufsize", str(plan.bild * 2),
                       "-qmin", str(int(cq) - _QMIN)] + _ohne_b(info, plan)
    # ratetol: sonst liegt x264 auch mit zwei Durchgängen bis zu fünf Prozent daneben
    return teil + ["-c:v", "libx264", "-preset", "medium", "-b:v", str(plan.bild), "-x264-params", "ratetol=0.1",
                   "-qmin", str(int(_X264[stufe][1]) - _QMIN)] + _ohne_b(info, plan)


def _kopierbar(a: Auftrag, info: dict[str, Any], geschnitten: bool) -> bool:
    if geschnitten or a.ausschnitt != "original" or a.lautstaerke != 100 or a.stimmen or a.qualitaet == "klein" or a.wasserzeichen or a.texte:
        return False
    bild, ton = _KOPIE[a.format]
    if a.format in TON:
        return info["ton_codec"] == ton
    if info["video_codec"] != bild or (info["ton"] and info["ton_codec"] != ton):
        return False
    gerade = info["breite"] % 2 == 0 and info["hoehe"] % 2 == 0
    return a.format == "gif" or (info["yuv420p"] and gerade and info["drehung"] == 0)


def _halte_fest(a: Auftrag) -> Path:
    """Speichert das Bild, das bei `a.anfang` zu sehen ist, als PNG."""
    if not a.quelle.is_file():
        raise _Scheitern(_FEHLT)
    if not shutil.which("ffmpeg"):
        raise _Scheitern(_OHNE_FFMPEG)
    info = _untersuche(a.quelle)
    if info is None or info["art"] != "video":
        raise _Scheitern(_UNLESBAR)
    ab = max(0.0, _sichtbar_seit(a.quelle, info, max(0.0, a.anfang)) - _SPIEL)
    sprung = _sprung(a.quelle, info, ab)
    sdr = _hdr_filter(a.quelle, info, sprung)
    lege_clipordner(a.ordner)
    teil = a.ordner / f".{uuid.uuid4().hex}.teil"
    try:
        zuschnitt, breite, hoehe = _zuschnitt(a, info)
        if a.eigen and a.eigen[0][2]:  # derselbe Ausschnitt wie in `_vergroessert`
            x, y, faktor = a.eigen[0][2]
            zuschnitt.append(f"crop=iw/{faktor:g}:ih/{faktor:g}:(iw-ow)*{x:g}:(ih-oh)*{y:g},scale={breite}:{hoehe},setsar=1")
        kette = _mitlesen(info, True) + f"[0:{info['video_index']}]" + ",".join(zuschnitt + ([sdr] if sdr else []) + ["format=rgb24"])
        with _mit_texten(a, info, _ab(sprung) + _QUELLE + ["-i", f"file:{a.quelle}"]) as (eingabe, mit):
            if a.texte:
                kette += ebenen.filter_dazu(a.texte, mit["texte"], breite, hoehe, rgb=True, immer=True)
            befehl = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"] + eingabe + (["-ss", f"{ab - sprung:.6f}"] if sprung < ab else []) + [
                "-filter_complex", kette + "[bild]", "-map", "[bild]", "-frames:v", "1", "-c:v", "png", "-f", "image2", "-update", "1", f"file:{teil}"]
            lauf = subprocess.run(befehl, capture_output=True, timeout=60, creationflags=_flags())
        if lauf.returncode != 0 or not teil.exists() or teil.stat().st_size == 0:
            meldung = lauf.stderr.decode("utf-8", "replace").strip()
            _log.error("Standbild gescheitert: %s", meldung)
            satz = _satz(meldung)
            raise _Scheitern(_FEHLT if not a.quelle.exists() else _KEIN_BILD if satz == _SONST else satz)
        return _lege_ab(teil, a.ordner, a.stamm, "png")
    except subprocess.TimeoutExpired:
        raise _Scheitern(_KEIN_BILD) from None
    finally:
        aufnahme.entferne(teil)


def _ausgabe(a: Auftrag, ziel: Path, kopiert: int = 0) -> list[str]:
    """`kopiert`: So viele Bytes kommen unverändert hinein. Bei vielen Gigabyte schriebe FFmpeg für „faststart“ alles ein zweites Mal,
    und so lange stünde der Balken bei 100 %."""
    fest = ["-movflags", "+faststart"] if a.format in ("mp4", "mov", "m4a") and kopiert < aufnahme.FASTSTART_BIS else []
    return ["-map_chapters", "-1"] + fest + ["-f", _MUXER.get(a.format, a.format), "-y", f"file:{ziel}"]


def _leere_spuren(meldung: str) -> list[str]:
    """„v“ und „a“ für jede Spur, zu der im Abschnitt nichts kam. Lehnt der Encoder selbst ab, etwa NVENC ein Bild unter 146 × 50, steht
    dasselbe noch einmal darunter: Das liegt nicht am Abschnitt, und der nächste Encoder soll es versuchen."""
    if "Error while opening encoder" in meldung:
        return []
    return re.findall(r"\[([av])ost#[^\n]*Could not open encoder before EOF", meldung)  # so sagt es FFmpeg ab 7


def _satz(meldung: str) -> str:
    if "No space left on device" in meldung or "Disk quota exceeded" in meldung:
        return _VOLL
    if "Permission denied" in meldung or "Read-only file system" in meldung:
        return _SCHREIBRECHT
    return _SONST


def _satz_os(fehler: OSError) -> str:
    if aufnahme.ist_voll(fehler):
        return _VOLL
    if fehler.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return _SCHREIBRECHT
    if fehler.errno == errno.ENAMETOOLONG:
        return _NAME
    return _SONST


def _lege_ab(teil: Path, ordner: Path, stamm: str, endung: str) -> Path:
    """Gibt der fertigen Teildatei einen freien Namen, ohne je etwas zu überschreiben."""
    for n in itertools.count(1):
        ziel = ordner / (f"{stamm}.{endung}" if n == 1 else f"{stamm} ({n}).{endung}")
        try:
            os.link(teil, ziel)  # scheitert, wenn es die Datei inzwischen gibt
            return ziel
        except FileExistsError:
            continue
        except OSError:  # Dateisystem ohne harte Links
            try:
                os.close(os.open(ziel, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))  # Namen sichern
            except FileExistsError:
                continue
            try:
                os.replace(teil, ziel)
            except OSError:
                ziel.unlink(missing_ok=True)
                raise
            return ziel
    raise AssertionError("unerreichbar")


def _entferne_ordner(ordner: Path) -> None:
    try:
        for datei in list(ordner.iterdir()):
            aufnahme.entferne(datei)
        ordner.rmdir()
    except OSError:
        _log.error("Zwischenordner ließ sich nicht löschen: %s", ordner)


def _quellgroesse(a: Auftrag, info: dict[str, Any]) -> int:
    """Ungefähr ohne Computerton und Mikrofon als eigene Spuren: Die kommen nie ins Ergebnis."""
    return a.quelle.stat().st_size - int(info["einzelrate"] / 8 * info["dauer"])


def _grenze(a: Auftrag) -> int:
    return int(a.groesse * 1_000_000 * _RESERVE)


def _pruefe_laenge(a: Auftrag, laenge: float, quellrate: float) -> None:
    if a.groesse * 8_000_000 / laenge < min(_MINDESTRATE, quellrate):
        raise _Scheitern(_zu_lang(a.groesse, a.mit_egal))


def _job() -> Any:
    """Windows-Auftragsobjekt: Alles darin endet, sobald dieses Programm endet, auch nach einem Absturz."""
    import ctypes
    from ctypes import wintypes as w

    from .windows.win32 import dll, funktion

    class Grenzen(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("zeit_prozess", ctypes.c_int64), ("zeit_job", ctypes.c_int64), ("flags", w.DWORD),
                    ("min_satz", ctypes.c_size_t), ("max_satz", ctypes.c_size_t), ("prozesse", w.DWORD),
                    ("kerne", ctypes.c_size_t), ("vorrang", w.DWORD), ("klasse", w.DWORD),
                    ("zaehler", ctypes.c_uint64 * 6), ("speicher", ctypes.c_size_t * 4)]

    kernel = dll("kernel32")
    neu = funktion(kernel, "CreateJobObjectW", w.HANDLE, ctypes.c_void_p, w.LPCWSTR)
    setze = funktion(kernel, "SetInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
    nimm = funktion(kernel, "AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
    job = neu(None, None)
    grenzen = Grenzen(flags=0x2000)  # KILL_ON_JOB_CLOSE
    if not job or not setze(job, 9, ctypes.byref(grenzen), ctypes.sizeof(grenzen)):
        _log.warning("Kein Auftragsobjekt: FFmpeg könnte das Programm überleben")
        return None
    return lambda prozess: nimm(job, int(prozess._handle))


class Umwandler:
    def __init__(self, melde: Callable[[str, dict], None]) -> None:
        self._melde = melde
        self._nvenc: Optional[bool] = None
        self._ohne_karte = math.inf  # wann die letzte Suche ohne Grafikkarte ausging; unendlich: keine erfolglose Suche
        self._aufgeraeumt: set[Path] = set()
        self._andere: Optional[str] = None  # geprüfte Karte ohne NVENC, leer: keine
        self._anteil = 0.0  # zuletzt gemeldet; nur im eigenen Thread
        self._nimm = _job() if sys.platform == "win32" else None
        self._bedingung = threading.Condition()
        # alles Folgende nur unter der Bedingung anfassen
        self._wartende: "deque[Auftrag]" = deque()
        self._laufend: Optional[str] = None
        self._abbruch = False
        self._prozess: Optional["subprocess.Popen[bytes]"] = None
        self._beendet = False
        self._boten: list[threading.Thread] = []
        self._thread = threading.Thread(target=self._lauf, name="umwandler", daemon=True)
        self._thread.start()

    def starte(self, auftrag: Auftrag, vorn: bool = False) -> None:
        """`vorn`: vor allen, die noch warten."""
        with self._bedingung:
            if not self._beendet:
                (self._wartende.appendleft if vorn else self._wartende.append)(auftrag)
                self._bedingung.notify()

    def halte_fest(self, auftrag: Auftrag) -> None:
        """Speichert das Bild bei `anfang` als PNG, auch während ein langer Auftrag läuft; Format und Ende zählen nicht."""
        def arbeit() -> None:
            self._sende(*self._erledige(auftrag, _halte_fest))
        with self._bedingung:
            if not self._beendet:
                self._starte_boten(threading.Thread(target=arbeit, name="standbild"))

    def brich_ab(self, id: str) -> None:
        with self._bedingung:
            if self._laufend == id:
                self._halte()
                return
            for auftrag in self._wartende:
                if auftrag.id == id:
                    self._wartende.remove(auftrag)
                    self._melde_abgebrochen(id)
                    return

    def beende(self) -> None:
        with self._bedingung:
            self._beendet = True
            while self._wartende:
                self._melde_abgebrochen(self._wartende.popleft().id)
            if self._laufend is not None:
                self._halte()
            self._bedingung.notify()
        self._thread.join()
        for bote in self._boten:
            bote.join()

    def _halte(self) -> None:
        """Bittet FFmpeg mit „q“ aufzuhören; wer nicht hört, wird beendet. Nur unter der Bedingung rufen."""
        self._abbruch = True
        prozess = self._prozess
        if prozess is None or prozess.poll() is not None:
            return
        try:
            assert prozess.stdin is not None
            prozess.stdin.write(b"q")
        except (OSError, ValueError):
            pass  # schon am Ende
        wecker = threading.Timer(2.0, prozess.kill)
        wecker.daemon = True
        wecker.start()

    def _melde_abgebrochen(self, id: str) -> None:
        # in eigenem Thread: `melde` soll nie im Thread des Aufrufers zurückschlagen
        self._starte_boten(threading.Thread(target=self._sende, args=("abgebrochen", {"id": id})))

    def _starte_boten(self, bote: threading.Thread) -> None:
        self._boten = [b for b in self._boten if b.is_alive()] + [bote]
        bote.start()

    def _sende(self, ereignis: str, daten: dict[str, Any]) -> None:
        try:
            self._melde(ereignis, daten)
        except Exception:  # fremder Rückruf
            _log.exception("melde(%s) ist gescheitert", ereignis)

    def _lauf(self) -> None:
        while True:
            with self._bedingung:
                while not self._wartende and not self._beendet:
                    self._bedingung.wait()
                if not self._wartende:
                    return
                auftrag = self._wartende.popleft()
                self._laufend, self._abbruch = auftrag.id, False
            self._anteil = 0.0
            if auftrag.ordner not in self._aufgeraeumt:
                self._aufgeraeumt.add(auftrag.ordner)
                reste.raeume(auftrag.ordner)
            ereignis, daten = self._erledige(auftrag, self._wandle)
            with self._bedingung:
                self._laufend = None
            self._sende(ereignis, daten)

    @staticmethod
    def _erledige(auftrag: Auftrag, arbeit: Callable[[Auftrag], Path]) -> tuple[str, dict[str, Any]]:
        text = _SONST
        try:
            return "fertig", {"id": auftrag.id, "pfad": arbeit(auftrag)}
        except _Abgebrochen:
            return "abgebrochen", {"id": auftrag.id}
        except _Scheitern as fehler:
            text = fehler.args[0]
        except OSError as fehler:
            _log.exception("Umwandeln gescheitert")
            text = _satz_os(fehler)
        except Exception:  # der Thread darf an keinem Auftrag sterben
            _log.exception("Umwandeln gescheitert")
        return "gescheitert", {"id": auftrag.id, "text": text, "quellen": auftrag.quellen or (auftrag.quelle,)}

    def _pruefe_abbruch(self) -> None:
        if self._abbruch:
            raise _Abgebrochen

    def _verbinde(self, a: Auftrag) -> Path:
        """Mehrere Clips zu einem MP4. Jeder kommt für sich dran, zuletzt hängt FFmpeg alles aneinander."""
        if a.format != "mp4" or a.qualitaet not in QUALITAET or a.groesse not in GROESSE or not 2 <= len(a.quellen) <= verbinden.MEISTE:
            raise _Scheitern(_SONST)
        if not shutil.which("ffmpeg"):
            raise _Scheitern(_OHNE_FFMPEG)
        self._sende("laeuft", {"id": a.id, "anteil": 0.0})
        lege_clipordner(a.ordner)
        arbeit = a.ordner / f".{uuid.uuid4().hex}.teil"  # hier statt bei den temporären Dateien: Die liegen unter Linux oft im Arbeitsspeicher
        arbeit.mkdir()
        reste.in_arbeit.add(arbeit.name)
        try:
            groessen = [q.stat().st_size if q.exists() else 0 for q in a.quellen]
            stellen = [_GELESEN * sum(groessen[:n]) / max(1, sum(groessen)) for n in range(len(groessen) + 1)]
            teile = [self._lies_teil(a, q, arbeit, stellen[n], stellen[n + 1]) for n, q in enumerate(a.quellen)]
            teile[0] = replace(teile[0], von=0.0)  # nur an einer Naht soll kein Bild fehlen
            laenge = sum(t.laenge for t in teile)
            if a.groesse:
                _pruefe_laenge(a, laenge, sum(q.stat().st_size for q in a.quellen) * 8 / laenge)
            if a.wasserzeichen and not wasserzeichen.lage(*_rahmen(a, teile)):
                a = replace(a, wasserzeichen=False)
            ganz = arbeit / "ganz.mp4"
            # Mit Höchstgröße kommt das Wasserzeichen erst beim Verkleinern dazu: So ist es nur einmal da und danach noch groß genug
            self._haenge_an(replace(a, wasserzeichen=a.wasserzeichen and not a.groesse), teile, arbeit, ganz, 0.4 if a.groesse else 1.0)
            if a.groesse:
                for rest in arbeit.iterdir():
                    if rest != ganz:
                        aufnahme.entferne(rest)
                info, klein = _untersuche(ganz), arbeit / "klein.mp4"
                if info is None:
                    raise _Scheitern(_SONST)
                eingabe = _QUELLE + ["-i", f"file:{ganz}"]
                if a.wasserzeichen:
                    eingabe, info = _mit_zeichen(info, eingabe)
                self._begrenze(replace(a, quelle=ganz, quellen=()), info, eingabe, klein, laenge, False, self._anteil)
                ganz = klein
            self._pruefe_abbruch()
            return _lege_ab(ganz, a.ordner, a.stamm, a.format)
        finally:
            _entferne_ordner(arbeit)
            reste.in_arbeit.discard(arbeit.name)

    def _lies_teil(self, a: Auftrag, pfad: Path, arbeit: Path, beginn: float, bis_hier: float) -> verbinden.Teil:
        """Liest jedes Paket der Bilder: Nur so stehen Anfang und Ende genau fest und ob sich die Bilder unverändert anhängen lassen."""
        self._pruefe_abbruch()
        unlesbar = _Scheitern(Satz("„{name}“ lässt sich nicht lesen.", name=pfad.name))
        try:
            with open(pfad, "rb"):
                pass
        except FileNotFoundError:
            raise _Scheitern(Satz("„{name}“ ist nicht mehr da.", name=pfad.name)) from None
        except OSError:
            raise unlesbar from None
        info = _untersuche(pfad)
        if info is None or info["art"] != "video":
            raise unlesbar
        info["hdr"] = _hdr_filter(pfad, info, 0.0)
        pakete, erstes = arbeit / "pakete.txt", arbeit / "erstes.h264"
        kopie = ["-map", f"0:{info['video_index']}", "-c", "copy"]
        befehl = _QUELLE + ["-i", f"file:{pfad}"] + kopie + ["-f", "framecrc", "-y", f"file:{pakete}"]
        h264 = info["video_codec"] == "h264"
        if h264:
            befehl += kopie + ["-frames:v", "1", "-bsf:v", "h264_mp4toannexb", "-f", "h264", "-y", f"file:{erstes}"]
        try:
            self._ffmpeg(a, befehl, info["dauer"], beginn, bis_hier)
        except _Scheitern as fehler:
            raise unlesbar if str(fehler) == _SONST else fehler
        gelesen = self._lies_pakete(pakete, 1 / _bildrate(info))
        if gelesen is None:
            raise unlesbar
        von, bis = verbinden.grenzen(gelesen, info["dauer"])
        return verbinden.Teil(pfad, info, gelesen, h264 and verbinden.beginnt_neu(erstes.read_bytes()), von, bis)

    def _haenge_an(self, a: Auftrag, teile: list[verbinden.Teil], arbeit: Path, ziel: Path, bis: float) -> None:
        """Wie `_kodiere`: Bilder unverändert übernehmen, mit der Grafikkarte, auf der CPU. Ein Encoder macht immer alle Clips,
        nur dann passen sie aneinander."""
        wege: list[str] = []
        if not a.wasserzeichen and verbinden.kopierbar(teile):
            if shutil.disk_usage(a.ordner).free < sum(q.stat().st_size for q in a.quellen):
                raise _Scheitern(_VOLL)
            wege.append("kopie")
        karte = self._karte(a)
        for weg in wege + ([karte] if karte else []) + ["cpu"]:
            try:
                self._haenge_so_an(a, teile, weg, arbeit, ziel, bis)
                return
            except _Scheitern as fehler:
                if weg == "cpu" or str(fehler) != _SONST:
                    raise
                self._karte_scheitert(weg)

    def _haenge_so_an(self, a: Auftrag, teile: list[verbinden.Teil], weg: str, arbeit: Path, ziel: Path, bis: float) -> None:
        """Die Bilder jedes Clips werden eine eigene Datei oder bleiben, wo sie sind. Der Ton wird eine einzige lange Spur und erst am
        Schluss kodiert: Sonst brächte jede Naht die Stille mit, mit der AAC beginnt, und Bild und Ton liefen auseinander."""
        beginn, zuschnitte, rahmen = self._anteil, [_zuschnitt(a, t.info) for t in teile], _rahmen(a, teile)
        rate = verbinden.bildrate(_bildrate(t.info) for t in teile)
        anzahl = verbinden.bilder(teile, rate)
        laengen = [t.laenge for t in teile] if weg == "kopie" else [n / rate for n in anzahl]
        stellen = [sum(laengen[:n]) for n in range(len(teile) + 1)]
        # Kopiert steckt die Arbeit im letzten Schritt: Er schreibt alles und kodiert den Ton
        balken = [beginn + (bis - beginn) * (0.25 if weg == "kopie" else 0.9) * s / stellen[-1] for s in stellen]
        # Die Lage der Farbpunkte lässt sich mit Filtern nicht löschen; ist sie verschieden, wären es auch die Angaben im Bildstrom
        gleich = ["-bsf:v", "h264_metadata=chroma_sample_loc_type=0"] if any(t.info["video_codec"] != "h264" for t in teile) else []
        mit_ton = any(t.info["ton"] for t in teile)
        spur, stueck, dateien = arbeit / "ton.pcm", arbeit / "stueck.pcm", []
        with open(spur, "wb") as ton:
            for n, t in enumerate(teile):
                befehl: list[str] = []
                eingabe, info = _QUELLE + ["-i", f"file:{t.pfad}"], t.info
                if weg != "kopie":
                    vorn, *mass = zuschnitte[n]
                    dateien.append(arbeit / f"{n}.mp4")
                    if a.wasserzeichen:
                        eingabe, info = _mit_zeichen(info, eingabe)
                    zeichen = wasserzeichen.filter_dazu(info["zeichen"], *rahmen) if a.wasserzeichen else ""
                    filter_ = verbinden.bildfilter(vorn, (mass[0], mass[1]), rahmen, t.info, t.von, rate, anzahl[n], zeichen)
                    befehl += _spur(info, "video", ["-vf", filter_] + _videoteil(a, t.info | {"wechselnd": False}, "" if weg == "cpu" else weg)[2:]) \
                        + gleich + ["-f", "mp4", "-y", f"file:{dateien[n]}"]
                if t.info["ton"]:
                    kette = (_plaetze(t.info["kanaele"]) + "," if t.info["namenlos"] else "") + _tonstueck(t.von, t.von + laengen[n], n == 0, n == len(teile) - 1)
                    # FFmpeg selbst machte aus einer Tonspur zwei, die um 3 dB leiser sind
                    kette += (",pan=stereo|c0=c0|c1=c0" if t.info["mono"] else t.info["misch"] and "," + t.info["misch"]) + ",aformat=channel_layouts=stereo"
                    befehl += ["-map", f"0:{t.info['ton_index']}", "-af", kette, "-c:a", "pcm_s16le", "-ar", str(verbinden.TONRATE),
                               "-f", "s16le", "-y", f"file:{stueck}"]
                if befehl:
                    self._ffmpeg(a, eingabe + befehl, laengen[n], balken[n], balken[n + 1])
                if t.info["ton"]:
                    with open(stueck, "rb") as neu:
                        shutil.copyfileobj(neu, ton, 1 << 20)
                if mit_ton:  # auf den Abtastwert genau so lang wie das Bild, fehlender Ton wird Stille
                    ton.truncate(round(stellen[n + 1] * verbinden.TONRATE) * verbinden.TONBYTES)
                    ton.seek(0, os.SEEK_END)
        if weg == "kopie":
            versatz = verbinden.versatz(teile) + [stellen[-1]]
            eintraege = [(t.pfad, versatz[n + 1] - versatz[n]) for n, t in enumerate(teile)]
        else:
            eintraege = list(zip(dateien, laengen))
        folge = arbeit / "folge.txt"
        folge.write_bytes(verbinden.liste(eintraege))
        # copyts: Sonst rückte FFmpeg alle Bilder um den Vorlauf von AAC nach hinten, den Clips mit eigener Tonspur mitbringen
        befehl = ["-copyts"] + _QUELLE[:3] + ["concat," + _QUELLE[3], "-f", "concat", "-safe", "0", "-i", f"file:{folge}"]
        if mit_ton:
            befehl += ["-f", "s16le", "-ar", str(verbinden.TONRATE), "-ac", "2", "-i", f"file:{spur}"]
        bild, pakete = ["-map", f"0:{teile[0].info['video_index'] if weg == 'kopie' else 0}", "-c:v", "copy"], arbeit / "pakete.txt"
        befehl += bild
        befehl += (["-map", "1:0"] + _tonteil(a, teile[0].info | {"mono": False, "surround": False}) if mit_ton else []) \
            + _ausgabe(a, ziel, sum(p.stat().st_size for p, _ in eintraege))
        self._ffmpeg(a, befehl + bild + ["-f", "framecrc", "-y", f"file:{pakete}"], stellen[-1], balken[-1], bis)
        # Nachzählen: Lässt sich etwa ein Clip nicht mehr öffnen, meldet FFmpeg das nicht als Fehler
        ist, soll = self._lies_pakete(pakete, 1 / rate), sum(t.pakete.anzahl for t in teile) if weg == "kopie" else sum(anzahl)
        if ist is None or ist.anzahl != soll or (weg == "kopie" and not ist.sauber):
            _log.error("Zusammengefügt (%s) stimmen die Bilder nicht: %s, erwartet %d", weg, ist, soll)
            raise _Scheitern(_SONST)

    @staticmethod
    def _lies_pakete(datei: Path, takt: float) -> Optional[verbinden.Pakete]:
        with open(datei, encoding="ascii", errors="replace") as zeilen:
            return verbinden.lies_pakete(zeilen, takt)

    def _wandle(self, a: Auftrag) -> Path:
        if a.quellen:
            return self._verbinde(a)
        if (a.format not in VIDEO + TON or a.qualitaet not in QUALITAET or a.groesse not in GROESSE
                or (a.groesse and a.format not in MIT_GROESSE) or a.tempo not in TEMPO or len(a.stuecke) > MEISTE_STUECKE or not 0 <= a.lage <= 1
                or (a.eigen and len(a.eigen) != max(1, len(a.stuecke))) or not all(eigen_geht(*e) for e in a.eigen)):
            raise _Scheitern(_SONST)
        try:
            with open(a.quelle, "rb"):
                pass
        except FileNotFoundError:
            raise _Scheitern(_FEHLT) from None
        except PermissionError:
            raise _Scheitern(_LESERECHT) from None
        except OSError:
            raise _Scheitern(_UNLESBAR) from None
        if not shutil.which("ffmpeg"):
            raise _Scheitern(_OHNE_FFMPEG)
        self._sende("laeuft", {"id": a.id, "anteil": 0.0})  # sonst hieße es noch „Wartet“, bis FFmpeg das erste Bild fertig hat
        info = _untersuche(a.quelle)
        self._pruefe_abbruch()
        if info is None:
            raise _Scheitern(_UNLESBAR)
        if a.format in VIDEO and info["art"] == "ton":
            raise _Scheitern(_NUR_TON)
        if a.format in TON and not info["ton"]:
            raise _Scheitern(_KEIN_TON)
        if a.stimmen:
            if not info["einzeln"]:
                raise _Scheitern(_SONST)
            if a.stimmen == (100, 100) or not any(a.stimmen):  # unverändert ist es die fertige Mischung, ganz ohne beide bleibt nichts
                a = replace(a, stimmen=None, lautstaerke=max(a.stimmen))
            else:
                a, info["vor_ton"] = replace(a, lautstaerke=100), _tonquelle(a, info)
        if a.wasserzeichen and (a.format in TON or not wasserzeichen.lage(*_zuschnitt(a, info)[1:])):
            a = replace(a, wasserzeichen=False)  # dann darf auch weiter nur kopiert werden

        dauer = info["dauer"]
        drin = [not dauer or von < dauer - _TOLERANZ for von, _ in a.stuecke]
        stuecke = [(max(0.0, von), min(bis, dauer or bis)) for von, bis in itertools.compress(a.stuecke, drin)]
        if a.stuecke:
            a = replace(a, eigen=tuple(itertools.compress(a.eigen, drin)))
        if a.stuecke and not stuecke:
            raise _Scheitern(_AUSSERHALB)
        anfang, ende = (max(0.0, a.anfang), a.ende) if not stuecke else (stuecke[0][0], stuecke[-1][1])
        ende = ende if ende is not None and (not dauer or ende < dauer - _TOLERANZ) else None
        laenge = (ende if ende is not None else dauer) - anfang
        if (dauer and anfang >= dauer) or (ende is not None and laenge <= 0):
            raise _Scheitern(_AUSSERHALB)
        if a.texte:
            bleibt = stuecke if len(stuecke) > 1 else [(anfang, anfang + laenge if laenge > 0 else math.inf)]
            tempi = [a.tempo * e[0] for e in a.eigen] or [a.tempo] * len(bleibt)
            a = replace(a, texte=ebenen.im_ergebnis(a.texte, [(von, bis, tempo) for (von, bis), tempo in zip(bleibt, tempi)]) if a.format in VIDEO else ())
        schnitt = _ab(anfang)
        if ende is not None:
            schnitt += ["-t", f"{laenge:.6f}"]
        sprung = anfang
        if a.format in VIDEO:
            sprung = _sprung(a.quelle, info, anfang)
            info["hdr"] = _hdr_filter(a.quelle, info, sprung)
        eingabe = schnitt + _QUELLE + ["-i", f"file:{a.quelle}"]
        geschnitten = bool(schnitt)
        # Ohne `_fuege` fehlte ein Bild, das am Anfang oder Ende schon steht, und FFmpeg nähme dafür welche von hinter dem Ende
        steht = bool(schnitt) and a.format in VIDEO and laenge > 0 and len(stuecke) < 2 and any(
            _steht(a.quelle, info, z) for z in (anfang, ende) if z)
        # Nach einem Sprung vor das erste Bild fehlte der Ton bis dahin, und FFmpeg zählt die Länge erst ab diesem Bild
        if schnitt and laenge > 0 and info["art"] == "video" and _beginnt_spaeter(a.quelle, info, anfang):
            if a.format in VIDEO and ende is not None and _beginnt_spaeter(a.quelle, info, ende):
                raise _Scheitern(_OHNE_BILD)
            steht = True
        steht = steht or bool(schnitt) and laenge > 0 and (info["strom"] or sprung < anfang)  # siehe `_sprung` und `_mitlesen`
        if not steht and a.format in VIDEO and ende is None and laenge > 0 and len(stuecke) < 2 and _bild_endet_frueh(a.quelle, info):
            # Das letzte Bild bleibt bis zum Ende des Tons stehen. Nur eine bloße Kopie bleibt, wie die Quelle ist
            steht = not _kopierbar(a, info, geschnitten) or a.groesse > 0 and _quellgroesse(a, info) > _grenze(a)
        # Texte brauchen die feste Bildrate daraus, sonst kämen und gingen sie in einem stehenden Bild erst mit dem nächsten
        if len(stuecke) > 1 or a.tempo != 1 or a.blende or a.eigen or a.texte or steht:
            if laenge <= 0:
                raise _Scheitern(_SONST)  # ohne Ende lässt sich nichts zusammenfügen
            stuecke = stuecke if len(stuecke) > 1 else [(anfang, anfang + laenge)]
            eingabe, info = _fuege(a, info, stuecke, self._pruefe_abbruch)
            laenge, geschnitten = sum(bis - von for von, bis in stuecke) / info["raffung"], True
            self._pruefe_abbruch()
        elif ende is not None:
            # „-t“ zählt je Spur ab ihrem ersten Bild oder Ton. Beginnt sie erst nach dem Schnitt, käme sonst noch etwas von hinter dem Ende dazu
            info["bis"] = laenge
        if a.wasserzeichen:
            eingabe, info = _mit_zeichen(info, eingabe)
        if info["wechselnd"] and a.format in ("mp4", "mkv", "mov"):  # nach `_fuege` nie
            info["wechselnd"] = laenge <= 0 or _lueckig(a.quelle, info, anfang + laenge)

        lege_clipordner(a.ordner)
        teil = a.ordner / f".{uuid.uuid4().hex}.teil"
        os.close(os.open(teil, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
        reste.in_arbeit.add(teil.name)
        try:
            mache = self._begrenze if a.groesse else self._kodiere
            with _mit_texten(a, info, eingabe) as (eingabe, info):
                try:
                    mache(a, info, eingabe, teil, laenge, geschnitten)
                except _TonFehlt:
                    mache(a, {**info, "ton": False}, eingabe, teil, laenge, geschnitten)
            self._pruefe_abbruch()
            if teil.stat().st_size == 0:
                raise _Scheitern(_SONST)
            return _lege_ab(teil, a.ordner, a.stamm, a.format)
        finally:
            aufnahme.entferne(teil)
            reste.in_arbeit.discard(teil.name)

    def _kodiere(self, a: Auftrag, info: dict[str, Any], eingabe: list[str], teil: Path, laenge: float,
                 geschnitten: bool) -> None:
        """Probiert der Reihe nach: nur kopieren, mit der Grafikkarte, auf der CPU."""
        info = {**info, "laenge": laenge}
        versuche: list[str] = []
        if _kopierbar(a, info, geschnitten):
            versuche.append("kopie")
        karte = self._karte(a)
        if karte:
            versuche.append(karte)
        versuche.append("cpu")
        for versuch in versuche:
            try:
                if versuch == "cpu" and a.format == "gif":
                    self._gif(a, info, eingabe, teil, laenge)
                else:
                    kopiert = a.quelle.stat().st_size if versuch == "kopie" and a.quelle.exists() else 0
                    self._ffmpeg(a, eingabe + self._spuren(a, info, versuch) + _ausgabe(a, teil, kopiert), laenge, self._anteil)
                return
            except _Scheitern as fehler:
                if versuch == versuche[-1] or str(fehler) != _SONST or not a.quelle.exists():
                    raise
                self._karte_scheitert(versuch)

    def _karte(self, a: Auftrag) -> str:
        """Welche Grafikkarte kodiert, leer: keine. Eine gefundene bleibt; ohne wird ab und zu neu gesucht, denn sie kann nur gerade
        belegt gewesen sein, etwa durch ein Spiel oder einen neuen Treiber."""
        if a.format not in ("mp4", "mkv", "mov"):
            return ""
        if time.monotonic() - self._ohne_karte >= _NEU_SUCHEN:
            self._nvenc = self._nvenc or None
            self._andere = self._andere or None
        if self._nvenc is None:
            self._nvenc = aufnahme.nvenc_da()
        if self._nvenc:
            return "nvenc"
        if self._andere is None:
            self._andere = next((k for k in _GESUCHT if _karte_taugt(k)), "")
            self._ohne_karte = math.inf if self._andere else time.monotonic()
        return self._andere

    def _karte_scheitert(self, karte: str) -> None:
        if karte in _ANDERE_KARTEN:
            _log.warning("%s ist gescheitert, der Prozessor übernimmt", karte)
            self._andere = None  # vor dem nächsten Auftrag neu prüfen

    def _begrenze(self, a: Auftrag, info: dict[str, Any], eingabe: list[str], teil: Path, laenge: float,
                  geschnitten: bool, von: float = 0.0) -> None:
        """Wie `_kodiere`, aber das Ergebnis bleibt unter `a.groesse`: Bitrate berechnen, messen, notfalls kleiner noch einmal.
        `von`: So weit ist der Balken schon."""
        info = {**info, "laenge": laenge}
        grenze = _grenze(a)
        quelle = _quellgroesse(a, info)
        if quelle <= grenze and _kopierbar(a, info, geschnitten):
            try:
                self._ffmpeg(a, eingabe + self._spuren(a, info, "kopie") + _ausgabe(a, teil), laenge, von)
                if teil.stat().st_size <= grenze:
                    return
            except _Scheitern as fehler:
                if str(fehler) != _SONST or not a.quelle.exists():
                    raise
        if laenge <= 0:
            raise _Scheitern(_OHNE_LAENGE)
        quellrate = quelle * 8 / info["dauer"] * info.get("raffung", 1) if info["dauer"] else math.inf
        _pruefe_laenge(a, laenge, quellrate)
        # Die Grafikkarte darf zweimal danebenliegen, danach übernimmt der Prozessor, der die Größe genauer trifft
        karte = self._karte(a)
        wege = ([karte] * 2 if karte else []) + ["cpu"] * 3
        faktor, hoechstens, gescheitert = 1.0, math.inf, False
        for nummer, weg in enumerate(wege):
            if weg != "cpu" and gescheitert:
                continue  # sie kann es nicht, ein zweiter Lauf kostet nur Zeit
            if nummer and weg != wege[nummer - 1]:
                faktor, hoechstens = 1.0, math.inf
            plan = _plane(a, info, grenze * 8 / laenge * _ANVISIERT[weg] * faktor, quellrate, hoechstens)
            bis = von + (1 - von) * 0.9  # lässt Platz für einen weiteren Versuch, der Balken läuft nie zurück
            try:
                self._versuche(a, info, eingabe, teil, laenge, plan, weg, von, bis, grenze)
                groesse: float = teil.stat().st_size
            except _ZuGross as fehler:
                groesse, bis = fehler.geschaetzt, fehler.anteil
            except _Scheitern as fehler:
                if weg == "cpu" or str(fehler) != _SONST or not a.quelle.exists():
                    raise
                self._karte_scheitert(weg)
                gescheitert, von = True, self._anteil
                continue
            if groesse <= grenze:
                return
            _log.info("%s mit %s wurde %d Byte groß, erlaubt sind %d", weg, plan, groesse, grenze)
            zuviel = groesse / grenze
            faktor *= max(0.8, 0.97 / zuviel)
            # Knapp daneben, obwohl viel Platz ist: Die Karte trifft kurze Clips ungenau. Dann reicht weniger Bitrate, halb so viele Bilder wären schade
            knapp = (not nummer or weg != wege[nummer - 1]) and zuviel <= 1.2 \
                and plan.bild >= 2 * _bedarf(plan.breite, plan.hoehe, plan.fps or info["fps"] or 60.0, a.format)
            if not knapp and (zuviel > 1.05 or nummer):  # am Anschlag hilft nur ein kleineres Bild; die Schätzung ist oft zu hoch, daher die Wurzel
                hoechstens = plan.menge * 0.99 / math.sqrt(zuviel)
            von = bis
        raise _Scheitern(_zu_schwierig(a.groesse, a.mit_egal))

    def _versuche(self, a: Auftrag, info: dict[str, Any], eingabe: list[str], teil: Path, laenge: float, plan: _Plan,
                  weg: str, von: float, bis: float, grenze: int) -> None:
        bild = _spur(info, "video", _videoteil_begrenzt(a, info, plan, "" if weg == "cpu" else weg))
        ton = _spur(info, "ton", _tonteil(a, info, plan.ton)) if plan.ton else []
        if weg != "cpu":
            self._ffmpeg(a, eingabe + bild + ton + _ausgabe(a, teil), laenge, von, bis, grenze)
            return
        # Zwei Durchgänge: Der erste ist schnell und ohne Ton, danach verteilt der Encoder die Bits dorthin, wo sich viel bewegt
        mitte = von + (bis - von) * (0.15 if a.format == "webm" else 0.35)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ordner:
            log = ["-passlogfile", str(Path(ordner) / "bild")]
            erster = eingabe + bild
            if a.format == "webm":
                graph, rest = (bild[1], bild[4:]) if bild[0] == "-filter_complex" else (f"[{bild[1]}]{bild[3]}[video]", bild[4:])
                erster = eingabe + ["-filter_complex", f"{graph};[video]split[bild][alle];[alle]{_ZAEHLER}"] + _ZAEHLT + ["-map", "[bild]"] + rest
            self._ffmpeg(a, erster + ["-pass", "1"] + log + ["-f", "null", "-"], laenge, von, mitte)
            for datei in Path(ordner).glob("bild-1.*"):  # die Nummer der Ausgabe; der zweite Durchgang sucht unter 0
                datei.rename(datei.with_stem("bild-0"))
            self._ffmpeg(a, eingabe + bild + ["-pass", "2"] + log + ton + _ausgabe(a, teil), laenge, mitte, bis, grenze)

    def _spuren(self, a: Auftrag, info: dict[str, Any], versuch: str) -> list[str]:
        teil: list[str] = []
        if a.format in VIDEO:
            kodiert = ["-c:v", "copy"] if versuch == "kopie" else _videoteil(a, info, "" if versuch == "cpu" else versuch)
            teil += _spur(info, "video", kodiert)
        if a.format != "gif" and info["ton"] and (a.format in TON or a.lautstaerke > 0):
            teil += _spur(info, "ton", ["-c:a", "copy"] if versuch == "kopie" else _tonteil(a, info))
        return teil

    def _gif(self, a: Auftrag, info: dict[str, Any], eingabe: list[str], teil: Path, laenge: float) -> None:
        # Zwei Läufe: in einem gemeinsamen Filter läge das ganze Video im Arbeitsspeicher
        kette = ",".join(_bildfilter(a, info))
        vorn = info["vor_video"] or f"[0:{info['video_index']}]"
        with tempfile.TemporaryDirectory() as ordner:
            palette = f"file:{Path(ordner) / 'palette.png'}"
            # „diff“ zählt eine Farbe erst, wenn sie wieder verschwindet: Das grüne Bild dahinter rettet die des letzten
            # Vorweg ein leeres Bild, das die Farben gleich überschreiben: Manche Fassungen warten mit allem, bis jede Ausgabe begonnen hat.
            # Seine Zeit liegt weit hinten: FFmpeg 7.1 holt sonst kein gezähltes Bild ab, bevor die Farben fertig sind, und der Balken steht
            spaet = "" if "nullsink;" in vorn else ",setpts=(N+1)*1e6/TB"  # beides zusammen verdirbt die Farben
            farben = f"{vorn}{kette},split[alle],format=bgra,tpad=stop=1:color=lime,palettegen=stats_mode=diff,setsar=1[palette];" \
                f"color=s=16x16:r=1:d=1,format=bgra,setsar=1{spaet}[leer];[leer][palette]concat[farben];" \
                f"[alle]{_ZAEHLER}"
            self._ffmpeg(a, eingabe + ["-filter_complex", farben] + _ZAEHLT
                         + ["-map", "[farben]", "-fps_mode", "passthrough", "-update", "1", "-y", palette], laenge, 0.0, 0.5)
            self._ffmpeg(a, eingabe + ["-i", palette, "-filter_complex",
                                       f"{vorn}{kette}[v];[v][{info['eingaben']}:v]paletteuse=dither=bayer:bayer_scale=3[aus]",
                                       "-map", "[aus]"] + _ausgabe(a, teil), laenge, 0.5)

    def _ffmpeg(self, a: Auftrag, argumente: list[str], laenge: float, von: float = 0.0, bis: float = 1.0,
                grenze: int = 0) -> None:
        """Ein FFmpeg-Lauf mit Fortschritt zwischen `von` und `bis`; `laenge` 0 meldet keinen, `grenze` in Byte bricht ab."""
        befehl = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
                  "-stats_period", str(_TAKT)] + _ein_graph(argumente)
        if sys.platform != "win32":
            if shutil.which("nice"):
                befehl = ["nice", "-n", "10"] + befehl
            befehl = mit_uns(befehl)
        # Hängt ihr Treiber, meldet FFmpeg weiter jede Viertelsekunde denselben Stand
        geduld = _STILLSTAND if {"h264_amf", "h264_qsv"}.intersection(argumente) else math.inf
        gemeldet, stelle, mit_zeit = 0.0, 0.0, False
        zaehlt = "[zaehlt]" in argumente
        woran, je_s = (b"frame", _ZAEHLT_JE_S) if zaehlt else (b"out_time_us", 1e6)
        zuletzt = bewegt = time.monotonic()
        stand: dict[bytes, bytes] = {}
        with tempfile.TemporaryFile() as fehler:
            with self._bedingung:
                self._pruefe_abbruch()
                prozess = subprocess.Popen(befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=fehler,
                                           bufsize=0, creationflags=_flags())
                self._prozess = prozess
            try:
                if self._nimm:
                    self._nimm(prozess)
                assert prozess.stdout is not None
                for zeile in prozess.stdout:
                    schluessel, _, wert = zeile.strip().partition(b"=")
                    jetzt = time.monotonic()
                    if schluessel in (b"frame", b"total_size", b"out_time_us") and stand.get(schluessel) != wert:
                        stand[schluessel], bewegt = wert, jetzt
                    if jetzt - zuletzt > _STILLSTAND / 6:
                        bewegt = jetzt  # auch FFmpeg selbst stand, etwa im Ruhezustand
                    zuletzt = jetzt
                    if jetzt - bewegt > geduld:
                        _log.error("FFmpeg kommt nicht mehr voran")
                        raise _Scheitern(_SONST)
                    if schluessel == b"out_time_us" and wert not in (b"N/A", b"0"):  # eine leere FLAC-Datei endet bei 0
                        mit_zeit = True
                    if schluessel == b"total_size" and grenze and wert.isdigit() and int(wert) > grenze:
                        raise _ZuGross(int(wert) / max(0.01, stelle), von + (bis - von) * stelle)
                    if schluessel == woran and wert.isdigit() and laenge > 0:
                        stelle = max(stelle, min(1.0, int(wert) / je_s / laenge))  # FFmpeg springt manchmal etwas zurück
                        if jetzt - gemeldet >= _TAKT:
                            gemeldet = jetzt
                            self._anteil = max(self._anteil, von + (bis - von) * stelle)
                            self._sende("laeuft", {"id": a.id, "anteil": self._anteil})
                code = prozess.wait()
            finally:
                with self._bedingung:
                    self._prozess = None
                if prozess.poll() is None:
                    beende_hart(prozess)
                for strom in (prozess.stdin, prozess.stdout):
                    if strom:
                        strom.close()
            self._pruefe_abbruch()
            if code != 0:
                fehler.seek(0)
                meldung = fehler.read()[-4000:].decode("utf-8", "replace").strip()
                _log.error("FFmpeg endete mit Code %s: %s", code, meldung)
                leer = _leere_spuren(meldung)
                if leer and not a.quellen:
                    if a.format in VIDEO and "v" not in leer:
                        raise _TonFehlt
                    raise _Scheitern(_OHNE_BILD if a.format in VIDEO else _OHNE_TON)
                raise _Scheitern(_satz(meldung) if all(q.exists() for q in a.quellen or (a.quelle,)) else _FEHLT)
            # Hat die Datei dort nur Bild oder nur Ton, meldet FFmpeg oft keinen Fehler und schreibt eine leere Spur
            if not a.quellen and a.format in VIDEO and stand.get(b"frame") == b"0" and not zaehlt:  # der nächste Durchgang merkt es auch
                raise _Scheitern(_OHNE_BILD)
            if not a.quellen and a.format in TON and not mit_zeit:
                raise _Scheitern(_OHNE_TON)

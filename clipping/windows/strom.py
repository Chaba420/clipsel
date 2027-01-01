"""Startet und beendet den dauernd laufenden FFmpeg-Prozess unter Windows und sucht den besten Weg vom Bildschirm zum Encoder.

Kein Weg greift in ein Spiel ein: `ddagrab` kopiert den fertigen Bildschirm, `gfxcapture` bittet Windows um ein Fenster, `gdigrab` ist der langsame Ersatz.
"""
from __future__ import annotations

import ctypes
import logging
import subprocess
import threading
import time
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from ..aufnahme import FARBANGABEN, einzelspuren, kodieren, mikrofonfilter, stueckausgabe, tonteil, zielmass
from ..flaeche import Flaeche
from ..gemeinsam import MIKROFON_FEHLT
from ..prozess import OHNE_FENSTER, Meldungen, beende_hart, probiere
from ..sprache import t
from . import lage
from .bildschirm import Windowsflaeche, innenmass
from .ton import COMPUTER, MIKROFON, Tonquelle, uhr
from .win32 import dll, funktion

FFMPEG = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
KODIERER = ("h264_nvenc", "h264_amf", "h264_qsv", "libx264")  # der beste zuerst
PROBE_HOECHSTENS = 12
KEINE_ANTWORT = "keine Antwort"
STEHT = "Das Bild steht still, eine Probe ist gerade nicht möglich"  # kein Fehler des Wegs
BEWEGT_MINDESTENS = 5.0  # so lange vor dem Ende der Probe muss sich etwas bewegt haben, damit ihr Scheitern zählt
KURZ = 10.0  # endet FFmpeg früher, liegt es wohl am Weg
ERHOLUNG = 600.0  # danach darf ein gescheiterter Weg wieder an die Reihe kommen
NACHSICHT = 4  # so oft hintereinander gilt eine Störung von außen als Entschuldigung; mit den Pausen des Motors sind das gut 10 s
# So endet FFmpeg, wenn Windows den Bildschirm umschaltet, sperrt oder die Grafikkarte zurücksetzt. Der Weg selbst ist in Ordnung.
STOERUNGEN = ("887a0026", "887a0005", "887a0006", "887a0007", "887a0020", "Output parameters changed", "duplication access denied",
               "Failed duplicating output", "Failed to enumerate DXGI output")  # die letzten beiden beim Start, solange ein Bildschirm erst angeht
UNSICHER = ("h264_amf", "h264_qsv")  # versagen sie im Betrieb auf zwei Wegen, übernimmt der Prozessor
AUSWEICHEN_NACH = 3  # so oft hintereinander muss jeder Weg eines Encoders seine Probe verfehlen, bis der nächste dran ist
NACHSEHEN, NACHSEHEN_HOECHSTENS = 60.0, 3600.0  # Sekunden bis zum Blick nach dem besseren Encoder, jedes Mal doppelt so lang
AUSFALL_NACH = 5.0  # Sekunden ohne Mikrofon, bis der Nutzer es erfährt: Beim Umstecken oder gleich nach dem Anmelden fehlt es oft nur kurz
_VORRANG = 0x00008000  # ABOVE_NORMAL_PRIORITY_CLASS: ein ausgelastetes Spiel soll die Aufnahme nicht aushungern
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Weg:
    quelle: str  # „ddagrab“, „gfxcapture“, „gdigrab“ oder „probe“ (künstliches Bild)
    kodierer: str
    direkt: bool  # das Bild bleibt auf der Grafikkarte

    def __str__(self) -> str:
        return f"{self.quelle}, {self.kodierer}, {'direkt' if self.direkt else 'über den Arbeitsspeicher'}"


def wege(flaeche: Windowsflaeche, kodierer: str) -> list[Weg]:
    """Alle Wege für diese Fläche, der beste zuerst.

    `ddagrab` steht vorn, weil es bei stehendem Bild weiterliefert. Beim Verkleinern scheiterte es direkt auf der einen geprüften Karte
    (RTX 4060). Dann ist `gfxcapture` dran, das selbst verkleinert, und erst danach der Arbeitsspeicher: Dort ginge neben dem Spiel jedes
    volle Bild über den Prozessor.
    """
    quellen = ["gfxcapture"] if flaeche.art == "fenster" else (["ddagrab"] if flaeche.ausgang >= 0 else []) + ["gfxcapture"]
    liste = [Weg(q, kodierer, True) for q in quellen] if kodierer != "libx264" else []
    liste += [Weg(q, kodierer, False) for q in quellen]
    liste.append(Weg("gdigrab", kodierer, False))
    if kodierer in UNSICHER:  # besteht der Encoder seine Probe, versagt aber mit dem echten Bild
        liste += [Weg(q, "libx264", False) for q in quellen + ["gdigrab"]]
    return liste


def _fange(f: Windowsflaeche, aufloesung: str) -> str:
    """Was `gfxcapture` aufnimmt. Verkleinern kann es selbst auf der Grafikkarte (render_capture_to_frame in vsrc_gfxcapture_winrt.cpp).

    `scale_d3d11` dahinter bräuchte feste Maße, denn es kennt kein „-2“, und legt NV12-Texturen an, die nicht jeder Treiber hergibt.
    """
    mass = zielmass(innenmass(f) if f.art == "fenster" else f, aufloesung)
    if f.art == "fenster":
        if mass is None:  # ohne Titelleiste, deshalb gibt Windows das Maß vor, nur auf gerade Zahlen gerundet
            return f"hwnd={f.hwnd}:width=-2:height=-2"
        # Ändert sich das Fenster gerade, bleibt das Seitenverhältnis trotzdem richtig; der Rest wird schwarz
        return f"hwnd={f.hwnd}:width={mass[0]}:height={mass[1]}:resize_mode=scale_aspect"
    was = f"hmonitor={f.hmonitor}:width={mass[0] if mass else f.breite}:height={mass[1] if mass else f.hoehe}"
    was += f":crop_left={f.links}:crop_top={f.oben}" if f.art == "bereich" else ""
    # Ohne Verkleinern schneidet schon das Maß rechts und unten ab, sonst käme der Rest des Monitors mit ins Bild
    return was + (f":crop_right={f.rechts}:crop_bottom={f.unten}:resize_mode=scale" if mass else "")


def bild_teile(weg: Weg, f: Flaeche, e: Mapping[str, Any], beginn: float,
               bild: Optional[Sequence[str]] = None) -> tuple[list[str], str]:
    """(Eingabe, Filterkette bis [bild]). `beginn` ist die Unix-Zeit, die im Strom 0 heißt: Bild und Ton zählen beide ab dort."""
    fps, mass = e["fps"], zielmass(f, e["aufloesung"])
    eingabe: list[str] = []
    kette: list[str] = []
    if weg.quelle in ("ddagrab", "gfxcapture"):
        assert isinstance(f, Windowsflaeche)
        adapter = f":{f.adapter}" if f.adapter >= 0 else ""
        eingabe = ["-init_hw_device", f"d3d11va=karte{adapter}", "-filter_hw_device", "karte"]
        if weg.quelle == "ddagrab":
            ausschnitt = f":offset_x={f.links}:offset_y={f.oben}:video_size={f.breite}x{f.hoehe}" if f.art == "bereich" else ""
            kette.append(f"ddagrab=output_idx={f.ausgang}:framerate={fps}{ausschnitt}")
        else:
            kette.append(f"gfxcapture={_fange(f, e['aufloesung'] if weg.direkt else 'original')}:max_framerate={fps}")
        if not weg.direkt:
            kette.append("hwdownload,format=bgra")
        elif weg.kodierer == "h264_qsv":  # nimmt nur NV12 in eigenen Rahmen; die Reserve füllt FFmpegs Warteschlangen
            kleiner = f"width={mass[0]}:height={mass[1]}:" if mass and weg.quelle == "ddagrab" else ""
            kette.append(f"scale_d3d11={kleiner}format=nv12:extra_hw_frames=16,hwmap=derive_device=qsv,format=qsv")
        elif mass and weg.quelle == "ddagrab":  # ein anderes Format als NV12 oder P010 lehnt der Filter ab
            kette.append(f"scale_d3d11=width={mass[0]}:height={mass[1]}:format=nv12")
    elif bild:
        eingabe, kette = list(bild), ["[0:v]null"]
    else:
        eingabe = ["-f", "gdigrab", "-framerate", str(fps), "-offset_x", str(f.x), "-offset_y", str(f.y),
                   "-video_size", f"{f.breite}x{f.hoehe}", "-i", "desktop"]
        kette = ["[0:v]null"]
    if mass and not weg.direkt:
        kette.append(f"scale={mass[0]}:{-2 if weg.quelle == 'gfxcapture' else mass[1]}")
    # Das erste Bild bekommt die Zeit seit `beginn`, alle weiteren behalten ihren Abstand dazu.
    kette.append(f"setpts='(if(eq(N,0),st(0,time(0)-{beginn:.6f}-T),0)*0+T+ld(0))/TB'")
    if not weg.direkt and weg.kodierer in FARBANGABEN:  # was AMF und Quick Sync aus RGB rechnen und dazuschreiben, ist auf keiner solchen Karte gemessen
        kette.append(FARBANGABEN[weg.kodierer])
    return eingabe, ",".join(kette) + "[bild]"


def puffer_befehl(weg: Weg, f: Flaeche, e: Mapping[str, Any], ordner: Path, beginn: float, ton: Sequence[str],
                  bild: Optional[Sequence[str]] = None, rein: str = "") -> list[str]:
    """Der Dauerbefehl; `ton` sind die Pipes, `rein` ist der Filter für das Mikrofon. Kein `-nostdin`: beendet wird mit „q“."""
    eingabe, filter_ = bild_teile(weg, f, e, beginn, bild)
    erste = 1 if "-i" in eingabe else 0
    befehl = FFMPEG + eingabe
    for pipe in ton:
        # Kein `-thread_queue_size`: Bei Eingaben ist es seit FFmpeg 7.0 ohne Wirkung, und 9.1 bricht daran ab.
        befehl += ["-f", "s16le", "-ar", "48000", "-ch_layout", "stereo", "-probesize", "32", "-i", pipe]
    befehl += ["-filter_complex", filter_, "-map", "[bild]"]
    if ton:
        # Die Lautstärken stecken schon in den Pipes und ändern sich ohne neues FFmpeg, die Grenze steht deshalb immer da. Was nicht
        # übersteuert, bleibt unverändert.
        befehl += tonteil(erste, [100] * len(ton), einzelspuren(e), "alimiter=level=0:limit=1:latency=1", "", rein)  # den Gleichlauf macht schon `Zeitachse`
    return befehl + kodieren(weg.kodierer, e["fps"], e.get("qualitaet", "mittel")) + stueckausgabe(ordner, bool(ton))


def _probiere(befehl: list[str]) -> Optional[str]:
    """None, wenn es klappt, sonst was FFmpeg dazu sagt."""
    try:
        p = probiere(befehl, PROBE_HOECHSTENS, binde=_binde)  # eine Probe ohne Antwort endet nie von selbst, und die Zeitgrenze stirbt mit dem Programm
    except subprocess.TimeoutExpired:
        return KEINE_ANTWORT
    if p.returncode == 0:
        return None
    zeilen = p.stderr.decode("utf-8", "replace").strip().splitlines()
    return " / ".join(zeilen[:3]) if zeilen else f"Code {p.returncode}"


def finde_kodierer(kandidaten: Sequence[str] = KODIERER[:-1]) -> str:
    for kodierer in kandidaten:
        probe = FFMPEG + ["-nostdin", "-f", "lavfi", "-i", "color=s=640x360:r=60:d=0.2"] + kodieren(kodierer, 60) + ["-f", "null", "-"]
        fehler = _probiere(probe)
        if fehler is None:
            return kodierer
        _log.info("%s geht nicht: %s", kodierer, fehler)
    return "libx264"


class _Anstoss:
    """Hilft `ddagrab` während einer Probe über ein stehendes Bild hinweg und merkt sich, ob sich etwas bewegt hat.

    Sein erstes Bild kommt erst, wenn sich auf dem Bildschirm etwas ändert (probe_output_format in vsrc_ddagrab.c), und bis dahin
    meldet FFmpeg gar nichts. Danach wiederholt es das letzte Bild von selbst.
    """

    def __init__(self, flaeche: Windowsflaeche) -> None:
        self._flaeche = flaeche
        self._ende = threading.Event()
        self._bewegt: Optional[float] = None
        self._thread = threading.Thread(target=self._lauf, name="anstoss", daemon=True)

    def __enter__(self) -> "_Anstoss":
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._ende.set()
        self._thread.join()

    def _lauf(self) -> None:
        alt = lage.abdruck(self._flaeche)
        while not self._ende.wait(1.0):
            neu = lage.abdruck(self._flaeche)
            if neu is None or neu != alt:  # ohne Abbild gilt wie bisher: Eine Probe ohne Antwort ist gescheitert
                self._bewegt = self._bewegt or time.monotonic()
            else:
                lage.stosse_an(self._flaeche)
            alt = neu

    def stand_still(self) -> bool:
        return self._bewegt is None or time.monotonic() - self._bewegt < BEWEGT_MINDESTENS


def pruefe_weg(weg: Weg, f: Flaeche, e: Mapping[str, Any]) -> Optional[str]:
    """Nimmt einen Augenblick auf und wirft das Ergebnis weg. None: geht, `STEHT`: ließ sich nicht prüfen, sonst der Fehler."""
    eingabe, filter_ = bild_teile(weg, f, e, time.time())
    bilder = "1" if weg.quelle == "gfxcapture" else "10"  # bei stehendem Bild kommt dort kein zweites
    befehl = FFMPEG + ["-nostdin"] + eingabe + ["-filter_complex", filter_, "-map", "[bild]"] \
        + kodieren(weg.kodierer, e["fps"], e.get("qualitaet", "mittel")) + ["-frames:v", bilder, "-f", "null", "-"]
    if weg.quelle != "ddagrab":
        return _probiere(befehl)
    assert isinstance(f, Windowsflaeche)
    with _Anstoss(f) as anstoss:
        fehler = _probiere(befehl)
        return STEHT if fehler == KEINE_ANTWORT and anstoss.stand_still() else fehler


class _GRENZEN(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("zeit_prozess", ctypes.c_longlong), ("zeit_auftrag", ctypes.c_longlong), ("schalter", w.DWORD),
                ("kleinster", ctypes.c_size_t), ("groesster", ctypes.c_size_t), ("prozesse", w.DWORD), ("kerne", ctypes.c_size_t),
                ("vorrang", w.DWORD), ("plan", w.DWORD), ("zaehler", ctypes.c_ulonglong * 6), ("speicher", ctypes.c_size_t * 4)]


_kernel32 = dll("kernel32")
_CreateJobObjectW = funktion(_kernel32, "CreateJobObjectW", w.HANDLE, ctypes.c_void_p, w.LPCWSTR)
_SetInformationJobObject = funktion(_kernel32, "SetInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
_AssignProcessToJobObject = funktion(_kernel32, "AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
_auftrag: Optional[int] = None


def _binde(prozess: "subprocess.Popen[bytes]") -> None:
    """FFmpeg endet dann mit dem Programm, auch wenn dieses abstürzt: Windows schließt dabei das Auftragsobjekt."""
    global _auftrag
    if _auftrag is None:
        _auftrag = _CreateJobObjectW(None, None)
        grenzen = _GRENZEN(schalter=0x2000)  # KILL_ON_JOB_CLOSE
        _SetInformationJobObject(_auftrag, 9, ctypes.byref(grenzen), ctypes.sizeof(grenzen))
    if not _AssignProcessToJobObject(_auftrag, int(prozess._handle)):  # type: ignore[attr-defined]
        _log.warning("FFmpeg ist nicht an das Programm gebunden: %s", ctypes.WinError(ctypes.get_last_error()))


def _tonwerte(art: int, e: Mapping[str, Any]) -> tuple[str, int]:
    """(gewünschtes Gerät, Lautstärke in Prozent); der Computerton kommt immer vom Standardgerät."""
    return ("", e["ton_laut"]) if art == COMPUTER else (e["mikrofon_geraet"], e["mikrofon_laut"])


class Strom:
    """Gehört dem Motor-Thread."""

    def __init__(self, bild: Optional[Sequence[str]] = None) -> None:
        self._bild = bild
        self.kodierer: Optional[str] = None
        self.weg: Optional[Weg] = None
        self._gewaehlt: dict[tuple[Any, ...], Weg] = {}  # geprüfte Wege je Quellenart
        self._schluessel: tuple[Any, ...] = ()
        self._schlecht: dict[tuple[tuple[Any, ...], Weg], float] = {}  # (Quellenart, Weg) -> bis wann er ausgelassen wird
        self._gehangen: dict[Weg, float] = {}  # wann ein Weg zuletzt hing
        self._versagt: set[Weg] = set()  # Wege mit einem Encoder aus UNSICHER, die im Betrieb gescheitert sind
        self._alle: list[Weg] = []
        self._ausfaelle = 0  # so oft hintereinander ging gar kein Weg
        self._zuletzt: Optional[tuple[Mapping[str, Any], Windowsflaeche]] = None  # wofür zuletzt gewählt wurde
        self._nachsehen_um = 0.0  # ab dann lohnt sich ein Blick, ob ein besserer Encoder wieder geht
        self._abstand = NACHSEHEN
        self._sucher: Optional[threading.Thread] = None
        self._fund: Optional[str] = None  # schreibt der Thread des Suchers
        self._gewechselt = -NACHSEHEN_HOECHSTENS  # wann zuletzt ein besserer Encoder zurückkam
        self._auf_probe = False  # er muss sich noch bewähren
        self._entschuldigt = 0
        self._abdruck: tuple[float, Optional[bytes]] = (0.0, None)
        self._ton: list[Tonquelle] = []
        self._ausfall_gemeldet = False  # dass das Mikrofon fehlt
        self._beginn = (0.0, 0.0)  # derselbe Augenblick auf `uhr` und auf der Computeruhr
        self._meldungen: Optional[Meldungen] = None

    def starte(self, e: Mapping[str, Any], flaeche: Flaeche, ordner: Path) -> "subprocess.Popen[bytes]":
        self.weg = weg = self._waehle(e, flaeche)
        self._beende_ton()
        if not e["mikrofon"]:
            self._ausfall_gemeldet = False
        rein = mikrofonfilter(e)  # die Probe dauert, deshalb vor der Uhr
        jetzt, beginn = self._beginn = uhr(), time.time()
        try:
            for art, an in ((COMPUTER, e["ton"]), (MIKROFON, e["mikrofon"])):
                if an:  # einzeln gemerkt: scheitert die zweite, muss die erste trotzdem enden
                    self._ton.append(Tonquelle(art, jetzt, *_tonwerte(art, e)))
            befehl = puffer_befehl(weg, flaeche, e, ordner, beginn, [t.name for t in self._ton], self._bild, rein)
            self._meldungen = Meldungen(ordner / "ffmpeg.log")
            prozess = subprocess.Popen(befehl, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._meldungen.strom,
                                       creationflags=OHNE_FENSTER["creationflags"] | _VORRANG)
        except OSError:
            self._beende_ton()
            self._schliesse_meldungen()
            raise
        _binde(prozess)
        return prozess

    def _waehle(self, e: Mapping[str, Any], f: Flaeche) -> Weg:
        if self._bild:
            return Weg("probe", "libx264", False)
        assert isinstance(f, Windowsflaeche)
        if self.kodierer is None:
            self.kodierer = finde_kodierer()
            self._nachsehen_um = time.monotonic() + self._abstand
        self._zuletzt = e, f
        self._schluessel = (f.art, f.adapter, f.ausgang, zielmass(f, e["aufloesung"]) is not None, e["fps"])
        s, jetzt = self._schluessel, time.monotonic()
        if any(bis <= jetzt for bis in self._schlecht.values()):  # die Störung kann vorbei sein: wieder mit dem besten Weg anfangen
            self._schlecht = {k: bis for k, bis in self._schlecht.items() if bis > jetzt}
            self._gewaehlt.clear()
            self._versagt.clear()
        if s in self._gewaehlt:
            return self._gewaehlt[s]
        # Beim zweiten Mal zuerst den Encoder allein fragen: Hängt der Treiber, kostete sonst jeder Weg wieder die volle Zeit
        tot = self._ausfaelle > 0 and self.kodierer != KODIERER[-1] and finde_kodierer([self.kodierer]) != self.kodierer
        weg = (None if tot else self._suche(e, f, self.kodierer)) or self._weiche_aus(e, f)
        if weg is None:
            self._alle = wege(f, self.kodierer)
            weg = self._alle[-1]  # nicht merken: beim nächsten Start neu prüfen
        return weg

    def _suche(self, e: Mapping[str, Any], f: Windowsflaeche, kodierer: str) -> Optional[Weg]:
        """Der erste Weg mit diesem Encoder, der geht."""
        s = self._schluessel
        self._alle = wege(f, kodierer)
        alle = [weg for weg in self._alle if (s, weg) not in self._schlecht]
        if kodierer == KODIERER[-1]:
            alle = alle or self._alle  # dahinter kommt nichts mehr
        ohne_erfolg: list[Weg] = []
        for weg in alle:
            fehler = pruefe_weg(weg, f, e)
            if fehler == STEHT:
                _log.info("Bildweg ungeprüft, das Bild steht still: %s", weg)
                return weg  # nicht merken; geht er doch nicht, sorgt `gescheitert` für den nächsten
            if fehler is None:
                _log.info("Bildweg: %s", weg)
                self._ausfaelle = 0
                if f.art != "fenster" or not ohne_erfolg:  # sonst lag es vielleicht nur an diesem einen Fenster
                    self._gewaehlt[s] = weg
                    self._schlecht.update({(s, w_): time.monotonic() + ERHOLUNG for w_ in ohne_erfolg})
                return weg
            _log.warning("Bildweg %s geht nicht: %s", weg, fehler)
            ohne_erfolg.append(weg)
        return None

    def _weiche_aus(self, e: Mapping[str, Any], f: Windowsflaeche) -> Optional[Weg]:
        """Mit dem jetzigen Encoder geht gerade nichts: Wiederholt sich das, übernimmt der nächste, aber nur, wenn es mit ihm geht."""
        assert self.kodierer is not None
        if self.kodierer == KODIERER[-1]:
            return None
        s, bisher = self._schluessel, wege(f, self.kodierer)
        im_betrieb = all((s, weg) in self._schlecht for weg in bisher)  # jeder ist schon einzeln gescheitert
        self._ausfaelle += 1
        if self._ausfaelle < AUSWEICHEN_NACH and not im_betrieb:
            return None
        ersatz = finde_kodierer(KODIERER[KODIERER.index(self.kodierer) + 1:-1])
        weg = self._suche(e, f, ersatz)
        if weg is None:
            return None  # dann liegt es nicht am Encoder
        _log.warning("%s fällt aus, vorerst übernimmt %s", self.kodierer, ersatz)
        self.kodierer, self._auf_probe = ersatz, False
        self._gewaehlt = {k: w_ for k, w_ in self._gewaehlt.items() if k == s}
        jetzt = time.monotonic()
        if jetzt - self._gewechselt >= NACHSEHEN_HOECHSTENS:  # er hat lange gehalten oder ist zum ersten Mal ausgefallen
            self._abstand = NACHSEHEN
        self._nachsehen_um = jetzt + max(self._abstand, ERHOLUNG if im_betrieb else 0.0)
        return weg

    def nimm_besseren(self) -> bool:
        """Der Motor fragt nur, solange ein neues FFmpeg keine Aufnahme zerteilt. True: Ein besserer Encoder geht wieder, der nächste Start nimmt ihn."""
        if self._bild or self.kodierer is None or self.kodierer == KODIERER[0] or self._zuletzt is None:
            return False
        jetzt, rang = time.monotonic(), KODIERER.index(self.kodierer)
        fund, self._fund = self._fund, None
        if fund and KODIERER.index(fund) < rang:
            _log.info("%s geht wieder", fund)
            self.kodierer, self._gewechselt, self._auf_probe, self._ausfaelle = fund, jetzt, True, 0
            for alt in (self._gewaehlt, self._schlecht, self._versagt):
                alt.clear()
            return True
        if jetzt >= self._nachsehen_um and not (self._sucher and self._sucher.is_alive()):
            self._nachsehen_um = jetzt + self._abstand
            self._abstand = min(self._abstand * 2, NACHSEHEN_HOECHSTENS)
            self._sucher = threading.Thread(target=self._sieh_nach, args=(KODIERER[:rang], *self._zuletzt), name="encoder", daemon=True)
            self._sucher.start()
        return False

    def _sieh_nach(self, bessere: Sequence[str], e: Mapping[str, Any], f: Windowsflaeche) -> None:
        """Eigener Thread, der Puffer läuft weiter. Die Probe mit dem echten Bild zählt: Manches Maß schafft nur ein anderer Encoder."""
        kodierer = finde_kodierer(bessere)
        if kodierer in bessere and any(pruefe_weg(weg, f, e) is None for weg in wege(f, kodierer) if weg.kodierer == kodierer):
            self._fund = kodierer

    def gesperrt(self) -> bool:
        return not self._bild and lage.gesperrt()

    def umgeschaltet(self, meldung: str) -> bool:
        """Endete FFmpeg, weil Windows ihm den Bildschirm weggenommen hat?"""
        return not self._bild and any(s in meldung for s in STOERUNGEN)

    def sorte(self) -> str:
        """Nur Stücke derselben Sorte passen in eine Datei."""
        return f"{self.weg.kodierer} {self.weg.direkt}" if self.weg else ""

    def bild_ruht(self, flaeche: Optional[Flaeche], begonnen: bool = True) -> bool:
        """`gfxcapture` liefert nur, wenn sich etwas ändert: Dort ist eine Pause bei stehendem Bild normal.

        `ddagrab` wiederholt das letzte Bild, wartet aber auf das erste (`begonnen` ist noch falsch). Dann hilft ein Anstoß.
        Gefragt wird nur, während nichts kommt, etwa einmal je Sekunde.
        """
        if self.weg is None or not isinstance(flaeche, Windowsflaeche):
            return False
        wartet = self.weg.quelle == "ddagrab" and not begonnen
        if self.weg.quelle != "gfxcapture" and not wartet:
            return False
        jetzt, neu = time.monotonic(), lage.abdruck(flaeche)
        (wann, alt), self._abdruck = self._abdruck, (jetzt, neu)
        if neu is None:  # bei einem Fenster heißt das verdeckt; ein Bildschirm lässt sich sonst immer ansehen
            return not wartet
        if alt is None or jetzt - wann > 3:
            return True
        if wartet and neu == alt:
            lage.stosse_an(flaeche)
        return neu == alt

    def nach_computeruhr(self, begonnen: bool) -> bool:
        """Kommen die Zeiten im Strom von der Uhr, die sich umstellen lässt? Nur bei `gdigrab`; sonst zählt sie bloß bis zum ersten Bild,
        das damit seinen Platz neben dem Ton bekommt (`setpts` in `bild_teile`)."""
        return not begonnen or (self.weg is not None and self.weg.quelle == "gdigrab")

    def stoppe(self, prozess: "subprocess.Popen[bytes]", geduld: float = 5.0) -> None:
        """Auch für einen Prozess, der schon von selbst geendet hat. `geduld`: so lange darf er sauber abschließen."""
        assert prozess.stdin is not None
        try:
            if prozess.poll() is None:
                prozess.stdin.write(b"q")
                prozess.stdin.flush()
        except OSError:
            pass  # gerade eben geendet
        try:
            prozess.wait(geduld)
        except subprocess.TimeoutExpired:
            beende_hart(prozess)
        try:
            prozess.stdin.close()
        except OSError:
            pass
        self._beende_ton()
        self._schliesse_meldungen()

    def kuerze_meldungen(self) -> None:
        if self._meldungen is not None:
            self._meldungen.kuerze()

    def halte_gleichlauf(self) -> None:
        """`gdigrab` stempelt mit der Computeruhr. Stellt Windows sie nach dem Zeitserver in kleinen Schritten nach, liefe der Ton sonst weg:
        `uhr` macht das nicht mit. Große Schritte merkt der Motor (`nach_computeruhr`)."""
        if self.weg is not None and self.weg.quelle == "gdigrab":
            jetzt, computer = uhr(), time.time()
            for quelle in self._ton:
                quelle.versetze(computer - self._beginn[1] - (jetzt - self._beginn[0]))

    def _schliesse_meldungen(self) -> None:
        """Solange sie offen sind, lässt Windows den Ordner nicht löschen."""
        if self._meldungen is not None:
            self._meldungen.schliesse()
            self._meldungen = None

    def _beende_ton(self) -> None:
        for quelle in self._ton:
            quelle.beende()
        self._ton = []

    def tonart(self, e: Mapping[str, Any]) -> tuple[Any, ...]:
        """Was am Ton nur mit einem neuen FFmpeg anders wird."""
        return e["ton"], e["mikrofon"]

    def hoerbar(self, e: Mapping[str, Any]) -> Mapping[str, Any]:
        """Fehlt ein Gerät, schreibt `Tonquelle` Stille: Die Spuren sind immer da."""
        return e

    def ton_weg(self) -> bool:
        return False

    def neuer_ausfall(self) -> str:
        """Der Satz für den Nutzer, wenn das eingeschaltete Mikrofon fehlt, je Ausfall nur einmal, auch über ein neues FFmpeg hinweg."""
        quelle = next((q for q in self._ton if q.art == MIKROFON), None)
        fehlt = quelle.fehlt() if quelle else 0.0
        if quelle and not fehlt and quelle.gehoert:
            self._ausfall_gemeldet = False
        if fehlt < AUSFALL_NACH or self._ausfall_gemeldet:
            return ""
        self._ausfall_gemeldet = True
        return t(MIKROFON_FEHLT)

    def stelle_ton(self, e: Mapping[str, Any]) -> None:
        """Lautstärke und Mikrofon wechseln im laufenden Strom."""
        for quelle in self._ton:
            quelle.stelle(*_tonwerte(quelle.art, e))

    def gescheitert(self, lief: float, code: Optional[int], meldung: str) -> str:
        """FFmpeg endete von selbst oder hing (`code` None), nachdem es `lief` Sekunden gut ging.

        Ging es nur kurz gut oder hing derselbe Weg schon einmal, kommt beim nächsten Start ein anderer dran.
        Davon muss der Nutzer nichts wissen, deshalb ist der Satz für ihn leer.
        """
        if self.weg is None or self._bild:
            return ""
        jetzt, kurz = time.monotonic(), lief < KURZ
        if not kurz:
            self._entschuldigt = 0
        if code is None:
            schuld = kurz or jetzt - self._gehangen.get(self.weg, -ERHOLUNG) < ERHOLUNG
            self._gehangen[self.weg] = jetzt
        else:
            # Code 0 heißt: Die Quelle ist weg, etwa ein geschlossenes Fenster.
            if (code == 0 or self.umgeschaltet(meldung)) and self._entschuldigt < NACHSICHT:
                self._entschuldigt += 1
                return ""  # derselbe Weg, ohne neue Probe
            schuld = kurz
        if schuld:
            _log.warning("Bildweg %s wird vorerst ausgelassen", self.weg)
            self._schlecht[self._schluessel, self.weg] = jetzt + ERHOLUNG
            auf_probe = self._auf_probe and jetzt - self._gewechselt < ERHOLUNG
            if self.weg.kodierer in UNSICHER or auf_probe:
                self._versagt.add(self.weg)
                if len(self._versagt) >= 2 or auf_probe:
                    _log.warning("%s wird vorerst ausgelassen", self.weg.kodierer)
                    self._schlecht.update({(self._schluessel, w_): jetzt + ERHOLUNG for w_ in self._alle
                                           if w_.kodierer == self.weg.kodierer})
        self._gewaehlt.pop(self._schluessel, None)
        return ""

    def von_vorn(self) -> None:
        """Neue Einstellungen: gescheiterte Wege dürfen wieder versucht werden."""
        self._nachsehen_um = min(self._nachsehen_um, time.monotonic() + NACHSEHEN)
        if self._schlecht:
            self._schlecht.clear()
            self._gewaehlt.clear()
            self._versagt.clear()

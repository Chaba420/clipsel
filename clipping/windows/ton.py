"""Computerton und Mikrofon über WASAPI, lückenlos auf eine gemeinsame Zeitachse gelegt und an FFmpeg gereicht.

FFmpeg kann unter Windows den Computerton nicht selbst aufnehmen. Jede `Tonquelle` liefert deshalb 48 kHz, Stereo, 16 Bit über eine Named Pipe.
Abtastwert n gehört genau zum Zeitpunkt `beginn + n / 48000`: Spielt nichts, fehlt das Gerät oder wird es gewechselt, steht dort Stille.
Das Umrechnen auf dieses Format übernimmt Windows, gemischt wird in FFmpeg.
"""
from __future__ import annotations

import ctypes
import logging
import threading
import time
import uuid
from collections import deque
from ctypes import wintypes as w
from typing import Callable, Optional, Sequence

from ..sprache import t
from ..tonrechnen import RAHMEN, RATE, VOLL, Verstaerker, spitze
from .win32 import GUID, HRESULT, Com, ComFehler, co_task_mem_free, com_ende, com_objekt, com_start, dll, funktion, nur_eigenes_konto, pruefe

COMPUTER, MIKROFON = 0, 1  # eRender, eCapture
TAKT = 0.01
VERZUG = 0.08  # erst so spät gilt ausbleibender Ton als Stille
GEDULD = 0.3  # so lange wartet das Schreiben auf ein stockendes Zuhören; mit `VERZUG` bleibt es bei höchstens ein paar wiederholten Bildern je Stocken
SPRUNG = 960  # ab 20 ms Abweichung wird aufgefüllt oder gekürzt, darunter unhörbar nachgeführt
NACHFUEHREN = 96  # 2 ms
HAPPEN = 5  # Sekunden Stille auf einmal; eine lange Lücke geht stückweise hinaus, statt ganz im Arbeitsspeicher zu liegen
GERAETEPROBE = 1.0
SPERRE = 10.0  # so lange gilt das Standardgerät, wenn sich das gewünschte nicht öffnen lässt
PEGELTAKT = 0.1  # kürzer als der Puffer von `_Geraet`, sonst ginge etwas verloren
HOECHSTENS = 3000  # Pakete auf Vorrat, etwa 30 s: ein hängendes FFmpeg soll den Speicher nicht füllen
_PIPE_PUFFER = 1024 * 1024
_log = logging.getLogger(__name__)

_kernel32 = dll("kernel32")
_CreateNamedPipeW = funktion(_kernel32, "CreateNamedPipeW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.DWORD,
                             w.DWORD, ctypes.c_void_p)
_ConnectNamedPipe = funktion(_kernel32, "ConnectNamedPipe", w.BOOL, w.HANDLE, ctypes.c_void_p)
_WriteFile = funktion(_kernel32, "WriteFile", w.BOOL, w.HANDLE, ctypes.c_char_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p)
_CloseHandle = funktion(_kernel32, "CloseHandle", w.BOOL, w.HANDLE)
_CreateFileW = funktion(_kernel32, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
_QueryPerformanceCounter = funktion(_kernel32, "QueryPerformanceCounter", w.BOOL, ctypes.POINTER(ctypes.c_longlong))
_QueryPerformanceFrequency = funktion(_kernel32, "QueryPerformanceFrequency", w.BOOL, ctypes.POINTER(ctypes.c_longlong))
_UNGUELTIG = ctypes.c_void_p(-1).value
_SCHON_VERBUNDEN = 535

_ZEIGER = ctypes.POINTER(ctypes.c_void_p)
_LOOPBACK, _WANDELN, _GUT_WANDELN = 0x00020000, 0x80000000, 0x08000000
_STILL, _ZEIT_FALSCH = 2, 4
_ANGESCHLOSSEN = 1  # DEVICE_STATE_ACTIVE
_VT_LPWSTR = 31
Paket = tuple[float, bytes]  # Zeit des ersten Abtastwerts, Daten


class _WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("art", w.WORD), ("kanaele", w.WORD), ("rate", w.DWORD), ("bytes_je_s", w.DWORD), ("rahmen", w.WORD),
                ("bits", w.WORD), ("zusatz", w.WORD)]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("gruppe", GUID), ("nummer", w.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("art", w.WORD), ("frei", w.WORD * 3), ("wert", ctypes.c_void_p), ("rest", ctypes.c_void_p)]


_PropVariantClear = funktion(dll("ole32"), "PropVariantClear", HRESULT, ctypes.POINTER(_PROPVARIANT))

_zahl = ctypes.c_longlong()
_QueryPerformanceFrequency(ctypes.byref(_zahl))
_FREQUENZ = _zahl.value


def uhr() -> float:
    """Sekunden auf der Uhr, mit der WASAPI seine Pakete stempelt."""
    stand = ctypes.c_longlong()
    _QueryPerformanceCounter(ctypes.byref(stand))
    return stand.value / _FREQUENZ


class Zeitachse:
    """Macht aus gestempelten Paketen einen lückenlosen Strom (ohne Windows prüfbar)."""

    def __init__(self, beginn: float) -> None:
        self.beginn = beginn
        self.versatz = 0.0  # so weit geht die Uhr, nach der das Bild zählt, inzwischen gegenüber `uhr` vor
        self.position = 0  # so viele Abtastwerte sind ausgegeben

    def _soll(self, zeit: float) -> int:
        return round((zeit + self.versatz - self.beginn) * RATE)

    def fehlt(self, zeit: float) -> int:
        """So viele Abtastwerte fehlen bis `zeit`. Auch nach Minuten darf davon nichts wegfallen, sonst käme ab da jeder Ton zu früh."""
        return self._soll(zeit) - self.position

    def paket(self, zeit: float, daten: bytes) -> bytes:
        """`zeit` gehört zum ersten Abtastwert von `daten`; das Ergebnis schließt an das bisher Ausgegebene an."""
        abstand = self.fehlt(zeit)
        if abstand > SPRUNG:
            daten = bytes(abstand * RAHMEN) + daten
        elif abstand < -SPRUNG:
            daten = daten[-abstand * RAHMEN:]
        elif len(daten) > 2 * RAHMEN:  # die Uhr der Soundkarte geht anders: je Paket ein Abtastwert mehr oder weniger
            if abstand > NACHFUEHREN:
                daten += daten[-RAHMEN:]
            elif abstand < -NACHFUEHREN:
                daten = daten[:-RAHMEN]
        self.position += len(daten) // RAHMEN
        return daten

    def stille_bis(self, zeit: float) -> bytes:
        """Höchstens `HAPPEN`."""
        fehlt = min(max(0, self.fehlt(zeit)), HAPPEN * RATE)
        self.position += fehlt
        return bytes(fehlt * RAHMEN)


def _aufzaehler() -> Com:
    return com_objekt("bcde0395-e52f-467c-8e3d-c4579291692e", "a95664d2-9614-4f35-a746-de8db63617e6")


def _finde(aufzaehler: Com, art: int, wunsch: str) -> Com:
    """Das gewünschte Gerät, solange es angeschlossen ist, sonst das Standardgerät von Windows."""
    zeiger = ctypes.c_void_p()
    if wunsch and aufzaehler.rufe(5, [w.LPCWSTR, _ZEIGER], wunsch, ctypes.byref(zeiger)) >= 0:
        geraet, stand = Com(zeiger), w.DWORD()
        if geraet.rufe(6, [ctypes.POINTER(w.DWORD)], ctypes.byref(stand)) >= 0 and stand.value == _ANGESCHLOSSEN:
            return geraet
        geraet.frei()
    zeiger = ctypes.c_void_p()
    pruefe(aufzaehler.rufe(4, [ctypes.c_int, ctypes.c_int, _ZEIGER], art, 0, ctypes.byref(zeiger)), "GetDefaultAudioEndpoint")
    return Com(zeiger)


def _lies_kennung(geraet: Com) -> str:
    text = ctypes.c_void_p()
    pruefe(geraet.rufe(5, [_ZEIGER], ctypes.byref(text)), "GetId")
    try:
        return ctypes.wstring_at(text.value) if text.value else ""
    finally:
        co_task_mem_free(text)


def _lies_namen(geraet: Com) -> str:
    """PKEY_Device_FriendlyName, etwa „Mikrofon (USB Audio)“."""
    zeiger = ctypes.c_void_p()
    pruefe(geraet.rufe(4, [w.DWORD, _ZEIGER], 0, ctypes.byref(zeiger)), "OpenPropertyStore")
    ablage, wert = Com(zeiger), _PROPVARIANT()
    try:
        schluessel = _PROPERTYKEY(GUID("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)
        pruefe(ablage.rufe(5, [ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT)], ctypes.byref(schluessel),
                           ctypes.byref(wert)), "GetValue")
        return ctypes.wstring_at(wert.wert) if wert.art == _VT_LPWSTR and wert.wert else ""
    finally:
        _PropVariantClear(ctypes.byref(wert))
        ablage.frei()


def _lies_mikrofone() -> list[dict[str, str]]:
    teile: list[Com] = []
    try:
        teile.append(_aufzaehler())
        zeiger, anzahl = ctypes.c_void_p(), w.UINT()
        pruefe(teile[0].rufe(3, [ctypes.c_int, w.DWORD, _ZEIGER], MIKROFON, _ANGESCHLOSSEN, ctypes.byref(zeiger)), "EnumAudioEndpoints")
        teile.append(Com(zeiger))
        pruefe(teile[1].rufe(3, [ctypes.POINTER(w.UINT)], ctypes.byref(anzahl)), "GetCount")
        liste = []
        for nummer in range(anzahl.value):
            zeiger = ctypes.c_void_p()
            if teile[1].rufe(4, [w.UINT, _ZEIGER], nummer, ctypes.byref(zeiger)) < 0:
                continue  # gerade eben abgezogen
            teile.append(Com(zeiger))
            try:
                liste.append({"id": _lies_kennung(teile[-1]), "name": _lies_namen(teile[-1]) or t("Mikrofon {n}", n=nummer + 1)})
            except ComFehler as fehler:
                _log.warning("Ein Mikrofon ist nicht lesbar: %s", fehler)
        return liste
    finally:
        for teil in reversed(teile):
            teil.frei()


def mikrofone() -> Optional[list[dict[str, str]]]:
    """[{id, name}] aller angeschlossenen Mikrofone; None, wenn Windows sie nicht nennt. Nur aus einem eigenen Thread rufen."""
    com_start(mehrere_threads=True)
    try:
        return _lies_mikrofone()
    except ComFehler as fehler:
        _log.warning("Mikrofone nicht lesbar: %s", fehler)
        return None
    finally:
        com_ende()


def _glaubhaft(zeit: float, jetzt: float) -> bool:
    """Manche Treiber stempeln nach einem Wechsel Unsinn. Ein Stempel weit in der Zukunft ergäbe minutenlange Stille."""
    return -10.0 < zeit - jetzt < 0.5


def _mit_zeiten(roh: Sequence[tuple[Optional[float], bytes]], jetzt: float) -> list[Paket]:
    """Ein Paket ohne brauchbaren Stempel endet, wo das nächste beginnt, das letzte jetzt.

    Nach einem Stocken liegen mehrere bereit. Endete jedes erst jetzt, stünde vorn Stille, und hinten fiele echter Ton weg.
    """
    liste: list[Paket] = []
    for zeit, daten in reversed(roh):
        jetzt = jetzt - len(daten) / RAHMEN / RATE if zeit is None else zeit
        liste.append((jetzt, daten))
    return liste[::-1]


class _Geraet:
    """Das gewünschte oder das gerade eingestellte Standardgerät, bereits am Aufnehmen. Nur im Thread benutzen, der es angelegt hat."""

    def __init__(self, art: int, wunsch: str = "") -> None:
        self._teile: list[Com] = []
        try:
            geraet = self._merke(_finde(self._merke(_aufzaehler()), art, wunsch))
            self.kennung = _lies_kennung(geraet)
            zeiger = ctypes.c_void_p()
            pruefe(geraet.rufe(3, [ctypes.POINTER(GUID), w.DWORD, ctypes.c_void_p, _ZEIGER],
                               ctypes.byref(GUID("1cb9ad4c-dbfa-4c32-b178-c2f568a703b2")), 23, None, ctypes.byref(zeiger)), "Activate")
            self._klient = self._merke(Com(zeiger))
            form = _WAVEFORMATEX(1, 2, RATE, RATE * RAHMEN, RAHMEN, 16, 0)
            schalter = _WANDELN | _GUT_WANDELN | (_LOOPBACK if art == COMPUTER else 0)
            pruefe(self._klient.rufe(3, [ctypes.c_int, w.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p, ctypes.c_void_p],
                                     0, schalter, 2_000_000, 0, ctypes.byref(form), None), "Initialize")
            zeiger = ctypes.c_void_p()
            pruefe(self._klient.rufe(14, [ctypes.POINTER(GUID), _ZEIGER], ctypes.byref(GUID("c8adbd64-e71e-48a0-a4de-185c395cd317")),
                                     ctypes.byref(zeiger)), "GetService")
            self._holer = self._merke(Com(zeiger))
            pruefe(self._klient.rufe(10, []), "Start")
        except BaseException:
            self.schliesse()
            raise

    def _merke(self, teil: Com) -> Com:
        self._teile.append(teil)
        return teil

    def ist_noch_richtig(self, art: int, wunsch: str) -> bool:
        geraet = _finde(self._teile[0], art, wunsch)
        try:
            return _lies_kennung(geraet) == self.kennung
        finally:
            geraet.frei()

    def pakete(self) -> list[Paket]:
        """Alles seit dem letzten Mal als (Zeit des ersten Abtastwerts, Daten); wirft ComFehler, wenn das Gerät weg ist."""
        roh: list[tuple[Optional[float], bytes]] = []
        while True:
            n = w.UINT()
            pruefe(self._holer.rufe(5, [ctypes.POINTER(w.UINT)], ctypes.byref(n)), "GetNextPacketSize")
            if not n.value:
                return _mit_zeiten(roh, uhr())
            daten, schalter, zeit = ctypes.c_void_p(), w.DWORD(), ctypes.c_ulonglong()
            hr = self._holer.rufe(3, [_ZEIGER, ctypes.POINTER(w.UINT), ctypes.POINTER(w.DWORD), ctypes.c_void_p,
                                      ctypes.POINTER(ctypes.c_ulonglong)],
                                  ctypes.byref(daten), ctypes.byref(n), ctypes.byref(schalter), None, ctypes.byref(zeit))
            pruefe(hr, "GetBuffer")
            if n.value:
                still = schalter.value & _STILL or not daten.value
                inhalt = bytes(n.value * RAHMEN) if still else ctypes.string_at(daten.value, n.value * RAHMEN)
                stempel = zeit.value / 1e7
                falsch = schalter.value & _ZEIT_FALSCH or not _glaubhaft(stempel, uhr())
                roh.append((None if falsch else stempel, inhalt))
            self._holer.rufe(4, [w.UINT], n.value)

    def schliesse(self) -> None:
        for teil in reversed(self._teile):
            teil.frei()
        self._teile.clear()


class Geraetewahl:
    """Hält immer das richtige Gerät offen: das gewünschte, sonst das Standardgerät von Windows (mit Attrappen prüfbar).

    Wird das Gerät abgezogen, ein anderes zum Standard oder das gewünschte wieder angeschlossen, geht es von selbst dort weiter.
    """

    def __init__(self, art: int, wunsch: str = "", oeffne: Callable[[int, str], _Geraet] = _Geraet) -> None:
        self.wunsch = wunsch  # darf ein anderer Thread jederzeit ändern
        self._art, self._oeffne = art, oeffne
        self._geraet: Optional[_Geraet] = None
        self._seit = self._naechste_probe = float("-inf")
        self._gesperrt = ("", 0.0)  # (Kennung, bis wann): da, ließ sich aber nicht öffnen
        self._gemeldet = ""
        self.fehlt_seit: Optional[float] = None  # lesen darf es jeder Thread

    def hole(self, jetzt: float) -> list[Paket]:
        """Alle neuen Pakete; wirft nie, denn der Ton soll nach jedem Fehler wiederkommen."""
        try:
            if jetzt >= self._naechste_probe:
                self._naechste_probe = jetzt + GERAETEPROBE
                wunsch = "" if self.wunsch == self._gesperrt[0] and jetzt < self._gesperrt[1] else self.wunsch
                if self._geraet is not None and not self._geraet.ist_noch_richtig(self._art, wunsch):
                    self.schliesse()
                if self._geraet is None:
                    self._geraet, self._seit = self._oeffne_passendes(wunsch, jetzt), jetzt
                    self._gemeldet = ""
            if self._geraet is None:
                return []
            pakete = self._geraet.pakete()
            self.fehlt_seit = None
            return pakete
        except Exception as fehler:  # kein Gerät, abgezogen oder von einem Programm allein benutzt: später wieder
            if self.fehlt_seit is None:
                self.fehlt_seit = jetzt
            if str(fehler) != self._gemeldet:
                self._gemeldet = str(fehler)
                _log.warning("Ton %d gerade nicht verfügbar: %s", self._art, fehler)
            if self._geraet is not None and jetzt - self._seit >= GERAETEPROBE:
                self._naechste_probe = jetzt  # es lief schon: gleich das nächste suchen, statt eine Sekunde Ton zu verlieren
            self.schliesse()
            return []

    def _oeffne_passendes(self, wunsch: str, jetzt: float) -> _Geraet:
        try:
            return self._oeffne(self._art, wunsch)
        except ComFehler as fehler:
            if not wunsch:
                raise
            geraet = self._oeffne(self._art, "")
            _log.warning("Das gewählte Gerät lässt sich nicht öffnen, solange gilt das Standardgerät: %s", fehler)
            self._gesperrt = (wunsch, jetzt + SPERRE)
            return geraet

    def schliesse(self) -> None:
        geraet, self._geraet = self._geraet, None
        if geraet is not None:
            geraet.schliesse()


class Tonquelle:
    """Schreibt den Ton ab `beginn` (siehe `uhr`) in die Pipe `name`, bis `beende` kommt oder FFmpeg weg ist.

    Ein Thread hört dem Gerät zu, ein zweiter schreibt. Das Öffnen eines Geräts kann lange dauern (Bluetooth), und solange nichts
    in der Pipe ankommt, hält FFmpeg auch das Bild an.
    """

    def __init__(self, art: int, beginn: float, geraet: str = "", prozent: int = 100,
                 oeffne: Callable[[int, str], _Geraet] = _Geraet) -> None:
        self.name = rf"\\.\pipe\clipsel-{uuid.uuid4().hex}"
        self.art = art
        self.gehoert = False  # kam je ein Paket von einem Gerät?
        self._achse, self._verstaerker, self._geraete = Zeitachse(beginn), Verstaerker(prozent), Geraetewahl(art, geraet, oeffne)
        self._pakete: "deque[Paket]" = deque(maxlen=HOECHSTENS)
        self._gehoert_bis = beginn  # alles davor liegt schon in `_pakete`
        self._ende = threading.Event()
        # nur ausgehend, das erste und einzige Exemplar, nur von diesem Computer und mit diesem Konto erreichbar
        self._pipe = _CreateNamedPipeW(self.name, 0x00000002 | 0x00080000, 0x00000008, 1, _PIPE_PUFFER, 0, 0, ctypes.byref(nur_eigenes_konto()))
        if self._pipe in (None, _UNGUELTIG):
            raise ctypes.WinError(ctypes.get_last_error())
        self._threads = [threading.Thread(target=f, name=f"{f.__name__.strip('_')}-{art}", daemon=True) for f in (self._hoere, self._schreibe)]
        for t in self._threads:
            t.start()

    def stelle(self, geraet: str, prozent: int) -> None:
        """Wirkt ohne neues FFmpeg, der Puffer bleibt also voll."""
        self._geraete.wunsch, self._verstaerker.prozent = geraet, prozent

    def fehlt(self) -> float:
        """So viele Sekunden gibt es schon kein Gerät, das sich öffnen lässt. 0, solange eines läuft oder noch keines versucht ist."""
        seit = self._geraete.fehlt_seit
        return 0.0 if seit is None else uhr() - seit

    def versetze(self, sekunden: float) -> None:
        """Siehe `Zeitachse.versatz`; der Ton holt es unhörbar nach."""
        self._achse.versatz = sekunden

    def beende(self) -> None:
        """Erst FFmpeg beenden, dann hier: Ein volles Schreiben wartet sonst auf einen Leser."""
        self._ende.set()
        # weckt ConnectNamedPipe, falls FFmpeg die Pipe nie geöffnet hat
        griff = _CreateFileW(self.name, 0x80000000, 0, None, 3, 0, None)
        if griff not in (None, _UNGUELTIG):
            _CloseHandle(griff)
        bis = time.monotonic() + 3
        for t in self._threads:
            t.join(max(0.0, bis - time.monotonic()))

    def _hoere(self) -> None:
        com_start(mehrere_threads=True)
        try:
            while not self._ende.is_set():
                jetzt = uhr()
                pakete = self._geraete.hole(jetzt)
                self.gehoert = self.gehoert or bool(pakete)
                self._pakete.extend(pakete)
                self._gehoert_bis = jetzt  # erst nach dem Ablegen
                time.sleep(TAKT)
        finally:
            self._geraete.schliesse()
            com_ende()

    def _schreibe(self) -> None:
        try:
            if not _ConnectNamedPipe(self._pipe, None) and ctypes.get_last_error() != _SCHON_VERBUNDEN:
                return
            while not self._ende.is_set():
                strom = b""
                # Vor dem Leeren gemerkt: Was danach kommt, darf nicht schon als Stille gelten, sonst fehlte echter Ton.
                gehoert_bis = self._gehoert_bis
                while self._pakete:
                    zeit, daten = self._pakete.popleft()
                    if self._achse.fehlt(zeit) > HAPPEN * RATE:
                        if not self._sende(strom) or not self._hole_auf(zeit):
                            return
                        strom = b""
                    strom += self._achse.paket(zeit, self._verstaerker.wende_an(daten))
                strom += self._achse.stille_bis(max(gehoert_bis, uhr() - GEDULD) - VERZUG)  # fehlt mehr, folgt es in der nächsten Runde
                if strom and not self._sende(strom):
                    return  # FFmpeg ist beendet
                time.sleep(TAKT)
        except Exception:  # ohne Ton läuft das Bild weiter
            _log.exception("Tonthread beendet")
        finally:
            self._ende.set()  # auch das Gerät loslassen
            _CloseHandle(self._pipe)

    def _hole_auf(self, zeit: float) -> bool:
        """Füllt eine lange Lücke mit Stille. Steht das Bild, nimmt FFmpeg nach gut fünf Sekunden auch keinen Ton mehr (`gfxcapture`), und
        `_pakete` hebt nur die letzten 30 auf."""
        while self._achse.fehlt(zeit) > HAPPEN * RATE:
            if self._ende.is_set() or not self._sende(self._achse.stille_bis(zeit)):
                return False
        return True

    def _sende(self, daten: bytes) -> bool:
        while daten:
            n = w.DWORD()
            if not _WriteFile(self._pipe, daten, len(daten), ctypes.byref(n), None):
                return False
            daten = daten[n.value:]
        return True


class Pegelmesser:
    """Hört beim Mikrofon mit und meldet aus einem eigenen Thread höchstens zehnmal je Sekunde die Spitze von 0 bis 1."""

    def __init__(self, geraet: str, melde: Callable[[float], None], oeffne: Callable[[int, str], _Geraet] = _Geraet) -> None:
        self._geraete, self._melde = Geraetewahl(MIKROFON, geraet, oeffne), melde
        self._ende = threading.Event()
        self._thread = threading.Thread(target=self._lauf, name="pegel", daemon=True)
        self._thread.start()

    def beende(self) -> None:
        """Wartet nicht: Der Aufrufer ist der Hauptthread."""
        self._ende.set()

    def _lauf(self) -> None:
        com_start(mehrere_threads=True)
        try:
            while not self._ende.wait(PEGELTAKT):
                self._melde(min(1.0, max((spitze(daten) for _, daten in self._geraete.hole(uhr())), default=0) / VOLL))
        finally:
            self._geraete.schliesse()
            com_ende()

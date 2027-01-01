"""Aufnahmebereich mit der Maus aufziehen: halbdurchsichtiges Vollbild über alle Bildschirme."""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes as w
from typing import Callable, Optional, Sequence

from ..gemeinsam import ANLEITUNG, HOECHSTENS, VERSUCHE, gross_genug, mass_text, rechteck
from ..sprache import t
from .malen import Ebenenfenster, Leinwand, Schirm, Schrift, schirme, textbreite
from .schleife import (WM_ACTIVATE, WM_CLOSE, WM_DISPLAYCHANGE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, ZEIGER_KREUZ,
                       Schleife)
from .win32 import dll, funktion

_log = logging.getLogger(__name__)
_user32 = dll("user32")

WM_KEYDOWN, WM_RBUTTONUP, WM_CAPTURECHANGED, VK_ESCAPE = 0x0100, 0x0205, 0x0215, 0x1B
_DUNKEL = 0x73000000  # 45 Prozent Schwarz
_LOCH = 0x01000000  # unsichtbar, fängt aber die Maus; bei Alpha 0 ginge der Klick ans Fenster darunter

_GetSystemMetrics = funktion(_user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
_ShowWindow = funktion(_user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
_SetForegroundWindow = funktion(_user32, "SetForegroundWindow", w.BOOL, w.HWND)
_GetForegroundWindow = funktion(_user32, "GetForegroundWindow", w.HWND)
_SetFocus = funktion(_user32, "SetFocus", w.HWND, w.HWND)
_SetCapture = funktion(_user32, "SetCapture", w.HWND, w.HWND)
_ReleaseCapture = funktion(_user32, "ReleaseCapture", w.BOOL)

_laufend: Optional["_Auswahl"] = None

Fertig = Callable[[Optional[list[int]]], None]


def _schild(text: str, x: float, y: float, breite: int, hoehe: int, f: float) -> tuple[int, int, int, int]:
    """Lage eines Schilds mit Text; x ist die Mitte, alles bleibt in der Fläche."""
    schrift = Schrift(15 * f, "halbfett")
    b, h = round(textbreite(text, schrift) + 24 * f), round(schrift.hoehe + 12 * f)
    return round(min(max(x - b / 2, 0), breite - b)), round(min(max(y, 0), hoehe - h)), b, h


def _male_schild(l: Leinwand, text: str, lage: Sequence[int], f: float) -> None:
    x, y, b, h = lage
    l.rund(x, y, b, h, 8 * f, 0xFF17191B)
    l.text(x + 12 * f, y + 6 * f, text, Schrift(15 * f, "halbfett"), 0xFFECEAE5)


def _schirm_bei(monitore: Sequence[Schirm], x: float, y: float) -> Schirm:
    for m in monitore:
        mx, my, b, h = m.ganz
        if mx <= x < mx + b and my <= y < my + h:
            return m
    return monitore[0]


def _mass(auswahl: Sequence[int], schirm: Schirm) -> tuple[str, tuple[int, int, int, int]]:
    """Text und Lage des Maß-Schilds. Es bleibt auf dem Bildschirm der Auswahl: Daneben ist bei verschieden großen vielleicht nichts zu sehen."""
    x, y, b, h = auswahl
    mx, my, breite, hoehe = schirm.ganz
    f = schirm.faktor
    text = mass_text(auswahl)
    unter = y + h + 8 * f
    sx, sy, sb, sh = _schild(text, x + b / 2 - mx, (unter if unter + 36 * f <= my + hoehe else y + h - 40 * f) - my, breite, hoehe, f)
    return text, (sx + mx, sy + my, sb, sh)


def zeichne(l: Leinwand, auswahl: Optional[Sequence[int]], monitore: Sequence[Schirm]) -> None:
    """Abdunkeln, Auswahl freilassen, Maß und Anleitung zeigen (auch ohne Fenster nutzbar).

    `auswahl` und die Monitore zählen ab der linken oberen Ecke der Leinwand.
    """
    l.ersetze(0, 0, l.breite, l.hoehe, _DUNKEL)
    if auswahl and auswahl[2] > 0 and auswahl[3] > 0:
        l.ersetze(*auswahl, _LOCH)
    anleitung = t(ANLEITUNG)
    for m in monitore:
        x, y, b, _ = m.ganz
        _male_schild(l, anleitung, _schild(anleitung, x + b / 2, y + 48 * m.faktor, l.breite, l.hoehe, m.faktor), m.faktor)
    if not auswahl:
        return
    x, y, b, h = auswahl
    schirm = _schirm_bei(monitore, x + b / 2, y + h / 2)
    f = schirm.faktor
    l.rahmen(x - f, y - f, b + 2 * f, h + 2 * f, 0xFFFFC04D, 2 * f)
    text, lage = _mass(auswahl, schirm)
    _male_schild(l, text, lage, f)


def _huelle(auswahl: Sequence[int], breite: int, hoehe: int, monitore: Sequence[Schirm]) -> list[int]:
    """Alles, was zu einer Auswahl gemalt wird: Fläche, Rahmen und Maß-Schild."""
    x, y, b, h = auswahl
    schirm = _schirm_bei(monitore, x + b / 2, y + h / 2)
    sx, sy, sb, sh = _mass(auswahl, schirm)[1]
    rand = int(2 * schirm.faktor) + 2
    links, oben = max(0, min(x - rand, sx)), max(0, min(y - rand, sy))
    rechts, unten = min(breite, max(x + b + rand, sx + sb)), min(hoehe, max(y + h + rand, sy + sh))
    return [links, oben, rechts - links, unten - oben]


def _vereint(a: Sequence[int], b: Sequence[int]) -> list[int]:
    x, y = min(a[0], b[0]), min(a[1], b[1])
    return [x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y]


class _Auswahl(Ebenenfenster):
    KLASSE = "ClipselBereich"
    ZEIGER = ZEIGER_KREUZ

    def __init__(self, schleife: Schleife, fertig: Fertig, faktor: Optional[float]) -> None:
        self._schleife = schleife
        self._fertig = fertig
        self._start: Optional[tuple[int, int]] = None
        self._auswahl: Optional[list[int]] = None
        self._uhren: list[int] = []
        self._aktiv = False
        self.vorbei = False
        self.leinwand: Optional[Leinwand] = None

        # virtueller Bildschirm: x und y sind negativ, wenn ein Monitor links oder über dem Hauptbildschirm steht
        self._x, self._y, breite, hoehe = (_GetSystemMetrics(i) for i in (76, 77, 78, 79))
        self._monitore = [Schirm((m.ganz[0] - self._x, m.ganz[1] - self._y, m.ganz[2], m.ganz[3]), m.arbeit, m.haupt,
                                 faktor or m.faktor) for m in schirme()]
        super().__init__(t("Aufnahmebereich wählen"), 0, self._x, self._y, breite, hoehe)
        try:
            self.leinwand = Leinwand(breite, hoehe)
            zeichne(self.leinwand, None, self._monitore)
            self.uebertrage(self.leinwand, self._x, self._y)
        except Exception:
            self.zerstoere()
            raise
        _ShowWindow(self.hwnd, 5)  # SW_SHOW
        self._versuch = 0
        self._uhren.append(schleife.nach(HOECHSTENS, lambda: self._ende(None)))
        self._hole_fokus()

    def _hole_fokus(self) -> None:
        """Ohne Fokus käme Esc nicht an; Windows gibt ihn nicht immer beim ersten Mal."""
        if self.vorbei:
            return
        _SetForegroundWindow(self.hwnd)
        _SetFocus(self.hwnd)
        if _GetForegroundWindow() == self.hwnd:
            return
        self._versuch += 1
        if self._versuch < VERSUCHE:
            self._uhren.append(self._schleife.nach(0.1, self._hole_fokus))
        else:
            self._ende(None)

    def _ende(self, ergebnis: Optional[list[int]]) -> None:
        global _laufend
        if self.vorbei:
            return
        self.vorbei = True
        for uhr in self._uhren:
            self._schleife.stopp(uhr)
        if self._start is not None:
            self._start = None
            _ReleaseCapture()
        self.zerstoere()
        if self.leinwand:
            self.leinwand.frei()
            self.leinwand = None
        _laufend = None
        self._fertig(None if ergebnis is None else [ergebnis[0] + self._x, ergebnis[1] + self._y, *ergebnis[2:]])

    def _setze(self, neu: Optional[list[int]]) -> None:
        """Nur den Teil neu malen und übertragen, der sich geändert hat."""
        l = self.leinwand
        if l is None or neu == self._auswahl:
            return
        teile = [_huelle(a, l.breite, l.hoehe, self._monitore) for a in (self._auswahl, neu) if a]
        geaendert = teile[0] if len(teile) == 1 else _vereint(*teile)
        self._auswahl = neu
        l.schneide(geaendert)
        zeichne(l, neu, self._monitore)
        l.schneide(None)
        self.uebertrage(l, self._x, self._y, geaendert)

    def _rechteck(self, lparam: int) -> list[int]:
        x, y = ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value
        assert self._start is not None and self.leinwand is not None
        return rechteck(*self._start, x, y, self.leinwand.breite, self.leinwand.hoehe)

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        if self.vorbei:
            return None
        if msg == WM_LBUTTONDOWN:
            self._start = (ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value)
            self._setze(None)
            _SetCapture(self.hwnd)
        elif msg == WM_MOUSEMOVE:
            if self._start is not None:
                self._setze(self._rechteck(lparam))
        elif msg == WM_LBUTTONUP:
            if self._start is None:
                return 0
            r = self._rechteck(lparam)
            self._start = None  # vor ReleaseCapture, sonst gilt dessen Meldung als Störung
            _ReleaseCapture()
            if gross_genug(r):
                self._ende(r)
            else:  # zu klein: stehen lassen, Maß mit Hinweis zeigen, neu ziehen
                self._setze(r)
        elif msg in (WM_RBUTTONUP, WM_CLOSE, WM_DISPLAYCHANGE):  # rechts erst beim Loslassen: sonst Kontextmenü darunter
            self._ende(None)
        elif msg == WM_KEYDOWN and wparam == VK_ESCAPE:
            self._ende(None)
        elif msg == WM_CAPTURECHANGED:
            if self._start is not None:
                self._start = None
                self._ende(None)
        elif msg == WM_ACTIVATE:
            if wparam & 0xFFFF:
                self._aktiv = True
            elif self._aktiv:
                self._ende(None)
            return None
        else:
            return None  # auch WM_MOUSEACTIVATE: dieses Fenster darf den Fokus holen
        return 0


def waehle_bereich(schleife: Schleife, fertig: Fertig, faktor: Optional[float] = None) -> None:
    """Ruft `fertig` genau einmal mit [x, y, breite, hoehe] oder None (abgebrochen)."""
    global _laufend
    if _laufend is not None:
        fertig(None)
        return
    gerufen: list[bool] = []

    def einmal(ergebnis: Optional[list[int]]) -> None:
        gerufen.append(True)
        fertig(ergebnis)

    try:
        auswahl = _Auswahl(schleife, einmal, faktor)
    except OSError:
        if gerufen:  # der Fehler kommt aus `fertig` selbst
            raise
        _log.exception("Bereichswahl lässt sich nicht öffnen")
        fertig(None)
        return
    if not auswahl.vorbei:
        _laufend = auswahl

"""Kleines Fenster unten rechts nach dem Speichern eines Clips; nimmt nie den Fokus."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w
from pathlib import Path
from typing import Any, Callable, Optional

from ..gemeinsam import (BILD_B, BILD_H, CLIP_BREITE, CLIP_TAKT, DAUER, RAND, Ablauf, clip_notiz, dauer_text,
                         ecke_unten_rechts, klein_knopf, lesezeit)
from ..sprache import Satz, t
from .malen import (WS_EX_NOACTIVATE, Ebenenfenster, Leinwand, Schirm, Schrift, mauszeiger, schirm_am_zeiger, schirm_bei,
                    textbreite, umbrich)
from .schleife import WM_CLOSE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, ZEIGER_HAND, ZEIGER_PFEIL, Schleife
from .win32 import dll, funktion

_user32 = dll("user32")

_KNOEPFE = {"zu": Satz("Schließen"), "ansehen": Satz("Ansehen"), "bearbeiten": Satz("Bearbeiten"), "umwandeln": Satz("Umwandeln")}

WM_SETCURSOR, WM_MOUSELEAVE = 0x0020, 0x02A3


class _MAUSSPUR(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("dwFlags", w.DWORD), ("hwndTrack", w.HWND), ("dwHoverTime", w.DWORD)]


_TrackMouseEvent = funktion(_user32, "TrackMouseEvent", w.BOOL, ctypes.POINTER(_MAUSSPUR))
_LoadCursorW = funktion(_user32, "LoadCursorW", w.HANDLE, w.HINSTANCE, ctypes.c_void_p)
_SetCursor = funktion(_user32, "SetCursor", w.HANDLE, w.HANDLE)
_GetWindowRect = funktion(_user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))


class Clipfenster(Ebenenfenster):
    KLASSE = "ClipselClipfenster"

    def __init__(self, schleife: Schleife, aktion: Callable[[str, dict], None], faktor: Optional[float] = None) -> None:
        self._schleife = schleife
        self._aktion = aktion
        self._fester_faktor = faktor
        self._faktor = 1.0
        self._clip: Optional[dict] = None
        self._im_ablage = False  # der gezeigte Clip war schon beim Speichern in der Zwischenablage
        self._hinweis = ""  # Meldung ohne Clip
        self._notiz = ""  # ersetzt die zweite Zeile, nachdem „Klein kopieren“ etwas zu sagen hatte
        self._klein: Optional[dict] = None  # wie weit das Verkleinern ist, vielleicht das eines anderen Clips
        self._kopiert_text = Satz("Kopieren")
        self._bild: Optional[Leinwand] = None
        self._leinwand: Optional[Leinwand] = None
        self._ablauf = Ablauf()
        self._uhr = 0
        self._ort = (0, 0)
        self._arbeit = (0, 0, 0, 0)  # Arbeitsbereich des Bildschirms, auf dem es steht
        self._hover = ""
        self._gedrueckt = ""
        self.knoepfe: dict[str, tuple[int, int, int, int]] = {}
        self.sichtbar = False
        super().__init__(t("Clip gespeichert"), WS_EX_NOACTIVATE)
        self.unsichtbar = self.nimm_vom_mitschnitt_aus()

    def zeige(self, clip: dict, kopiert: bool) -> None:
        self._clip, self._im_ablage, self._notiz = clip, kopiert, ""
        self._kopiert_text = Satz("Kopieren")
        self._oeffne(DAUER)

    def hinweis(self, text: str) -> None:
        self._clip = None
        self._hinweis = text
        self._oeffne(lesezeit(text))

    def gezeigt(self) -> Optional[str]:
        """Pfad des Clips, der gerade zu sehen ist."""
        return self._clip["pfad"] if self.sichtbar and self._clip is not None else None

    def notiz(self, text: str) -> None:
        """Ein Satz zum gezeigten Clip an der Stelle der zweiten Zeile."""
        if self.gezeigt() is not None:
            self._notiz = text
            self._ablauf.neu()
            self._baue()

    def klein(self, stand: Optional[dict]) -> None:
        """`stand` ist `klein` aus dem Stand für die Seite; der Knopf zeigt, wie weit es ist."""
        vorher, self._klein = klein_knopf(self._klein, self._clip)[0], stand
        if self.sichtbar and klein_knopf(stand, self._clip)[0] != vorher:  # höchstens einmal je Prozent
            self._male()

    def neue_sprache(self) -> None:
        self._notiz = ""
        self.betitle(t("Clip gespeichert"))
        if self.sichtbar:
            self._baue()

    def schliesse(self) -> None:
        self._schleife.stopp(self._uhr)
        self._uhr = 0
        self.verstecke()
        self.sichtbar = False
        self._hover = self._gedrueckt = ""
        for leinwand in (self._bild, self._leinwand):
            if leinwand:
                leinwand.frei()
        self._bild = self._leinwand = None

    def _s(self, wert: float) -> int:
        return round(wert * self._faktor)

    def monitore_geaendert(self) -> None:
        """Bleibt auf seinem Bildschirm; fehlt er, auf dem nächstgelegenen."""
        if self.sichtbar:
            x, y, breite, hoehe = self._arbeit
            self._stelle_auf(schirm_bei(x + breite // 2, y + hoehe // 2))

    def _stelle_auf(self, schirm: Schirm) -> None:
        self._faktor = self._fester_faktor or schirm.faktor
        self._hover = self._gedrueckt = ""
        self._arbeit = schirm.arbeit
        self._lade_bild()
        self._baue()

    def _oeffne(self, dauer: float) -> None:
        self._stelle_auf(schirm_am_zeiger())
        self.zeige_ohne_fokus()
        self.sichtbar = True
        self._ablauf = Ablauf(dauer)
        if not self._uhr:
            self._uhr = self._schleife.wiederhole(CLIP_TAKT, self._takt)

    def _baue(self) -> None:
        breite, hoehe = self._ordne()
        extra = self._s(RAND) - RAND  # der Rand wächst mit der Vergrößerung
        self._ort = ecke_unten_rechts(self._arbeit, breite + extra, hoehe + extra)
        if self._leinwand:
            self._leinwand.frei()
        self._leinwand = Leinwand(breite, hoehe)
        self._male()

    def _lade_bild(self) -> None:
        if self._bild:
            self._bild.frei()
            self._bild = None
        if self._clip is None:
            return
        self._bild = Leinwand(self._s(BILD_B), self._s(BILD_H))
        self._bild.leere(0xFF111314)
        adresse = self._clip.get("bild")
        if adresse:
            self._bild.decke(str(Path.from_uri(adresse)))  # ohne Vorschaubild bleibt die Fläche dunkel

    def _ordne(self) -> tuple[int, int]:
        """Legt Knöpfe und Textzeilen in echten Pixeln fest und gibt die Fenstergröße."""
        s = self._s
        breite, rand = s(CLIP_BREITE), s(15)  # 14 Innenabstand und 1 Rahmen
        innen = breite - 2 * rand
        titel, notiz = Schrift(15 * self._faktor, "fett"), Schrift(14 * self._faktor)
        zu_b = round(textbreite(t(_KNOEPFE["zu"]), Schrift(15 * self._faktor, "halbfett"))) + s(22)
        zu_h = s(44)
        platz = innen - zu_b - s(8)
        titel_text, notiz_text = (self._hinweis, "") if self._clip is None else (
            t("Clip gespeichert"), self._notiz or clip_notiz(self._clip, self._im_ablage))
        zeilen = [(z, titel, 0xFFECEAE5) for z in umbrich(titel_text, platz, lambda z: textbreite(z, titel), 6)]
        zeilen += [(z, notiz, 0xFFC3C7C9) for z in umbrich(notiz_text, platz, lambda z: textbreite(z, notiz), 3)]
        text_h = sum(schrift.hoehe for _, schrift, _ in zeilen)
        kopf_h = max(zu_h, text_h)
        y = rand + (kopf_h - text_h) // 2
        self._zeilen = []
        for text, schrift, farbe in zeilen:
            self._zeilen.append((rand, y, text, schrift, farbe))
            y += schrift.hoehe
        self.knoepfe = {"zu": (breite - rand - zu_b, rand, zu_b, zu_h)}
        unten = rand + kopf_h
        if self._clip is not None:
            y = unten + s(8)
            self.knoepfe["bild"] = (rand, y, s(BILD_B), s(BILD_H))
            y += s(BILD_H) + s(12)
            spalte = (innen - s(8)) // 2
            # „Umwandeln“ gibt es auch im Hauptfenster; ein Knopf mehr machte dieses hier voller
            for namen in (("ansehen", "kopieren"), ("bearbeiten", "klein_kopieren" if self._clip.get("klein") else "umwandeln")):
                for i, name in enumerate(namen):
                    self.knoepfe[name] = (rand + i * (innen - spalte), y, spalte, s(44))
                y += s(44) + s(8)
            unten = y - s(8)
        return breite, unten + rand

    def _male(self) -> None:
        l = self._leinwand
        if l is None:
            return
        s, f = self._s, self._faktor
        l.leere()
        l.rund(0, 0, l.breite, l.hoehe, s(16), 0xFF2A2F33, 0xFF454C51, f)
        for x, y, text, schrift, farbe in self._zeilen:
            l.text(x, y, text, schrift, farbe)
        halbfett = Schrift(15 * f, "halbfett")
        klein, anteil = klein_knopf(self._klein, self._clip)
        for name, (x, y, b, h) in self.knoepfe.items():
            if name == "bild":
                self._male_bild(x, y, b, h)
                continue
            arbeitet = name == "klein_kopieren" and anteil is not None
            darueber = name == self._hover and not arbeitet
            schriftfarbe = 0xFFECEAE5
            if name == "zu":
                if darueber:
                    l.rund(x, y, b, h, s(10), 0xFF3A3F43)
            elif name == "ansehen":
                gelb = 0xFFFFD07A if darueber else 0xFFFFC04D
                l.rund(x, y, b, h, s(10), gelb, gelb, f)
                schriftfarbe = 0xFF1B1608
            else:
                l.rund(x, y, b, h, s(10), 0xFF2E3337 if darueber else 0xFF24282B, 0xFF3A3F43, f)
            if arbeitet and anteil is not None:
                l.rund(x + s(12), y + h - s(8), b - s(24), s(3), s(1.5), 0xFF454C51)
                if anteil > 0:
                    l.rund(x + s(12), y + h - s(8), max(s(3), (b - s(24)) * anteil), s(3), s(1.5), 0xFFFFC04D)
            text = klein if name == "klein_kopieren" else t(self._kopiert_text if name == "kopieren" else _KNOEPFE[name])
            oben = y + (h - halbfett.hoehe) / 2
            l.text(x + (b - textbreite(text, halbfett)) / 2, oben, text, halbfett, schriftfarbe)
        self.uebertrage(l, *self._ort)

    def _male_bild(self, x: int, y: int, b: int, h: int) -> None:
        l, s = self._leinwand, self._s
        if l is None or self._bild is None or self._clip is None:
            return
        l.lege(self._bild, x, y, s(10))
        schrift = Schrift(13 * self._faktor, "halbfett")
        text = dauer_text(self._clip.get("dauer") or 0)
        tb = round(textbreite(text, schrift))
        kb, kh = tb + s(16), schrift.hoehe + s(4)
        kx, ky = x + b - kb - s(8), y + h - kh - s(8)
        l.rund(kx, ky, kb, kh, s(6), 0xFF111314)
        l.text(kx + s(8), ky + s(2), text, schrift, 0xFFFFFFFF)

    def _knopf_bei(self, x: int, y: int) -> str:
        for name, (kx, ky, b, h) in self.knoepfe.items():
            if kx <= x < kx + b and ky <= y < ky + h:
                return name
        return ""

    def _tu(self, name: str) -> None:
        if name == "zu":
            self.schliesse()
            return
        clip = self._clip
        if clip is None:
            return
        was = "ansehen" if name == "bild" else name
        if was == "klein_kopieren":
            if klein_knopf(self._klein, clip)[1] is not None:
                return  # läuft schon, der Knopf zeigt es
            self._ablauf.neu()
        elif was == "kopieren":
            self._kopiert_text, self._notiz = Satz("Kopiert"), ""
            self._ablauf.neu()
            self._baue()
        else:
            self.schliesse()  # es geht im Hauptfenster weiter
        self._aktion(was, clip)

    def _maus_darueber(self) -> bool:
        r = w.RECT()
        _GetWindowRect(self.hwnd, ctypes.byref(r))
        x, y = mauszeiger()
        return r.left <= x < r.right and r.top <= y < r.bottom

    def _takt(self) -> None:
        if self._ablauf.takt(CLIP_TAKT, self._maus_darueber()):
            self.schliesse()

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        if msg == WM_MOUSEMOVE:
            name = self._knopf_bei(*_punkt(lparam))
            if name != self._hover:
                self._hover = name
                self._male()
            spur = _MAUSSPUR(ctypes.sizeof(_MAUSSPUR), 2, self.hwnd, 0)  # 2 = TME_LEAVE
            _TrackMouseEvent(ctypes.byref(spur))
            _SetCursor(_LoadCursorW(None, ZEIGER_HAND if name else ZEIGER_PFEIL))
            return 0
        if msg == WM_SETCURSOR:
            _SetCursor(_LoadCursorW(None, ZEIGER_HAND if self._hover else ZEIGER_PFEIL))
            return 1
        if msg == WM_MOUSELEAVE:
            if self._hover:
                self._hover = ""
                self._male()
            return 0
        if msg == WM_LBUTTONDOWN:
            self._gedrueckt = self._knopf_bei(*_punkt(lparam))
            return 0
        if msg == WM_LBUTTONUP:
            name, self._gedrueckt = self._gedrueckt, ""
            if name and name == self._knopf_bei(*_punkt(lparam)):
                self._tu(name)
            return 0
        if msg == WM_CLOSE:
            self.schliesse()
            return 0
        return super().nachricht(msg, wparam, lparam)


def _punkt(lparam: Any) -> tuple[int, int]:
    return ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value

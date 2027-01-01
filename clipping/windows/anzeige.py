"""Kleine Marke im Vordergrund, die den Zustand von Puffer und Aufnahme zeigt; nimmt nie den Fokus."""
from __future__ import annotations

import time
from typing import Callable, Optional

from ..gemeinsam import MARKE_ABSTAND, MARKE_ANFANG, MARKE_HOEHE, MARKE_PUNKT, Rechteck, beschriftung, platz, verdeckt
from ..sprache import t
from .malen import WS_EX_NOACTIVATE, Ebenenfenster, Leinwand, Schrift, schirme, textbreite
from .schleife import WM_CLOSE, WM_DPICHANGED, WM_LBUTTONDOWN, ZEIGER_HAND, Schleife

FARBEN = {"gruen": 0xFF7CCF95, "rot": 0xFFFF6B57, "grau": 0xFF999EA3, "gelb": 0xFFFFC04D}


class Anzeige(Ebenenfenster):
    KLASSE = "ClipselAnzeige"
    ZEIGER = ZEIGER_HAND

    def __init__(self, schleife: Schleife, bei_klick: Callable[[], None], faktor: Optional[float] = None) -> None:
        self._schleife = schleife
        self._bei_klick = bei_klick
        self.fenster_lage: Callable[[], tuple[Optional[Rechteck], bool]] = lambda: (None, False)  # `Hauptfenster.lage`: ihm weicht die Marke
        self._fester_faktor = faktor
        self._zustand = MARKE_ANFANG
        self._an = False
        self._uhr = 0
        self._gemalt: Optional[tuple] = None
        self.nur_punkt = False
        self.sichtbar = False
        super().__init__(t("Clipping-Zustand"), WS_EX_NOACTIVATE)
        self.unsichtbar = self.nimm_vom_mitschnitt_aus()

    def setze(self, zustand: dict) -> None:
        self._zustand = dict(zustand)
        self._aktualisiere()

    def zeige(self, an: bool) -> None:
        self._an = an
        self._aktualisiere()

    def monitore_geaendert(self) -> None:
        self._gemalt = None
        self._aktualisiere()

    def neue_sprache(self) -> None:
        self.betitle(t("Clipping-Zustand"))
        self._aktualisiere()

    def weiche(self) -> None:
        """Das Hauptfenster liegt anders oder hat den Fokus gewechselt."""
        self._aktualisiere()

    def schliesse(self) -> None:
        self._an = False
        self._aktualisiere()
        self.zerstoere()

    def _aktualisiere(self) -> None:
        if not self.hwnd:
            return
        laeuft = self._an and self._zustand.get("aufnahme_seit") is not None
        if laeuft and not self._uhr:
            self._uhr = self._schleife.wiederhole(0.5, self._aktualisiere)
        elif not laeuft and self._uhr:
            self._schleife.stopp(self._uhr)
            self._uhr = 0
        monitore = schirme() if self._an else []
        if not monitore:
            self.verstecke()
            self.sichtbar = False
            return
        haupt = next((i for i, m in enumerate(monitore) if m.haupt), 0)
        index, nur_punkt = platz([m.ganz for m in monitore], haupt, self._zustand.get("flaeche"))
        self.nur_punkt = nur_punkt and not self.unsichtbar  # im Mitschnitt unsichtbar stört der Text nicht
        schirm = monitore[index]
        farbe, text = beschriftung(self._zustand, time.time())
        stand = (farbe, "" if self.nur_punkt else text, schirm.arbeit, self._fester_faktor or schirm.faktor)
        if verdeckt(self._rechteck(*stand[1:]), *self.fenster_lage()):
            self.verstecke()
            self.sichtbar = False
            return
        if stand != self._gemalt or not self.sichtbar:
            self._male(*stand)
            self._gemalt = stand
        self.zeige_ohne_fokus()  # auch ohne Änderung: wieder über andere Vordergrundfenster
        self.sichtbar = True

    def _rechteck(self, text: str, arbeit: Rechteck, f: float) -> Rechteck:
        if text:
            breite, hoehe = round(textbreite(text, Schrift(13 * f, "halbfett")) + 38 * f), round(MARKE_HOEHE * f)
        else:
            breite = hoehe = round(MARKE_PUNKT * f)
        abstand = round(MARKE_ABSTAND * f)
        x, y, b, _ = arbeit
        return x + b - breite - abstand, y + abstand, breite, hoehe

    def _male(self, farbe: str, text: str, arbeit: Rechteck, f: float) -> None:
        schrift = Schrift(13 * f, "halbfett")
        x_links, y_oben, breite, hoehe = self._rechteck(text, arbeit, f)
        l = Leinwand(breite, hoehe)
        try:
            l.rund(0, 0, breite, hoehe, hoehe / 2, 0xEB17191B, 0xFF454D52, f)
            l.kreis(15 * f if text else breite / 2, hoehe / 2, 4.5 * f, FARBEN[farbe])
            if text:
                l.text(27 * f, (hoehe - schrift.hoehe) / 2, text, schrift, 0xFFECEAE5)
            self.uebertrage(l, x_links, y_oben)
        finally:
            l.frei()  # Windows hat den Inhalt übernommen

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        if msg == WM_LBUTTONDOWN:
            self._bei_klick()
            return 0
        if msg == WM_DPICHANGED:  # kommt auch mitten in `_male`, wenn die Marke selbst den Bildschirm wechselt: erst danach nachsehen
            self._schleife.im_hauptthread(self._aktualisiere)
            return 0
        if msg == WM_CLOSE:
            return 0
        return super().nachricht(msg, wparam, lparam)

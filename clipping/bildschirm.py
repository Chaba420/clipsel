"""Bildschirme und aktives Fenster über X11 abfragen (eigene Verbindung, daher auch neben GTK nutzbar)."""
from __future__ import annotations

import os
import time
from typing import Any, Optional

from Xlib import X, display, error
from Xlib.ext import randr, shape  # noqa: F401  (`randr` meldet seine Aufrufe an)

from .flaeche import Flaeche, Monitor


_STREIFEN = 4  # Bildpunkte; so viel darf von einem Fenster hereinragen, etwa von einer ausgeblendeten Leiste
_AUF_ALLEN = 0xFFFFFFFF  # als _NET_WM_DESKTOP
_WURZEL_NEU = ("_NET_ACTIVE_WINDOW", "_NET_CLIENT_LIST_STACKING", "_NET_CURRENT_DESKTOP")
_FENSTER_NEU = ("_NET_WM_STATE", "_NET_WM_DESKTOP", "_NET_WM_WINDOW_TYPE", "_GTK_FRAME_EXTENTS")  # der Titel ändert sich in einem Chat dauernd
_NACHSEHEN = 2.0  # Sekunden; dazwischen sieht `vollbild` nur nach, wenn der X-Server eine Änderung gemeldet hat


class Bildschirm:
    _blick: tuple[float, Any, bool] = (0.0, None, False)  # (gilt bis, wonach gefragt war, Vollbild)
    _lauscht: Optional[dict[int, Any]] = None  # die Fenster, deren Änderungen der X-Server meldet; None: auch die des Wurzelfensters noch nicht

    def __init__(self) -> None:
        self._d = display.Display()
        self._wurzel = self._d.screen().root
        self._zuletzt: Optional[int] = None  # letztes fremdes Fenster im Vordergrund

    def monitore(self) -> list[Monitor]:
        antwort = self._wurzel.xrandr_get_monitors()
        return [Monitor(self._d.get_atom_name(m.name), bool(m.primary),
                        Flaeche(m.x, m.y, m.width_in_pixels, m.height_in_pixels)) for m in antwort.monitors]

    def _wert(self, fenster: Any, name: str) -> Optional[list[int]]:
        e = fenster.get_full_property(self._d.intern_atom(name), X.AnyPropertyType)
        return list(e.value) if e is not None and len(e.value) else None

    def _ist_flaechig(self, fenster: Any, *namen: str) -> bool:
        """Desktop und Leisten sind keine Fenster: sonst würde „fenster“ den ganzen Bildschirm aufnehmen."""
        arten = self._wert(fenster, "_NET_WM_WINDOW_TYPE") or []
        return any(self._d.intern_atom(f"_NET_WM_WINDOW_TYPE_{n}") in arten for n in namen or ("DESKTOP", "DOCK"))

    def aktives_fenster(self) -> Optional[Flaeche]:
        """Fläche des aktiven Fensters ohne Schatten. Ist ein eigenes vorn, gilt das letzte fremde, solange es sichtbar ist."""
        try:
            nummer = self._wert(self._wurzel, "_NET_ACTIVE_WINDOW")
            if not nummer or not nummer[0]:
                return None
            fenster = self._d.create_resource_object("window", nummer[0])
            if (self._wert(fenster, "_NET_WM_PID") or [0])[0] == os.getpid():
                if self._zuletzt is None:
                    return None
                fenster = self._d.create_resource_object("window", self._zuletzt)
                if fenster.get_attributes().map_state != X.IsViewable:
                    return None
            elif self._ist_flaechig(fenster):
                return None
            else:
                self._zuletzt = nummer[0]
            g, ort = fenster.get_geometry(), fenster.translate_coords(self._wurzel, 0, 0)
            # translate_coords rechnet hier vom Wurzelfenster ins Fenster, daher das Minus
            l, r, o, u = self._wert(fenster, "_GTK_FRAME_EXTENTS") or (0, 0, 0, 0)
            return Flaeche(-ort.x + l, -ort.y + o, g.width - l - r, g.height - o - u)
        except error.XError:
            return None  # das Fenster wurde gerade geschlossen

    def klasse_vorn(self, eigen: int, art: str = "fenster", bereich: Optional[list[int]] = None) -> str:
        """Klasse (WM_CLASS) des Programms im Vollbild auf dem Bildschirm dieser Quelle, sonst des Fensters im Vordergrund; leer für den
        Desktop, Leisten und Fenster des Prozesses `eigen`."""
        nummer = (self._vollbild_zu_sehen(art, bereich) if art != "fenster" else 0) or (self._wert(self._wurzel, "_NET_ACTIVE_WINDOW") or [0])[0]
        if not nummer:
            return ""
        fenster = self._d.create_resource_object("window", nummer)
        if (self._wert(fenster, "_NET_WM_PID") or [0])[0] == eigen or self._ist_flaechig(fenster):
            return ""
        klasse = fenster.get_wm_class()  # (Instanz, Klasse)
        return klasse[1] or klasse[0] if klasse else ""

    def vollbild(self, art: str, bereich: Optional[list[int]], nur_aktives: bool = False) -> bool:
        """Ist auf dem Bildschirm dieser Quelle zuoberst ein Fenster zu sehen, das ihn füllt? Clipsel selbst, Desktop und Leisten zählen nicht.

        Bei „fenster“ und mit `nur_aktives` muss es das aktive sein, sonst darf der Fokus auf einem anderen Bildschirm liegen.
        Der Motor fragt fünfmal je Sekunde. Jedes Mal alles nachzulesen kostete ein halbes Prozent eines Prozessorkerns."""
        nur_aktives = nur_aktives or art == "fenster"
        frage, jetzt = (art, bereich, nur_aktives), time.monotonic()
        if self._etwas_neu() or jetzt >= self._blick[0] or self._blick[1] != frage:
            self._blick = jetzt + _NACHSEHEN, frage, self._sieh_nach(*frage)
        return self._blick[2]

    def _etwas_neu(self) -> bool:
        """Leert die Meldungen des X-Servers. Kam eine, die das Vollbild betreffen kann?"""
        if self._lauscht is None:
            return False
        neu = False
        wurzel, fenster = ([self._d.intern_atom(n) for n in namen] for namen in (_WURZEL_NEU, _FENSTER_NEU))
        while self._d.pending_events():
            ereignis = self._d.next_event()
            atom = getattr(ereignis, "atom", None)  # ohne: Es wurde verschoben, gezeigt, versteckt oder geschlossen
            neu |= atom in wurzel if getattr(ereignis, "window", None) == self._wurzel else atom is None or atom in fenster
        return neu

    def _lausche(self, nummer: int, fenster: Any) -> None:
        assert self._lauscht is not None
        if nummer not in self._lauscht:
            fenster.change_attributes(event_mask=X.PropertyChangeMask | X.StructureNotifyMask, onerror=error.CatchError())
            self._lauscht[nummer] = fenster

    def _sieh_nach(self, art: str, bereich: Optional[list[int]], nur_aktives: bool) -> bool:
        if self._lauscht is None:
            self._wurzel.change_attributes(event_mask=X.PropertyChangeMask)
            self._lauscht = {}
        angesehen: set[int] = set()
        try:
            aktiv, stapel = self._stapel(nur_aktives)
            gemeint = [m.flaeche for m in self._gemeint(self.monitore(), art, bereich)]
            leiste, davor = False, 0  # `davor`: das Fenster, zu dem alles gehört, was bis hier darüber lag
            for nummer in reversed(stapel):
                fenster = self._d.create_resource_object("window", nummer)
                angesehen.add(nummer)
                self._lausche(nummer, fenster)  # vor dem Lesen, sonst ginge eine Änderung dazwischen verloren
                try:
                    f = self._zu_sehen(fenster, gemeint)
                    if f is None or nummer != aktiv and self._ist_einblendung(fenster):
                        continue
                    if self._ist_flaechig(fenster, "DOCK"):
                        leiste = True
                        continue
                    if self._ist_vollbild(fenster, f, gemeint, art, bereich, nummer == aktiv):
                        # mit dem Programm vorn weicht die Leiste von selbst, manche Fenstermanager führen sie trotzdem weiter oben
                        return (nummer == aktiv or not leiste) and davor in (0, nummer)
                    besitzer = (self._wert(fenster, "WM_TRANSIENT_FOR") or [0])[0] if nummer != aktiv else 0
                    if not besitzer or davor not in (0, nummer, besitzer):
                        return False
                    davor = besitzer  # vielleicht ein Menü des Spiels
                except error.XError:
                    continue  # das Fenster wurde gerade geschlossen
            return False
        except error.XError:
            return False
        finally:
            for nummer in self._lauscht.keys() - angesehen:
                self._lauscht.pop(nummer).change_attributes(event_mask=X.NoEventMask, onerror=error.CatchError())  # vielleicht gibt es es nicht mehr

    def _stapel(self, nur_aktives: bool = False) -> tuple[int, list[int]]:
        """(aktives Fenster, alle Fenster von unten nach oben)"""
        aktiv = (self._wert(self._wurzel, "_NET_ACTIVE_WINDOW") or [0])[0]
        stapel = [] if nur_aktives else self._wert(self._wurzel, "_NET_CLIENT_LIST_STACKING") or []
        return aktiv, stapel + [aktiv] if aktiv and aktiv not in stapel else stapel  # die Liste führt nicht jeder Fenstermanager

    def _vollbild_zu_sehen(self, art: str, bereich: Optional[list[int]]) -> int:
        """Das Programm im Vollbild auf diesem Bildschirm, auch wenn etwas Kleineres darüber liegt; 0, wenn dort keines zu sehen ist."""
        aktiv, stapel = self._stapel()
        gemeint = [m.flaeche for m in self._gemeint(self.monitore(), art, bereich)]
        for nummer in reversed(stapel):
            fenster = self._d.create_resource_object("window", nummer)
            try:
                f = self._zu_sehen(fenster, gemeint)
                if f is None or nummer != aktiv and self._ist_einblendung(fenster):
                    continue
                if self._ist_vollbild(fenster, f, gemeint, art, bereich, nummer == aktiv):
                    return nummer
                if self._ist_maximiert(fenster) or any(f.deckt(m) for m in gemeint):
                    return 0  # darunter ist nichts mehr zu sehen
            except error.XError:
                continue  # das Fenster wurde gerade geschlossen
        return 0

    def _ist_maximiert(self, fenster: Any) -> bool:
        stand = self._wert(fenster, "_NET_WM_STATE") or []
        return all(self._d.intern_atom(f"_NET_WM_STATE_MAXIMIZED_{n}") in stand for n in ("HORZ", "VERT"))

    def _zu_sehen(self, fenster: Any, gemeint: list[Flaeche]) -> Optional[Flaeche]:
        """Wo das Fenster liegt, samt Schatten; None, wenn davon auf diesen Bildschirmen nichts zu sehen ist, auch wenn es niemand verdeckt."""
        g, ort = fenster.get_geometry(), fenster.translate_coords(self._wurzel, 0, 0)
        f = Flaeche(-ort.x, -ort.y, g.width, g.height)
        l, r, o, u = self._wert(fenster, "_GTK_FRAME_EXTENTS") or (0, 0, 0, 0)
        teile = [t for m in gemeint if (t := m.schnitt(f.x + l, f.y + o, f.breite - l - r, f.hoehe - o - u))]
        if not any(min(t.breite, t.hoehe) > _STREIFEN for t in teile) or fenster.get_attributes().map_state != X.IsViewable:
            return None
        if self._d.intern_atom("_NET_WM_STATE_HIDDEN") in (self._wert(fenster, "_NET_WM_STATE") or []):
            return None
        wo, hier = self._wert(fenster, "_NET_WM_DESKTOP"), self._wert(self._wurzel, "_NET_CURRENT_DESKTOP")
        return f if not wo or not hier or wo[0] in (hier[0], _AUF_ALLEN) else None

    def _ist_einblendung(self, fenster: Any) -> bool:
        """Klicks gehen hindurch, so liegt nur ein Overlay über einem Spiel; oder es zeigt gar nichts; oder es ist eine Benachrichtigung."""
        if self._ist_flaechig(fenster, "NOTIFICATION", "TOOLTIP"):
            return True
        return self._d.has_extension("SHAPE") and not all(fenster.shape_get_rectangles(a).rectangles for a in (shape.SK.Input, shape.SK.Bounding))

    def _ist_vollbild(self, fenster: Any, f: Flaeche, gemeint: list[Flaeche], art: str, bereich: Optional[list[int]], vorn: bool) -> bool:
        stand = self._wert(fenster, "_NET_WM_STATE") or []
        voll, ohne_knopf = (self._d.intern_atom(f"_NET_WM_STATE_{n}") in stand for n in ("FULLSCREEN", "SKIP_TASKBAR"))
        if self._ist_maximiert(fenster) and not voll:
            return False  # ohne Leiste füllt auch ein maximiertes Fenster alles
        if ohne_knopf and not vorn:
            return False  # eine Einblendung oder etwas auf dem Desktop; dahinter läge er sonst auf Dauer
        if not any(f.deckt(m) for m in gemeint):
            return False
        if art == "bereich" and bereich and not all(f.deckt(t) for m in gemeint if (t := m.schnitt(*bereich))):  # er reicht vielleicht auf einen zweiten
            return False
        if (self._wert(fenster, "_NET_WM_PID") or [0])[0] == os.getpid() or self._ist_flaechig(fenster):
            return False
        # Manche Spiele melden kein Vollbild und legen nur ein Fenster ohne Rahmen über alles; der Schatten zählt dabei nicht mit
        return voll or self._wert(fenster, "_GTK_FRAME_EXTENTS") in (None, [0, 0, 0, 0])

    @staticmethod
    def _gemeint(alle: list[Monitor], art: str, bereich: Optional[list[int]]) -> list[Monitor]:
        """Die Monitore, auf denen ein Vollbild für diese Quelle zählt."""
        if art == "fenster":
            return alle
        if art == "bereich":
            return [m for m in alle if bereich and m.flaeche.schnitt(*bereich)]
        name = art.partition(":")[2]
        return [m for m in alle if (m.name == name if name else m.haupt)] or ([] if name else alle[:1])

    def gibt_es(self, alt: Flaeche) -> bool:
        """Aufgenommen wird hier eine Stelle des Bildschirms, nicht das Fenster selbst."""
        return True

    def wieder(self, alt: Flaeche) -> Optional[Flaeche]:
        """Wo eine unterbrochene Aufnahme des aktiven Fensters weitergeht."""
        return alt

    def schliesse(self) -> None:
        self._d.close()

    def quelle(self, art: str, bereich: Optional[list[int]]) -> Optional[Flaeche]:
        """Die aufzunehmende Fläche; None, wenn es sie gerade nicht gibt."""
        if self._etwas_neu():  # sonst sammelten sich die Meldungen, wenn niemand mehr nach dem Vollbild fragt
            self._blick = 0.0, None, False
        schirm = self._wurzel.get_geometry()
        if art == "fenster":
            flaeche = self.aktives_fenster()
        elif art == "bereich":
            flaeche = Flaeche(*bereich) if bereich else None
        else:
            passend = self._gemeint(self.monitore(), art, None)
            flaeche = passend[0].flaeche if passend else None
        return flaeche.zugeschnitten(schirm.width, schirm.height) if flaeche else None

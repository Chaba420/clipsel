"""Die Marke weicht dem eigenen Fenster: die Regel, die Marken beider Systeme und was das Hauptfenster dazu meldet."""
import importlib
import os
import sys
import types
import unittest
from unittest import mock

from clipping import gemeinsam

try:
    from clipping import anzeige, hauptfenster
    from gi.repository import Gdk, GLib, Gtk
except (ImportError, ValueError):  # ohne GTK und WebKitGTK, etwa unter Windows
    anzeige = hauptfenster = None

ZUSTAND = {"puffer": "laeuft", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None}


class Regel(unittest.TestCase):
    def test_nur_vorn_und_darueber(self) -> None:
        marke = (1800, 8, 112, 28)
        for fenster, vorn, erwartet in (((0, 0, 1920, 1080), True, True),    # maximiert
                                        ((0, 0, 1920, 1080), False, False),  # ein anderes Programm ist vorn
                                        ((100, 100, 800, 600), True, False),  # kleines Fenster daneben
                                        ((1000, 30, 801, 600), True, True),  # ragt einen Punkt hinein
                                        ((1000, 36, 900, 600), True, False),  # beginnt genau darunter
                                        (None, True, False)):                # geschlossen oder minimiert, ein Dialog ist vorn
            self.assertEqual(gemeinsam.verdeckt(marke, fenster, vorn), erwartet, (fenster, vorn))


@unittest.skipUnless(anzeige and os.environ.get("DISPLAY"), "braucht GTK und einen X-Bildschirm")
class Linux(unittest.TestCase):
    def setUp(self) -> None:
        patch = mock.patch.object(anzeige, "fenster_ohne_fokus", Gtk.OffscreenWindow)
        patch.start()
        self.addCleanup(patch.stop)
        self.marke = anzeige.Anzeige(lambda: None)
        self.addCleanup(self.marke.fenster.destroy)

    def monitore(self, *lagen: tuple[int, int, int, int], faktor: int = 1) -> None:
        def monitor(i: int, lage: tuple[int, int, int, int]) -> mock.Mock:
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = lage
            return mock.Mock(**{"get_geometry.return_value": r, "get_workarea.return_value": r,
                                "get_scale_factor.return_value": faktor, "is_primary.return_value": i == 0})
        alle = [monitor(i, lage) for i, lage in enumerate(lagen)]
        self.marke.fenster.realize()  # der Zeiger wird dabei gesetzt und braucht die echte Anzeige
        patch = mock.patch.object(self.marke.fenster, "get_display", return_value=mock.Mock(
            **{"get_n_monitors.return_value": len(alle), "get_monitor.side_effect": alle.__getitem__}))
        patch.start()
        self.addCleanup(patch.stop)

    def test_weicht_und_kommt_wieder(self) -> None:
        self.monitore((0, 0, 1440, 900))
        lage = [((0, 0, 1440, 900), True)]
        self.marke.fenster_lage = lambda: lage[0]
        self.marke.setze(ZUSTAND)
        self.marke.zeige(True)
        self.assertFalse(self.marke.fenster.get_visible())
        for neu, sichtbar in ((((0, 0, 1440, 900), False), True), (((0, 0, 1440, 900), True), False),
                              (((100, 100, 700, 500), True), True), ((None, True), True)):
            lage[0] = neu
            self.marke.weiche()
            self.assertEqual(self.marke.fenster.get_visible(), sichtbar, neu)

    def test_zweiter_bildschirm_bei_200_prozent(self) -> None:
        self.monitore((0, 0, 960, 540), (960, 0, 960, 540), faktor=2)  # die Marke liegt rechts auf dem zweiten
        self.marke.setze({**ZUSTAND, "flaeche": [0, 0, 1920, 1080]})  # aufgenommen wird der erste, in echten Pixeln
        self.marke.zeige(True)
        for fenster, sichtbar in (((960, 0, 960, 540), False), ((0, 0, 960, 540), True)):
            self.marke.fenster_lage = lambda: (fenster, True)
            self.marke.weiche()
            self.assertEqual(self.marke.fenster.get_visible(), sichtbar, fenster)


@unittest.skipUnless(hauptfenster, "braucht GTK und WebKitGTK")
class Lage(unittest.TestCase):
    """Ohne Bildschirm: Fenster und Seite sind nachgebaut."""

    def fenster(self, sichtbar: bool, zustand: int, aktiv: list[bool], tastatur: bool = False) -> tuple:
        f = hauptfenster.Hauptfenster.__new__(hauptfenster.Hauptfenster)
        f.fenster, f.sicht = mock.Mock(), mock.Mock()
        f.fenster.get_visible.return_value = sichtbar
        f.fenster.get_window.return_value.get_state.return_value = Gdk.WindowState(zustand)
        f.fenster.get_window.return_value.get_origin.return_value = (1, 90, 40)
        f.sicht.get_allocation.return_value = mock.Mock(x=10, y=10, width=800, height=600)
        alle = [mock.Mock(**{"is_active.return_value": a}) for a in aktiv]
        with mock.patch.object(hauptfenster.Gtk.Window, "list_toplevels", return_value=alle), \
                mock.patch.object(hauptfenster, "_tastatur_bei", return_value=tastatur):
            return f.lage()

    def test_lage(self) -> None:
        # ohne den Schatten: die Sicht zählt, nicht das X-Fenster
        self.assertEqual(self.fenster(True, 0, [True]), ((100, 50, 800, 600), True))
        self.assertEqual(self.fenster(True, 0, [False, True]), ((100, 50, 800, 600), True))  # ein Dialog gilt als Clipsel
        self.assertEqual(self.fenster(True, 0, [False]), ((100, 50, 800, 600), False))
        self.assertEqual(self.fenster(True, 0, [False], tastatur=True), ((100, 50, 800, 600), True))  # Fenstermenü offen
        self.assertEqual(self.fenster(False, 0, [True]), (None, True))
        self.assertEqual(self.fenster(True, int(Gdk.WindowState.ICONIFIED), [False]), (None, False))

    def test_viele_ereignisse_eine_meldung(self) -> None:
        f = hauptfenster.Hauptfenster.__new__(hauptfenster.Hauptfenster)
        gemeldet: list[int] = []
        f._lage_uhr, f.bei_lage = 0, lambda: gemeldet.append(1)
        for _ in range(20):
            self.assertFalse(f._lage_neu())  # False: GTK behandelt das Ereignis weiter
        kontext, ende = GLib.MainContext.default(), GLib.get_monotonic_time() + 400_000
        while GLib.get_monotonic_time() < ende:
            kontext.iteration(False)
        self.assertEqual(gemeldet, [1])
        self.assertEqual(f._lage_uhr, 0)


class Windows(unittest.TestCase):
    """Ohne Windows: Zeichnen und Nachrichtenschleife sind nachgebaut, die Entscheidung der Marke läuft echt."""

    def setUp(self) -> None:
        class Ebenenfenster:
            def __init__(self, *_: object) -> None:
                self.hwnd, self.da = 1, False

            def nimm_vom_mitschnitt_aus(self) -> bool:
                return False

            def uebertrage(self, *_: object) -> None:
                pass

            def verstecke(self) -> None:
                self.da = False

            def zeige_ohne_fokus(self) -> None:
                self.da = True

        schirm = types.SimpleNamespace(haupt=True, ganz=(0, 0, 2880, 1800), arbeit=(0, 0, 2880, 1700), faktor=2.0)
        malen = types.ModuleType("clipping.windows.malen")
        malen.__dict__.update(WS_EX_NOACTIVATE=0, Ebenenfenster=Ebenenfenster, Leinwand=mock.MagicMock(), Schrift=mock.MagicMock(),
                              schirme=lambda: [schirm], textbreite=lambda *_: 150.0)
        schleife = types.ModuleType("clipping.windows.schleife")
        schleife.__dict__.update(WM_CLOSE=0x10, WM_DPICHANGED=0x2E0, WM_LBUTTONDOWN=0x201, ZEIGER_HAND=0, Schleife=object)
        patch = mock.patch.dict(sys.modules, {"clipping.windows.malen": malen, "clipping.windows.schleife": schleife})
        patch.start()
        self.addCleanup(patch.stop)
        sys.modules.pop("clipping.windows.anzeige", None)  # patch.dict stellt danach den Stand von vorher wieder her
        import clipping.windows as paket
        davor = vars(paket).get("anzeige")  # das Paket merkt sich den Import auch selbst
        self.addCleanup(lambda: setattr(paket, "anzeige", davor) if davor else vars(paket).pop("anzeige", None))
        self.marke = importlib.import_module("clipping.windows.anzeige").Anzeige(mock.Mock(), lambda: None)

    def test_weicht_und_kommt_wieder(self) -> None:
        lage = [((0, 0, 2880, 1700), True)]
        self.marke.fenster_lage = lambda: lage[0]
        self.marke.setze(ZUSTAND)
        self.marke.zeige(True)
        self.assertEqual((self.marke.da, self.marke.sichtbar), (False, False))
        for neu, sichtbar in ((((0, 0, 2880, 1700), False), True), (((0, 0, 2880, 1700), True), False),
                              (((0, 100, 2000, 1500), True), True), (((2864, 0, 16, 90), True), True),
                              (((2863, 0, 16, 90), True), False), ((None, True), True)):
            lage[0] = neu
            self.marke.weiche()
            self.assertEqual((self.marke.da, self.marke.sichtbar), (sichtbar, sichtbar), neu)


if __name__ == "__main__":
    unittest.main()

"""Bildschirme und Fenster; mehrere Monitore werden eingespeist, weil es hier nur einen gibt."""
import ctypes
import os
import sys
import threading
import unittest
from unittest import mock

from clipping.flaeche import Flaeche, Monitor

if sys.platform == "win32":
    from clipping.windows import bildschirm
    from clipping.windows.bildschirm import Bildschirm, Windowsflaeche
    from clipping.windows.schleife import Fenster

SICHTBAR = 0x90000000  # WS_POPUP | WS_VISIBLE


def zwei() -> list:
    return [(11, Monitor("DISPLAY1", True, Flaeche(0, 0, 1920, 1080))),
            (22, Monitor("DISPLAY2", False, Flaeche(-1280, -100, 1280, 1024)))]


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class EchtTest(unittest.TestCase):
    def fenster(self, klasse: str = "ClipselProbe", x: int = 100, y: int = 60, breite: int = 401, hoehe: int = 301):
        art = type(klasse, (Fenster,), {"KLASSE": klasse})
        f = art("Probe", stil=SICHTBAR, x=x, y=y, breite=breite, hoehe=hoehe)
        self.addCleanup(f.zerstoere)
        return f

    def setUp(self) -> None:
        self.schirm = Bildschirm()
        self.addCleanup(self.schirm.schliesse)
        self.vorn = None
        self.schirm._vordergrund = lambda: self.vorn

    def braucht_dxgi(self) -> None:
        if not bildschirm.lies_dxgi():
            self.skipTest("keine Grafikkarte mit Bildschirm: DXGI kennt keinen Ausgang")

    def test_monitore_und_dxgi(self) -> None:
        erster = self.schirm.monitore()[0]
        self.assertTrue(erster.haupt)
        self.assertTrue(erster.name.startswith("DISPLAY"), erster.name)
        f = self.schirm.quelle("bildschirm", None)
        self.assertEqual((f.art, f.x, f.y, f.breite, f.hoehe, f.links, f.oben, f.name),
                         ("bildschirm", 0, 0, erster.flaeche.breite, erster.flaeche.hoehe, 0, 0, erster.name))
        self.assertEqual(self.schirm.quelle(f"bildschirm:{erster.name}", None), f)
        self.assertIsNone(self.schirm.quelle("bildschirm:DISPLAY9", None))
        self.braucht_dxgi()
        self.assertGreaterEqual(f.adapter, 0)
        self.assertGreaterEqual(f.ausgang, 0)

    def test_fenster_verschieben(self) -> None:
        a = self.fenster()
        self.schirm._eigen, self.vorn = -1, a.hwnd
        vorher = self.schirm.quelle("fenster", None)
        self.assertEqual((vorher.x, vorher.y, vorher.breite, vorher.hoehe, vorher.hwnd), (100, 60, 400, 300, a.hwnd))
        ctypes.windll.user32.MoveWindow(a.hwnd, -50, 200, 401, 301, True)
        nachher = self.schirm.quelle("fenster", None)
        self.assertEqual((nachher.x, nachher.y, nachher.links, nachher.breite), (-50, 200, -50, 400))
        self.assertEqual(vorher, nachher)
        self.assertEqual(hash(vorher), hash(nachher))
        ctypes.windll.user32.MoveWindow(a.hwnd, -50, 200, 501, 301, True)
        self.assertNotEqual(vorher, self.schirm.quelle("fenster", None))

    def test_dasselbe_fenster_wieder(self) -> None:
        a, b = self.fenster(), self.fenster(x=600)
        self.schirm._eigen, self.vorn = -1, a.hwnd
        vorher = self.schirm.quelle("fenster", None)
        self.vorn = b.hwnd
        self.assertEqual(self.schirm.wieder(vorher), vorher)
        ctypes.windll.user32.ShowWindow(a.hwnd, 0)
        self.assertTrue(self.schirm.gibt_es(vorher))
        self.assertIsNone(self.schirm.wieder(vorher))
        a.zerstoere()
        self.assertFalse(self.schirm.gibt_es(vorher))
        self.assertIsNone(self.schirm.wieder(vorher))

    def test_eigene_und_desktop_behalten_das_letzte(self) -> None:
        a, eigen, desktop = self.fenster(), self.fenster(x=600), self.fenster("WorkerW", x=900)
        self.vorn = eigen.hwnd
        self.assertIsNone(self.schirm.aktives_fenster())
        self.schirm._eigen, self.vorn = -1, a.hwnd
        self.assertEqual(self.schirm.aktives_fenster().hwnd, a.hwnd)
        for hwnd in (desktop.hwnd, None):
            self.vorn = hwnd
            self.assertEqual(self.schirm.aktives_fenster().hwnd, a.hwnd)
        self.schirm._eigen, self.vorn = os.getpid(), eigen.hwnd
        self.assertEqual(self.schirm.aktives_fenster().hwnd, a.hwnd)
        ctypes.windll.user32.ShowWindow(a.hwnd, 6)  # SW_MINIMIZE
        self.assertIsNone(self.schirm.aktives_fenster())
        self.schirm._eigen, self.vorn = -1, a.hwnd
        self.assertIsNone(self.schirm.aktives_fenster())

    def test_oberflaeche_von_windows_zaehlt_nicht(self) -> None:
        """Startmenü, Suche und Alt+Tab liegen über dem Spiel. Die Aufnahme soll beim Spiel bleiben und den Puffer behalten."""
        a, darueber = self.fenster(), self.fenster("MultitaskingViewFrame", x=600)
        self.schirm._eigen, self.vorn = -1, a.hwnd
        self.assertEqual(self.schirm.aktives_fenster().hwnd, a.hwnd)
        self.vorn = darueber.hwnd
        self.assertEqual(self.schirm.aktives_fenster().hwnd, a.hwnd)
        self.vorn = self.fenster("Windows.UI.Core.CoreWindow", x=900).hwnd
        for datei, soll in ((r"C:\Windows\SystemApps\x\StartMenuExperienceHost.exe", a.hwnd), (r"C:\Spiele\Spiel.exe", self.vorn)):
            with mock.patch("clipping.windows.vordergrund._datei", return_value=datei):
                self.assertEqual(self.schirm.aktives_fenster().hwnd, soll, datei)

    def test_zu_klein_und_vollbild(self) -> None:
        self.schirm._eigen = -1
        self.vorn = self.fenster(breite=159, hoehe=200).hwnd
        self.assertIsNone(self.schirm.aktives_fenster())
        voll = self.schirm.monitore()[0].flaeche
        self.vorn = self.fenster(x=-2, y=-2, breite=voll.breite + 4, hoehe=voll.hoehe + 4).hwnd
        f = self.schirm.aktives_fenster()
        self.assertEqual((f.x, f.y, f.breite, f.hoehe), (0, 0, voll.breite, voll.hoehe))

    def test_aus_anderem_thread(self) -> None:
        ergebnis = []
        thread = threading.Thread(target=lambda: ergebnis.append(Bildschirm().quelle("bildschirm", None)))
        thread.start()
        thread.join(5)
        self.assertEqual(ergebnis[0].art, "bildschirm")
        self.braucht_dxgi()
        self.assertGreaterEqual(ergebnis[0].adapter, 0)


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class EingespeistTest(unittest.TestCase):
    def setUp(self) -> None:
        self.monitore, self.gelesen = zwei(), 0
        flicken = mock.patch.object(bildschirm, "_monitore", lambda: list(self.monitore))
        flicken.start()
        self.addCleanup(flicken.stop)
        self.schirm = Bildschirm(self.zuordnung)

    def zuordnung(self) -> dict:
        self.gelesen += 1
        return {11: (0, 0), 22: (1, 0)}

    def werte(self, f: "Windowsflaeche") -> tuple:
        return f.x, f.y, f.breite, f.hoehe, f.links, f.oben, f.adapter, f.ausgang, f.name

    def test_bereich(self) -> None:
        f = self.schirm.quelle("bereich", [-301, -51, 401, 251])
        self.assertEqual(self.werte(f), (-300, -50, 300, 250, 980, 50, 1, 0, "DISPLAY2"))
        f = self.schirm.quelle("bereich", [-100, 11, 500, 201])
        self.assertEqual(self.werte(f), (0, 12, 400, 200, 0, 12, 0, 0, "DISPLAY1"))
        m = self.monitore[0][1].flaeche
        self.assertEqual((f.rechts, f.unten), (m.breite - 400, m.hoehe - 12 - 200))
        # Ändert sich nur die Auflösung dahinter, stimmen die Ränder nicht mehr
        self.monitore[0] = (self.monitore[0][0], Monitor("DISPLAY1", True, Flaeche(0, 0, m.breite - 2, m.hoehe)))
        self.assertNotEqual(self.schirm.quelle("bereich", [-100, 11, 500, 201]), f)
        self.assertIsNone(self.schirm.quelle("bereich", [5000, 0, 400, 400]))
        self.assertIsNone(self.schirm.quelle("bereich", [0, 0, 150, 400]))
        self.assertIsNone(self.schirm.quelle("bereich", None))

    def test_zuordnung_nur_bei_aenderung(self) -> None:
        for _ in range(3):
            self.assertEqual(self.schirm.quelle("bildschirm:DISPLAY2", None).adapter, 1)
        self.assertEqual(self.gelesen, 1)
        self.monitore[0] = (11, Monitor("DISPLAY1", True, Flaeche(0, 0, 2560, 1440)))
        self.assertEqual(self.schirm.quelle("bildschirm", None).breite, 2560)
        self.assertEqual(self.gelesen, 2)

    def test_dxgi_scheitert(self) -> None:
        def kaputt() -> dict:
            raise OSError("kein DXGI")

        with self.assertLogs(bildschirm._log, "WARNING"):
            f = Bildschirm(kaputt).quelle("bildschirm", None)
        self.assertEqual((f.adapter, f.ausgang), (-1, -1))

    def test_gedrehter_bildschirm(self) -> None:
        """`ddagrab` bekommt das Bild so, wie es auf dem Gerät liegt: gedreht läge der Clip auf der Seite. Dort darf es nicht drankommen."""
        ausgaenge = {0: [(11, 1), (22, 2)], 1: [(33, 3), (44, 4), (55, 0)]}  # je Karte (HMONITOR, DXGI_MODE_ROTATION)

        class Objekt:
            def __init__(self, zeiger: object, *werte: int) -> None:
                self.werte = werte

            def rufe(self, _nummer: int, _typen: object, ziel: object) -> int:
                ziel._obj.Monitor, ziel._obj.Rotation = self.werte
                return 0

            def frei(self) -> None:
                pass

        def kinder(eltern: Objekt, methode: int):
            liste = ausgaenge[eltern.karte] if methode == 7 else ausgaenge
            for nummer, werte in enumerate(liste):
                kind = Objekt(None, *(werte if methode == 7 else ()))
                kind.karte = nummer
                yield nummer, kind
        with mock.patch.multiple(bildschirm, Com=Objekt, _kinder=kinder, _CreateDXGIFactory1=lambda *_: 0):
            self.assertEqual(bildschirm.lies_dxgi(), {11: (0, 0), 22: (0, -1), 33: (1, -1), 44: (1, -1), 55: (1, 2)})


if __name__ == "__main__":
    unittest.main()

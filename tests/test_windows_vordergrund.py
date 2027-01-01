"""Das Programm im Vordergrund unter Windows, nur mit eigenen Fenstern und eigenen Prozessen."""
import ctypes
import os
import subprocess
import sys
import time
import unittest
from dataclasses import replace
from unittest import mock

if sys.platform == "win32":
    from clipping.flaeche import Flaeche, Monitor
    from clipping.windows import bildschirm, vordergrund
    from clipping.windows.leiste import kurzhinweis
    from clipping.windows.schleife import Fenster

SYSTEM = os.path.join(os.environ.get("SystemRoot", ""), "System32")


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class VordergrundTest(unittest.TestCase):
    def test_eigener_prozess_zaehlt_nicht(self) -> None:
        f = type("ClipselVorn", (Fenster,), {"KLASSE": "ClipselVorn"})("Geheimer Titel")
        self.addCleanup(f.zerstoere)
        self.assertEqual(os.path.basename(vordergrund._datei(vordergrund._prozess(f.hwnd))).lower(), os.path.basename(sys.executable).lower())
        with mock.patch.object(vordergrund, "_NIE", set()):
            self.assertEqual(vordergrund.programm(f.hwnd), "")
            with mock.patch.object(vordergrund.os, "getpid", return_value=-1):
                name = vordergrund.programm(f.hwnd)
        self.assertTrue(name)
        self.assertNotIn("Titel", name)

    def test_fremdes_programm(self) -> None:
        p = subprocess.Popen([os.path.join(SYSTEM, "notepad.exe")])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        finde = ctypes.windll.user32.FindWindowW
        finde.restype, ende, hwnd = ctypes.c_void_p, time.monotonic() + 20, None
        while not hwnd and time.monotonic() < ende:
            time.sleep(0.1)
            hwnd = finde("Notepad", None)
        self.assertTrue(hwnd)
        with mock.patch.object(vordergrund, "_GetForegroundWindow", return_value=hwnd):
            lies = vordergrund.merke_vorn()
        self.assertTrue(lies())
        self.assertNotIn("\0", lies())
        with mock.patch.object(vordergrund, "_beschreibung", return_value=""):
            self.assertEqual(lies().lower(), "notepad.exe")
        with mock.patch.object(vordergrund, "_datei", return_value="C:\\Windows\\explorer.exe"):
            self.assertEqual(lies(), "")

    def test_nichts_da(self) -> None:
        self.assertEqual(vordergrund._datei(0), "")
        self.assertEqual(vordergrund._beschreibung("C:\\gibt\\es\\nicht.exe"), "")
        self.assertEqual(vordergrund.programm(0x7FFFFFF0), "")
        with mock.patch.object(vordergrund, "_GetForegroundWindow", return_value=None):
            self.assertEqual(vordergrund.merke_vorn()(), "")

    def test_beschreibung(self) -> None:
        self.assertTrue(vordergrund._beschreibung(os.path.join(SYSTEM, "kernel32.dll")))


RAHMENLOS, NORMAL = 0x90000000, 0x10CF0000  # WS_POPUP | WS_VISIBLE, WS_OVERLAPPEDWINDOW | WS_VISIBLE


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class VollbildTest(unittest.TestCase):
    def setUp(self) -> None:
        self.m, self.echt = bildschirm.Bildschirm().monitore()[0], vordergrund._nie_vollbild
        nie = mock.patch.object(vordergrund, "_nie_vollbild", return_value=False)  # die Fenster hier gehören ja Python selbst
        exklusiv = mock.patch.object(vordergrund.lage, "_spiel_hat_den_bildschirm", return_value=False)
        nie.start()
        self.spiel_hat_den_bildschirm = exklusiv.start()
        self.addCleanup(nie.stop)
        self.addCleanup(exklusiv.stop)

    def fenster(self, stil: int = RAHMENLOS, klasse: str = "ClipselVoll", rand: int = 0, unten: int = 0, zusatz: int = 0) -> int:
        f = self.m.flaeche
        w = type(klasse, (Fenster,), {"KLASSE": klasse})("Probe", stil=stil, zusatzstil=zusatz, x=f.x - rand, y=f.y - rand, breite=f.breite + 2 * rand,
                                                         hoehe=f.hoehe + 2 * rand - unten)
        self.addCleanup(w.zerstoere)
        return w.hwnd

    def voll(self, hwnd: int, art: str = "bildschirm", bereich=None, fenster=None) -> bool:
        return self.stapel([hwnd], hwnd, art, bereich, fenster)

    def stapel(self, fenster: list, vorn: int, art: str = "bildschirm", bereich=None, aufgenommen=None) -> bool:
        """`fenster` liegen in dieser Folge von oben nach unten übereinander, der Fokus ist bei `vorn`."""
        def zaehle_auf(nimm, wert: int) -> int:
            return int(all(nimm(h, wert) for h in fenster))
        with mock.patch.object(vordergrund, "_GetForegroundWindow", return_value=vorn), mock.patch.object(vordergrund, "_EnumWindows", zaehle_auf):
            return vordergrund.vollbild_vorn(None, art, bereich, aufgenommen)

    def nebenan(self):
        """Der aufgenommene Bildschirm ist hier die linke Hälfte des echten, die rechte spielt den zweiten."""
        f, echt = self.m.flaeche, vordergrund._lies_monitor

        def lies(griff):
            ziel = echt(griff)  # beim ersten Blick kennt `_ziel` noch keinen
            return ziel and replace(ziel, flaeche=Flaeche(f.x, f.y, f.breite // 2, f.hoehe))
        return mock.patch.object(vordergrund, "_lies_monitor", lies)

    def lege(self, x: int, y: int, breite: int, hoehe: int, stil: int = NORMAL, zusatz: int = 0, eltern: int = 0) -> int:
        w = type("ClipselProbe", (Fenster,), {"KLASSE": "ClipselProbe"})("Probe", stil=stil, zusatzstil=zusatz, x=self.m.flaeche.x + x, y=self.m.flaeche.y + y,
                                                                        breite=breite, hoehe=hoehe, eltern=eltern or None)
        self.addCleanup(w.zerstoere)
        return w.hwnd

    def taskleiste(self, hoehe: int):
        """Auf echtem Windows ist eine da, unter Wine nicht. 0 steht für eine, die sich ausblendet."""
        echt = vordergrund._GetMonitorInfoW

        def mit_leiste(monitor: int, zeiger: object) -> int:
            ergebnis, info = echt(monitor, zeiger), zeiger._obj
            ctypes.memmove(ctypes.byref(info.rcWork), ctypes.byref(info.rcMonitor), ctypes.sizeof(info.rcWork))
            info.rcWork.bottom -= hoehe
            return ergebnis
        return mock.patch.object(vordergrund, "_GetMonitorInfoW", mit_leiste)

    def test_randlos(self) -> None:
        self.assertTrue(self.voll(self.fenster()))
        self.assertTrue(self.voll(self.fenster(rand=2)))
        self.assertTrue(self.voll(self.fenster(unten=1)))  # so vermeiden manche Spiele das exklusive Vollbild
        self.assertFalse(self.voll(self.fenster(unten=40)))  # Platz für die Taskleiste
        weg = self.fenster()
        ctypes.windll.user32.ShowWindow(weg, 0)
        self.assertFalse(self.voll(weg))
        self.assertFalse(self.voll(0x7FFFFFF0))
        self.assertFalse(self.voll(0))

    def test_gewoehnliches_fenster_zaehlt_nie(self) -> None:
        """Auch maximiert ohne sichtbare Taskleiste, wie hier unter Wine: Dann füllt es wirklich alles."""
        hwnd = self.fenster(NORMAL, rand=2)
        self.assertFalse(self.voll(hwnd))
        self.spiel_hat_den_bildschirm.return_value = True  # ein älteres Spiel im exklusiven Vollbild behält seinen Rahmen
        self.assertTrue(self.voll(hwnd))
        ctypes.windll.user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        self.assertFalse(self.voll(hwnd))
        selbst_gemalt = self.fenster(RAHMENLOS | 0x00040000, rand=10)  # der Greifrand liegt außerhalb; WS_THICKFRAME, die Titelleiste zeichnet das Programm
        self.assertTrue(self.voll(selbst_gemalt))
        ctypes.windll.user32.ShowWindow(selbst_gemalt, 3)
        with self.taskleiste(0):
            self.assertFalse(self.voll(selbst_gemalt))

    def test_unsichtbarer_greifrand(self) -> None:
        """Echtes Windows meldet ein Fenster mit Greifrand kleiner, als es ist. Wine kennt den Rand nicht."""
        hwnd, f = self.fenster(NORMAL, rand=2), self.m.flaeche
        with mock.patch.object(bildschirm, "_rahmen", return_value=Flaeche(f.x + 5, f.y, f.breite - 10, f.hoehe - 5)):
            self.assertFalse(self.voll(hwnd))
            self.spiel_hat_den_bildschirm.return_value = True
            self.assertTrue(self.voll(hwnd))

    def test_titelleiste_liegt_ausserhalb(self) -> None:
        """Manche Spiele behalten ihren Rahmen und machen das Fenster so groß, dass nur noch der Inhalt zu sehen ist."""
        hwnd = self.fenster(RAHMENLOS | 0x00C00000, rand=60)  # WS_CAPTION
        self.assertTrue(self.voll(hwnd))

    def test_maximiert_ueber_der_taskleiste(self) -> None:
        """Ohne Titelleiste deckt auch ein maximiertes Fenster die Taskleiste zu. Dann ist es wirklich im Vollbild."""
        hwnd = self.fenster(RAHMENLOS | 0x00040000)
        ctypes.windll.user32.ShowWindow(hwnd, 3)
        for hoehe in (0, 40):
            with self.subTest(hoehe=hoehe), self.taskleiste(hoehe):
                self.assertIs(self.voll(hwnd), hoehe > 0)

    def test_einblendungen_zaehlen_nicht(self) -> None:
        """Ein Fenster ohne Knopf in der Taskleiste liegt nur über allem, darunter kann der Desktop sein."""
        self.assertFalse(self.voll(self.fenster(zusatz=0x80)))  # WS_EX_TOOLWINDOW

    def test_store_apps(self) -> None:
        """Ihr Fenster gehört ApplicationFrameHost. Welche es ist, sagt erst das Fenster darin."""
        hwnd = self.fenster(klasse="ApplicationFrameWindow")
        self.assertTrue(self.voll(hwnd))
        with mock.patch.object(vordergrund, "_FindWindowExW", return_value=77), mock.patch.object(vordergrund, "_nie_vollbild", lambda h, _: h == 77):
            self.assertFalse(self.voll(hwnd))

    def test_das_aufgenommene_fenster(self) -> None:
        """Bei „Aktives Fenster“ zeigt die Aufnahme nur dieses eine, auch wenn längst ein anderes im Vollbild vorn ist."""
        hwnd, f = self.fenster(), self.m.flaeche
        for nummer, erwartet in ((hwnd, True), (hwnd + 1, False)):
            self.assertIs(self.voll(hwnd, "fenster", None, bildschirm.Windowsflaeche(f.x, f.y, f.breite, f.hoehe, "fenster", hwnd=nummer)), erwartet)

    def test_bereich_ueber_zwei_bildschirme(self) -> None:
        """Aufgenommen wird der Bildschirm mit dem größeren Teil, auch wenn die Mitte des Bereichs auf dem anderen liegt."""
        bereich = [900, 0, 2000, 1400]
        links, rechts = Monitor("DISPLAY1", True, Flaeche(0, 0, 1920, 1080)), Monitor("DISPLAY2", False, Flaeche(1920, 0, 2560, 1440))
        hwnd = self.fenster()
        griff = bildschirm._MonitorFromWindow(hwnd, 2)
        anderer = griff + 1
        for vorn, erwartet in (([(griff, links), (anderer, rechts)], False), ([(anderer, links), (griff, rechts)], True)):
            with mock.patch.object(bildschirm, "_monitore", return_value=vorn):
                self.assertIs(self.voll(hwnd, "bereich", bereich), erwartet)
                gewaehlt = bildschirm.Bildschirm(lambda: {}).quelle("bereich", bereich)
                self.assertEqual(gewaehlt.hmonitor == griff, erwartet)

    def test_desktop_und_oberflaeche(self) -> None:
        for klasse in ("Progman", "WorkerW", "Shell_TrayWnd", "XamlExplorerHostIslandWindow", "MultitaskingViewFrame"):
            self.assertFalse(self.voll(self.fenster(klasse=klasse)), klasse)

    def test_welche_programme_nie(self) -> None:
        nie = self.echt
        for datei, erwartet in (("C:\\Windows\\explorer.exe", True), ("C:\\x\\LockApp.exe", True), ("C:\\x\\SnippingTool.exe", True),
                                ("C:\\x\\Blasen.scr", True),
                                ("C:\\x\\GameBar.exe", True), ("C:\\x\\NVIDIA Overlay.exe", True), ("C:\\x\\PowerToys.PowerOCR.exe", True), ("C:\\x\\Spiel.exe", False), ("", False)):
            with mock.patch.object(vordergrund, "_datei", return_value=datei):
                vordergrund._dateiname.cache_clear()
                self.assertIs(nie(1, 4), erwartet, datei)
        vordergrund._dateiname.cache_clear()
        self.assertTrue(nie(1, os.getpid()))

    def test_auf_welchem_bildschirm(self) -> None:
        hwnd, f = self.fenster(), self.m.flaeche
        for art, bereich, erwartet in ((f"bildschirm:{self.m.name}", None, True), ("bildschirm:DISPLAY9", None, False), ("fenster", None, True),
                                       ("bereich", [f.x + 10, f.y + 10, 400, 300], True), ("bereich", [f.x + 99999, f.y, 400, 300], False),
                                       ("bereich", None, False)):
            with self.subTest(art=art, bereich=bereich):
                self.assertIs(self.voll(hwnd, art, bereich), erwartet)

    def test_bildschirme_umgesteckt(self) -> None:
        """Den HMONITOR vom letzten Blick gibt es nicht mehr, oder er meint inzwischen einen anderen Bildschirm."""
        hwnd, griff = self.fenster(), bildschirm._monitore()[0][0]
        links, rechts = (vordergrund._Ziel(g, n, haupt, self.m.flaeche, True) for g, n, haupt in ((griff, "DISPLAY1", False), (77, "DISPLAY2", True)))
        with mock.patch.object(vordergrund, "_griffe", {"": griff, "DISPLAY1": 77, "DISPLAY2": 5}), \
                mock.patch.object(vordergrund, "_lies_monitor", {griff: links, 77: rechts}.get), \
                mock.patch.object(bildschirm, "_monitore", return_value=[(z.griff, Monitor(z.name, z.haupt, z.flaeche)) for z in (rechts, links)]):
            self.assertEqual([vordergrund._ziel(a, None) for a in ("bildschirm", "bildschirm:DISPLAY1", "bildschirm:DISPLAY2", "bildschirm:DISPLAY3")],
                             [rechts, links, rechts, None])
            self.assertTrue(self.stapel([hwnd], hwnd, "bildschirm:DISPLAY1"))

    def test_symbol_sagt_worauf_es_wartet(self) -> None:
        self.assertEqual(kurzhinweis({"puffer": "wartet", "text": "Wartet auf Vollbild", "ruht": True, "aufnahme_seit": None}), "Clipsel: Wartet auf Vollbild")

    def test_kurz_kein_fenster_vorn(self) -> None:
        with mock.patch.object(vordergrund, "_GetForegroundWindow", side_effect=[None, self.fenster()]):
            self.assertTrue(vordergrund.vollbild_vorn(None, "fenster", None))
        self.assertTrue(self.stapel([self.fenster()], 0))

    def test_fokus_auf_dem_zweiten_bildschirm(self) -> None:
        """Mit echten Fenstern in echter Reihenfolge: links das Spiel, rechts der Chat, in dem gerade jemand schreibt."""
        halb, hoehe, oben = self.m.flaeche.breite // 2, self.m.flaeche.hoehe, 0x8  # WS_EX_TOPMOST: über allem, was auf dem Rechner sonst offen ist
        spiel = self.lege(0, 0, halb, hoehe, RAHMENLOS, oben)
        chat = self.lege(halb + 20, 50, 600, 500, zusatz=oben)

        echt = vordergrund._EnumWindows

        def nur_unsere(nimm, wert: int) -> int:
            """In echter Reihenfolge, aber ohne das, was auf dem Rechner sonst offen ist."""
            return echt(vordergrund._WNDENUMPROC(lambda h, n: nimm(h, n) if h in (spiel, chat) else 1), wert)

        def voll(art: str = "bildschirm", bereich=None) -> bool:
            with mock.patch.object(vordergrund, "_GetForegroundWindow", return_value=chat), self.nebenan(), \
                    mock.patch.object(vordergrund, "_EnumWindows", nur_unsere):
                return vordergrund.vollbild_vorn(None, art, bereich)
        self.assertTrue(voll())
        self.assertTrue(voll("bereich", [self.m.flaeche.x + 10, self.m.flaeche.y + 10, 400, 300]))
        self.assertFalse(voll("fenster"))
        ctypes.windll.user32.MoveWindow(chat, self.m.flaeche.x + halb - 100, self.m.flaeche.y + 50, 600, 500, True)  # ragt herüber
        self.assertFalse(voll())
        ctypes.windll.user32.MoveWindow(chat, self.m.flaeche.x + halb + 20, self.m.flaeche.y + 50, 600, 500, True)
        self.assertTrue(voll())
        ctypes.windll.user32.ShowWindow(spiel, 6)  # SW_MINIMIZE: So verschwindet ein Spiel im exklusiven Vollbild
        self.assertFalse(voll())

    def test_etwas_liegt_ueber_dem_spiel(self) -> None:
        spiel, drueber = self.fenster(), self.lege(100, 100, 400, 300)
        for vorn in (spiel, drueber, 0):
            self.assertFalse(self.stapel([drueber, spiel], vorn))
        self.assertTrue(self.stapel([spiel, drueber], spiel))  # darunter stört es nicht
        self.assertFalse(self.stapel([spiel, drueber], drueber))  # das kann nicht sein, also lieber nicht
        self.assertFalse(self.stapel([spiel], self.lege(100, 100, 400, 300)))  # Startmenü und Suche nennt EnumWindows nicht
        for weg in (0, 6):  # versteckt, minimiert
            ctypes.windll.user32.ShowWindow(drueber, weg)
            self.assertTrue(self.stapel([drueber, spiel], spiel))
        streifen = self.lege(0, self.m.flaeche.hoehe - 2, self.m.flaeche.breite, 40, RAHMENLOS)
        self.assertTrue(self.stapel([streifen, spiel], spiel))
        self.assertFalse(self.stapel([], spiel))

    def test_protokoll_nennt_was_im_weg_liegt(self) -> None:
        spiel, drueber = self.fenster(), self.lege(100, 100, 400, 300)
        with mock.patch.object(vordergrund, "_im_weg", ""), self.assertLogs(vordergrund._log, "INFO") as log:
            for _ in range(3):
                self.stapel([drueber, spiel], spiel)
        self.assertEqual(len(log.records), 1)
        self.assertTrue(log.output[0].endswith("(ClipselProbe)"))  # Datei und Klasse, nie der Titel

    def test_maximiert_nebenan(self) -> None:
        """Ein maximiertes Fenster ist größer als sein Bildschirm, Windows zeigt den Rand auf dem anderen aber nicht."""
        spiel, chat = self.fenster(), self.lege(100, 100, 400, 300)
        ctypes.windll.user32.ShowWindow(chat, 3)
        self.assertFalse(self.stapel([chat, spiel], chat))
        with mock.patch.object(vordergrund, "_MonitorFromWindow", return_value=12345):
            self.assertTrue(self.stapel([chat, spiel], chat))

    def test_harmlos(self) -> None:
        spiel, u = self.fenster(), ctypes.windll.user32
        durchklickbar = self.lege(100, 100, 400, 300, RAHMENLOS, 0x80000 | 0x20)  # WS_EX_LAYERED, WS_EX_TRANSPARENT
        marke = self.lege(100, 100, 400, 300, RAHMENLOS, 0x08000000)  # WS_EX_NOACTIVATE und ein eigenes Fenster
        haupt = self.lege(100, 100, 400, 300)
        unsichtbar = self.lege(100, 100, 400, 300, RAHMENLOS, 0x80000)
        u.SetLayeredWindowAttributes(unsichtbar, 0, 0, 2)  # LWA_ALPHA
        menue = self.lege(100, 100, 400, 300, RAHMENLOS, eltern=spiel)
        for hwnd in (durchklickbar, marke, unsichtbar, menue):
            self.assertTrue(self.stapel([hwnd, spiel], spiel))
            self.assertFalse(self.stapel([hwnd, spiel], hwnd))  # dort arbeitet gerade jemand
        self.assertFalse(self.stapel([haupt, spiel], spiel))
        u.SetLayeredWindowAttributes(unsichtbar, 0, 200, 2)
        self.assertFalse(self.stapel([unsichtbar, spiel], spiel))
        self.assertFalse(self.stapel([menue, haupt, spiel], spiel))
        with mock.patch.object(vordergrund, "_prozess", return_value=4):
            self.assertFalse(self.stapel([marke, spiel], spiel))
            for datei, erwartet in (("shellexperiencehost.exe", True), ("nvidia overlay.exe", True), ("chat.exe", False), ("explorer.exe", False)):
                with mock.patch.object(vordergrund, "_dateiname", return_value=datei):
                    self.assertIs(self.stapel([haupt, spiel], spiel), erwartet, datei)

        def schutz(_hwnd: int, zeiger) -> int:
            zeiger._obj.value = 0x11
            return 1
        with mock.patch.object(vordergrund, "_GetWindowDisplayAffinity", schutz):  # Wine merkt sich das nicht
            self.assertTrue(self.stapel([haupt, spiel], spiel))

    def test_gebiet(self) -> None:
        """Manche Programme lassen ein großes Fenster offen und zeigen über SetWindowRgn nichts oder nur einen Teil davon."""
        spiel, drueber, f = self.fenster(), self.lege(100, 100, 400, 300), self.m.flaeche

        def zeige(hwnd: int, *ecken: int) -> None:
            gdi, u = ctypes.windll.gdi32, ctypes.windll.user32
            gdi.CreateRectRgn.restype, u.SetWindowRgn.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)
            u.SetWindowRgn(hwnd, gdi.CreateRectRgn(*ecken), 0)
        zeige(drueber, 0, 0, 0, 0)
        self.assertTrue(self.stapel([drueber, spiel], spiel))
        zeige(drueber, 0, 0, 2, 300)
        self.assertTrue(self.stapel([drueber, spiel], spiel))
        zeige(drueber, 0, 0, 200, 100)
        self.assertFalse(self.stapel([drueber, spiel], spiel))
        zeige(spiel, 0, 0, f.breite, f.hoehe)
        self.assertTrue(self.stapel([spiel], spiel))
        zeige(spiel, 0, 0, f.breite // 2, f.hoehe)  # daneben liegt der Desktop offen
        self.assertFalse(self.stapel([spiel], spiel))
        self.assertFalse(self.stapel([spiel], 0))

    def test_overlay_ueber_dem_ganzen_spiel(self) -> None:
        """Manche Overlays lassen Klicks nicht durch, sondern sortieren sie selbst. Mit dem Fokus im Spiel sind sie sicher durchsichtig."""
        spiel, chat, u = self.fenster(), self.lege(100, 100, 400, 300), ctypes.windll.user32
        for zusatz in (0x80000 | 0x80, 0x200000 | 0x8):  # WS_EX_LAYERED | WS_EX_TOOLWINDOW, WS_EX_NOREDIRECTIONBITMAP | WS_EX_TOPMOST
            overlay = self.fenster(zusatz=zusatz)
            with self.subTest(zusatz=zusatz):
                self.assertTrue(self.stapel([overlay, spiel], spiel))
                self.assertFalse(self.stapel([overlay, spiel], chat))
                self.assertFalse(self.stapel([overlay, spiel], 0))
                self.assertFalse(self.stapel([overlay], chat))  # darunter ist vielleicht der Desktop
                self.assertFalse(self.stapel([overlay, chat, spiel], spiel))
                with mock.patch.object(vordergrund, "_nie_vollbild", lambda h, _: h == overlay):  # Alt+Tab, Bildschirmausschnitt
                    self.assertFalse(self.stapel([overlay, spiel], spiel))
        klein = self.lege(100, 100, 400, 300, RAHMENLOS, 0x80000)  # könnte ein Chat sein
        self.assertFalse(self.stapel([klein, spiel], spiel))
        u.SetLayeredWindowAttributes(klein, 0, 1, 2)  # so gut wie unsichtbar, fängt aber Klicks
        self.assertTrue(self.stapel([klein, spiel], spiel))

    def test_eingabehilfen(self) -> None:
        """Die Bildschirmtastatur nimmt nie den Fokus. Wer nur mit ihr spielen kann, hätte sonst nie einen Puffer."""
        spiel, tastatur, chat = self.fenster(), self.lege(100, 700, 800, 300), self.lege(100, 100, 400, 300)
        for datei in ("osk.exe", "magnify.exe", "livecaptions.exe"):
            with self.subTest(datei=datei), mock.patch.object(vordergrund, "_dateiname", lambda h, _: datei if h == tastatur else ""):
                self.assertTrue(self.stapel([tastatur, spiel], spiel))
                self.assertFalse(self.stapel([tastatur, spiel], chat))
                self.assertFalse(self.stapel([tastatur, chat, spiel], spiel))

    def test_name_vom_aufgenommenen_bildschirm(self) -> None:
        """Wer nebenan im Chat schreibt, meint trotzdem das Spiel: Der Clip soll nicht nach dem Chat heißen."""
        spiel, chat, klein = self.fenster(), self.lege(100, 100, 400, 300), self.lege(200, 200, 400, 300)

        def name(fenster: list, vorn: int, art: str = "bildschirm", bereich=None) -> int:
            with mock.patch.object(vordergrund, "_GetForegroundWindow", return_value=vorn), mock.patch.object(vordergrund, "programm", lambda h: h), \
                    mock.patch.object(vordergrund, "_EnumWindows", lambda nimm, wert: int(all(nimm(h, wert) for h in fenster))):
                return vordergrund.merke_vorn(art, bereich)()
        bereich = [self.m.flaeche.x + 10, self.m.flaeche.y + 10, 400, 300]
        for art, b, erwartet in (("bildschirm", None, spiel), (f"bildschirm:{self.m.name}", None, spiel), ("bereich", bereich, spiel), ("fenster", None, chat),
                                 ("bildschirm:DISPLAY9", None, chat), ("bereich", None, chat)):
            with self.subTest(art=art):
                self.assertEqual(name([spiel, chat], chat, art, b), erwartet)
        self.assertEqual(name([klein, spiel, chat], chat), spiel)  # es ist daneben zu sehen
        self.assertEqual(name([chat], chat), chat)
        self.assertEqual(name([spiel], 0), spiel)
        self.assertEqual(name([], 0), "")
        ctypes.windll.user32.ShowWindow(klein, 3)
        self.assertEqual(name([klein, spiel, chat], chat), chat)
        desktop = self.fenster(klasse="Progman")
        self.assertEqual(name([desktop, spiel, chat], chat), chat)

    def test_ohne_fokus_nur_was_sicher_ein_programm_ist(self) -> None:
        """Ein durchsichtiges Fenster über dem ganzen Bildschirm bekommt nie den Fokus. Dahinter läge sonst auf Dauer der Desktop."""
        chat = self.lege(100, 100, 400, 300)
        for zusatz in (0x80000, 0x08000000):
            hwnd = self.fenster(zusatz=zusatz)
            with mock.patch.object(vordergrund, "_prozess", return_value=4), mock.patch.object(vordergrund, "_dateiname", return_value=""):
                self.assertTrue(self.stapel([hwnd], hwnd))
                self.assertFalse(self.stapel([hwnd, chat], 0))
        ctypes.windll.user32.SetLayeredWindowAttributes(ebene := self.fenster(zusatz=0x80000), 0, 255, 2)
        self.assertTrue(self.stapel([ebene], 0))
        mit_rahmen = self.fenster(NORMAL, rand=2)
        self.spiel_hat_den_bildschirm.return_value = True  # auf dem anderen Bildschirm
        self.assertFalse(self.stapel([mit_rahmen], 0))

    def test_taskleiste_und_desktop(self) -> None:
        """Der Desktop reicht über alle Bildschirme. Ein Klick darauf nebenan deckt das Spiel nicht zu, Win+D schon."""
        spiel, desktop, leiste = self.fenster(), self.fenster(klasse="Progman"), self.fenster(klasse="Shell_TrayWnd", unten=self.m.flaeche.hoehe - 48)
        self.assertTrue(self.stapel([spiel, desktop], desktop))
        self.assertFalse(self.stapel([desktop, spiel], desktop))
        self.assertTrue(self.stapel([leiste, spiel], spiel))  # weicht von selbst, egal wo sie im Stapel steht
        self.assertFalse(self.stapel([leiste, spiel], leiste))
        self.assertFalse(self.stapel([leiste, spiel], 0))

    def test_billig(self) -> None:
        """Fünfmal je Sekunde darf es nicht auffallen: unter 0,2 % eines Kerns sind 0,4 ms je Blick."""
        self.fenster()  # der Fokus liegt woanders, gefragt wird nach allen Fenstern, die es wirklich gibt
        for art in ("bildschirm", f"bildschirm:{self.m.name}"):
            beginn = time.perf_counter()
            for _ in range(500):
                vordergrund.vollbild_vorn(None, art, None)
            je = (time.perf_counter() - beginn) / 500
            if os.environ.get("CLIPSEL_MESSE"):
                print(f"{art}: {je * 1000:.3f} ms je Blick")
            self.assertLess(je, 0.002)  # reichlich Luft für ausgelastete Rechner


if __name__ == "__main__":
    unittest.main()

"""Der ganze Ablauf unter Windows (oder Wine) mit künstlichem Bild und ohne WebView2: Clip speichern, schneiden, umwandeln, zweiter Start, beenden."""
import functools
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

BILD = ["-re", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30"]


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class ProgrammTest(unittest.TestCase):
    def test_ablauf(self) -> None:
        from clipping import ablauf
        from clipping.windows import programm

        gesendet: list[dict] = []
        spur: list[str] = []

        class Attrappe:
            hwnd = None

            def __init__(self, _schleife, bei_nachricht, symbol) -> None:
                assert symbol.is_file(), symbol
                self.nachricht = bei_nachricht

            def sende(self, n: dict) -> None:
                gesendet.append(n)

            def lage(self) -> tuple:
                return None, False

            def zeige(self) -> None:
                spur.append("gezeigt")

            def schliesse(self) -> None:
                spur.append("geschlossen")

        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, CLIPSEL_ORDNER=t, CLIPSEL_SPRACHE="de"), \
                mock.patch.object(programm, "Hauptfenster", Attrappe), \
                mock.patch.object(ablauf, "Motor", functools.partial(ablauf.Motor, bild=BILD)):
            programm.bereite_vor()
            schleife = programm.Hauptschleife()
            p = programm.Programm(schleife)
            for name, wert in (("ordner", str(Path(t) / "Clips äöü")), ("ton", False), ("fps", 30), ("kopieren", False),
                               ("taste_clip", "Strg+Alt+Umschalt+F23"), ("taste_aufnahme", "Strg+Alt+Umschalt+F22")):
                self.assertTrue(p.einstellungen.setze(name, wert))
            p.starte()
            p.nachricht("bereit", {})

            def fertig(name: str) -> bool:
                stand = next((n[name] for n in reversed(gesendet) if n.get(name)), None)
                return bool(stand) and (stand[0] if name == "dateien" else stand)["zustand"] in ("fertig", "fehler")

            def runde() -> None:
                zustand = next((n["zustand"] for n in reversed(gesendet) if "zustand" in n), {})
                if "clip" not in spur and zustand.get("gefuellt", 0) >= 1:
                    spur.append("clip")
                    p.nachricht("clip", {})
                    p.taste_gedrueckt("taste_bild", time.monotonic())
                elif "schnitt" not in spur and any(n.get("clips") for n in gesendet):
                    spur.append("schnitt")
                    clip = next(n["clips"] for n in gesendet if n.get("clips"))[0]["pfad"]
                    p.nachricht("schneiden", {"pfad": clip, "anfang": 0.2, "ende": 0.8, "ausschnitt": "quadrat", "lautstaerke": 100,
                                              "format": "gif", "groesse": 0, "kopieren": False, "stuecke": [[0.2, 0.4], [0.6, 0.8]], "tempo": 0.5, "lage": 0.2, "blende": True})
                    p.nachricht("standbild", {"pfad": clip, "zeit": 0.5, "ausschnitt": "original"})
                    p.nachricht("zum_umwandeln", {"pfad": clip})
                elif "liste" not in spur and any(n.get("dateien") for n in gesendet):
                    spur.append("liste")
                    p.nachricht("umwandeln", {"format": "webm", "qualitaet": "klein", "groesse": 10, "ids": [d["id"] for d in p.werkbank._dateien]})
                elif "zweiter" not in spur and fertig("schnitt") and fertig("dateien"):
                    spur.append("zweiter")
                    programm._wecke_erstes()
                    schleife.nach(0.5, lambda: p.nachricht("beenden", {}))
            schleife.wiederhole(0.1, runde)
            schleife.nach(45, schleife.beende)
            beginn = time.monotonic()
            schleife.laufe()
            self.assertLess(time.monotonic() - beginn, 44, spur)
            schleife.zerstoere()
            for name, endung in (("schnitt", ".gif"), ("dateien", ".webm")):
                stand = next(n[name] for n in reversed(gesendet) if n.get(name))
                stand = stand[0] if name == "dateien" else stand
                self.assertEqual(stand["zustand"], "fertig", stand)
                self.assertEqual(Path(stand["ergebnis"]).suffix, endung)
                self.assertTrue(Path(stand["ergebnis"]).is_file())
            clips = next(n["clips"] for n in reversed(gesendet) if n.get("clips"))
            self.assertEqual([Path(c["pfad"]).suffix for c in clips], [".webm", ".mp4"])  # auch das Ergebnis steht in der Übersicht
            self.assertTrue(Path(clips[1]["pfad"]).is_file())
            bild = Path(clips[1]["pfad"]).with_name(Path(clips[1]["pfad"]).stem + " (Bild).png")
            self.assertTrue(bild.is_file())
            self.assertIn({"typ": "toast", "text": f"„{bild.name}“ gespeichert"}, gesendet)
            self.assertIn({"typ": "toast", "text": "Bild gespeichert"}, gesendet)
            self.assertEqual(len(list(bild.parent.glob("Bild *.png"))), 1)
            self.assertTrue(clips[1]["bild"])
            self.assertGreater(clips[1]["dauer"], 0.8)
            self.assertEqual(spur.count("gezeigt"), 2)  # beim Start und durch den zweiten Start
            self.assertEqual(spur[-1], "geschlossen")
            self.assertEqual(list((Path(t) / "Local" / "puffer").iterdir()), [])
            monitore = next(n["monitore"] for n in gesendet if "monitore" in n)
            self.assertGreater(monitore[0]["breite"], 0)

    def test_leise_mit_symbol(self) -> None:
        """Start beim Anmelden: kein Fenster, aber Symbol; der Hinweis beim Schließen kommt genau einmal."""
        from clipping.windows import programm

        gesendet: list[dict] = []
        spur: list[str] = []
        hinweise: list[str] = []
        fenster = mock.Mock(hwnd=None, sende=gesendet.append, zeige=lambda: spur.append("gezeigt"), lage=lambda: (None, False))
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, CLIPSEL_ORDNER=t, CLIPSEL_SPRACHE="de"), \
                mock.patch.object(programm, "Hauptfenster", lambda *_: fenster), mock.patch.object(programm, "Tasten"), \
                mock.patch("clipping.ablauf.Motor") as motor:
            programm.bereite_vor()
            schleife = programm.Hauptschleife()
            p = programm.Programm(schleife)
            p.tasten.belege.return_value = {}
            p.leiste.zeige = lambda: spur.append("symbol")
            with mock.patch.object(programm.autostart, "melde_neustart_an") as an:
                p.starte(leise=True)
            an.assert_called_once_with()
            self.assertEqual(spur, ["symbol"])

            p.leiste.hinweis = lambda text: False  # noch kein Symbol da: später noch einmal
            fenster.bei_verstecken()
            self.assertFalse(p.einstellungen["hinweis_gezeigt"])
            p.leiste.hinweis = lambda text: not hinweise.append(text)
            p.einstellungen.setze("taste_clip", "Strg+Alt+R")
            fenster.bei_verstecken()
            fenster.bei_verstecken()
            self.assertEqual(hinweise, ["Clipsel läuft weiter. Strg + Alt + R speichert deine Clips."])
            self.assertTrue(programm.pfade.einstellungsdatei().read_text("utf-8").count('"hinweis_gezeigt": true'))

            p.ereignis("zustand", {"puffer": "pausiert", "text": "", "gefuellt": 0, "aufnahme_seit": None, "flaeche": None})
            self.assertEqual(p.leiste._text, "Clipsel: Puffer pausiert")
            p.leiste._bei_nachricht("pause", {"an": False})
            motor.return_value.pause.assert_called_once_with(False)

            gesendet.clear()
            with mock.patch.object(programm.autostart, "stand", return_value=False), \
                    mock.patch.object(programm.autostart, "stelle", return_value=False) as stelle:
                p.nachricht("autostart", {"an": True})
                stelle.assert_called_once_with(True)
            self.assertEqual([n["typ"] for n in gesendet], ["toast", "stand"])
            self.assertIs(gesendet[1]["autostart"], False)
            fenster.bei_aktiv()
            self.assertEqual(gesendet[-1], {"typ": "stand", "autostart": None})  # eine Probe fasst den echten Eintrag nicht an
            with mock.patch.object(p, "versuche_tasten") as versuche:  # die Clip-Taste kann inzwischen frei sein
                fenster.bei_aktiv()
            versuche.assert_called_once_with()

            schleife.nach(10, schleife.beende)
            with mock.patch.object(programm.autostart, "melde_neustart_ab") as ab:
                p.beende()
            ab.assert_called_once_with()
            self.assertEqual(p.leiste._text, "Clipsel wird beendet …")
            schleife.laufe()
            self.assertEqual(p.leiste.hwnd, 0)
            schleife.zerstoere()

    def test_abmelden(self) -> None:
        """Auch ein Installationsprogramm (Restart Manager) schickt WM_ENDSESSION und verlangt, dass das Programm danach wirklich endet."""
        from clipping.windows import programm
        from clipping.windows.schleife import WM_ENDSESSION
        from clipping.windows.win32 import LRESULT, dll, funktion

        w = programm.w
        sende = funktion(dll("user32"), "SendMessageW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        spur: list[str] = []
        fenster = mock.Mock(hwnd=None, schliesse=lambda: spur.append("fenster"), lage=lambda: (None, False))
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, CLIPSEL_ORDNER=t, CLIPSEL_SPRACHE="de"), \
                mock.patch.object(programm, "Hauptfenster", lambda *_: fenster), mock.patch.object(programm, "Tasten"), \
                mock.patch("clipping.ablauf.Motor") as motor, mock.patch.object(programm.autostart, "melde_neustart_ab") as ab:
            programm.bereite_vor()
            schleife = programm.Hauptschleife()
            p = programm.Programm(schleife)
            p.tasten.belege.return_value = {}
            p.leiste.zeige = lambda: None
            motor.return_value.beende.side_effect = lambda: spur.append("motor")
            p.starte(leise=True)
            schleife.nach(0.1, lambda: sende(schleife.hwnd, WM_ENDSESSION, 0, 0))  # abgesagt
            schleife.nach(0.3, lambda: spur.append("lebt"))
            schleife.nach(0.5, lambda: sende(schleife.hwnd, WM_ENDSESSION, 1, 1))  # ENDSESSION_CLOSEAPP
            schleife.nach(5, lambda: (spur.append("hängt"), schleife.beende()))
            schleife.laufe()
            self.assertEqual(spur, ["lebt", "motor", "fenster"])
            self.assertEqual((p.leiste.hwnd, p.clipfenster.sichtbar), (0, False))
            self.assertTrue(p.endet)
            ab.assert_not_called()  # Windows soll es nach der Installation wieder starten
            schleife.zerstoere()

    def test_zweiter_start(self) -> None:
        from clipping.windows import programm

        umgebung = {k: v for k, v in os.environ.items() if k != "CLIPSEL_ORDNER"}
        for argumente, geweckt in ((["clipping"], 1), (["clipping", "--leise"], 0)):
            with mock.patch.dict(os.environ, umgebung, clear=True), mock.patch.object(sys, "argv", argumente), \
                    mock.patch.object(programm, "_CreateMutexW"), mock.patch.object(programm, "_wecke_erstes") as wecke, \
                    mock.patch.object(programm.ctypes, "get_last_error", return_value=programm._GIBT_ES_SCHON):
                self.assertEqual(programm.starte(), 0)
            self.assertEqual(wecke.call_count, geweckt)

    def test_erstes_laeuft_als_administrator(self) -> None:
        """Dann darf dieses hier die Sperre nicht öffnen. Liefe es trotzdem an, löschte es dem ersten den Puffer."""
        import ctypes
        from ctypes import wintypes as w

        from clipping.windows import programm
        from clipping.windows.win32 import dll, funktion

        wandle = funktion(dll("advapi32"), "ConvertStringSecurityDescriptorToSecurityDescriptorW", w.BOOL, w.LPCWSTR, w.DWORD,
                          ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)

        class Rechte(ctypes.Structure):  # SECURITY_ATTRIBUTES
            _fields_ = [("groesse", w.DWORD), ("beschreibung", ctypes.c_void_p), ("vererbt", w.BOOL)]
        zeiger = ctypes.c_void_p()
        self.assertTrue(wandle("D:(A;;GA;;;SY)", 1, ctypes.byref(zeiger), None))  # niemand außer dem System
        rechte = Rechte(ctypes.sizeof(Rechte), zeiger, False)
        kennung = programm._KENNUNG + ".probe"
        sperre = programm._CreateMutexW(ctypes.byref(rechte), False, "Local\\" + kennung)
        self.assertTrue(sperre)
        umgebung = {k: v for k, v in os.environ.items() if k != "CLIPSEL_ORDNER"}
        with mock.patch.dict(os.environ, umgebung, clear=True), mock.patch.object(sys, "argv", ["clipping"]), \
                mock.patch.object(programm, "_KENNUNG", kennung), mock.patch.object(programm, "_wecke_erstes") as wecke, \
                mock.patch.object(programm, "_protokolliere", side_effect=AssertionError("läuft doppelt")):
            self.assertEqual(programm.starte(), 0)
        wecke.assert_called_once_with()

    def test_nur_das_beigelegte_ffmpeg(self) -> None:
        """Windows sucht zuerst im aktuellen Ordner: Ein ffmpeg.exe, das dort liegt, darf nicht an die Reihe kommen."""
        from clipping.windows import programm

        vorher = os.getcwd()
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ), mock.patch.object(programm, "com_start"):
            fremd, eigen = Path(t).resolve() / "Downloads", Path(t).resolve() / "Clipsel" / "ffmpeg"
            befehle = Path(os.environ["SystemRoot"]) / "System32"
            for ordner, programm_ in ((fremd, "hostname.exe"), (eigen, "cmd.exe")):
                ordner.mkdir(parents=True)
                shutil.copyfile(befehle / programm_, ordner / "ffmpeg.exe")
            os.chdir(fremd)
            try:
                with mock.patch.object(programm, "__file__", str(eigen.parent / "clipping" / "windows" / "programm.py")):
                    programm.bereite_vor()
                self.assertEqual(Path(shutil.which("ffmpeg")).resolve().parent, eigen)
                lauf = subprocess.run(["ffmpeg", "/c", "echo beigelegt"], capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
                self.assertIn(b"beigelegt", lauf.stdout)
            finally:
                os.chdir(vorher)

    def test_ohne_beigelegtes_ffmpeg_auch_kein_fremdes(self) -> None:
        """Hat etwa ein Virenscanner den Ordner entfernt, gilt der Suchpfad, aber nie der Ordner, aus dem Clipsel gestartet wurde."""
        from clipping.windows import programm

        vorher, system = os.getcwd(), Path(os.environ["SystemRoot"]) / "System32"
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, PATH=str(system)), mock.patch.object(programm, "com_start"):
            fremd = Path(t).resolve()
            shutil.copyfile(system / "hostname.exe", fremd / "ffmpeg.exe")
            os.chdir(fremd)
            try:
                with mock.patch.object(programm, "__file__", str(fremd / "a" / "clipping" / "windows" / "programm.py")):
                    programm.bereite_vor()
                self.assertIsNone(shutil.which("ffmpeg"))
            finally:
                os.chdir(vorher)

    def test_protokoll_ohne_konto_und_namen(self) -> None:
        import logging

        from clipping.windows import programm

        wurzel, haken = logging.getLogger(), (sys.excepthook, threading.excepthook)
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, CLIPSEL_ORDNER=t), mock.patch.object(wurzel, "handlers", []):
            try:
                programm._protokolliere()
                logging.getLogger("clipping.probe").error("Datei nicht lesbar: %s", Path.home() / "Videos" / "Geheim 1.mp4")
                text = programm.pfade.protokoll().read_text("utf-8")
            finally:
                sys.excepthook, threading.excepthook = haken
                for h in wurzel.handlers:
                    h.close()
        self.assertIn("Datei nicht lesbar: <Datei>.mp4", text)

    def test_start_laedt_nichts_unnoetiges(self) -> None:
        """Netzmodule braucht hier niemand, und `platform.version` startet für seine Antwort ein anderes Programm. Beides verzögerte den Start."""
        frage = "import sys, clipping.windows.programm; print(*{'http.client', 'platform', 'ssl', 'urllib.request'} & set(sys.modules))"
        lauf = subprocess.run([sys.executable, "-c", frage], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual((lauf.returncode, lauf.stdout.strip()), (0, ""), lauf.stderr)

    def test_schluss_von_aussen(self) -> None:
        """So beendet das Installationsprogramm ein laufendes Clipsel: Das Fenster verschwindet erst nach dem sauberen Ende."""
        from clipping.windows import programm
        from clipping.windows.schleife import WM_CLOSE

        schleife = programm.Hauptschleife()
        spur: list[bool] = []

        def schluss() -> None:
            spur.append(bool(programm._FindWindowW(schleife.KLASSE, None)))
            schleife.beende()
        schleife.bei_schluss = schluss
        schleife.nach(5, schleife.beende)
        self.assertTrue(programm._PostMessageW(schleife.hwnd, WM_CLOSE, 0, 0))
        schleife.laufe()
        self.assertEqual(spur, [True])
        self.assertTrue(schleife.hwnd)
        schleife.zerstoere()


if __name__ == "__main__":
    unittest.main()

"""„Clipsel deinstallieren“ unter Windows mit einer Attrappe statt `Deinstallieren.exe`. Das echte Programm und der echte Eintrag in der
Registrierung sind nie in Reichweite: Die Wache unten lässt in diesem Prozess nichts davon durch."""
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping.ablauf import Ablauf

if sys.platform == "win32":
    from clipping.windows import autostart, deinstallieren, programm

WURZEL = Path(__file__).resolve().parent.parent
STARTET = {"subprocess.Popen": 2, "_winapi.CreateProcess": 2, "os.startfile": 1, "os.startfile/2": 1, "os.system": 1}  # so viele Werte nennen das Programm
SCHLUESSEL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Clipsel"
EINTRAG = r"currentversion\uninstall"
SCHREIBEND = 0x2 | 0x4 | 0x10000 | 0x40000 | 0x80000 | 0x10000000 | 0x40000000  # KEY_SET_VALUE, KEY_CREATE_SUB_KEY, DELETE und alles, was sie enthält


def verboten(ereignis: str, werte: tuple) -> bool:
    """Der Start von etwas, das deinstalliert und nicht in einem Testordner liegt, und jedes Schreiben bei den installierten Programmen."""
    if ereignis.startswith("winreg.") and len(werte) > 1 and EINTRAG in str(werte[1]).lower():
        return ereignis != "winreg.OpenKey" or bool(werte[2] & SCHREIBEND)
    texte = [str(t).lower() for w in werte[:STARTET.get(ereignis, 0)] for t in (w if isinstance(w, (list, tuple)) else [w])]
    erlaubt = os.path.join(os.path.realpath(tempfile.gettempdir()), "").lower()
    return any(re.search(r"(deinstallieren|uninst\w*|\bun_\w*)\.(exe|cmd)", t) and not t.strip('"').startswith(erlaubt) for t in texte)


def _wache(ereignis: str, werte: tuple) -> None:
    """Gilt bis zum Ende des Prozesses, auch für die übrigen Module darin."""
    if (ereignis in STARTET or ereignis.startswith("winreg.")) and verboten(ereignis, werte):
        raise AssertionError(f"echt: {ereignis} {werte[:2]}")


sys.addaudithook(_wache)

ATTRAPPE = '@echo off\n>>"%~dp0aufrufe" echo %CD%^|%*\n'


class Wache(unittest.TestCase):
    def test_erkennt_das_echte(self) -> None:
        """Nur die Regel. Zum Ausprobieren wird hier nie etwas gestartet oder geschrieben."""
        echt = r"C:\Users\x\AppData\Local\Programs\Clipsel\Deinstallieren.exe"
        for ereignis, werte in (("subprocess.Popen", (echt, [echt], None, None)), ("subprocess.Popen", (None, f'"{echt}" /S', None, None)),
                                ("os.startfile", (echt, "open")), ("os.system", (f'"{echt}"',)), ("_winapi.CreateProcess", (None, echt, None)),
                                ("subprocess.Popen", (None, [r"C:\Temp\~nsu.tmp\Un_A.exe"], None, None)),
                                ("winreg.CreateKey", (1, SCHLUESSEL, 0x20006)), ("winreg.DeleteKey", (1, SCHLUESSEL, 0)),
                                ("winreg.OpenKey", (1, SCHLUESSEL, 0x2)), ("winreg.OpenKey", (1, SCHLUESSEL, 0xF003F))):
            self.assertTrue(verboten(ereignis, werte), werte)
            with self.assertRaises(AssertionError):
                _wache(ereignis, werte)
        im_test = os.path.join(os.path.realpath(tempfile.gettempdir()), "x", "Deinstallieren.cmd")
        self.assertFalse(verboten("subprocess.Popen", (None, [im_test], None, None)))
        self.assertFalse(verboten("subprocess.Popen", (None, ["ffmpeg", "-version"], None, {"A": echt})))
        self.assertFalse(verboten("winreg.OpenKey", (1, SCHLUESSEL, 0x20019)))  # nur lesen


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class Basis(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name).resolve()
        self.ort = self.t / "Mein Ordner" / "Clipsel"
        (self.ort / "python").mkdir(parents=True)
        python = self.ort / "python" / "pythonw.exe"
        python.touch()
        self.attrappe = self.ort / "Deinstallieren.cmd"
        self.attrappe.write_text(ATTRAPPE, "ascii")
        self.eintrag = mock.Mock(return_value=str(self.ort))
        for wo, name, wert in ((deinstallieren, "WURZEL", self.ort), (deinstallieren, "PROGRAMM", self.attrappe.name), (autostart, "PYTHON", python),
                               (deinstallieren, "_eingetragen", self.eintrag), (deinstallieren, "_AllowSetForegroundWindow", mock.Mock())):
            ersatz = mock.patch.object(wo, name, wert)
            ersatz.start()
            self.addCleanup(ersatz.stop)
        umgebung = mock.patch.dict(os.environ)
        umgebung.start()
        self.addCleanup(umgebung.stop)
        os.environ.pop("CLIPSEL_ORDNER", None)

    def aufrufe(self, anzahl: int = 0) -> list[str]:
        """Wartet auf so viele; die Attrappe läuft für sich."""
        datei, ende = self.ort / "aufrufe", time.monotonic() + 15
        while True:
            zeilen = datei.read_text("oem").splitlines() if datei.exists() else []
            if len(zeilen) >= anzahl or time.monotonic() > ende:
                return zeilen
            time.sleep(0.05)


class Moeglich(Basis):
    def test_nur_die_installierte_fassung(self) -> None:
        self.assertTrue(deinstallieren.moeglich())
        for schreibweise in (str(self.ort).upper(), f"{self.ort}\\", str(self.ort).replace("\\", "/")):
            self.eintrag.return_value = schreibweise
            self.assertTrue(deinstallieren.moeglich(), schreibweise)
        daneben = self.t / "Programme" / "Clipsel"  # dort ist Clipsel installiert, gestartet ist eine ZIP-Fassung
        daneben.mkdir(parents=True)
        for wert in (None, "", 5, b"x", str(daneben), str(self.t / "weg"), "\0", str(self.ort.parent)):
            self.eintrag.return_value = wert
            self.assertFalse(deinstallieren.moeglich(), wert)
            self.assertFalse(deinstallieren.oeffne(), wert)
        self.assertEqual(self.aufrufe(), [])

    def test_probe_und_quelltext(self) -> None:
        with mock.patch.dict(os.environ, CLIPSEL_ORDNER=str(self.t)):
            self.assertFalse(deinstallieren.moeglich())
        with mock.patch.object(autostart, "PYTHON", self.t / "python" / "pythonw.exe"):  # im Quelltext liegt keines daneben
            self.assertFalse(deinstallieren.moeglich())
        self.attrappe.unlink()
        self.assertFalse(deinstallieren.moeglich())

    def test_aus_diesem_quelltext(self) -> None:
        mock.patch.stopall()
        self.assertFalse(deinstallieren.moeglich())


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class Registrierung(unittest.TestCase):
    def test_lesen(self) -> None:
        self.assertIsInstance(deinstallieren._eingetragen(), (str, type(None)))  # einmal echt, nur lesend
        for schluessel in (r"Software\ClipselTest-gibt-es-nicht", "Environment"):
            with mock.patch.object(deinstallieren, "SCHLUESSEL", schluessel):
                self.assertIsNone(deinstallieren._eingetragen())


class Setup(unittest.TestCase):
    def test_passt_zum_installationsprogramm(self) -> None:
        nsi = (WURZEL / "tools" / "clipsel.nsi").read_text("utf-8")
        quelle = (WURZEL / "clipping" / "windows" / "deinstallieren.py").read_text("utf-8")
        self.assertIn(f'SCHLUESSEL = r"{re.search(r"!define DEINSTALLATION .(.*).$", nsi, re.M)[1]}"', quelle)
        self.assertIn('WriteRegStr HKCU "${DEINSTALLATION}" "InstallLocation" "$INSTDIR"', nsi)
        self.assertIn('WriteUninstaller "$INSTDIR\\Deinstallieren.exe"', nsi)
        self.assertIn('PROGRAMM = "Deinstallieren.exe"', quelle)

    def test_die_rueckfrage_verspricht_nichts_falsches(self) -> None:
        """Erst fragen, dann Clipsel beenden, und Einstellungen und Puffer bleiben liegen."""
        nsi = (WURZEL / "tools" / "clipsel.nsi").read_text("utf-8")
        self.assertIn("!insertmacro MUI_UNPAGE_CONFIRM", nsi)
        entfernen = nsi.split('Section "Uninstall"')[1].split("SectionEnd")[0]
        befehle = [z.strip() for z in entfernen.splitlines() if z.strip() and not z.strip().startswith(";")]
        self.assertEqual(befehle[0], "Call un.beendeClipsel")
        self.assertNotRegex(entfernen, r"\$(LOCAL)?APPDATA")


class Weg(Basis):
    """Vom Klick bis zum Start der Attrappe."""

    def setUp(self) -> None:
        super().setUp()
        self.a: Any = Ablauf.__new__(Ablauf)
        self.gesendet: list[dict] = []
        self.a.endet, self.a.im_hauptthread = False, lambda f, *werte: f(*werte)
        self.a.fenster = mock.Mock(sende=self.gesendet.append)
        self.a.werkbank = mock.Mock(laufende=mock.Mock(return_value=[]))
        for name in ("klein", "toast", "beende", "motor"):
            setattr(self.a, name, mock.Mock())
        self.a.klein.laufende.return_value = []
        puffer = mock.patch("clipping.pfade.puffer", return_value=self.t / "puffer")
        puffer.start()
        self.addCleanup(puffer.stop)
        self.d = deinstallieren.Deinstallation(self.a)

    def staende(self) -> list:
        return [n["deinstallieren"] for n in self.gesendet]

    def warte_threads(self) -> None:
        for thread in [th for th in threading.enumerate() if th.name == "deinstallieren"]:
            thread.join(30)

    def doch(self, einstellungen: bool = False) -> None:
        self.d.nachricht("deinstallieren_doch", {"einstellungen": einstellungen})
        self.warte_threads()

    def test_ganzer_weg(self) -> None:
        self.d.nachricht("bereit", {})
        self.d.nachricht("deinstallieren", {})
        self.assertEqual(self.staende(), [{"zustand": "bereit"}, {"zustand": "frage", "unfertig": [], "saetze": [], "setup": True}])
        self.assertEqual(self.aufrufe(), [])
        for _ in range(2):  # ein doppelter Klick öffnet es nur einmal
            self.doch(einstellungen=True)
        self.assertEqual(self.aufrufe(1), [f"{Path(tempfile.gettempdir())}|"])  # ohne Angaben, auch der Haken der Seite gilt hier nicht
        self.assertEqual(self.staende()[2:], [{"zustand": "bereit"}])
        self.a.toast.assert_called_once_with("Das Deinstallationsprogramm öffnet sich.")
        # Ob der Nutzer dort weitermacht, steht noch nicht fest: Bis dahin läuft alles weiter
        self.assertFalse(self.d.laeuft())
        self.a.beende.assert_not_called()
        self.assertEqual(self.a.motor.mock_calls, [])

    def test_abbrechen(self) -> None:
        self.doch()  # ohne Frage gilt es nicht
        self.d.nachricht("deinstallieren", {})
        self.d.nachricht("deinstallieren_nicht", {})
        self.doch()
        self.assertEqual(self.staende()[-1], {"zustand": "bereit"})
        self.assertEqual(self.aufrufe(), [])

    def test_laesst_sich_nicht_oeffnen(self) -> None:
        kaputt = self.ort / "Deinstallieren.exe"
        kaputt.write_bytes(b"kein Programm")
        self.d.nachricht("deinstallieren", {})
        with mock.patch.object(deinstallieren, "PROGRAMM", kaputt.name), self.assertLogs("clipping.windows.deinstallieren", "ERROR"):
            self.doch()
        self.assertEqual(self.staende()[-1]["zustand"], "fehler")
        self.assertNotIn("befehl", self.staende()[-1])
        self.assertIn("Es ist nichts geändert.", self.staende()[-1]["text"])
        self.d.nachricht("deinstallieren_nicht", {})
        self.assertEqual(self.staende()[-1], {"zustand": "bereit"})

    def test_aufnahme_und_auftrag_werden_genannt(self) -> None:
        self.a._zustand = {"aufnahme_seit": 100.0}
        self.a.werkbank.laufende.return_value = ["a entsteht"]
        self.d.nachricht("deinstallieren", {})
        self.assertEqual(self.staende()[-1], {"zustand": "frage", "unfertig": ["a entsteht"], "setup": True,
                                              "saetze": ["Deine laufende Aufnahme endet dabei und wird gespeichert."]})
        self.a.werkbank.laufende.return_value = []
        self.d.auftrag_neu()
        self.assertEqual(self.staende()[-1]["unfertig"], [])

    def test_ohne_installation_gibt_es_das_nicht(self) -> None:
        self.eintrag.return_value = None
        d = deinstallieren.Deinstallation(self.a)
        for typ in ("bereit", "deinstallieren", "deinstallieren_doch", "deinstallieren_nicht"):
            d.nachricht(typ, {"einstellungen": True})
        d.auftrag_neu()
        self.warte_threads()
        self.assertEqual((self.gesendet, self.aufrufe()), ([], []))

    def test_das_programm_reicht_alles_weiter(self) -> None:
        p: Any = programm.Programm.__new__(programm.Programm)
        p.deinstallation = mock.Mock()
        with mock.patch.object(Ablauf, "nachricht") as nachricht, mock.patch.object(Ablauf, "umgewandelt") as umgewandelt:
            p.nachricht("deinstallieren", {})
            p.umgewandelt("fertig", {"id": 1})
        nachricht.assert_called_once_with("deinstallieren", {})
        umgewandelt.assert_called_once_with("fertig", {"id": 1})
        p.deinstallation.nachricht.assert_called_once_with("deinstallieren", {})
        p.deinstallation.auftrag_neu.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()

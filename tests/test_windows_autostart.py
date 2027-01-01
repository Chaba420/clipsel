"""Autostart unter Windows (oder Wine), nur in einem eigenen Testschlüssel; der echte Eintrag bleibt unberührt."""
import ctypes
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

if sys.platform == "win32":
    import winreg
    from ctypes import wintypes

    from clipping.windows import autostart

WURZEL = rf"Software\ClipselTest-{os.getpid()}"


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class AutostartTest(unittest.TestCase):
    def setUp(self) -> None:
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.python = Path(ordner.name) / "pythonw.exe"
        self.python.touch()
        for name, wert in (("START", WURZEL + r"\Run"), ("FREIGABE", WURZEL + r"\Approved\Run"), ("PYTHON", self.python)):
            ersatz = mock.patch.object(autostart, name, wert)
            ersatz.start()
            self.addCleanup(ersatz.stop)
        umgebung = mock.patch.dict(os.environ)
        umgebung.start()
        self.addCleanup(umgebung.stop)
        os.environ.pop("CLIPSEL_ORDNER", None)
        self.addCleanup(self.raeume_auf)

    def raeume_auf(self) -> None:
        for schluessel in (autostart.START, autostart.FREIGABE, WURZEL + r"\Approved", WURZEL):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, schluessel)
            except FileNotFoundError:
                pass

    def lege(self, schluessel: str, name: str, art: int, wert: object) -> None:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, schluessel) as k:
            winreg.SetValueEx(k, name, 0, art, wert)

    def werte(self, schluessel: str) -> dict:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, schluessel) as k:
                return {n: v for n, v, _ in (winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1]))}
        except FileNotFoundError:
            return {}

    def test_nach_einem_installationsprogramm(self) -> None:
        """Windows selbst sagt, was es nach dem Restart Manager starten würde: leise, nie nach Absturz, Hänger oder Neustart des Computers."""
        def angemeldet() -> Optional[tuple[str, int]]:
            zeile, laenge, schalter = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024), wintypes.DWORD()
            hr = ctypes.windll.kernel32.GetApplicationRestartSettings(wintypes.HANDLE(-1), zeile, ctypes.byref(laenge), ctypes.byref(schalter))
            return (zeile.value, schalter.value) if hr == 0 else None
        with mock.patch.object(autostart, "_RegisterApplicationRestart", wraps=autostart._RegisterApplicationRestart) as an:
            autostart.melde_neustart_an()
        an.assert_called_once_with("-m clipping --leise", 1 | 2 | 8)
        if not hasattr(ctypes.windll.ntdll, "wine_get_version"):  # Wine merkt sich nichts
            self.assertEqual(angemeldet(), ("-m clipping --leise", 11))
        autostart.melde_neustart_ab()
        self.assertIsNone(angemeldet())
        os.environ["CLIPSEL_ORDNER"] = "x"  # eine Probe kommt nicht wieder
        with mock.patch.object(autostart, "_RegisterApplicationRestart") as an:
            autostart.melde_neustart_an()
        an.assert_not_called()

    def test_ein_und_aus(self) -> None:
        self.assertIs(autostart.stand(), False)
        self.assertTrue(autostart.stelle(False))  # war schon aus
        self.assertTrue(autostart.stelle(True))
        self.assertIs(autostart.stand(), True)
        self.assertEqual(self.werte(autostart.START), {"Clipsel": f'"{self.python}" -m clipping --leise'})
        self.assertEqual(self.werte(autostart.FREIGABE), {})
        self.assertTrue(autostart.stelle(False))
        self.assertEqual(self.werte(autostart.START), {})

    def test_vom_task_manager_abgeschaltet(self) -> None:
        aus = b"\x03\x00\x00\x00" + b"\x11" * 8
        self.lege(autostart.START, "Clipsel", winreg.REG_SZ, "alt")
        self.lege(autostart.START, "Fremd", winreg.REG_SZ, "fremd")
        self.lege(autostart.FREIGABE, "Clipsel", winreg.REG_BINARY, aus)
        self.lege(autostart.FREIGABE, "Fremd", winreg.REG_BINARY, aus)
        self.assertIs(autostart.stand(), False)
        self.assertTrue(autostart.stelle(True))
        self.assertIs(autostart.stand(), True)
        self.assertEqual(self.werte(autostart.FREIGABE), {"Clipsel": b"\x02" + bytes(11), "Fremd": aus})
        self.assertTrue(autostart.stelle(False))
        self.assertEqual(self.werte(autostart.START), {"Fremd": "fremd"})
        self.assertEqual(self.werte(autostart.FREIGABE)["Fremd"], aus)

    def test_alter_eintrag_bleibt_bis_zum_umschalten(self) -> None:
        alt = f'"{self.python}" -m clipping'
        self.lege(autostart.START, "Clipsel", winreg.REG_SZ, alt)
        self.lege(autostart.FREIGABE, "Clipsel", winreg.REG_BINARY, b"\x02" + bytes(11))
        self.assertIs(autostart.stand(), True)
        self.assertEqual(self.werte(autostart.START), {"Clipsel": alt})
        autostart.stelle(False)
        autostart.stelle(True)
        self.assertEqual(self.werte(autostart.START), {"Clipsel": alt + " --leise"})

    def test_eintrag_ohne_programm(self) -> None:
        """Zeigt er auf eine gelöschte Fassung, etwa einen alten ZIP-Ordner, startet Windows nichts, und der Schalter darf nicht „an“ sagen."""
        self.lege(autostart.START, "Clipsel", winreg.REG_SZ, f'"{self.python.parent / "weg" / "pythonw.exe"}" -m clipping --leise')
        self.assertIs(autostart.stand(), False)
        self.assertTrue(autostart.stelle(True))
        self.assertEqual(self.werte(autostart.START), {"Clipsel": f'"{self.python}" -m clipping --leise'})
        self.assertIs(autostart.stand(), True)

    def test_schreiben_scheitert(self) -> None:
        with mock.patch.object(winreg, "CreateKeyEx", side_effect=PermissionError), self.assertLogs("clipping.windows.autostart", "ERROR"):
            self.assertFalse(autostart.stelle(True))
        self.assertIs(autostart.stand(), False)

    def test_nur_im_paket(self) -> None:
        self.lege(autostart.START, "Clipsel", winreg.REG_SZ, "x")
        with mock.patch.dict(os.environ, CLIPSEL_ORDNER="x"):
            self.assertIsNone(autostart.stand())
        self.python.unlink()
        self.assertIsNone(autostart.stand())
        self.assertFalse(autostart.stelle(False))
        self.assertEqual(self.werte(autostart.START), {"Clipsel": "x"})


if __name__ == "__main__":
    unittest.main()

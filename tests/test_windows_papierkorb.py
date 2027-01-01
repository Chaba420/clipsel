"""Der Papierkorb von Windows, nur mit eigenen Dateien in einem Wegwerf-Ordner. Sie bleiben danach im Papierkorb liegen."""
import ctypes
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

if sys.platform == "win32":
    from clipping import verwalten
    from clipping.verwalten import Hindernis
    from clipping.windows import papierkorb


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class PapierkorbTest(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.clip = Path(t.name) / "Clipsel-Test äöü 🎮.mp4"
        self.clip.write_bytes(b"clip")
        self.nachbar = Path(t.name) / "Clipsel-Test äöü.mp4"
        self.nachbar.write_bytes(b"bleibt")

    def test_struktur(self) -> None:
        breit = ctypes.sizeof(ctypes.c_void_p) == 8
        self.assertEqual(ctypes.sizeof(papierkorb.SHFILEOPSTRUCTW), 56 if breit else 30)
        self.assertEqual(papierkorb.SHFILEOPSTRUCTW.fAnyOperationsAborted.offset, 36 if breit else 18)
        self.assertEqual(ctypes.sizeof(papierkorb._Dateistand), 24)

    def test_in_den_papierkorb(self) -> None:
        ergebnis: list[bool] = []
        thread = threading.Thread(target=lambda: ergebnis.append(papierkorb.wirf_weg(self.clip)))  # wie im Ablauf
        thread.start()
        thread.join(30)
        self.assertEqual(ergebnis, [True])
        self.assertFalse(self.clip.exists())
        self.assertEqual(self.nachbar.read_bytes(), b"bleibt")

    def test_auftrag_an_windows(self) -> None:
        """Nie ohne die Warnung vor dem endgültigen Löschen; der Pfad ist doppelt abgeschlossen."""
        gesehen, erwartet = [], f"{self.clip}\0\0".encode("utf-16-le")

        def shell(zeiger) -> int:
            a = zeiger._obj
            gesehen.append((a.wFunc, a.fFlags, ctypes.string_at(a.pFrom, len(erwartet))))
            a.fAnyOperationsAborted = True
            return 0
        with mock.patch.object(papierkorb, "_SHFileOperationW", shell), self.assertRaisesRegex(Hindernis, "nicht gelöscht"):
            papierkorb.wirf_weg(self.clip)
        (art, flags, text), = gesehen
        self.assertEqual((art, text), (3, erwartet))
        self.assertEqual(flags & (0x40 | 0x4000), 0x40 | 0x4000)  # FOF_ALLOWUNDO, FOF_WANTNUKEWARNING
        self.assertFalse(flags & 0x400)  # FOF_NOERRORUI
        self.assertTrue(self.clip.is_file())

    def test_shell_scheitert(self) -> None:
        with mock.patch.object(papierkorb, "_SHFileOperationW", lambda _: 0x78), self.assertLogs("clipping.windows.papierkorb"), \
                self.assertRaisesRegex(Hindernis, "bleibt"):
            papierkorb.wirf_weg(self.clip)
        self.assertTrue(self.clip.is_file())

    def test_endgueltig_geloescht_wird_erkannt(self) -> None:
        def shell(_zeiger) -> int:
            os.unlink(self.clip)
            return 0
        with mock.patch.object(papierkorb, "_SHFileOperationW", shell):
            self.assertFalse(papierkorb.wirf_weg(self.clip))

    def test_offen_fehlt_zu_lang(self) -> None:
        with mock.patch.object(verwalten, "GEDULD", 0.3), open(self.clip, "rb"), self.assertRaisesRegex(Hindernis, "geöffnet"):
            papierkorb.wirf_weg(self.clip)
        self.assertTrue(self.clip.is_file())
        with self.assertRaisesRegex(Hindernis, "nicht mehr da"):
            papierkorb.wirf_weg(self.clip.with_name("fehlt.mp4"))
        with self.assertRaisesRegex(Hindernis, "zu lang"):
            papierkorb.wirf_weg(self.clip.with_name("x" * 250 + ".mp4"))


if __name__ == "__main__":
    unittest.main()

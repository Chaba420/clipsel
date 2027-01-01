"""Zwischenablage: Dateien hineinlegen und wie ein einfügendes Programm wieder lesen."""
import ctypes
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

if sys.platform == "win32":
    from ctypes import wintypes as w

    from clipping.windows.win32 import dll, funktion
    from clipping.windows.zwischenablage import Zwischenablage

    user32, kernel32, shell32 = dll("user32"), dll("kernel32"), dll("shell32")
    oeffne = funktion(user32, "OpenClipboard", w.BOOL, w.HWND)
    schliesse = funktion(user32, "CloseClipboard", w.BOOL)
    hole = funktion(user32, "GetClipboardData", w.HANDLE, w.UINT)
    da = funktion(user32, "IsClipboardFormatAvailable", w.BOOL, w.UINT)
    format_nummer = funktion(user32, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
    sperre = funktion(kernel32, "GlobalLock", ctypes.c_void_p, w.HGLOBAL)
    entsperre = funktion(kernel32, "GlobalUnlock", w.BOOL, w.HGLOBAL)
    frage = funktion(shell32, "DragQueryFileW", w.UINT, w.HANDLE, w.UINT, w.LPWSTR, w.UINT)
    erzeuge = funktion(user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                       ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
    zerstoere = funktion(user32, "DestroyWindow", w.BOOL, w.HWND)


def lies() -> tuple[list[str], int]:
    """(Pfade aus CF_HDROP, Preferred DropEffect)."""
    assert oeffne(None)
    try:
        griff = hole(15)
        namen = []
        for i in range(frage(griff, 0xFFFFFFFF, None, 0)):
            puffer = ctypes.create_unicode_buffer(frage(griff, i, None, 0) + 1)
            frage(griff, i, puffer, len(puffer))
            namen.append(puffer.value)
        wirkung = hole(format_nummer("Preferred DropEffect"))
        wert = w.DWORD.from_address(sperre(wirkung)).value
        entsperre(wirkung)
        return namen, wert
    finally:
        schliesse()


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class ZwischenablageTest(unittest.TestCase):
    def setUp(self) -> None:
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.pfade = [Path(ordner.name) / name for name in ("Clip Übung äöß.mp4", "Zwei 🎮 Emoji.mp4")]
        for pfad in self.pfade:
            pfad.write_bytes(b"x")

    def test_dateien(self) -> None:
        self.assertTrue(Zwischenablage().lege(self.pfade))
        self.assertEqual(lies(), ([str(p.absolute()) for p in self.pfade], 1))
        self.assertFalse(da(13) or da(1), "kein Text neben den Dateien")

    def test_text(self) -> None:
        """Für „Info zu Clipsel“: reiner Text statt der Datei, mit den Zeilenenden von Windows."""
        ablage = Zwischenablage()
        self.assertTrue(ablage.lege(self.pfade))
        vorher = ablage.stand()
        self.assertTrue(ablage.lege_text("Clipsel ü 🎮\nzwei"))
        self.assertNotEqual(ablage.stand(), vorher)
        self.assertFalse(da(15))
        assert oeffne(None)
        try:
            griff = hole(13)
            text = ctypes.wstring_at(sperre(griff))
            entsperre(griff)
        finally:
            schliesse()
        self.assertEqual(text, "Clipsel ü 🎮\r\nzwei")

    def test_bild_neben_der_datei(self) -> None:
        """Chats nehmen die Datei, Bildbearbeitung die Bildpunkte; ein Clip danach lässt kein altes Bild zurück."""
        pfad = self.pfade[0].with_name("Bild Übung.png")
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=0x3366CC:s=322x181,format=rgb24", "-frames:v", "1", str(pfad)],
                       check=True, timeout=30)
        ablage = Zwischenablage()
        self.assertTrue(ablage.lege([pfad], ablage.lies_bild(pfad)))
        self.assertEqual(lies(), ([str(pfad)], 1))
        self.assertTrue(da(2), "Windows macht daraus auch eine Bitmap")
        assert oeffne(None)
        try:
            griff = hole(8)
            daten = ctypes.string_at(sperre(griff), 40 + 181 * 968)
            entsperre(griff)
        finally:
            schliesse()
        groesse, breite, hoehe, _, tiefe, art = struct.unpack_from("<IiiHHI", daten)
        self.assertEqual((groesse, breite, hoehe, tiefe, art), (40, 322, 181, 24, 0))
        self.assertEqual(daten[40:43], b"\xcc\x66\x33")
        self.assertTrue(ablage.lege(self.pfade[:1]))
        self.assertFalse(da(8))
        self.assertIsNone(ablage.lies_bild(self.pfade[0]))
        self.assertTrue(ablage.lege([pfad], None))  # ohne Bildpunkte bleibt die Datei

    def test_stand(self) -> None:
        """Er ändert sich mit jedem Wechsel, auch durch andere Programme, und sonst nie."""
        ablage = Zwischenablage()
        vorher = ablage.stand()
        self.assertTrue(ablage.lege(self.pfade[:1]))
        eigen = ablage.stand()
        self.assertNotEqual(eigen, vorher)
        lies()  # wer nur einfügt, ändert nichts
        self.assertEqual(ablage.stand(), eigen)
        subprocess.run([sys.executable, "-c", "import sys; from pathlib import Path; from clipping.windows.zwischenablage import Zwischenablage;"
                        " sys.exit(not Zwischenablage().lege([Path(sys.argv[1])]))", str(self.pfade[1])], check=True, timeout=30)
        self.assertNotEqual(ablage.stand(), eigen)

    def test_enthaelt(self) -> None:
        """Auch, was ein voriger Programmlauf hineingelegt hat: Unter Windows bleibt es nach dessen Ende darin."""
        ablage, (a, b) = Zwischenablage(), self.pfade
        self.assertTrue(ablage.lege([a]))
        self.assertEqual([ablage.enthaelt(p) for p in (a, Path(str(a).lower()), b)], [True, True, False])
        subprocess.run([sys.executable, "-c", "import sys; from pathlib import Path; from clipping.windows.zwischenablage import Zwischenablage;"
                        " sys.exit(not Zwischenablage().lege([Path(sys.argv[1])]))", str(b)], check=True, timeout=30)
        self.assertEqual([ablage.enthaelt(p) for p in (a, b)], [False, True])
        self.halte_offen(1.0)
        self.assertTrue(ablage.enthaelt(b), "im Zweifel ja")

    def test_fremdes_wird_nicht_gelesen(self) -> None:
        """Wer den Inhalt erst auf Nachfrage liefert und gerade hängt, hielte das Programm an."""
        hwnd = erzeuge(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
        self.addCleanup(zerstoere, hwnd)
        self.assertTrue(Zwischenablage(hwnd).lege(self.pfade[:1]))
        self.assertTrue(Zwischenablage(hwnd).enthaelt(self.pfade[0]))
        with mock.patch("clipping.windows.zwischenablage._OpenClipboard") as offen:
            self.assertFalse(Zwischenablage().enthaelt(self.pfade[0]))
        offen.assert_not_called()

    def test_eigenes_fenster(self) -> None:
        hwnd = erzeuge(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
        self.addCleanup(zerstoere, hwnd)
        self.assertTrue(Zwischenablage(hwnd).lege(self.pfade[:1]))
        self.assertEqual(lies()[0], [str(self.pfade[0])])

    def test_fehlende_datei(self) -> None:
        ablage = Zwischenablage()
        self.assertTrue(ablage.lege(self.pfade[:1]))
        self.assertFalse(ablage.lege([]))
        self.assertFalse(ablage.lege([self.pfade[0], self.pfade[0].with_name("fehlt.mp4")]))
        self.assertEqual(lies()[0], [str(self.pfade[0])])

    def halte_offen(self, sekunden: float) -> None:
        offen = threading.Event()

        def halte() -> None:
            hwnd = erzeuge(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
            assert oeffne(hwnd)
            offen.set()
            threading.Event().wait(sekunden)
            schliesse()
            zerstoere(hwnd)

        thread = threading.Thread(target=halte)
        thread.start()
        self.addCleanup(thread.join)
        self.assertTrue(offen.wait(2))

    def test_kurz_belegt(self) -> None:
        self.halte_offen(0.08)
        self.assertTrue(Zwischenablage().lege(self.pfade))

    def test_lange_belegt(self) -> None:
        self.halte_offen(1.0)
        self.assertFalse(Zwischenablage().lege(self.pfade))


if __name__ == "__main__":
    unittest.main()

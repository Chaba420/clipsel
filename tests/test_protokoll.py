"""Das Protokoll nennt weder Konto noch Clips: Es wird mit Fehlermeldungen verschickt."""
import logging
import sys
import unittest
from pathlib import Path
from unittest import mock

from clipping import protokoll

HEIM = r"C:\Users\Erika Muster"


class Protokoll(unittest.TestCase):
    def test_kein_konto_und_keine_namen(self) -> None:
        with mock.patch.object(protokoll.Path, "home", return_value=HEIM):
            for roh in (rf"Datei nicht lesbar: {HEIM}\Videos\Clips\Geheim 2026-12-31 (2).mp4",
                        rf"[in#0 @ 0000] Error opening input file file:{HEIM}\Videos\Geheim.mkv.",
                        r"PermissionError: [WinError 5] Zugriff verweigert: 'C:\\Users\\Erika Muster\\Videos\\Geheim a.mp4' -> 'C:\\Users\\Erika Muster\\b.mp4'",
                        r"Bleibt liegen: \\nas\Geheim\Muster und Söhne.webm", "file:///C:/Users/Erika Muster/Geheim.mp4",
                        r"C:\Users\ERIKAM~1\AppData\Local\Temp\x", rf"Zwischenordner: {HEIM}\Videos", "/home/erika/Videos/Geheim 1.mp4: Invalid data",
                        r"Error opening input file file:D:\Kamera\Geheim 7.MTS.", r"Datei nicht lesbar: E:\Geheim.m2ts", r"D:\Geheim.3gp: Invalid data"):
                sauber = protokoll.saeubere(roh).lower()
                for wort in ("erika", "muster", "geheim"):
                    self.assertNotIn(wort, sauber, roh)

    def test_der_rest_bleibt_lesbar(self) -> None:
        with mock.patch.object(protokoll.Path, "home", return_value=HEIM):
            for text in ("Bildweg: ddagrab, h264_nvenc, direkt", "FFmpeg endete mit Code 1: Invalid data found when processing input",
                         "Fehler um 12:30: 5/8 Stücke, 1.5 s", r'  File "C:\Programme\Clipsel\programm\clipping\motor.py", line 12, in _lauf'):
                self.assertEqual(protokoll.saeubere(text), text)
            self.assertEqual(protokoll.saeubere(rf'File "{HEIM}\AppData\Local\Programs\Clipsel\motor.py", line 1'),
                             r'File "<Benutzer>\AppData\Local\Programs\Clipsel\motor.py", line 1')
            self.assertEqual(protokoll.saeubere(rf"Error opening {HEIM}\a.mp4: No such file"), "Error opening <Datei>.mp4: No such file")

    def test_auch_in_der_fehlerspur(self) -> None:
        try:
            raise OSError(5, "Zugriff verweigert", str(Path("/home/erika/Geheim.mp4")))
        except OSError:
            eintrag = logging.LogRecord("x", logging.ERROR, "x.py", 1, "gescheitert", (), sys.exc_info())
        text = protokoll.Schreiber("%(message)s").format(eintrag)
        self.assertIn("OSError", text)
        self.assertNotIn("Geheim", text)


if __name__ == "__main__":
    unittest.main()

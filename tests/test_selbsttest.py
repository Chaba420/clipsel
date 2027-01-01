"""Der Bericht des Selbsttests für Windows: Zusammenfassung zuerst, und nichts Persönliches darin."""
import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import windows_selbsttest as s  # noqa: E402

UMGEBUNG = {"USERNAME": "Erika Muster", "COMPUTERNAME": "ERIKA-PC", "USERDOMAIN": "ERIKA-PC", "USERPROFILE": r"C:\Users\Erika Muster",
            "OneDrive": r"D:\OneDrive - Firma"}

# Führt den Kopf eines Skripts aus, bis alles importiert ist. Was es nur unter Windows gibt, ersetzt eine Attrappe.
KOPF = """
import ast, sys
from unittest.mock import MagicMock
pfad = sys.argv[1]
baum = ast.parse(open(pfad, encoding="utf-8").read())
baum.body = baum.body[:max(i for i, k in enumerate(baum.body) if isinstance(k, (ast.Import, ast.ImportFrom))) + 1]
if sys.platform != "win32":
    sys.modules.update(dict.fromkeys(("winreg", "winsound"), MagicMock()))
    sys.modules.update((k.module, MagicMock()) for k in baum.body if isinstance(k, ast.ImportFrom) and k.module.startswith("clipping.windows"))
exec(compile(baum, pfad, "exec"), {"__file__": pfad, "__name__": "kopf"})
"""


class SelbsttestBericht(unittest.TestCase):
    def test_skripte_finden_ihre_nachbarn_im_paket(self) -> None:
        """Dort lässt Python wegen `python313._pth` den Ordner des gestarteten Skripts nicht in den Suchpfad. Dasselbe tut `-I`."""
        for name in ("windows_selbsttest.py", "windows_proben.py"):  # alles, was das Paket als Datei startet
            lauf = subprocess.run([sys.executable, "-I", "-c", KOPF, str(TOOLS / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(lauf.returncode, 0, lauf.stderr)

    def test_nichts_persoenliches(self) -> None:
        with mock.patch.dict(os.environ, UMGEBUNG):
            for roh in (r"kann C:\Users\Erika Muster\AppData\Local\x.log nicht lesen", r"[WinError 5] Zugriff verweigert: 'C:\\Users\\Erika Muster\\a b.mp4'",
                        "file:///c:/users/ERIKA%20MUSTER/a.mp4", r'"E:\Clips von Erika\a b.mp4" fehlt', r"\\?\C:\$Recycle.Bin\S-1-5-21-1-2-3-1001\$R1.txt",
                        "Konto erika muster auf Erika-PC", r"D:\OneDrive - Firma\Videos\1.mp4", "S-1-5-21-11-22-33-1001",
                        r"Fehler bei \\Muster-NAS\Firma\1.mp4: weg", r"file:\\nas\erika\1.mp4"):
                sauber = s.saeubere(roh)
                for wort in ("erika", "muster", "firma", "1001"):
                    self.assertNotIn(wort, sauber.lower(), roh)
            self.assertEqual(s.saeubere("[h264_nvenc @ 00007fffff4c3b40] Cannot load nvcuda.dll"), "[h264_nvenc] Cannot load nvcuda.dll")
            self.assertEqual(s.saeubere("ddagrab, h264_nvenc, direkt: 1,2 s"), "ddagrab, h264_nvenc, direkt: 1,2 s")

    def test_zusammenfassung_zuerst(self) -> None:
        e = [s.Ergebnis("Eins", 1.5, [(s.GUT, "A", "geht"), (s.AUFFAELLIG, "B", "langsam")], ["mehr zu A"]),
             s.Ergebnis("Zwei", 2, [(s.FEHLER, "C", "hing")])]
        text = s.bericht(["Kopf"], e)
        self.assertIn("Ergebnis: 1 gut, 1 auffällig, 1 fehlgeschlagen, 0 entfällt", text)
        stellen = [text.index(t) for t in ("== Zusammenfassung", "C: hing", "B: langsam", "A: geht", "== Einzelheiten", "-- Eins (1,5 s)", "mehr zu A")]
        self.assertEqual(stellen, sorted(stellen))
        self.assertNotIn("UNVOLLSTÄNDIG", text)
        self.assertIn("UNVOLLSTÄNDIG", s.bericht(["Kopf"], e, fertig=False))

    def test_jeder_abschnitt_hat_seine_probe(self) -> None:
        baum = ast.parse((TOOLS / "windows_proben.py").read_text("utf-8"))
        proben = next(k.value for k in baum.body if isinstance(k, ast.AnnAssign) and getattr(k.target, "id", "") == "PROBEN")
        namen = {n.value for n in proben.keys}  # type: ignore[attr-defined]
        self.assertEqual({a.name for a in s.ABSCHNITTE}, {n for n in namen if not n.startswith("_")})

    def test_unter_drei_minuten(self) -> None:
        """Auch wenn alles hängt: Zeitgrenze, dazu das Beenden des letzten Abschnitts und das Aufräumen."""
        self.assertLessEqual(s.GESAMT + 8, 180)
        self.assertTrue(all(s.MINDESTENS < a.grenze < s.GESAMT / 2 for a in s.ABSCHNITTE))


if __name__ == "__main__":
    unittest.main()

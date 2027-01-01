"""Der Testläufer selbst: Was nicht gelaufen ist, darf nicht gelungen aussehen."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAEUFER = Path(__file__).resolve().parent.parent / "tools" / "testlauf.py"
KOPF = "import os, sys, unittest\nclass A(unittest.TestCase):\n"
GUT = KOPF + "    def test_a(self): pass\n"


class Testlauf(unittest.TestCase):
    def lauf(self, inhalt: str) -> tuple[int, str]:
        """Rückgabewert und Ausgabe für ein gutes Modul und eines mit `inhalt`."""
        with tempfile.TemporaryDirectory() as t:
            for ordner in ("tools", "tests"):
                (Path(t) / ordner).mkdir()
            shutil.copy(LAEUFER, Path(t) / "tools")
            (Path(t) / "tests" / "test_gut.py").write_text(GUT, "utf-8")
            (Path(t) / "tests" / "test_x.py").write_text(inhalt, "utf-8")
            p = subprocess.run([sys.executable, str(Path(t) / "tools" / "testlauf.py"), "--grenze", "30"], capture_output=True, timeout=100)
            return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")

    def test_gelungen(self) -> None:
        for inhalt in (GUT, KOPF + "    @unittest.skip('Grund')\n    def test_a(self): self.fail()\n"):
            code, text = self.lauf(inhalt)
            self.assertEqual(code, 0, text)
            self.assertIn("0 von 2 Modulen gescheitert", text)

    def test_nicht_gelaufen_ist_gescheitert(self) -> None:
        for inhalt in ("import unittest\n", KOPF + "    def tst_a(self): pass\n", "import sys\nsys.exit(0)\n", "def x(:\n", "import gibt_es_nicht\n",
                       KOPF + "    def test_a(self): os._exit(0)\n", KOPF + "    def test_a(self): sys.exit(0)\n", KOPF + "    def test_a(self): self.fail()\n"):
            with self.subTest(inhalt=inhalt):
                code, text = self.lauf(inhalt)
                self.assertEqual(code, 1, text)
                self.assertIn("GESCHEITERT test_x", text)
                self.assertIn("1 von 2 Modulen gescheitert", text)  # das andere läuft trotzdem


if __name__ == "__main__":
    unittest.main()

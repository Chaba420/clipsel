"""Schleife und Fenster unter Windows (oder Wine)."""
import sys
import threading
import time
import unittest


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class SchleifeTest(unittest.TestCase):
    def test_auftraege_und_uhren(self) -> None:
        from clipping.windows.schleife import Schleife

        s = Schleife()
        spur: list[object] = []
        threading.Thread(target=lambda: s.im_hauptthread(lambda a: spur.append((a, threading.get_ident() == s.thread)), "x")).start()
        s.im_hauptthread(lambda: 1 / 0)  # ein Fehler hält die Schleife nicht an
        wieder = s.wiederhole(0.02, lambda: spur.append("takt"))
        weg = s.nach(0.05, lambda: spur.append("nie"))
        s.stopp(weg)
        s.nach(0.3, s.beende)
        beginn = time.monotonic()
        with self.assertLogs("clipping.windows.schleife", "ERROR"):
            s.laufe()
        s.stopp(wieder)
        self.assertLess(time.monotonic() - beginn, 3)
        self.assertIn(("x", True), spur)
        self.assertGreater(spur.count("takt"), 3)
        self.assertNotIn("nie", spur)
        s.zerstoere()
        self.assertEqual(s.hwnd, 0)


if __name__ == "__main__":
    unittest.main()

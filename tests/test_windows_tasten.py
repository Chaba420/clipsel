"""Globale Tasten, echt gedrückt über xdotool (nur unter Wine; Windows bräuchte dafür ein anderes Werkzeug)."""
import ctypes
import os
import subprocess
import sys
import time
import unittest

if sys.platform == "win32":
    from ctypes import wintypes as w

    from clipping.windows import tasten
    from clipping.windows.schleife import Fenster

XDOTOOL = "/usr/bin/xdotool"


def halten(taste: str) -> str:
    """xdotool-Befehl: lange genug halten, dass der X-Server die Taste wiederholt."""
    return f"keydown {taste} sleep 1.5 keyup {taste}"


def pumpe(sekunden: float) -> None:
    user32 = ctypes.windll.user32
    nachricht, ende = w.MSG(), time.monotonic() + sekunden
    while time.monotonic() < ende:
        while user32.PeekMessageW(ctypes.byref(nachricht), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(nachricht))
        time.sleep(0.01)


def xdotool(befehl: str, warte: float = 0.6) -> None:
    subprocess.run(["start.exe", "/unix", "/bin/sh", "-c", f"{XDOTOOL} {befehl}"], check=True)
    pumpe(warte)


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class TastenTest(unittest.TestCase):
    def setUp(self) -> None:
        self.druecke: list[tuple[str, float]] = []
        self.tasten = tasten.Tasten(lambda name, zeit: self.druecke.append((name, zeit)))
        self.addCleanup(self.tasten.beende)

    def namen(self) -> list[str]:
        namen = [n for n, _ in self.druecke]
        self.druecke.clear()
        return namen

    def fremd_belegt(self, mods: int, vk: int) -> bool:
        """Ob die Kombination vergeben ist: dann darf sie der Testthread nicht anmelden."""
        user32 = ctypes.windll.user32
        if user32.RegisterHotKey(None, 99, mods, vk):
            user32.UnregisterHotKey(None, 99)
            return False
        return True

    def test_saetze(self) -> None:
        antwort = self.tasten.belege({"a": "Strg+Alt+F7", "b": "Strg+Alt+F7", "c": "F12", "d": "Q"})
        self.assertIsNone(antwort["a"])
        self.assertIn("schon für eine andere Funktion", antwort["b"])
        self.assertIn("F12", antwort["c"])
        self.assertIn("keine gültige Taste", antwort["d"])

    def test_von_anderen_belegt(self) -> None:
        user32 = ctypes.windll.user32
        self.assertTrue(user32.RegisterHotKey(None, 98, 8 | 2, 0x76))  # Windows-Taste+Strg+F7
        try:
            antwort = self.tasten.belege({"a": "Strg+Super+F7"})
        finally:
            user32.UnregisterHotKey(None, 98)
        self.assertEqual(antwort["a"], "Strg+Windows-Taste+F7 ist schon von einem anderen Programm oder von Windows belegt. Bitte eine andere Taste wählen.")
        self.assertIsNone(self.tasten.belege({"a": "Strg+Super+F7"})["a"])

    def test_entfernte_taste_ist_wieder_frei(self) -> None:
        self.assertEqual(self.tasten.belege({"a": "Strg+Alt+F6", "b": "Strg+Alt+F7"}), {"a": None, "b": None})
        self.assertTrue(self.fremd_belegt(3, 0x76))
        self.assertEqual(self.tasten.belege({"a": "Strg+Alt+F6"}), {"a": None})
        self.assertFalse(self.fremd_belegt(3, 0x76))
        self.assertTrue(self.fremd_belegt(3, 0x75))

    def test_wiederholt_pause_und_ende(self) -> None:
        wunsch = {"a": "Strg+Alt+F6", "b": "Rollen"}
        for _ in range(20):
            self.assertEqual(self.tasten.belege(wunsch), {"a": None, "b": None})
        self.assertTrue(self.fremd_belegt(3, 0x75))
        self.tasten.pausiere(True)
        self.tasten.pausiere(True)
        self.assertFalse(self.fremd_belegt(3, 0x75))
        self.assertEqual(self.tasten.belege(wunsch), {"a": None, "b": None})
        self.assertFalse(self.fremd_belegt(3, 0x75))
        self.tasten.pausiere(False)
        self.assertTrue(self.fremd_belegt(3, 0x75))
        self.assertTrue(self.fremd_belegt(0, 0x91))
        self.tasten.beende()
        self.tasten.beende()
        self.assertFalse(self.tasten._thread.is_alive())
        self.assertFalse(self.fremd_belegt(3, 0x75))
        self.assertIn("nicht verfügbar", self.tasten.belege(wunsch)["a"])

    def test_meldet_ohne_wiederholung_an(self) -> None:
        echt, gesehen = tasten._RegisterHotKey, []
        self.addCleanup(setattr, tasten, "_RegisterHotKey", echt)
        tasten._RegisterHotKey = lambda hwnd, nummer, mods, vk: gesehen.append((mods, vk)) or echt(hwnd, nummer, mods, vk)
        self.tasten.belege({"a": "Strg+Alt+F5"})
        self.assertEqual(gesehen, [(0x4003, 0x74)])

    def test_buchstaben_folgen_der_belegung(self) -> None:
        echt = tasten._VkKeyScanExW
        self.addCleanup(setattr, tasten, "_VkKeyScanExW", echt)
        tasten._VkKeyScanExW = lambda zeichen, lage: {"y": 0x5A, "z": 0x59}.get(zeichen, -1)
        self.assertEqual(tasten.virtuelle_taste("y", ("Strg",)), 0x5A)
        self.assertEqual(tasten.virtuelle_taste("z", ("Strg",)), 0x59)
        self.assertEqual(tasten.virtuelle_taste("a", ("Strg",)), 0x41)  # Schrift ohne dieses Zeichen
        self.assertEqual(tasten.virtuelle_taste("7", ("Strg",)), 0x37)


@unittest.skipUnless(sys.platform == "win32" and os.path.exists("Z:" + XDOTOOL), "nur unter Wine mit xdotool")
class GedruecktTest(unittest.TestCase):
    wiederholungen = 0

    @classmethod
    def setUpClass(cls) -> None:
        class Ziel(Fenster):
            KLASSE = "ClipselTastenprobe"

            def nachricht(self, msg: int, wparam: int, lparam: int):
                if msg == 0x0100 and wparam == 0x77:  # WM_KEYDOWN F8
                    cls.wiederholungen += 1
                return None

        # Wine bekommt Tasten nur, wenn eines seiner Fenster den X-Fokus hat (ohne Fensterverwalter: unter der Maus).
        # Ein Fenster für alle Versuche: Wine stürzt hier beim Auf- und Zumachen gelegentlich mit BadWindow ab.
        cls.fenster = Ziel("Tastenprobe", stil=0x90000000, x=0, y=0, breite=300, hoehe=200)

    def setUp(self) -> None:
        # vor jedem Versuch neu nach vorn: andere Wine-Programme derselben Sitzung nehmen sonst den Fokus
        ctypes.windll.user32.SetForegroundWindow(self.fenster.hwnd)
        pumpe(0.3)
        xdotool("mousemove 150 100 click 1", 1.0)
        ctypes.windll.user32.SetFocus(self.fenster.hwnd)
        self.druecke: list[tuple[str, float]] = []
        self.tasten = tasten.Tasten(lambda name, zeit: self.druecke.append((name, zeit)))
        self.addCleanup(self.tasten.beende)

    namen = TastenTest.namen

    def test_druecken(self) -> None:
        # nicht Strg+Alt+F…: daraus macht X den Wechsel der Konsole
        wunsch = {"f": "Strg+Umschalt+F9", "p": "Strg+Pause", "y": "Strg+Alt+Y", "d": "Druck"}
        self.assertEqual(self.tasten.belege(wunsch), dict.fromkeys(wunsch))
        for taste, name in (("ctrl+shift+F9", "f"), ("ctrl+Pause", "p"), ("ctrl+alt+y", "y"), ("Print", "d")):
            vorher = time.monotonic()
            xdotool(f"key {taste}")
            self.assertEqual([n for n, _ in self.druecke], [name], taste)
            self.assertTrue(vorher <= self.druecke[0][1] <= time.monotonic())
            self.druecke.clear()

    def wiederholt_windows_selbst(self) -> bool:
        """Gegenprobe ohne unser Modul: ob das System MOD_NOREPEAT überhaupt beachtet (Wine 9 tut es nicht)."""
        user32, nachricht, anzahl = ctypes.windll.user32, w.MSG(), 0
        self.assertTrue(user32.RegisterHotKey(None, 97, 0x4000, 0x76))  # F7
        try:
            subprocess.run(["start.exe", "/unix", "/bin/sh", "-c", f"{XDOTOOL} {halten('F7')}"], check=True)
            ende = time.monotonic() + 2.5
            while time.monotonic() < ende:
                while user32.PeekMessageW(ctypes.byref(nachricht), None, 0, 0, 1):
                    anzahl += nachricht.message == 0x0312
                    user32.DispatchMessageW(ctypes.byref(nachricht))
                time.sleep(0.01)
        finally:
            user32.UnregisterHotKey(None, 97)
        self.assertGreater(anzahl, 0)
        return anzahl > 1

    def test_gehalten_nur_ein_druck(self) -> None:
        xdotool(halten("F8"), 2.5)
        self.assertGreater(self.wiederholungen, 1, "ohne Wiederholung beweist der Versuch nichts")
        if self.wiederholt_windows_selbst():
            self.skipTest("Dieses System beachtet MOD_NOREPEAT nicht; nur unter Windows prüfbar")
        self.assertIsNone(self.tasten.belege({"f": "F8"})["f"])
        xdotool(halten("F8"), 2.5)
        self.assertEqual(self.namen(), ["f"])

    def test_pause_und_neu_belegen(self) -> None:
        self.tasten.belege({"f": "Strg+Umschalt+F9"})
        self.tasten.pausiere(True)
        xdotool("key ctrl+shift+F9")
        self.assertEqual(self.namen(), [])
        self.tasten.pausiere(False)
        self.tasten.belege({"g": "Strg+Umschalt+F9"})
        xdotool("key ctrl+shift+F9")
        self.assertEqual(self.namen(), ["g"])


if __name__ == "__main__":
    unittest.main()

"""GitHub nennt für Windows die Testmodule einzeln (.github/workflows/tests.yml). Keines darf dabei vergessen werden."""
import re
import unittest
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
_SEITE = "lädt test_seite_bearbeiten, und das braucht fcntl"
# Was dort nicht läuft, mit Grund. Nur hier eintragen.
NICHT_UNTER_WINDOWS = {
    "test_bildschirm": "braucht Xlib",
    "test_deinstallieren": "prüft den Weg über apt, für Windows gibt es test_windows_deinstallieren",
    "test_hauptfenster": "braucht GTK und WebKitGTK",
    "test_linux_paket": "baut das .deb mit dpkg-deb",
    "test_linux_start": "prüft die Einträge und das Terminal unter Linux",
    "test_strom": "alle Klassen sind nur für Linux",
    "test_system": "braucht Xlib und GTK",
    "test_tasten": "braucht Xlib",
    **{f"test_seite_{n}": _SEITE for n in ("aufbau", "bearbeiten", "ebenen", "gestaltung", "klein", "kopf", "ordnung", "schrift", "sprache", "stueck", "verbinden", "verwalten", "zeitleiste", "ziehen")},
}


class Pruefliste(unittest.TestCase):
    def test_windows_vergisst_kein_modul(self) -> None:
        text = (WURZEL / ".github" / "workflows" / "tests.yml").read_text("utf-8").replace("\\\n", " ")
        gelistet: set[str] = set()
        for muster in re.search(r"for datei in (.+?); do", text)[1].split():
            klammer = re.fullmatch(r"(.*)\{(.*)\}(.*)", muster)
            for eins in [klammer[1] + n + klammer[3] for n in klammer[2].split(",")] if klammer else [muster]:
                treffer = {p.stem for p in WURZEL.glob(eins)}
                self.assertTrue(treffer, f"{eins} gibt es nicht")
                gelistet |= treffer
        alle = {p.stem for p in (WURZEL / "tests").glob("test_*.py")}
        self.assertEqual(sorted(alle - gelistet - NICHT_UNTER_WINDOWS.keys()), [], "weder in tests.yml noch in NICHT_UNTER_WINDOWS")
        self.assertEqual(sorted(NICHT_UNTER_WINDOWS.keys() - (alle - gelistet)), [], "Ausnahme überflüssig: gibt es nicht oder steht in tests.yml")


if __name__ == "__main__":
    unittest.main()

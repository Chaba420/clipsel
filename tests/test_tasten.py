"""Tests der Tastenlogik mit einer nachgebauten X-Verbindung, ohne Bildschirm und ohne echte Tasten."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any, Optional

from Xlib import X, XK, error

from clipping import tasten

F9, F10, NUM = 75, 76, 77


class FalscheWurzel:
    def __init__(self) -> None:
        self.gegriffen: set[tuple[int, int]] = set()
        self.fremd: set[tuple[int, int]] = set()  # von „anderen Programmen“ belegt

    def grab_key(self, code: int, maske: int, *_: Any, onerror: Any) -> None:
        if (code, maske) in self.fremd:
            onerror(error.BadAccess.__new__(error.BadAccess), None)
        else:
            self.gegriffen.add((code, maske))

    def ungrab_key(self, code: int, maske: int) -> None:
        self.gegriffen.discard((code, maske))


class FalscheVerbindung:
    def __init__(self) -> None:
        self.wurzel = FalscheWurzel()

    def screen(self) -> Any:
        return SimpleNamespace(root=self.wurzel)

    def sync(self) -> None:
        pass

    def refresh_keyboard_mapping(self, _: Any) -> None:
        pass

    def keysym_to_keycode(self, keysym: int) -> int:
        return {XK.string_to_keysym(n): c for n, c in (("F9", F9), ("F10", F10), ("Num_Lock", NUM))}.get(keysym, 0)

    def get_modifier_mapping(self) -> list[list[int]]:
        return [[], [], [], [], [NUM], [], [], []]  # Num-Taste auf Mod2


GNOME = tasten.sammle_kuerzel([(tasten.deutscher_name("toggle-maximized"), ["<Alt>F10"])])
WUNSCH = {"taste_clip": "Alt+F9", "taste_aufnahme": "Alt+F10"}


def druck(art: int, code: int, zeit: int, zustand: int = X.Mod1Mask) -> Any:
    return SimpleNamespace(type=art, detail=code, time=zeit, state=zustand)


def belegung(kuerzel: Optional[dict] = None) -> tuple[tasten.Belegung, FalscheWurzel]:
    d = FalscheVerbindung()
    return tasten.Belegung(d, lambda: kuerzel or {}), d.wurzel


class Schreibweise(unittest.TestCase):
    def test_gnome_und_eigene_passen(self) -> None:
        self.assertEqual(tasten.gnome_kombination("<Shift><Control><Alt>r"), tasten.kombination("Strg+Alt+Umschalt+R"))
        self.assertEqual(tasten.gnome_kombination("<Primary>Print"), tasten.kombination("Strg+Druck"))

    def test_unlesbares(self) -> None:
        for text in ("", "<Hyper>a", "<Alt>", "disabled>"):
            self.assertIsNone(tasten.gnome_kombination(text), text)

    def test_namen(self) -> None:
        self.assertEqual(tasten.deutscher_name("toggle-maximized"), "„Fenster maximieren“")
        self.assertEqual(tasten.deutscher_name("switch-to-workspace-left"), "den Arbeitsflächenwechsel")
        self.assertEqual(tasten.deutscher_name("etwas-neues"), "„etwas-neues“")


class Tastaturwechsel(unittest.TestCase):
    def melde(self, b: tasten.Belegung) -> None:
        b.ereignis(SimpleNamespace(type=X.MappingNotify, request=X.MappingKeyboard))

    def test_gleiche_belegung_bleibt_unberuehrt(self) -> None:
        b, wurzel = belegung()
        b.belege(WUNSCH)
        geloest: list[int] = []
        wurzel.ungrab_key = lambda code, maske: geloest.append(code)  # type: ignore[method-assign]
        self.melde(b)
        self.assertEqual(geloest, [])  # sonst ginge ein Druck in der Lücke verloren

    def test_neue_belegung_wird_uebernommen(self) -> None:
        b, wurzel = belegung()
        b.belege(WUNSCH)
        b._d.keysym_to_keycode = lambda k: {XK.string_to_keysym("F9"): 90, XK.string_to_keysym("F10"): F10}.get(k, 0)
        self.melde(b)
        self.assertEqual({c for c, _ in wurzel.gegriffen}, {90, F10})


class Konflikte(unittest.TestCase):
    def test_frei(self) -> None:
        b, wurzel = belegung()
        self.assertEqual(b.belege(WUNSCH), {"taste_clip": None, "taste_aufnahme": None})
        masken = {m for c, m in wurzel.gegriffen if c == F9}
        alt = X.Mod1Mask
        self.assertEqual(masken, {alt, alt | X.LockMask, alt | X.Mod2Mask, alt | X.LockMask | X.Mod2Mask})

    def test_gnome_wird_gemeldet(self) -> None:
        b, wurzel = belegung(GNOME)
        self.assertEqual(b.belege(WUNSCH), {"taste_clip": None,
                                            "taste_aufnahme": "GNOME benutzt Alt+F10 schon für „Fenster maximieren“. Bitte eine andere Taste wählen."})
        self.assertEqual({c for c, _ in wurzel.gegriffen}, {F9})  # GNOME behält seine Taste

    def test_fremd_belegt_die_andere_bleibt(self) -> None:
        b, wurzel = belegung()
        wurzel.fremd.add((F9, X.Mod1Mask | X.LockMask))  # schon eine Variante reicht
        ergebnis = b.belege(WUNSCH)
        self.assertEqual(ergebnis["taste_clip"], "Alt+F9 ist schon von einem anderen Programm belegt. Bitte eine andere Taste wählen.")
        self.assertIsNone(ergebnis["taste_aufnahme"])
        self.assertEqual({c for c, _ in wurzel.gegriffen}, {F10})
        self.assertEqual(b.ereignis(druck(X.KeyPress, F10, 1)), "taste_aufnahme")

    def test_zweimal_dieselbe(self) -> None:
        b, _ = belegung()
        ergebnis = b.belege({"taste_clip": "Alt+F9", "taste_aufnahme": "Alt+F9"})
        self.assertIsNone(ergebnis["taste_clip"])
        self.assertIn("andere Funktion", ergebnis["taste_aufnahme"])
        self.assertEqual(b.ereignis(druck(X.KeyPress, F9, 1)), "taste_clip")

    def test_ungueltig_und_nicht_vorhanden(self) -> None:
        b, _ = belegung()
        ergebnis = b.belege({"taste_clip": "A", "taste_aufnahme": "Alt+F12"})
        self.assertIn("keine gültige Taste", ergebnis["taste_clip"])
        self.assertIn("gibt es auf dieser Tastatur nicht", ergebnis["taste_aufnahme"])

    def test_neu_belegen_gibt_alte_frei(self) -> None:
        b, wurzel = belegung()
        b.belege(WUNSCH)
        b.belege({"taste_clip": "Strg+F10"})
        self.assertEqual({c for c, _ in wurzel.gegriffen}, {F10})

    def test_pause(self) -> None:
        b, wurzel = belegung()
        b.belege(WUNSCH)
        b.pausiere(True)
        self.assertEqual(wurzel.gegriffen, set())
        b.belege({"taste_clip": "Strg+F9"})
        self.assertEqual(wurzel.gegriffen, set())
        b.pausiere(False)
        self.assertEqual({m & X.ControlMask for _, m in wurzel.gegriffen}, {X.ControlMask})


class Druecken(unittest.TestCase):
    def test_gehalten_zaehlt_einmal(self) -> None:
        b, _ = belegung()
        b.belege(WUNSCH)
        self.assertEqual(b.ereignis(druck(X.KeyPress, F9, 100)), "taste_clip")
        for zeit in (600, 633, 666):  # Auto-Wiederholung
            self.assertIsNone(b.ereignis(druck(X.KeyRelease, F9, zeit)))
            self.assertIsNone(b.ereignis(druck(X.KeyPress, F9, zeit)))
        self.assertIsNone(b.ereignis(druck(X.KeyPress, F9, 700)))  # Wiederholung ohne Loslassen
        b.ereignis(druck(X.KeyRelease, F9, 800))
        self.assertEqual(b.ereignis(druck(X.KeyPress, F9, 900)), "taste_clip")

    def test_num_und_feststelltaste(self) -> None:
        b, _ = belegung()
        b.belege(WUNSCH)
        zustand = X.Mod1Mask | X.LockMask | X.Mod2Mask
        self.assertEqual(b.ereignis(druck(X.KeyPress, F9, 1, zustand)), "taste_clip")

    def test_mit_und_ohne_umschalt_getrennt(self) -> None:
        b, _ = belegung()
        self.assertEqual(b.belege({"taste_clip": "Alt+F9", "taste_aufnahme": "Alt+Umschalt+F9"}),
                         {"taste_clip": None, "taste_aufnahme": None})
        zeit = 0
        for schloss in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
            for umschalt, name in ((0, "taste_clip"), (X.ShiftMask, "taste_aufnahme")):
                zeit += 10
                zustand = X.Mod1Mask | umschalt | schloss
                self.assertEqual(b.ereignis(druck(X.KeyPress, F9, zeit, zustand)), name, zustand)
                b.ereignis(druck(X.KeyRelease, F9, zeit + 5, zustand))


if __name__ == "__main__":
    unittest.main()

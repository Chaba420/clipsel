"""Das Symbol neben der Uhr unter Windows (oder Wine): Menü mit echten Eingaben, Kurzhinweis, Wiederkehr und Aufräumen."""
import ctypes
import sys
import time
import unittest
from ctypes import wintypes as w
from pathlib import Path
from unittest import mock

if sys.platform == "win32":
    from clipping import sprache
    from clipping.windows import leiste
    from clipping.windows.leiste import KLICK, TASTENKLICK, WM_SYMBOL, Leiste, eintraege, kurzhinweis
    from clipping.windows.schleife import Fenster, Schleife
    from clipping.windows.win32 import dll, funktion

    user32 = dll("user32")
    sende = funktion(user32, "SendMessageW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    post = funktion(user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    finde = funktion(user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
    vordergrund = funktion(user32, "GetForegroundWindow", w.HWND)
    setze_zeiger = funktion(user32, "SetCursorPos", w.BOOL, ctypes.c_int, ctypes.c_int)
    maus = funktion(user32, "mouse_event", None, w.DWORD, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t)
    taste = funktion(user32, "keybd_event", None, ctypes.c_ubyte, ctypes.c_ubyte, w.DWORD, ctypes.c_size_t)

SYMBOL = Path(__file__).resolve().parent.parent / "clipping" / "ui" / "clipsel.ico"
MENUE, RUNTER, EINGABE, ESC = "#32768", 0x28, 0x0D, 0x1B
LAEUFT = {"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None}


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class WorteTest(unittest.TestCase):
    def texte(self, laenge: int = 30, **zustand) -> list:
        return [e and e.text for e in eintraege({**LAEUFT, **zustand}, laenge)]

    def test_menue_folgt_dem_zustand(self) -> None:
        self.assertEqual(self.texte(), ["Clipsel öffnen", "Letzte 30 s speichern", "Bild speichern", "Aufnahme starten", "Puffer pausieren",
                                        "Puffer-Anzeige ausblenden", "Clip-Ordner öffnen", None, "Clipsel beenden"])
        self.assertEqual([(e.text, e.typ, e.daten) for e in eintraege(LAEUFT, 30, anzeige=False) if e and e.typ == "setze"],
                         [("Puffer-Anzeige einblenden", "setze", {"name": "anzeige", "wert": True})])
        self.assertEqual(self.texte(120, puffer="pausiert", aufnahme_seit=1.0)[1:5],
                         ["Letzte 2 min speichern", "Bild speichern", "Aufnahme stoppen", "Puffer fortsetzen"])
        self.assertEqual([e.daten for e in eintraege({**LAEUFT, "puffer": "pausiert"}, 30) if e and e.typ == "pause"], [{"an": False}])
        self.assertEqual([e.typ for e in eintraege({"puffer": "startet"}, 30) if e and not e.aktiv], ["clip", "bild", "pause"])

    def test_kurzhinweis(self) -> None:
        self.assertEqual(kurzhinweis(LAEUFT), "Clipsel: Bereit")
        self.assertEqual(kurzhinweis({**LAEUFT, "puffer": "pausiert"}), "Clipsel: Puffer pausiert")
        self.assertEqual(kurzhinweis({**LAEUFT, "aufnahme_seit": 1.0}), "Clipsel: Aufnahme läuft")
        self.assertEqual(kurzhinweis({**LAEUFT, "speichert": 0}), "Clipsel: Aufnahme wird gespeichert")
        self.assertEqual(kurzhinweis({**LAEUFT, "speichert": 40, "aufnahme_seit": 1.0}), "Clipsel: Aufnahme läuft")
        self.assertEqual(kurzhinweis({**LAEUFT, "aufnahme_seit": 1.0, "stockt": True}), "Clipsel: Gerade kommt kein neues Bild an")
        self.assertEqual(kurzhinweis({"puffer": "wartet", "text": "Warte auf etwas."}), "Clipsel: Warte auf etwas.")
        self.assertEqual(kurzhinweis({"puffer": "startet", "text": ""}), "Clipsel: Startet …")

    def test_englisch(self) -> None:
        self.addCleanup(sprache.stelle, "de")
        sprache.stelle("en")
        self.assertEqual(self.texte(120, aufnahme_seit=1.0), ["Open Clipsel", "Save last 2 min", "Save picture", "Stop recording",
                                                              "Pause buffer", "Hide buffer display", "Open clips folder", None, "Quit Clipsel"])
        self.assertEqual(kurzhinweis(LAEUFT), "Clipsel: Ready")
        self.assertEqual(kurzhinweis({"puffer": "startet", "text": ""}), "Clipsel: Starting…")

    def test_struktur(self) -> None:
        self.assertEqual(ctypes.sizeof(leiste.NOTIFYICONDATAW), 976)


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class SymbolTest(unittest.TestCase):
    """Die Leiste von Windows ist nachgestellt: So ist jeder Aufruf sichtbar, und Fehler lassen sich auslösen."""

    def setUp(self) -> None:
        self.rufe: list[tuple] = []  # (Auftrag, Felder, Kurzhinweis, Hinweis)
        self.geht = True

        def ruf(was: int, zeiger) -> bool:
            d = zeiger._obj
            self.rufe.append((was, d.uFlags, d.szTip, d.szInfo))
            self.bild = d.hIcon
            return self.geht
        ersatz = mock.patch.object(leiste, "_Shell_NotifyIconW", ruf)
        ersatz.start()
        self.addCleanup(ersatz.stop)
        self.spur: list = []
        self.s = Schleife()
        self.addCleanup(self.s.zerstoere)
        self.l = Leiste(self.s, SYMBOL, lambda: 30, lambda: self.spur.append("offen"), lambda typ, daten: self.spur.append((typ, daten)))
        self.addCleanup(self.l.schliesse)
        self.l.setze(LAEUFT)

    def pumpe(self, sekunden: float = 0.2) -> None:
        self.s.nach(sekunden, self.s.beende)
        self.s.laufe()

    def druecke(self, *tasten: int) -> None:
        for t in tasten:
            taste(t, 0, 0, 0)
            taste(t, 0, 2, 0)

    def menue(self, dann, x: int = 300, y: int = 300) -> None:
        """Öffnet das Menü wie ein Rechtsklick und führt `dann` aus, während es offen ist."""
        post(self.l.hwnd, WM_SYMBOL, x | y << 16, 0x007B)
        offen: list[bool] = []
        self.s.nach(0.3, lambda: (offen.append(bool(finde(MENUE, None))), dann()))
        self.pumpe(1)
        self.assertEqual(offen, [True])
        self.assertFalse(self.l._menue, "das Menü ist hängen geblieben")

    def test_anlegen_und_entfernen(self) -> None:
        self.assertEqual(self.rufe, [])
        self.l.zeige()
        self.assertTrue(self.l.da)
        self.assertEqual([r[0] for r in self.rufe], [0, 4])
        self.assertEqual(self.rufe[0][1:3], (0x87, "Clipsel: Bereit"))
        self.assertTrue(self.bild)
        self.l.schliesse()
        self.l.schliesse()
        self.assertEqual([r[0] for r in self.rufe], [0, 4, 2])
        self.assertFalse(self.l.da)

    def test_kurzhinweis_nur_bei_aenderung(self) -> None:
        self.l.zeige()
        self.rufe.clear()
        self.l.setze({**LAEUFT, "gefuellt": 12})
        self.assertEqual(self.rufe, [])
        self.l.setze({**LAEUFT, "puffer": "pausiert"})
        self.assertEqual([(r[0], r[2]) for r in self.rufe], [(1, "Clipsel: Puffer pausiert")])

    def test_andere_sprache(self) -> None:
        self.addCleanup(sprache.stelle, "de")
        self.l.zeige()
        self.rufe.clear()
        sprache.stelle("en")
        self.l.neue_sprache()
        self.assertEqual([(r[0], r[2]) for r in self.rufe], [(1, "Clipsel: Ready")])

    def test_spaeter_noch_einmal(self) -> None:
        self.geht = False
        with mock.patch.object(leiste, "_ERSTE_PAUSE", 0.05):
            self.l._pause = 0.05
            self.l.zeige()
            self.assertFalse(self.l.da)
            self.assertFalse(self.l.hinweis("x"))
            self.pumpe(0.2)
            self.assertGreater(len(self.rufe), 2)
            self.geht = True
            self.pumpe(0.5)
        self.assertTrue(self.l.da)
        self.assertFalse(self.l._uhr)

    def test_neustart_des_explorers(self) -> None:
        self.l.zeige()
        self.rufe.clear()
        sende(self.l.hwnd, leiste._RegisterWindowMessageW("TaskbarCreated"), 0, 0)
        self.assertEqual([r[0] for r in self.rufe], [0, 4])

    def test_verlorenes_symbol_kommt_wieder(self) -> None:
        self.l.zeige()
        self.geht = False
        self.l._pause = 0.05
        self.l.setze({**LAEUFT, "puffer": "pausiert"})
        self.assertFalse(self.l.da)
        self.geht = True
        self.pumpe(0.3)
        self.assertTrue(self.l.da)
        self.assertEqual(self.rufe[-1][2], "Clipsel: Puffer pausiert")

    def test_hinweis(self) -> None:
        self.l.zeige()
        self.assertTrue(self.l.hinweis("Clipsel läuft weiter. " + "x" * 400))
        self.assertEqual(self.rufe[-1][:2], (1, 0x10))
        self.assertEqual(len(self.rufe[-1][3]), 255)

    def test_klick_und_eingabetaste_oeffnen(self) -> None:
        sende(self.l.hwnd, WM_SYMBOL, 0, KLICK)
        sende(self.l.hwnd, WM_SYMBOL, 0, TASTENKLICK | 1 << 16)  # oben steht die Nummer des Symbols
        sende(self.l.hwnd, WM_SYMBOL, 0, 0x0200)  # Mausbewegung
        self.assertEqual(self.spur, ["offen", "offen"])

    def test_menue_waehlen(self) -> None:
        self.menue(lambda: self.druecke(RUNTER, RUNTER, EINGABE))
        self.assertEqual(self.spur, [("clip", {})])
        self.menue(lambda: self.druecke(RUNTER, EINGABE))
        self.assertEqual(self.spur[1:], ["offen"])
        self.menue(lambda: self.druecke(RUNTER, RUNTER, RUNTER, EINGABE))
        self.assertEqual(self.spur[2:], [("bild", {})])

    def test_menue_daneben_geklickt(self) -> None:
        def daneben() -> None:
            self.assertEqual(vordergrund(), self.l.hwnd)
            setze_zeiger(20, 20)
            maus(2, 0, 0, 0, 0)
            maus(4, 0, 0, 0, 0)
        self.menue(daneben)
        self.menue(lambda: self.druecke(ESC))
        self.assertEqual(self.spur, [])

    def test_aufnahme_beginnt_bei_offenem_menue(self) -> None:
        """„Aufnahme starten“ darf eine Aufnahme nicht stoppen, die inzwischen die Taste gestartet hat."""
        self.menue(lambda: (self.l.setze({**LAEUFT, "aufnahme_seit": 1.0}), self.druecke(RUNTER, RUNTER, RUNTER, RUNTER, EINGABE)))
        self.assertEqual(self.spur, [])
        self.menue(lambda: self.druecke(RUNTER, RUNTER, RUNTER, RUNTER, EINGABE))
        self.assertEqual(self.spur, [("aufnahme", {})])

    def test_schluss_bei_offenem_menue(self) -> None:
        self.l.zeige()
        self.menue(self.l.schliesse)
        self.assertEqual(self.l.hwnd, 0)
        self.assertEqual(self.rufe[-1][0], 2)

    def test_beim_beenden_nimmt_es_nichts_mehr_an(self) -> None:
        self.l.zeige()
        self.l.beende()
        self.l.setze({**LAEUFT, "puffer": "pausiert"})
        self.assertEqual(self.rufe[-1][2], "Clipsel wird beendet …")
        sende(self.l.hwnd, WM_SYMBOL, 0, KLICK)
        self.assertEqual(self.spur, [])

    def test_bild_in_passender_groesse(self) -> None:
        self.l.zeige()
        self.assertFalse(self.l._lade_bild())
        with mock.patch.object(leiste, "_GetSystemMetricsForDpi", lambda *_: 32):
            self.l._passe_an()
        self.assertEqual((self.l._kante, self.rufe[-1][:2]), (32, (1, 0x02)))

    def test_bild_folgt_der_vergroesserung(self) -> None:
        """Eine andere Vergrößerung ohne neue Auflösung meldet Windows nicht als WM_DISPLAYCHANGE."""
        self.l.zeige()
        for msg, wert, kante in ((0x02E0, 144 | 144 << 16, 24), (0x001A, 0x002F, 20)):  # WM_DPICHANGED; WM_SETTINGCHANGE, SPI_SETWORKAREA
            with mock.patch.object(leiste, "_GetSystemMetricsForDpi", lambda *_: kante):
                sende(self.l.hwnd, msg, wert, 0)
                self.pumpe(1.3)
            self.assertEqual(self.l._kante, kante)


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class EchteLeiste(unittest.TestCase):
    def test_echtes_symbol(self) -> None:
        s = Schleife()
        for _ in range(50):  # Wine startet sie erst mit dem ersten Fenster
            if finde("Shell_TrayWnd", None):
                break
            time.sleep(0.1)
        else:
            s.zerstoere()
            self.skipTest("hier gibt es keine Leiste")
        l = Leiste(s, SYMBOL, lambda: 30, lambda: None, lambda *_: None)
        try:
            l.zeige()
            self.assertTrue(l.da)
            self.assertTrue(l.hinweis("Prüfung"))
        finally:
            l.schliesse()
            s.zerstoere()
        self.assertFalse(l._rufe(leiste._AENDERN, l._daten(0)))
        self.assertNotIn(l, Fenster._alle.values())


if __name__ == "__main__":
    unittest.main()

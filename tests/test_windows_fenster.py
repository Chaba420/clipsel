"""Clip-Fenster, Marke und Bereichswahl unter Windows (oder Wine), mit echten Maus- und Tasteneingaben."""
import ctypes
import os
import sys
import tempfile
import time
import unittest
from ctypes import wintypes as w
from pathlib import Path
from unittest import mock

if sys.platform == "win32":
    from clipping import sprache
    from clipping.gemeinsam import Ablauf
    from clipping.windows import bereich, malen
    from clipping.windows.anzeige import Anzeige
    from clipping.windows.clipfenster import _KNOEPFE as KNOEPFE, Clipfenster
    from clipping.windows.schleife import Fenster, Schleife
    from clipping.windows.win32 import dll, funktion

    user32, kernel32 = dll("user32"), dll("kernel32")
    funktion(user32, "SetProcessDpiAwarenessContext", w.BOOL, ctypes.c_void_p)(ctypes.c_void_p(-4))
    vordergrund = funktion(user32, "GetForegroundWindow", w.HWND)
    nach_vorn = funktion(user32, "SetForegroundWindow", w.BOOL, w.HWND)
    fokus = funktion(user32, "GetFocus", w.HWND)
    setze_zeiger = funktion(user32, "SetCursorPos", w.BOOL, ctypes.c_int, ctypes.c_int)
    maus = funktion(user32, "mouse_event", None, w.DWORD, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t)
    taste = funktion(user32, "keybd_event", None, ctypes.c_ubyte, ctypes.c_ubyte, w.DWORD, ctypes.c_size_t)
    sende = funktion(user32, "SendMessageW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    sichtbar = funktion(user32, "IsWindowVisible", w.BOOL, w.HWND)
    zusatzstil = funktion(user32, "GetWindowLongW", w.LONG, w.HWND, ctypes.c_int)
    lage = funktion(user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
    gui = funktion(user32, "GetGuiResources", w.DWORD, w.HANDLE, w.DWORD)
    prozess = funktion(kernel32, "GetCurrentProcess", w.HANDLE)

LINKS_AB, LINKS_AUF, RECHTS_AB, RECHTS_AUF = 2, 4, 8, 16
CLIP = {"dauer": 83, "bild": None, "pfad": "x"}
ZUSTAND = {"puffer": "laeuft", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None}


class _Speicher(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("fehler", w.DWORD)] + [(f"w{i}", ctypes.c_size_t) for i in range(8)]


def arbeitssatz() -> int:
    s = _Speicher(cb=ctypes.sizeof(_Speicher))
    funktion(kernel32, "K32GetProcessMemoryInfo", w.BOOL, w.HANDLE, ctypes.c_void_p, w.DWORD)(prozess(), ctypes.byref(s), s.cb)
    return s.w1  # WorkingSetSize


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class TextTest(unittest.TestCase):
    def test_kuerzen_und_umbrechen(self) -> None:
        self.assertEqual(malen.kuerze("abc", 3, len), "abc")
        self.assertEqual(malen.kuerze("abcdefgh", 4, len), "abc…")
        self.assertEqual(malen.umbrich("eins zwei drei", 9, len, 3), ["eins zwei", "drei"])
        self.assertEqual(malen.umbrich("abcdefghij", 4, len, 5), ["abcd", "efgh", "ij"])
        self.assertEqual(malen.umbrich("eins zwei drei vier", 5, len, 2), ["eins", "zwei…"])
        self.assertEqual(malen.umbrich("", 5, len, 2), [])


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class FensterTest(unittest.TestCase):
    def setUp(self) -> None:
        setze_zeiger(100, 100)
        self.s = Schleife()
        self.spiel = Fenster("Spiel", 0x10CF0000, 0, 50, 50, 500, 400)  # gewöhnliches sichtbares Fenster
        nach_vorn(self.spiel.hwnd)
        self.pumpe()

    def tearDown(self) -> None:
        self.spiel.zerstoere()
        self.s.zerstoere()

    def pumpe(self, sekunden: float = 0.15) -> None:
        self.s.nach(sekunden, self.s.beende)
        self.s.laufe()

    def klick(self, x: int, y: int, ab: int = 2, auf: int = 4) -> None:
        setze_zeiger(x, y)
        self.pumpe()
        maus(ab, 0, 0, 0, 0)
        self.pumpe(0.05)
        maus(auf, 0, 0, 0, 0)
        self.pumpe()

    def klicke_knopf(self, f: "Clipfenster", name: str) -> None:
        r = w.RECT()
        lage(f.hwnd, ctypes.byref(r))
        x, y, b, h = f.knoepfe[name]
        self.klick(r.left + x + b // 2, r.top + y + h // 2)

    def test_nimmt_nie_den_fokus(self) -> None:
        vorher = (vordergrund(), fokus())
        self.assertEqual(vorher[0], self.spiel.hwnd)
        aktionen: list[str] = []
        marke = Anzeige(self.s, lambda: aktionen.append("marke"))
        f = Clipfenster(self.s, lambda was, clip: aktionen.append(was))
        marke.setze(ZUSTAND)
        marke.zeige(True)
        f.zeige(CLIP, True)
        self.pumpe()
        for hwnd in (f.hwnd, marke.hwnd):
            self.assertTrue(sichtbar(hwnd))
            self.assertEqual(zusatzstil(hwnd, -20) & 0x08080088, 0x08080088)
        self.assertEqual((vordergrund(), fokus()), vorher)
        self.klicke_knopf(f, "kopieren")
        r = w.RECT()
        lage(marke.hwnd, ctypes.byref(r))
        self.klick((r.left + r.right) // 2, (r.top + r.bottom) // 2)
        self.assertEqual(aktionen, ["kopieren", "marke"])
        self.assertEqual((vordergrund(), fokus()), vorher)
        f.hinweis("Puffer ist pausiert")
        f.schliesse()
        marke.zeige(False)
        self.assertFalse(sichtbar(marke.hwnd))
        self.assertEqual((vordergrund(), fokus()), vorher)
        marke.schliesse()
        f.zerstoere()

    def test_knoepfe(self) -> None:
        for faktor in (1.0, 1.5):
            with self.subTest(faktor=faktor):
                aktionen: list[str] = []
                f = Clipfenster(self.s, lambda was, clip: aktionen.append(was), faktor=faktor)
                f.zeige(CLIP, False)
                r = w.RECT()
                lage(f.hwnd, ctypes.byref(r))
                arbeit = malen.schirm_am_zeiger().arbeit
                self.assertEqual(r.right - r.left, round(372 * faktor))
                self.assertEqual((r.right, r.bottom), (arbeit[0] + arbeit[2] - round(24 * faktor),
                                                       arbeit[1] + arbeit[3] - round(24 * faktor)))
                for name in ("bearbeiten", "umwandeln"):
                    self.klicke_knopf(f, name)
                    self.assertEqual((aktionen[-1], f.sichtbar), (name, False))
                    f.zeige(CLIP, False)
                aktionen.clear()
                self.klicke_knopf(f, "kopieren")
                self.assertEqual((aktionen, f._kopiert_text, f.sichtbar), (["kopieren"], "Kopiert", True))
                self.klicke_knopf(f, "bild")
                self.assertEqual((aktionen, f.sichtbar), (["kopieren", "ansehen"], False))
                f.zeige(CLIP, False)
                self.klicke_knopf(f, "ansehen")
                self.assertEqual(aktionen[-1], "ansehen")
                f.hinweis("Puffer ist pausiert")
                self.assertEqual(list(f.knoepfe), ["zu"])
                self.klicke_knopf(f, "zu")
                self.assertFalse(sichtbar(f.hwnd))
                self.assertEqual(len(aktionen), 3)
                f.zerstoere()

    def test_klein_kopieren(self) -> None:
        for faktor in (1.0, 1.5):
            aktionen: list[str] = []
            f = Clipfenster(self.s, lambda was, clip: aktionen.append(was), faktor=faktor)
            f.zeige(CLIP, False)
            vorher, ort = set(f.knoepfe), f.knoepfe["umwandeln"]
            gross = {**CLIP, "klein": True}
            f.zeige(gross, False)
            self.assertEqual(set(f.knoepfe), vorher - {"umwandeln"} | {"klein_kopieren"})  # nicht voller als sonst
            self.assertEqual(f.knoepfe["klein_kopieren"], ort)
            spiel = (vordergrund(), fokus())
            self.klicke_knopf(f, "klein_kopieren")
            self.assertEqual((aktionen, f.gezeigt()), (["klein_kopieren"], "x"))
            x, y, b, h = ort
            stelle = (x + round(20 * faktor), y + h - round(6.5 * faktor))
            f.klein({"pfad": "x", "zustand": "laeuft", "anteil": 0.42})
            self.assertEqual(f._leinwand.punkt(*stelle), 0xFFFFC04D)
            self.klicke_knopf(f, "klein_kopieren")
            self.assertEqual(aktionen, ["klein_kopieren"])  # läuft schon
            f._ablauf.rest = 0.1
            f.klein(None)
            self.assertNotEqual(f._leinwand.punkt(*stelle), 0xFFFFC04D)
            f.notiz("Kleine Fassung in die Zwischenablage kopiert")
            self.assertGreater(f._ablauf.rest, 7)
            self.assertIn("Kleine Fassung", " ".join(z[2] for z in f._zeilen))
            r, arbeit = w.RECT(), malen.schirm_am_zeiger().arbeit
            lage(f.hwnd, ctypes.byref(r))
            self.assertEqual(r.bottom, arbeit[1] + arbeit[3] - round(24 * faktor))
            self.klicke_knopf(f, "kopieren")
            self.assertNotIn("Kleine Fassung", " ".join(z[2] for z in f._zeilen))
            self.assertEqual((vordergrund(), fokus()), spiel)
            f.schliesse()
            self.assertIsNone(f.gezeigt())
            f.notiz("nichts")
            f.klein({"pfad": "x", "zustand": "wartet", "anteil": 0.0})
            self.assertFalse(sichtbar(f.hwnd))
            f.zerstoere()

    def test_andere_sprache(self) -> None:
        """Alles passt auch auf Englisch in seinen Platz, und ein offenes Fenster wechselt mit."""
        self.addCleanup(sprache.stelle, "de")
        for faktor in (1.0, 1.25, 1.5, 2.0):
            f = Clipfenster(self.s, lambda *a: None, faktor=faktor)
            sprache.stelle("de")
            f.zeige(CLIP, True)
            for wahl, titel in (("de", "Clip gespeichert"), ("en", "Clip saved")):
                sprache.stelle(wahl)
                f.neue_sprache()
                self.assertEqual(f._zeilen[0][2], titel)
                halbfett = malen.Schrift(15 * faktor, "halbfett")
                for name, satz in (*KNOEPFE.items(), ("kopieren", "Kopieren"), ("kopieren", "Kopiert"),
                                   ("umwandeln", "Klein kopieren"), ("umwandeln", "Wartet …")):
                    self.assertLess(malen.textbreite(sprache.t(satz), halbfett) + 16 * faktor, f.knoepfe[name][2], (wahl, name))
                zu = f.knoepfe["zu"][0]
                for x, _, text, schrift, _ in f._zeilen:
                    self.assertLessEqual(x + malen.textbreite(text, schrift), zu, (wahl, text))
            f.zerstoere()

    def test_zeit_beginnt_mit_maus_darueber_von_vorn(self) -> None:
        f = Clipfenster(self.s, lambda *a: None)
        f.zeige(CLIP, False)
        r = w.RECT()
        lage(f.hwnd, ctypes.byref(r))
        setze_zeiger(r.left + 40, r.top + 40)
        f._ablauf = Ablauf(0.5)
        self.pumpe(1.2)
        self.assertTrue(f.sichtbar)
        setze_zeiger(100, 100)
        self.pumpe(1.2)
        self.assertFalse(f.sichtbar)
        f.zerstoere()

    def test_vorschaubild_wird_freigegeben(self) -> None:
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner, "Vorschau ü.bmp")
            kopf = b"BM" + (54 + 16).to_bytes(4, "little") + bytes(4) + (54).to_bytes(4, "little")
            info = b"".join(n.to_bytes(4, "little") for n in (40, 2, 2)) + b"\x01\0\x20\0" + bytes(24)
            pfad.write_bytes(kopf + info + b"\x00\x00\xff\xff" * 4)  # vier rote Punkte
            f = Clipfenster(self.s, lambda *a: None, faktor=1.0)
            f.zeige({"dauer": 1, "bild": pfad.as_uri()}, False)
            self.assertEqual(f._bild.punkt(171, 96), 0xFFFF0000)
            os.remove(pfad)  # ginge nicht, solange GDI+ die Datei hielte
            f.zerstoere()
            f.schliesse()

    def test_marke(self) -> None:
        haupt = next(s for s in malen.schirme() if s.haupt)
        einer = mock.patch("clipping.windows.anzeige.schirme", return_value=[haupt])  # auf einen zweiten wiche die Marke aus
        einer.start()
        self.addCleanup(einer.stop)
        marke = Anzeige(self.s, lambda: None, faktor=1.5)
        ganz = list(haupt.ganz)
        marke.zeige(True)
        marke.unsichtbar = False
        marke.setze({**ZUSTAND, "flaeche": ganz})
        r = w.RECT()
        lage(marke.hwnd, ctypes.byref(r))
        self.assertEqual((marke.nur_punkt, r.right - r.left, r.bottom - r.top), (True, 24, 24))
        marke.unsichtbar = True
        marke.setze({**ZUSTAND, "flaeche": ganz, "aufnahme_seit": time.time()})
        lage(marke.hwnd, ctypes.byref(r))
        self.assertFalse(marke.nur_punkt)
        self.assertGreater(r.right - r.left, 80)
        self.assertEqual(r.bottom - r.top, 42)
        self.assertEqual((r.right, r.top), (ganz[0] + ganz[2] - 12, ganz[1] + 12))
        self.assertTrue(marke._uhr)
        gemalt = marke._gemalt
        self.pumpe(1.8)  # Windows darf den Takt bei 1,0 s knapp zu früh auslösen, dann zählt erst der bei 1,5 s
        self.assertNotEqual(marke._gemalt, gemalt)  # die Zeit läuft weiter
        marke.monitore_geaendert()
        marke.schliesse()
        self.assertEqual((marke.hwnd, marke._uhr), (0, 0))

    def rechteck(self, hwnd: int) -> tuple[int, int, int, int]:
        r = w.RECT()
        lage(hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def test_clipfenster_folgt_dem_bildschirm(self) -> None:
        """Beendet sich ein Spiel mit eigener Auflösung oder wird ein Bildschirm abgesteckt, stünde es sonst mitten im Bild oder im Nichts."""
        zweiter = malen.Schirm((-1920, -200, 1920, 1080), (-1920, -160, 1920, 1040), False, 1.5)  # links oben, Taskleiste oben
        danach = malen.Schirm((0, 0, 1280, 720), (48, 0, 1232, 720), True, 1.25)  # Taskleiste links
        f = Clipfenster(self.s, lambda *a: None)
        f.monitore_geaendert()
        self.assertFalse(sichtbar(f.hwnd))
        with mock.patch("clipping.windows.clipfenster.schirm_am_zeiger", return_value=zweiter):
            f.zeige(CLIP, False)
        self.assertEqual(self.rechteck(f.hwnd)[2:], (-36, 844))
        rest = f._ablauf
        with mock.patch.object(malen, "_schirm", return_value=danach):
            f.monitore_geaendert()
        links, oben, rechts, unten = self.rechteck(f.hwnd)
        self.assertEqual((rechts, unten, rechts - links), (1250, 690, round(372 * 1.25)))
        self.assertGreaterEqual(oben, 0)
        self.assertEqual((f._bild.breite, f._ablauf), (round(342 * 1.25), rest))
        f.schliesse()
        f.zerstoere()

    def test_marke_folgt_vergroesserung_und_taskleiste(self) -> None:
        """Ist der Puffer voll, meldet der Motor lange nichts Neues. Umstellungen ohne neue Auflösung kommen nur als diese Nachrichten."""
        stand = [malen.Schirm((0, 0, 1920, 1080), (0, 0, 1920, 1040), True, 1.0)]
        marke = Anzeige(self.s, lambda: None)
        self.s.bei_monitorwechsel = marke.monitore_geaendert
        with mock.patch("clipping.windows.anzeige.schirme", lambda: stand):
            marke.setze(ZUSTAND)
            marke.zeige(True)
            self.assertEqual(self.rechteck(marke.hwnd)[1:3], (8, 1912))
            stand[0] = malen.Schirm((0, 0, 1920, 1080), (0, 0, 1920, 1020), True, 1.5)
            sende(marke.hwnd, 0x02E0, 144 | 144 << 16, 0)  # WM_DPICHANGED
            self.pumpe()
            _, oben, rechts, unten = self.rechteck(marke.hwnd)
            self.assertEqual((oben, rechts, unten - oben), (12, 1908, 42))
            stand[0] = malen.Schirm((0, 0, 1920, 1080), (0, 60, 1920, 1020), True, 1.5)
            sende(self.s.hwnd, 0x001A, 0x002F, 0)  # WM_SETTINGCHANGE, SPI_SETWORKAREA
            self.pumpe()
            self.assertEqual(self.rechteck(marke.hwnd)[1], 72)
        marke.schliesse()

    def waehle(self, **werte: float) -> list:
        ergebnisse: list = []
        bereich.waehle_bereich(self.s, ergebnisse.append, **werte)
        self.pumpe()
        return ergebnisse

    def ziehe(self, von: tuple[int, int], nach: tuple[int, int]) -> None:
        setze_zeiger(*von)
        self.pumpe()
        maus(LINKS_AB, 0, 0, 0, 0)
        self.pumpe()
        for i in range(1, 5):
            setze_zeiger(von[0] + (nach[0] - von[0]) * i // 4, von[1] + (nach[1] - von[1]) * i // 4)
            self.pumpe(0.05)
        maus(LINKS_AUF, 0, 0, 0, 0)
        self.pumpe()

    def test_bereich_ziehen(self) -> None:
        for faktor in (1.0, 1.5):
            with self.subTest(faktor=faktor):
                ergebnisse = self.waehle(faktor=faktor)
                fenster = bereich._laufend
                self.assertEqual(vordergrund(), fenster.hwnd)
                self.assertEqual(fenster.leinwand.punkt(5, 500), 0x73000000)
                self.ziehe((300, 300), (350, 340))  # zu klein: bleibt offen
                self.assertEqual((ergebnisse, fenster.vorbei), ([], False))
                self.assertEqual(fenster.leinwand.punkt(325, 320), 0x01000000)
                self.ziehe((800, 600), (400, 300))
                self.assertEqual(ergebnisse, [[400, 300, 400, 300]])
                self.assertIsNone(bereich._laufend)

    def test_bereich_mit_negativem_ursprung(self) -> None:
        masse = {76: -100, 77: -50, 78: 2020, 79: 1130}
        with mock.patch.object(bereich, "_GetSystemMetrics", masse.__getitem__):
            ergebnisse = self.waehle()
            self.ziehe((300, 300), (700, 600))
        self.assertEqual(ergebnisse, [[300, 300, 400, 300]])

    def test_mass_bleibt_auf_seinem_bildschirm(self) -> None:
        """Neben einem höheren Bildschirm ist unter dem niedrigeren nichts zu sehen; daneben beginnt schon der andere."""
        links = malen.Schirm((0, 0, 1920, 1080), (0, 0, 1920, 1080), False, 1.25)
        rechts = malen.Schirm((1920, 0, 2560, 1440), (1920, 0, 2560, 1400), True, 1.5)
        leinwand = malen.Leinwand(4480, 1440)
        for (mx, my, mb, mh), auswahlen in ((links.ganz, ([200, 500, 800, 580], [1860, 100, 60, 60], [0, 1000, 50, 80])),
                                            (rechts.ganz, ([1920, 100, 60, 60], [2000, 700, 900, 740], [4420, 0, 60, 1440]))):
            for a in auswahlen:
                schilder: list = []
                with mock.patch.object(bereich, "_male_schild", lambda _l, _text, ort, _f: schilder.append(ort)):
                    bereich.zeichne(leinwand, a, [links, rechts])
                x, y, b, h = schilder[-1]
                self.assertTrue(mx <= x and x + b <= mx + mb and my <= y and y + h <= my + mh, (a, x, y, b, h))
        leinwand.frei()

    def test_bereich_abbrechen(self) -> None:
        ergebnisse = self.waehle()
        zweite: list = []
        bereich.waehle_bereich(self.s, zweite.append)
        self.assertEqual(zweite, [None])
        taste(0x1B, 0, 0, 0)
        taste(0x1B, 0, 2, 0)
        self.pumpe()
        self.assertEqual(ergebnisse, [None])

        ergebnisse = self.waehle()
        self.klick(500, 500, RECHTS_AB, RECHTS_AUF)
        self.assertEqual(ergebnisse, [None])

        ergebnisse = self.waehle()
        nach_vorn(self.spiel.hwnd)
        self.pumpe()
        self.assertEqual(ergebnisse, [None])

        with mock.patch.object(bereich, "HOECHSTENS", 0.4):
            ergebnisse = self.waehle()
            self.pumpe(0.6)
        self.assertEqual(ergebnisse, [None])
        self.assertIsNone(bereich._laufend)

    def test_teilweises_neumalen_gleicht_dem_ganzen(self) -> None:
        self.waehle(faktor=1.5)
        f = bereich._laufend
        for auswahl in ([10, 10, 100, 50], [200, 40, 900, 700], [600, 500, 30, 20], [1500, 900, 420, 180], None, [0, 0, 400, 300]):
            f._setze(auswahl)
            ganz = malen.Leinwand(f.leinwand.breite, f.leinwand.hoehe)
            bereich.zeichne(ganz, auswahl, f._monitore)
            groesse = ganz.breite * ganz.hoehe * 4
            self.assertEqual(ctypes.string_at(f.leinwand.punkte, groesse), ctypes.string_at(ganz.punkte, groesse), auswahl)
            ganz.frei()
        beginn = time.perf_counter()
        for i in range(100):
            f._setze([100, 100, 900 + i * 5, 500 + i * 3])
        print(f"\nNeumalen beim Ziehen: {(time.perf_counter() - beginn) * 10:.1f} ms je Schritt")
        f._ende(None)

    def test_bildschirm_verschwindet_beim_fragen(self) -> None:
        """Wird einer gerade abgezogen, kennt Windows seinen Griff schon nicht mehr. Die übrigen zählen trotzdem."""
        echt = malen._EnumDisplayMonitors

        def zaehle(dc: object, r: object, ruf: object, daten: int) -> int:
            ruf(0x7FFF, None, None, 0)
            return echt(dc, r, ruf, daten)
        soll = malen.schirme()
        self.assertTrue(soll)
        with mock.patch.object(malen, "_EnumDisplayMonitors", zaehle):
            self.assertEqual(malen.schirme(), soll)

    def test_nichts_laeuft_voll(self) -> None:
        f = Clipfenster(self.s, lambda *a: None)
        marke = Anzeige(self.s, lambda: None)
        marke.zeige(True)

        def runde(i: int) -> None:
            f.zeige(CLIP, True)
            f.schliesse()
            f.hinweis("Kurz")
            f.schliesse()
            marke.setze({**ZUSTAND, "gefuellt": i})
            auswahl._setze([10, 10, 200 + i, 200])

        def vollbild() -> None:
            ergebnisse: list = []
            bereich.waehle_bereich(self.s, ergebnisse.append)
            bereich._laufend._ende(None)
            self.assertEqual(ergebnisse, [None])

        vollbild()
        ergebnisse: list = []
        bereich.waehle_bereich(self.s, ergebnisse.append)
        auswahl = bereich._laufend
        auswahl.nachricht = lambda *a: None  # fremde Fenster dürfen die lange Schleife nicht durch Fokusklau beenden
        for i in range(10):  # Schriften und Zwischenspeicher anlegen
            runde(i)
        self.pumpe()
        vorher = (gui(prozess(), 0), gui(prozess(), 1), malen.Leinwand.lebend, arbeitssatz())
        for i in range(200):
            runde(i)
            self.s.nach(0.001, self.s.beende)  # Nachrichten abholen, damit sich nichts staut
            self.s.laufe()
        nachher = (gui(prozess(), 0), gui(prozess(), 1), malen.Leinwand.lebend, arbeitssatz())
        print(f"\nGDI {vorher[0]}->{nachher[0]}, USER {vorher[1]}->{nachher[1]}, Leinwände {vorher[2]}->{nachher[2]}, "
              f"Arbeitsspeicher {vorher[3] >> 20}->{nachher[3] >> 20} MB")
        self.assertLessEqual(nachher[0] - vorher[0], 2)
        self.assertLessEqual(nachher[1] - vorher[1], 2)
        self.assertEqual(nachher[2], vorher[2])
        self.assertLess(nachher[3] - vorher[3], 40 << 20)
        auswahl._ende(None)
        for _ in range(3):  # das Schließen dauert unter Wine ohne Fenstermanager 2 s
            vollbild()
        self.assertEqual(malen.Leinwand.lebend, vorher[2] - 1)
        self.assertLessEqual(gui(prozess(), 0) - vorher[0], 2)
        marke.schliesse()
        f.zerstoere()


if __name__ == "__main__":
    unittest.main()

"""Der Selbsttest unter Windows (oder Wine): Ein hängender und ein abgestürzter Abschnitt halten die anderen nicht auf."""
import ctypes
import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class SelbsttestTest(unittest.TestCase):
    def laufe(self, *argumente: str) -> str:
        import windows_selbsttest as s

        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, CLIPSEL_BERICHT=str(Path(t) / "bericht.txt")), \
                mock.patch.object(tempfile, "tempdir", t):
            ausgabe = io.TextIOWrapper(io.BytesIO(), "utf-8")
            with contextlib.redirect_stdout(ausgabe):
                self.assertEqual(s.main(["--ohne-anzeige", *argumente]), 0)
            self.assertEqual([p.name for p in Path(t).iterdir()], ["bericht.txt"])  # alles Eigene ist weg, auch nach einem Hänger
            return (Path(t) / "bericht.txt").read_text("utf-8-sig")

    def test_haenger_und_absturz(self) -> None:
        beginn = time.monotonic()
        text = self.laufe("--nur", "_haengt,_stuerzt_ab,rechner")
        self.assertLess(time.monotonic() - beginn, 30)
        self.assertRegex(text, r"fehlgeschlagen +_haengt: hing und wurde nach 6 s abgebrochen, zuletzt: absichtlich hängen")
        self.assertRegex(text, r"gut +davor: bleibt stehen")
        self.assertRegex(text, r"fehlgeschlagen +_stuerzt_ab: abgestürzt mit Code 0x")
        self.assertRegex(text, r"gut +Bildschirme: Hauptbildschirm \d+x\d+")
        self.assertNotIn("UNVOLLSTÄNDIG", text)

    def test_lecks(self) -> None:
        """Wie im Selbsttest, dazu Auf und Zu, Zwischenablage und ein absichtliches Leck. Wine zählt nichts, erst ein echtes Windows."""
        import windows_proben as p
        from clipping.windows.schleife import Schleife
        from clipping.windows.zwischenablage import Zwischenablage

        self.assertRegex(self.laufe("--nur", "lecks"), r"(gut|entfällt) +Lecks bei Fenstern: ")
        schleife = Schleife()
        self.addCleanup(schleife.zerstoere)
        klein, ablage, offen = p.Clipfenster(schleife, lambda *_: None), Zwischenablage(schleife.hwnd), []
        self.addCleanup(klein.zerstoere)

        def clip(_: int) -> None:
            klein.zeige({"pfad": "", "name": "x", "dauer": 3, "bild": None, "bytes": 0}, True)
            klein.schliesse()

        def marke(_: int) -> None:
            m = p.Anzeige(schleife, lambda: None)
            m.zeige(True)
            m.schliesse()
        p.ENDE = time.monotonic() + 60
        mehr = p.miss_lecks({"clip": clip, "marke": marke, "leck": lambda _: offen.append(p.malen.Leinwand(8, 8)),
                             "ablage": lambda _: self.assertTrue(ablage.lege([Path(__file__)], b"\x28\0\0\0" + bytes(60)))}, 50)
        for leinwand in offen:
            leinwand.frei()
        if not p.griffe()["USER"]:
            self.skipTest("Wine nennt keine Zahlen")
        self.assertGreaterEqual(mehr.pop("leck")["GDI"], 50)
        for name, werte in mehr.items():
            self.assertLess(max(werte.values()), 15, (name, werte))

    def test_gesamtzeit(self) -> None:
        import windows_selbsttest as s

        with mock.patch.object(s, "GESAMT", 0.0):
            text = self.laufe("--nur", "rechner,umwandeln")
        self.assertEqual(text.count("die Zeit für den ganzen Test war aufgebraucht"), 4)  # je einmal oben und unten

    def test_schirme(self) -> None:
        text = self.laufe("--nur", "schirme")
        self.assertRegex(text, r"gut +Aufnahme vom Hauptbildschirm: (\d+x\d+), geliefert als \1, .*; Maße und Ausschnitt stimmen")
        self.assertRegex(text, r"gut +Aufräumen: alle Testdateien und eigenen Prozesse sind weg")
        self.assertIn("Zwischenablage: ", text)

    def test_zweiter_bildschirm(self) -> None:
        """Ein Bildschirm, der nicht bei 0,0 beginnt. Kommt das Bild von der falschen Stelle, fällt das auf."""
        import dataclasses

        import windows_proben as p
        from clipping.flaeche import Monitor
        from clipping.windows.bildschirm import Windowsflaeche

        q = Windowsflaeche(640, 100, 1280, 900)
        mass = ctypes.windll.user32.GetSystemMetrics
        if mass(0) < q.x + q.breite or mass(1) < q.y + q.hoehe:
            self.skipTest("der Bildschirm ist zu klein dafür")
        echt, um = p.strom.bild_teile, 0

        def teile(weg, f, *mehr):
            return echt(weg, dataclasses.replace(f, x=f.x - um), *mehr)
        punkte: list[tuple[str, str, str]] = []
        with tempfile.TemporaryDirectory() as t, mock.patch.object(p.Bildschirm, "quelle", lambda *_: q), mock.patch.object(p.malen, "schirme", lambda: []), \
                mock.patch.object(p, "ORDNER", Path(t)), mock.patch.object(p, "ENDE", time.monotonic() + 60), mock.patch.object(p.strom, "bild_teile", teile), \
                mock.patch.object(p, "zeile"), mock.patch.object(p, "schritt"), mock.patch.object(p, "punkt", lambda *punkt: punkte.append(punkt)):
            s, m = p.strom.Strom(), Monitor("DISPLAY2", False, q)
            s.kodierer = "libx264"
            p._schirm(s, m, "X")
            um = 60
            p._schirm(s, m, "X")
        self.assertEqual(punkte[0], (p.GUT, "X", "1280x900, geliefert als 1280x900, 1024x720; Maße und Ausschnitt stimmen"))
        self.assertEqual(punkte[1], (p.FEHLER, "X", "bei 1280x900 stimmt der Ausschnitt nicht; bei 1024x720 stimmt der Ausschnitt nicht"))

    def test_ganzes_programm(self) -> None:
        """Mit einer Attrappe statt WebView2: Start, drei Stufen der Last, ein Tastendruck und ein ordentliches Ende."""
        import windows_proben as p

        attrappe = """
class Attrappe:
    hwnd = None
    def __init__(self, schleife, bei_nachricht, symbol): schleife.im_hauptthread(bei_nachricht, "bereit", {})
    def sende(self, n): pass
    def lage(self): return None, False
    zeige = schliesse = lambda self: None
programm.Hauptfenster = Attrappe
"""
        gesendet: list[dict] = []
        teile = p.BEGLEITER.split("; import windows_proben; ")
        befehl = f"{teile[0].replace('; ', chr(10))}\n{attrappe}import windows_proben\nwindows_proben.MESSZEIT = 0.5\n{teile[1]}"
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, CLIPSEL_ORDNER=str(Path(t) / "daten"), CLIPSEL_SPRACHE="de"), \
                mock.patch.object(p, "BEGLEITER", befehl.replace("{}", "{{}}")), mock.patch.object(p, "ORDNER", Path(t)), \
                mock.patch.object(p, "ENDE", time.monotonic() + 50), \
                mock.patch.object(p, "_sende", lambda art, text, **mehr: gesendet.append({"art": art, "text": text, **mehr})):
            p.programm_()
            clips = list((Path(t) / "programm" / "clips").glob("*.mp4"))
        punkte = {n["name"]: (n["stand"], n["text"]) for n in gesendet if n["art"] == "punkt"}
        self.assertRegex(punkte["Programmstart"][1], r"^(\w+ nach \d+,\d\d s(, |$)){4}$", gesendet)
        self.assertRegex(punkte["Rechenlast in Prozent eines Kerns"][1], r"mit Puffer ohne Ton: Clipsel \d+,\d, WebView2 0,0, FFmpeg .*; "
                         r"mit Computerton und Mikrofon: .*; im Leerlauf, Puffer pausiert: Clipsel \d+,\d, WebView2 0,0, FFmpeg 0,0$")
        self.assertRegex(punkte["Von der Taste bis zum Clip"][1], r"Clipsel merkt sie nach \d+ ms, fertige Datei nach .* s, Clip-Fenster nach .* s")
        self.assertEqual(len(clips), 1)
        self.assertNotIn("Programm beenden", punkte)


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class Urteile(unittest.TestCase):
    """Eingespeiste Messwerte: Was auf dem echten PC vorkommen kann, hier aber nicht."""

    def setUp(self) -> None:
        import windows_proben
        self.p = windows_proben

    def test_prozesse(self) -> None:
        p = self.p
        liste = [(1, 0, "explorer.exe"), (5, 1, "python.exe"), (6, 5, "msedgewebview2.exe"), (7, 6, "msedgewebview2.exe"), (8, 5, "ffmpeg.exe"),
                 (9, 5, "conhost.exe"), (10, 1, "msedgewebview2.exe"), (11, 1, "geheim.exe")]
        familie = p.eigene_prozesse(liste, 5)
        self.assertEqual(familie, {5: "Clipsel", 6: "WebView2", 7: "WebView2", 8: "FFmpeg"})  # nicht das WebView2 eines anderen Programms
        werte = p.last({5: (1.0, 0), 6: (2.0, 0), 8: (9.0, 0)}, {5: (1.04, 0), 6: (2.0, 0), 7: (5.0, 0)}, familie, 4.0)
        self.assertAlmostEqual(werte.pop("Clipsel"), 1.0)
        self.assertEqual(werte, {"WebView2": 0.0, "FFmpeg": 0.0})
        self.assertEqual(p.laufende_overlays(d for _, _, d in liste), {})
        self.assertEqual(p.laufende_overlays(["geheim.exe", "steam.exe", "nvidia overlay.exe"]), {"NVIDIA": ["nvidia overlay.exe"], "Steam": ["steam.exe"]})
        eigen = {n: d for n, _, d in p.prozesse()}
        self.assertIn(os.getpid(), eigen)
        self.assertGreater(p.verbrauch({os.getpid(): "Clipsel"})[os.getpid()][1], 1_000_000)

    def test_tasten(self) -> None:
        p = self.p
        codes = {"DVRHKeyCount": b"\2\0\0\0", "DVRHKey0": b"\x12\0\0\0", "DVRHKey1": b"\x78\0\0\0", "ManualHKey0": 0x11, "ManualHKey1": 0x10,
                 "ManualHKey2": 0x4D, "DefaultPathW": "C:\\Users\\Erika".encode("utf-16"), "XHKey0": "Erika"}
        nvidia = p.nvidia_tasten(codes)
        self.assertEqual(nvidia, {"DVR": "Alt+F9", "Manual": "Strg+Umschalt+M"})
        for satz, overlays, tasten, stand, enthaelt in (
                ("frei", [], None, p.GUT, "frei"), ("frei", ["Steam"], None, p.GUT, "auch neben Steam."),
                ("frei", ["NVIDIA"], nvidia, p.AUFFAELLIG, "NVIDIA benutzt sie auch (DVR), Windows meldet: frei"),
                ("schon belegt.", ["AMD", "Discord"], None, p.AUFFAELLIG, "schon belegt. Es laufen: AMD, Discord"),
                ("", ["Discord"], nvidia, p.ENTFAELLT, "das laufende Clipsel"), ("", ["NVIDIA"], nvidia, p.AUFFAELLIG, "Clipsel läuft schon")):
            ergebnis = p.urteil_taste("Alt+F9", satz, overlays, tasten)
            self.assertEqual(ergebnis[:2], (stand, "Taste Alt+F9"), satz)
            self.assertIn(enthaelt, ergebnis[2])

    def test_eingestellt(self) -> None:
        from clipping.flaeche import Flaeche, Monitor

        p, schirme = self.p, [Monitor("DISPLAY1", True, Flaeche(0, 0, 2560, 1440)), Monitor("DISPLAY2", False, Flaeche(2560, 0, 1920, 1080))]
        roh = {"quelle": "bildschirm:DISPLAY2", "ordner": r"D:\Erika", "mikrofon_geraet": "Headset von Erika", "ton": True, "fps": 60, "laenge": "Erika",
               "ordner_gesehen": ["D:", "1"], "bereich": [1, 2, 300, 300], "erfunden": "Erika"}
        self.assertEqual(p.eingestellt(roh, schirme), "quelle bildschirm (weiterer), fps 60, ton an")
        self.assertIn("(gerade nicht da)", p.eingestellt({"quelle": "bildschirm:DISPLAY9"}, schirme))
        self.assertEqual(p.eingestellt(["Erika"], schirme), "")

    def test_schirm(self) -> None:
        p, voll, klein = self.p, (2560, 1440), (1280, 720)
        gut = [("a", voll, voll, [True, True]), ("b", klein, klein, [True, True])]
        self.assertEqual(p.urteil_schirm("X", voll, gut)[::2], (p.GUT, "2560x1440, geliefert als 2560x1440, 1280x720; Maße und Ausschnitt stimmen"))
        for falsch, text in ((("b", klein, (1280, 800), [False, False]), "1280x800 statt 1280x720"), (("b", klein, (0, 0), [False, False]), "nichts statt 1280x720"),
                             (("b", klein, klein, [True, False]), "bei 1280x720 stimmt der Ausschnitt nicht")):
            self.assertEqual(p.urteil_schirm("X", voll, [gut[0], falsch])[::2], (p.FEHLER, text))
        self.assertEqual(p.urteil_schirm("X", voll, [])[0], p.FEHLER)

    def test_groessen(self) -> None:
        p = self.p
        self.assertEqual(p.beurteile_groesse([(1.0, 500)], 500), (0, 0.0))
        self.assertEqual(p.beurteile_groesse([(1.0, 0), (1.5, 500)], 500), (-500, 0.5))
        self.assertEqual(p.beurteile_groesse([(1.0, 0)], 500), (-500, None))
        self.assertEqual(p.urteil_groessen([(0, 0.0)] * 20, "NTFS")[::2], (p.GUT, "bei allen 20 sofort richtig (NTFS)"))
        self.assertEqual(p.urteil_groessen([(0, 0.0), (-65000, 0.5), (-2000, None)], "NTFS")[::2], (
            p.AUFFAELLIG, "bei 2 von 3 zuerst falsch, bis zu 65 kB daneben (NTFS); richtig nach höchstens 0,50 s; bei 1 bis zum Ende falsch"))
        self.assertEqual(p.urteil_groessen([], "NTFS")[0], p.ENTFAELLT)
        with tempfile.TemporaryDirectory() as t:
            g, ordner = p.Groessen(), Path(t)
            for i in range(3):
                (ordner / f"{i:08d}.ts").write_bytes(bytes(1000 + i))
            g.schau(ordner)
            g.miss_laufendes(ordner)
            self.assertEqual(([b for b, _ in g.werte_aus()], g.laufend), ([0, 0], [(1002, 1002)]))  # das letzte schreibt FFmpeg noch

    def test_vergleich(self) -> None:
        p = self.p
        zeiten = p.bildfolge.Malen([i / 60 + 0.001 for i in range(300)])

        def fall(stillstand: int = 0, weg: str = "ddagrab", malen=zeiten):
            nummern = list(range(100)) + [100] * stillstand + list(range(100 + stillstand, 300))
            return p.Fall(p.bildfolge.werte_aus(nummern, zeiten), malen, weg)
        ohne, ton, spur = (f[0] for f in p.FAELLE[:3])
        for faelle, stand, enthaelt in (
                ({ohne: fall(), ton: fall(), spur: fall()}, p.GUT, "mit Computerton und eigener Mikrofonspur 0,0 % doppelt, 0 Sprünge, längster Stillstand 0"),
                ({ohne: fall(), ton: fall(), spur: fall(12)}, p.AUFFAELLIG, "der Ton hält das Bild an (mit Computerton und eigener Mikrofonspur)"),
                ({ohne: fall(12), ton: fall(12)}, p.AUFFAELLIG, "auch ohne Ton nicht flüssig"),
                ({ohne: fall(), ton: fall(weg="gdigrab")}, p.AUFFAELLIG, "die Wege wechselten"),
                ({ohne: fall(), ton: fall(malen=p.bildfolge.Malen([0.0, 1.0]))}, p.AUFFAELLIG, "nicht zu beurteilen"),
                ({ohne: fall(), p.FAELLE[-1][0]: fall(12)}, p.ENTFAELLT, "ein Lauf fehlt"), ({ton: fall()}, p.ENTFAELLT, "ein Lauf fehlt")):
            ergebnis = p.urteil_vergleich(faelle)
            self.assertEqual(ergebnis[0], stand, ergebnis)
            self.assertIn(enthaelt, ergebnis[2])
        self.assertEqual({(bool(w.get("ton")), bool(w.get("mikrofon")), stumm) for _, w, stumm in p.FAELLE},
                         {(False, False, True), (True, False, False), (True, True, False), (True, False, True), (True, True, True)})

    def test_spurlage(self) -> None:
        p = self.p
        bild, computer = p.aufnahme._TS_BILD, p.aufnahme._TS_TON
        umlauf = p.aufnahme._UMLAUF
        with mock.patch.object(p.aufnahme, "anfaenge", lambda _: {bild: 100, computer: umlauf - 800}), \
                mock.patch.object(p.aufnahme, "enden", lambda _: {bild: 90000, computer: 63000}):
            self.assertEqual(p.spurlage(b"", b""), "1 Tonspur, Beginn gegen Bild -10 ms, Ende gegen Bild -300 ms")
        self.assertEqual(p.spurlage(b"", b""), "keine Tonspur")

    def test_programm(self) -> None:
        p, mb = self.p, 2 ** 20

        def stufe(name: str, clipsel: float) -> dict:
            return {"art": "stufe", "text": name, "last": {"Clipsel": clipsel, "WebView2": 0.1, "FFmpeg": 1.0},
                    "speicher": {"Clipsel": 50 * mb, "WebView2": 150 * mb, "FFmpeg": 300 * mb}, "anzahl": {"Clipsel": 1, "WebView2": 6, "FFmpeg": 1}}
        start = {"art": "start", "text": "", "weg": "ddagrab, h264_nvenc, direkt", "konflikt": "", "flaeche": [0, 0, 2560, 1440],
                 "marken": {"python": 10.1, "module": 10.3, "begleiter": 0.2, "fenster_beginn": 10.6, "fenster": 10.7, "tasten": 10.8, "symbol": 10.75, "puffer": 11.9,
                            "seite": 11.2}}
        taste = {"art": "taste", "text": "", "werte": {"angekommen": 0.004, "clip": 0.4, "fenster": 0.52}}
        alles = [start, *(stufe(n, 1.5) for n in p.STUFEN), taste]
        gesendet: list[str] = []
        with mock.patch.object(p, "zeile", gesendet.append):
            punkte = {name: (stand, text) for stand, name, text in p.urteil_programm(alles, 10.0, False)}
            self.assertEqual(punkte["Programmstart"], (p.GUT, "Symbol nach 0,55 s, Tasten nach 0,60 s, Seite nach 1,00 s, Puffer nach 1,70 s"))
            self.assertEqual(punkte["Anteil von WebView2"][1], "150 MB in 6 Prozessen, dazu Clipsel 50 MB (75 % des zugesagten Speichers ohne FFmpeg); das Anlegen des "
                             "Fensters hält den Start 0,10 s auf, seine Seite ist 0,60 s nach dessen Beginn da")
            self.assertEqual(punkte["Von der Taste bis zum Clip"], (p.GUT, "Clipsel merkt sie nach 4 ms, fertige Datei nach 0,40 s, Clip-Fenster nach 0,52 s"))
            self.assertEqual({stand for stand, _ in punkte.values()}, {p.GUT})
            self.assertIn("Aufgenommen wird mit den Vorgaben 2560x1440 ab 0,0 über ddagrab, h264_nvenc, direkt", gesendet)

            schlecht = {name: stand for stand, name, _ in p.urteil_programm([start, stufe(p.STUFEN[0], 30.0)], 10.0, True)}  # brach danach ab
            self.assertEqual((schlecht["Rechenlast in Prozent eines Kerns"], schlecht["Von der Taste bis zum Clip"]), (p.AUFFAELLIG, p.AUFFAELLIG))
            ohne_puffer = {**start, "marken": {n: z for n, z in start["marken"].items() if n != "puffer"}, "konflikt": "belegt", "flaeche": []}
            punkte = {name: (stand, text) for stand, name, text in p.urteil_programm([ohne_puffer], 10.0, False)}
            self.assertEqual(punkte["Programmstart"][0], p.FEHLER)
            self.assertIn("nie: Puffer", punkte["Programmstart"][1])
            self.assertEqual(punkte["Von der Taste bis zum Clip"][0], p.ENTFAELLT)
            self.assertEqual([x[0] for x in p.urteil_programm([], 10.0, False)], [p.FEHLER])

    def test_qualitaet(self) -> None:
        p = self.p
        stufen = {"klein": (10.0, 40.0, 0.2), "mittel": (20.0, 43.0, 0.2), "hoch": (30.0, 46.0, 0.2)}
        self.assertEqual(p.urteil_qualitaet("NVENC (NVIDIA)", stufen)[::2], (
            p.GUT, "NVENC (NVIDIA), 1920x1080 mit künstlichem Bild: klein 10,0 Mbit/s (40,0 dB), mittel 20,0 Mbit/s (43,0 dB), hoch 30,0 Mbit/s (46,0 dB)"))
        self.assertEqual(p.urteil_qualitaet("X", {**stufen, "hoch": (15.0, 46.0, 0.2)})[0], p.AUFFAELLIG)
        self.assertEqual(p.urteil_qualitaet("X", {"klein": stufen["klein"]})[2], "nur 1 von 3 gemessen")


if __name__ == "__main__":
    unittest.main()

"""Clips mit eigener Tonspur für das Mikrofon, vom Befehl der Aufnahme bis zum fertigen Ergebnis (läuft unter Linux und Windows).

Der Computerton ist ein tiefer Ton am Anfang jeder Sekunde, zugleich mit einem weißen Bild, das Mikrofon ein hoher in ihrer Mitte.
"""
import cmath
import json
import math
import re
import subprocess
import tempfile
import unittest
from array import array
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import aufnahme, sprache, tonspuren, umwandler
from clipping.bibliothek import Bibliothek
from clipping.einstellungen import VORGABEN
from clipping.flaeche import Flaeche
from tests.test_umwandler import Basis, ffmpeg

TIEF, HOCH, LAUT = 400, 2000, 0.4
KNACK = "aevalsrc='between(t,{von},{von}+0.05)*sin(2*PI*1000*t)*0.8':s=48000:d=3"
_ordner: tempfile.TemporaryDirectory
Q: Path  # 4 s mit drei Spuren


def lauf(ordner: Path, dauer: float, laut: tuple[int, int] = (100, 100), computer: float = LAUT, mikrofon: float = LAUT) -> list[Path]:
    """Stücke, wie sie der Puffer mit drei Spuren schreibt."""
    ordner.mkdir()

    def ton(frequenz: int, ab: float, amplitude: float) -> list[str]:
        an = f"between(mod(t,1),{ab},{ab + 0.0999})"
        welle = f"{amplitude}*{an}*sin(2*PI*{frequenz}*t)"
        return ["-f", "lavfi", "-i", f"aevalsrc='{welle}|{welle}':s=48000:d={dauer}"]
    ffmpeg("-f", "lavfi", "-i", f"color=black:s=320x180:r=30:d={dauer},drawbox=c=white:t=fill:enable='lt(mod(t+0.0001,1),0.1)'",
           *ton(TIEF, 0, computer), *ton(HOCH, 0.5, mikrofon), "-map", "0:v", *aufnahme.tonteil(1, laut, True, "alimiter=level=0:limit=1"),
           *aufnahme.kodieren("libx264", 30), *aufnahme.stueckausgabe(ordner, True))
    return aufnahme.stuecke(ordner)


def setUpModule() -> None:
    global _ordner, Q
    _ordner = tempfile.TemporaryDirectory()
    ordner = Path(_ordner.name)
    Q = aufnahme.zusammenfuegen(lauf(ordner / "stuecke", 4), ordner, "Clip")


def tearDownModule() -> None:
    _ordner.cleanup()


def staerke(pfad: Path, frequenz: int, spur: int = 0) -> list[float]:
    """Wie laut dieser eine Ton in jeder Hundertstelsekunde ist."""
    werte = array("h", ffmpeg("-i", pfad, "-map", f"0:a:{spur}", "-af", "aresample=async=1:min_hard_comp=0.01:first_pts=0", "-ac", "1", "-ar", "48000",
                              "-f", "s16le", "-"))
    drehung = [cmath.exp(-2j * cmath.pi * frequenz * i / 48000) for i in range(480)]
    return [abs(sum(w * d for w, d in zip(werte[i:i + 480], drehung))) / 240 / 32768 for i in range(0, len(werte) - 479, 480)]


def laut(pfad: Path, spur: int = 0) -> tuple[float, float]:
    """(Computerton, Mikrofon) an ihren lautesten Stellen"""
    return round(max(staerke(pfad, TIEF, spur)), 2), round(max(staerke(pfad, HOCH, spur)), 2)


def klingt(test: unittest.TestCase, pfad: Path, soll: tuple[float, float], spur: int = 0) -> None:
    """AAC trifft die Lautstärke nur ungefähr, je nach Fassung von FFmpeg etwas anders."""
    for ist, s in zip(laut(pfad, spur), soll):
        test.assertAlmostEqual(ist, s, delta=0.021)


def beginne(pfad: Path, frequenz: int, spur: int = 0) -> list[float]:
    s = staerke(pfad, frequenz, spur)
    schwelle = max(s) / 3
    return [i / 100 for i, w in enumerate(s) if w > schwelle and (i == 0 or max(s[max(0, i - 20):i]) <= schwelle)]


def namen(pfad: Path) -> list[set[str]]:
    aus = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(pfad)], capture_output=True).stderr.decode("utf-8", "replace")
    return [{z.split(":", 1)[1].strip() for z in teil.splitlines() if z.startswith("      ") and z.split(":")[0].strip() in ("title", "handler_name")}
            for teil in aus.split("  Stream #")[1:] if ": Audio:" in teil.splitlines()[0]]


class Aufnahme(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)

    def test_nur_mit_beiden_toenen(self) -> None:
        def zuordnungen(**werte: Any) -> list[str]:
            befehl = aufnahme.puffer_befehl({**VORGABEN, "mikrofon": True, **werte}, Flaeche(0, 0, 320, 180), Path("/x"), False)
            self.assertEqual(befehl[befehl.index("-filter_complex") + 1].count("asetpts=PTS+0.3/TB"), befehl.count("pulse"))
            return [befehl[i + 1] for i, teil in enumerate(befehl) if teil == "-map"]
        self.assertEqual(zuordnungen(), ["0:v", "[ton]", "[computer]", "[mikrofon]"])
        self.assertEqual(zuordnungen(ton=False), ["0:v", "[ton]"])
        self.assertEqual(zuordnungen(mikrofon=False), ["0:v", "[ton]"])

    def test_drei_spuren(self) -> None:
        """Vorn die Mischung, dahinter beide Töne einzeln, alle gleich lang und mit dem Bild gleichauf."""
        for spur, soll in enumerate(((LAUT, LAUT), (LAUT, 0), (0, LAUT))):
            klingt(self, Q, soll, spur)
        self.assertEqual(len({len(staerke(Q, TIEF, i)) for i in range(3)}), 1)
        for spur in (0, 1):
            self.assertEqual([round(z) for z in beginne(Q, TIEF, spur)], [0, 1, 2, 3])
            self.assertLess(max(abs(z - round(z)) for z in beginne(Q, TIEF, spur)), 0.03)
        self.assertEqual(beginne(Q, HOCH, 0), beginne(Q, HOCH, 2))
        for name, bekannt in zip(namen(Q), tonspuren.NAMEN):
            self.assertIn(bekannt, name)
        self.assertTrue(umwandler._untersuche(Q)["einzeln"])

    def test_nur_die_erste_spur_ist_vorgewaehlt(self) -> None:
        """QuickTime spielt sonst alle Spuren zugleich."""
        roh = Q.read_bytes()
        an = [roh[i + 7] & 1 for i in range(len(roh) - 8) if roh[i:i + 4] == b"tkhd"]
        self.assertEqual(an, [1, 1, 0, 0])

    def test_lautstaerke_steckt_in_allen_spuren(self) -> None:
        clip = aufnahme.zusammenfuegen(lauf(self.t / "s", 2, laut=(50, 200)), self.t, "Clip")
        for spur, soll in enumerate(((0.2, 0.8), (0.2, 0), (0, 0.8))):
            klingt(self, clip, soll, spur)

    def test_uhr_des_mikrofons_geht_anders(self) -> None:
        """Jedes Gerät zählt nach seiner eigenen Uhr, die Stempel kommen von der des Computers. Hier geht es 1 Prozent falsch, wie sonst nach
        einem halben Tag: Zwei Töne, die zugleich zu hören waren, bleiben in jeder Spur zugleich."""
        def geraet(frequenz: int, faktor: float) -> list[str]:
            piep = f"sin(2*PI*{frequenz}*t)*{LAUT}*between(mod(t/{faktor},9),1,1.1)"
            return ["-f", "lavfi", "-i", f"aevalsrc='{piep}|{piep}':s=48000:d={20 * faktor}:n=960,asetpts=PTS/{faktor}"]
        for faktor in (0.99, 1.01):
            ziel = self.t / f"{faktor}.mkv"
            ffmpeg(*geraet(TIEF, 1), *geraet(HOCH, faktor), *aufnahme.tonteil(0, (100, 100), True), "-c:a", "pcm_s16le", ziel)
            for frequenz, spur in ((TIEF, 0), (HOCH, 0), (TIEF, 1), (HOCH, 2)):
                with self.subTest(faktor, frequenz=frequenz, spur=spur):
                    zeiten = beginne(ziel, frequenz, spur)
                    self.assertEqual(len(zeiten), 3)
                    for zeit, soll in zip(zeiten, (1, 10, 19)):
                        self.assertAlmostEqual(zeit, soll, delta=0.04)

    def test_eingang_verstummt(self) -> None:
        """Endet ein Eingang, gehen alle drei Spuren weiter und bleiben gleich lang."""
        befehl = aufnahme.tonteil(0, (100, 100), True, "alimiter=level=0:limit=1:latency=1")
        sinus = "sine=f={}:r=48000:d={},aformat=channel_layouts=stereo"
        for laengen in ((3, 1), (1, 3)):
            ziel = self.t / f"{laengen[0]}.mp4"
            ffmpeg("-f", "lavfi", "-i", sinus.format(TIEF, laengen[0]), "-f", "lavfi", "-i", sinus.format(HOCH, laengen[1]), *befehl, "-c:a", "aac", ziel)
            with self.subTest(laengen):
                self.assertEqual([round(len(staerke(ziel, TIEF, i)) / 100, 1) for i in range(3)], [3, 3, 3])

    def test_naht(self) -> None:
        """Ein Clip aus zwei Läufen von FFmpeg: Alle Spuren gehen hinter der Naht gemeinsam weiter."""
        teile = lauf(self.t / "a", 2.5)
        naht = len(teile)
        clip = aufnahme.zusammenfuegen(teile + lauf(self.t / "b", 2.5), self.t, "Clip", (naht,))
        tief, hoch = beginne(clip, TIEF), beginne(clip, HOCH)
        self.assertEqual((len(tief), len(hoch)), (6, 4), (tief, hoch))
        for a, b in ((tief, beginne(clip, TIEF, 1)), (hoch, beginne(clip, HOCH, 2))):
            self.assertLess(max(abs(x - y) for x, y in zip(a, b)), 0.03, (a, b))
        hell = [float(z.split()[0]) for z in subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(clip), "-an", "-vf", "blackdetect=d=0.2:pix_th=0.2", "-f", "null", "-"],
            capture_output=True, text=True).stderr.split("black_end:")[1:]]
        for z in tief[1:]:
            self.assertLess(min(abs(z - h) for h in hell), 0.05, (tief, hell))

    def test_naht_nach_hartem_ende(self) -> None:
        """Ein abgeschossenes FFmpeg hört irgendwo auf, auch mitten in einem Paket. Der Clip darüber hinweg muss trotzdem gelingen."""
        teile, danach = lauf(self.t / "a", 2.5), lauf(self.t / "b", 1.5)
        letztes = teile[-1].read_bytes()
        for ende in range(len(letztes) // 3, len(letztes), 188 * 4 + 47):
            teile[-1].write_bytes(letztes[:ende])
            with self.subTest(ende=ende):
                clip = aufnahme.zusammenfuegen(teile + danach, self.t / "ziel", "Clip", (len(teile),))
                self.assertAlmostEqual(umwandler._untersuche(clip)["dauer"], 3.8, delta=0.3)

    def test_clip_vor_dem_ersten_ton(self) -> None:
        """Gleich nach dem Start oder dem Umschalten der Spuren hat das erste Stück schon Bilder, aber noch keinen Ton."""
        stueck = lauf(self.t / "a", 1)[0]
        daten = stueck.read_bytes()
        erster = next(i for i in range(0, len(daten), 188) if daten[i + 1] & 0x40 and (daten[i + 1] & 0x1F) << 8 | daten[i + 2] == 0x101)
        stueck.write_bytes(daten[:erster])
        info = umwandler._untersuche(aufnahme.zusammenfuegen([stueck], self.t / "ziel", "Clip"))
        self.assertEqual((info["art"], info["ton"], info["einzeln"]), ("video", False, None))

    def test_zahl_der_spuren(self) -> None:
        teile = lauf(self.t / "a", 2)
        self.assertEqual([aufnahme.zaehle_ton(t) for t in teile[:2]], [3, 3])
        ohne = self.t / "ohne"
        ohne.mkdir()
        for spuren in ([], ["-f", "lavfi", "-i", "sine=d=1"]):
            ffmpeg("-f", "lavfi", "-i", "color=s=320x180:r=30:d=1", *spuren, *aufnahme.kodieren("libx264", 30), *aufnahme.stueckausgabe(ohne, bool(spuren)))
            self.assertEqual(aufnahme.zaehle_ton(aufnahme.stuecke(ohne)[0]), 1 if spuren else 0)
        self.assertEqual(namen(aufnahme.zusammenfuegen(aufnahme.stuecke(ohne)[:1], self.t, "x")), [{"SoundHandler"}])
        for kaputt in (b"", b"G" * 1000, teile[0].read_bytes()[:500], b"\x47\x50\x00\x30\xff" + b"\xff" * 400):
            (ohne / "kaputt").write_bytes(kaputt)
            self.assertIn(aufnahme.zaehle_ton(ohne / "kaputt"), (0, 3))


class Erkennen(unittest.TestCase):
    def test_namen(self) -> None:
        de = [{str(n)} for n in tonspuren.NAMEN]
        en = [{"SoundHandler", n} for n in ("Everything together", "Computer sound", "Microphone")]
        for eigene in (de, en):
            self.assertTrue(tonspuren.sind_einzeln(eigene))
            for fremde in (eigene[:2], eigene[::-1], [*eigene, {"x"}], [], [set(), *eigene[1:]]):
                self.assertFalse(tonspuren.sind_einzeln(fremde), fremde)

    def test_jede_einrueckung(self) -> None:
        """FFmpeg 7.1.6 rückt die Angaben zu einer Spur um acht Zeichen ein, andere Fassungen um sechs."""
        echt = subprocess.run

        def frage(tiefe: int) -> Any:
            def lauf(*argumente: Any, **werte: Any) -> Any:
                ergebnis = echt(*argumente, **werte)
                text = re.sub(rb"(?m)^ {6,8}(?=\w)", b" " * tiefe, ergebnis.stderr)
                return subprocess.CompletedProcess(ergebnis.args, ergebnis.returncode, ergebnis.stdout, text)
            return lauf
        for tiefe in (6, 8):
            with self.subTest(tiefe), mock.patch.object(subprocess, "run", frage(tiefe)), tempfile.TemporaryDirectory() as t:
                self.assertEqual(umwandler._untersuche(Q)["einzeln"], (2, 3))
                self.assertEqual([c["einzeln"] for c in Bibliothek(Path(t) / "vorschau").liste(Q.parent)], [True])

    def test_uebersicht_merkt_es_sich(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t)
            with mock.patch.object(sprache, "_aktuell", "en"):
                clip = aufnahme.zusammenfuegen(aufnahme.stuecke(Path(_ordner.name) / "stuecke"), ordner / "clips", "Clip")
            fremd = ordner / "clips" / "fremd.mkv"
            ffmpeg("-i", clip, "-map", "0", "-c", "copy", "-map_metadata", "-1", "-map_metadata:s", "-1", fremd)
            for bib in (Bibliothek(ordner / "vorschau"), Bibliothek(ordner / "vorschau")):
                self.assertEqual({c["name"]: c["einzeln"] for c in bib.liste(ordner / "clips")}, {"Clip": True, "fremd": False})
            # Eine ältere Fassung versteht nur Zahlen und liest den Rest neu; umgekehrt gelten ihre Zahlen weiter
            werte = json.loads((ordner / "vorschau.json").read_text("utf-8"))
            self.assertEqual(sorted(type(w).__name__ for m, w in werte.items() if m != "fps"), ["float", "list"])
            for kaputt in ([4.0], [4.0, "x"], [4.0, 0], ["a", True], [True, True], [-1, True], None):
                (ordner / "vorschau.json").write_text(json.dumps({"a" * 24: kaputt}), "utf-8")
                self.assertEqual(Bibliothek(ordner / "vorschau")._dauer, {}, kaputt)


class Bearbeiten(Basis):
    def wandle(self, format: str, quelle: Path = None, **werte: Any) -> Path:
        """Jedes Ergebnis hat genau eine Tonspur ohne unseren Namen."""
        pfad = super().wandle(format, quelle or Q, **werte)
        if format != "gif":
            self.assertEqual([n - {"SoundHandler"} for n in namen(pfad)], [set()])
        self.assertEqual(self.reste(), [])
        return pfad

    def test_einzeln_lauter_und_leiser(self) -> None:
        for stimmen, erwartet in (((100, 0), (0.4, 0)), ((0, 100), (0, 0.4)), ((50, 150), (0.2, 0.6)), ((0, 150), (0, 0.6))):
            with self.subTest(stimmen):
                pfad = self.wandle("mp4", stimmen=stimmen)
                klingt(self, pfad, erwartet)
                self.assertAlmostEqual(umwandler._untersuche(pfad)["dauer"], 4, delta=0.05)
                for f, ab in ((TIEF, 0), (HOCH, 0.5)):
                    if erwartet[f == HOCH]:
                        self.assertLess(max(abs(z - ab - round(z - ab)) for z in beginne(pfad, f)), 0.05)

    def test_unveraendert_wird_nur_kopiert(self) -> None:
        """Umpacken nimmt die fertige Mischung, ohne neu zu kodieren."""
        for werte in ({}, {"stimmen": (100, 100)}, {"groesse": 10}):
            with self.subTest(werte), mock.patch.object(umwandler, "_videoteil", side_effect=AssertionError):
                klingt(self, self.wandle("mp4", qualitaet="beste", **werte), (0.4, 0.4))
        klingt(self, self.wandle("m4a", qualitaet="beste"), (0.4, 0.4))

    def test_stumm(self) -> None:
        pfad = super().wandle("mp4", Q, stimmen=(0, 0))
        self.assertFalse(umwandler.lies(pfad)["ton"])
        self.assertEqual(laut(self.wandle("wav", stimmen=(0, 0))), (0, 0))

    def test_formate(self) -> None:
        for format in umwandler.VIDEO + umwandler.TON:
            with self.subTest(format):
                pfad = self.wandle(format, stimmen=(0, 100), anfang=0.25, ende=2.75)
                self.assertAlmostEqual(umwandler._untersuche(pfad)["dauer"], 2.5, delta=0.1)
                if format != "gif":
                    tief, hoch = laut(pfad)
                    self.assertLess(tief, 0.02)
                    self.assertAlmostEqual(hoch, 0.4, delta=0.05)
                    self.assertLess(max(abs(z - soll) for z, soll in zip(beginne(pfad, HOCH), (0.25, 1.25, 2.25))), 0.07)

    def test_uebersteuert_nicht(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            clip = aufnahme.zusammenfuegen(lauf(Path(t) / "s", 2, computer=0.9, mikrofon=0.9), Path(t), "Clip")
            for stimmen in ((150, 150), (150, 0), (150, 100)):
                roh = array("f", ffmpeg("-i", self.wandle("flac", clip, stimmen=stimmen), "-f", "f32le", "-"))
                self.assertLess(max(roh), 0.96)
                self.assertGreater(max(roh), 0.85)

    def test_stuecke_tempo_und_blende(self) -> None:
        """Mehrere Stücke, Zeitlupe und Blende gehen denselben Weg wie sonst, nur mit neu gemischtem Ton."""
        pfad = self.wandle("mp4", stimmen=(50, 100), stuecke=((0.25, 1.25), (2.25, 3.75)))
        self.assertEqual(([round(z, 1) for z in beginne(pfad, TIEF)], [round(z, 1) for z in beginne(pfad, HOCH)]), ([0.8, 1.8], [0.3, 1.3, 2.3]))
        self.assertAlmostEqual(max(staerke(pfad, TIEF)), 0.2, delta=0.02)
        pfad = self.wandle("mp4", stimmen=(100, 0), tempo=0.5, anfang=0.5, ende=2.5)
        self.assertEqual([round(z) for z in beginne(pfad, TIEF)], [1, 3])
        self.assertLess(max(staerke(pfad, HOCH)), 0.01)
        self.assertAlmostEqual(umwandler._untersuche(pfad)["dauer"], 4, delta=0.05)
        pfad = self.wandle("mp4", stimmen=(0, 100), blende=True)
        self.assertLess(max(staerke(pfad, TIEF)), 0.01)
        with mock.patch.object(umwandler, "_SPRUNG", 0.5):  # jede Lücke bekommt eine eigene Eingabe
            pfad = self.wandle("mp4", stimmen=(100, 50), stuecke=((0.25, 1.25), (2.25, 3.75)))
        self.assertEqual([round(z, 1) for z in beginne(pfad, TIEF)], [0.8, 1.8])
        self.assertAlmostEqual(max(staerke(pfad, HOCH)), 0.2, delta=0.02)

    def test_hoechstgroesse(self) -> None:
        with mock.patch.object(umwandler, "_grenze", return_value=60_000):
            pfad = self.wandle("mp4", stimmen=(100, 0), groesse=10)
            self.assertLess(pfad.stat().st_size, 60_000)
            self.assertLess(max(staerke(pfad, HOCH)), 0.02)
        info = umwandler._untersuche(Q)
        auftrag = umwandler.Auftrag("1", Q, self.ziel, "x", "mp4", qualitaet="beste")
        kopie = self.wandle("mp4", qualitaet="beste").stat().st_size
        self.assertAlmostEqual(umwandler._quellgroesse(auftrag, info) / kopie, 1, delta=0.15)
        # Passt der Clip ohne die beiden Spuren, die ohnehin wegfallen, bleibt das Bild unangetastet
        with mock.patch.object(umwandler, "_grenze", return_value=int(kopie * 1.15)), mock.patch.object(umwandler, "_videoteil_begrenzt", side_effect=AssertionError):
            self.assertGreater(Q.stat().st_size, kopie * 1.2)
            self.wandle("mp4", qualitaet="beste", groesse=10)

    def test_zusammenfuegen(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            normal = Path(t) / "normal.mp4"
            ffmpeg("-i", Q, "-map", "0:v", "-map", "0:a:1", "-c", "copy", normal)
            pfad = self.wandle("mp4", Q, quellen=(Q, normal, Q))
        self.assertEqual([round(z) for z in beginne(pfad, TIEF)], list(range(12)))
        self.assertEqual([round(z - 0.5) for z in beginne(pfad, HOCH)], [0, 1, 2, 3, 8, 9, 10, 11])

    def test_fremde_datei_mit_drei_spuren(self) -> None:
        """Ohne unsere Namen zählt wie immer die erste Spur, und einzeln lässt sich nichts einstellen."""
        with tempfile.TemporaryDirectory() as t:
            fremd = Path(t) / "fremd.mp4"
            ffmpeg("-i", Q, "-map", "0:v", "-map", "0:a:2", "-map", "0:a:0", "-map", "0:a:1", "-c", "copy", fremd)
            self.assertIsNone(umwandler._untersuche(fremd)["einzeln"])
            klingt(self, super().wandle("mp4", fremd, anfang=0.2), (0, 0.4))
            self.scheitert("mp4", fremd, stimmen=(100, 0))


def knackzeit(datei: Path, spur: int) -> float:
    """Sekunden ab dem Beginn des Bildes, an denen der Knack in dieser Spur liegt."""
    roh = subprocess.run(["ffmpeg", "-v", "error", "-copyts", "-i", str(datei), "-map", f"0:a:{spur}", "-af", "aresample=async=1:first_pts=0",
                          "-ac", "1", "-f", "s16le", "-"], capture_output=True, check=True, timeout=20).stdout
    return next(i for i, wert in enumerate(array("h", roh)) if abs(wert) > 5000) / 48000


class Gleichzeitig(unittest.TestCase):
    """Computerton und Mikrofon beginnen nie im selben Augenblick. Der Mischer zählt nur Abtastwerte: Ohne Ausgleich läge das Mikrofon im Clip
    um diesen Abstand zu früh gegenüber dem Computerton."""

    def test_derselbe_knack_liegt_in_allen_spuren_an_seiner_stelle(self) -> None:
        # Sekunden nach dem Beginn des Bildes, ab denen Computerton und Mikrofon liefern; unter null: schon davor
        for beginn in ((0.0, 0.08), (0.08, 0.0), (0.03, 0.06), (1.2, 0.05), (-0.5, 0.0)):
            with self.subTest(beginn=beginn), tempfile.TemporaryDirectory() as ordner:
                datei = Path(ordner) / "ton.mkv"
                eingaenge = []
                for spaet in beginn:  # der Knack ist für beide derselbe Augenblick: 1,5 s nach Beginn des Bildes
                    eingaenge += ["-itsoffset", str(spaet), "-f", "lavfi", "-i", KNACK.format(von=1.5 - spaet)]
                # „-copyts“ behält die Zeiten der Eingänge wie „-isync“ beim Aufnehmen
                subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-copyts", *eingaenge, *aufnahme.tonteil(0, [100, 100], True),
                                "-c:a", "pcm_s16le", str(datei)], check=True, timeout=20)
                for spur in range(3):  # im Ablaufplan liegt alles um den Tonvorsprung später
                    self.assertAlmostEqual(knackzeit(datei, spur), 1.5 + aufnahme.TONVORSPRUNG, delta=0.005, msg=f"Spur {spur}")

    def test_befehl_unter_windows_bleibt(self) -> None:
        """Dort zählen beide Eingänge schon nach derselben Uhr und beginnen gemeinsam."""
        grenze = "alimiter=level=0:limit=1:latency=1"
        self.assertEqual(aufnahme.tonteil(1, [100, 100], False, grenze, ""),
                         ["-filter_complex", "[1:a]asetpts=PTS+0.3/TB,asplit=1[ton0];[2:a]asetpts=PTS+0.3/TB,asplit=1[ton1];"
                          f"[ton0][ton1]amix=inputs=2:normalize=0:weights=1 1,{grenze}[ton]", "-map", "[ton]"])


# Wie eine Stimme: Obertöne mit wandernder Grundfrequenz in Silben, dazwischen Ruhe. Das Modell hält sie dafür, und sie klingt an keiner Stelle
# wie an einer anderen
_TON = "2*PI*(140*t+6*sin(2*PI*0.7*t))"
STIMME = "0.25*sqrt(max(0,sin(2*PI*1.5*t)))*(" + "+".join(f"sin({k}*{_TON})/{k}" for k in range(1, 16)) + ")"


@unittest.skipUnless(aufnahme.rauschfilter_da(), "FFmpeg ohne arnndn")
class Rauschfilter(unittest.TestCase):
    """Der Filter gibt alles später aus, als er es bekommt, und sagt es niemandem. Ohne Ausgleich käme die Stimme zu spät."""

    def nimm_auf(self, rein: str, beide: bool, rate: int = 48000, geraet: str = "anull", welle: str = STIMME, laut: int = 100) -> list[array]:
        """Je Spur ihr Ton von null an, wie ihn `tonteil` dem Encoder gibt."""
        eingaenge = ["-f", "lavfi", "-i", "aevalsrc='0.1*sin(2*PI*400*t)|0.1*sin(2*PI*400*t)':s=48000:d=4:n=960"] if beide else []
        stimme = Path(_ordner.name) / f"{rate}-{hash(welle)}.wav"
        if not stimme.exists():  # das Ausrechnen dauert länger als alles andere
            ffmpeg("-f", "lavfi", "-i", f"aevalsrc='{welle}|{welle}':s={rate}:d=4", "-c:a", "pcm_f32le", stimme)
        eingaenge += ["-f", "lavfi", "-i", f"amovie={aufnahme.maskiere(stimme)},{geraet}"]
        with tempfile.TemporaryDirectory() as t:
            ziel = Path(t) / "ton.mkv"
            ffmpeg("-copyts", *eingaenge, *aufnahme.tonteil(0, [100, laut] if beide else [laut], beide, rein=rein), "-ar", "48000", "-c:a", "pcm_f32le", ziel)
            return [array("f", ffmpeg("-copyts", "-i", ziel, "-map", f"0:a:{spur}", "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-f", "f32le", "-"))
                    for spur in range(3 if beide else 1)]

    def versatz(self, ohne: array, mit: array, ab: float) -> float:
        """Um so viele Millisekunden liegt dieselbe Stelle mit dem Filter später."""
        von, n = round(ab * 48000), 9600
        x = ohne[von:von + n]

        def gleich(um: int) -> float:
            y = mit[von + um:von + um + n]
            return math.sumprod(x, y) / math.sqrt(math.sumprod(x, x) * math.sumprod(y, y) + 1e-9)
        bester = max(range(-960, 961, 8), key=gleich)
        self.assertGreater(gleich(bester), 0.9)  # sonst verglichen wir zwei verschiedene Stellen
        return bester / 48

    def test_stimme_bleibt_an_ihrem_platz(self) -> None:
        faelle = [(beide, rate, geraet) for beide in (False, True) for rate, geraet in (
            (48000, "anull"), (44100, "anull"), (48000, "volume=0:enable='lt(t,1)'"), (48000, "asetpts=PTS+0.035/TB"))]
        for beide, rate, geraet in faelle:
            with self.subTest(beide=beide, rate=rate, geraet=geraet):
                ohne, mit = (self.nimm_auf(rein, beide, rate, geraet) for rein in ("", aufnahme.rauschfilter()))
                for spur in (0, 2) if beide else (0,):
                    for ab in (1.75, 3.05):  # mitten in einer Silbe; im Ablaufplan liegt alles 0,3 s später
                        self.assertLess(abs(self.versatz(ohne[spur], mit[spur], ab)), 0.5, (spur, ab))
                if beide:
                    lang = min(len(ohne[1]), len(mit[1]))
                    self.assertAlmostEqual(lang, len(ohne[1]), delta=480)
                    self.assertTrue(ohne[1][:lang] == mit[1][:lang], "der Computerton bleibt unberührt")
                    self.assertEqual(len({len(s) for s in mit}), 1)
                    self.assertLess(max(abs(alles - pc - mikrofon) for alles, pc, mikrofon in zip(*mit)), 1e-5)

    def test_haeppchen_sind_immer_voll(self) -> None:
        """Der Filter liest immer 480 Abtastwerte. Bekäme er am Ende weniger, läse er fremden Speicher: FFmpeg stürzte ab oder gab Unsinn aus."""
        rein = aufnahme.rauschfilter().replace("arnndn", "ashowinfo,arnndn")
        for beide in (False, True):
            for rate, n in ((48000, 24001), (48000, 1), (44100, 22050), (96000, 47999)):
                with self.subTest(beide=beide, rate=rate, n=n):
                    ton = ["-f", "lavfi", "-i", f"aevalsrc='0.1*sin(t)|0':s={rate}:n=441,atrim=end_sample={n}"] * (1 + beide)
                    meldung = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-copyts", *ton, *aufnahme.tonteil(0, [100] * (1 + beide), rein=rein),
                                              "-f", "null", "-"], check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=30).stderr.decode("utf-8", "replace")
                    self.assertEqual(set(re.findall(r" fmt:\S+ .*? rate:\d+ nb_samples:\d+", meldung)),
                                     {" fmt:fltp channels:2 chlayout:stereo rate:48000 nb_samples:480"})

    def test_rauschen_geht_stimme_bleibt(self) -> None:
        for laut, staerke_ in ((100, 1.0), (200, 1.0), (200, 0.1), (100, 2.0)):  # unter Windows steckt die Lautstärke schon im Eingang
            with self.subTest(laut=laut, staerke=staerke_):
                welle = f"{staerke_}*({STIMME}+0.05*(random(0)-0.5))"
                ohne, mit = (self.nimm_auf(rein, True, welle=welle, laut=laut)[2] for rein in ("", aufnahme.rauschfilter()))

                def pegel(ton: array, ab: float) -> float:
                    teil = ton[round(ab * 48000):round((ab + 0.1) * 48000)]
                    return 10 * math.log10(math.sumprod(teil, teil) / len(teil) + 1e-12)
                self.assertAlmostEqual(pegel(mit, 3.07), pegel(ohne, 3.07), delta=1.5)  # in der Silbe
                self.assertLess(pegel(mit, 2.84), pegel(ohne, 2.84) - 10)  # in der Ruhe davor


if __name__ == "__main__":
    unittest.main()

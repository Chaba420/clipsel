"""Eigenes Tempo, eigene Lautstärke und Zoom je Stück, mit kleinen künstlichen Dateien (läuft unter Linux und Windows)."""
import subprocess
import tempfile
import time
import unittest
from array import array
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import umwandler
from clipping.umwandler import Auftrag
from clipping.werkbank import Werkbank
from tests import test_umwandler as basis
from tests.test_umwandler import ffmpeg

NICHTS = (1, 100, None)


def setUpModule() -> None:
    basis.setUpModule()


def tearDownModule() -> None:
    basis.tearDownModule()


def ton(pfad: Path) -> array:
    return array("h", ffmpeg("-i", pfad, "-map", "0:a", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))


class Tempo(basis.Stuecke):
    """Liest wie dort aus jedem Bild, aus welcher Sekunde der Quelle es stammt."""
    DREI = ((0.5, 1.5), (1.5, 2.1), (4.0, 5.0))

    def soll(self, stuecke: Any, tempi: Any, zeit: float) -> float:
        for (von, bis), tempo in zip(stuecke, tempi):
            if zeit < (bis - von) / tempo:
                return von + zeit * tempo
            zeit -= (bis - von) / tempo
        return stuecke[-1][1]

    def test_jedes_bild_zur_rechten_zeit(self) -> None:
        for sprung in (umwandler._SPRUNG, 0.5):  # aus einer Eingabe und aus mehreren
            for tempi, ganz in (((1, 0.5, 2), 1), ((1.5, 1, 0.5), 2), ((0.5, 1, 2), 0.5)):
                with self.subTest(sprung=sprung, tempi=tempi, ganz=ganz), mock.patch.object(umwandler, "_SPRUNG", sprung):
                    ist = self.nummern(self.wandle("mp4", self.gezaehlt, stuecke=self.DREI, tempo=ganz, eigen=tuple((t, 100, None) for t in tempi), qualitaet="beste"))
                    zusammen = [t * ganz for t in tempi]
                    dauer = sum((bis - von) / t for (von, bis), t in zip(self.DREI, zusammen))
                    self.assertEqual(len(ist), round(dauer * min(60, 30 * max(zusammen))))
                    for zeit, nummer in ist:
                        self.assertLessEqual(abs(nummer - self.soll(self.DREI, zusammen, zeit + 1e-6) * 30), 1.6 * max(1, max(zusammen) / 2), (zeit, nummer))

    def test_ton_ohne_luecken(self) -> None:
        """An jeder Naht bleibt nur die kurze Blende: `atempo` gibt den Ton zu früh aus und behält am Ende etwas für sich."""
        sinus = self.t / "sinus.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=f=440:r=48000:d=8", sinus)
        stuecke = tuple((1 + i * 0.7, 1.7 + i * 0.7) for i in range(8))
        for ganz in (1, 0.5, 2):
            tempi = (0.5, 1, 2, 0.5, 1.5, 0.5, 2, 1)
            werte = ton(self.wandle("wav", sinus, stuecke=stuecke, tempo=ganz, eigen=tuple((t, 100, None) for t in tempi)))
            self.assertAlmostEqual(len(werte) / 48000, sum(0.7 / t / ganz for t in tempi), delta=0.001)
            pegel = [max(map(abs, werte[i:i + 240])) for i in range(0, len(werte) - 480, 240)]
            leise = [i for i, p in enumerate(pegel) if p < max(pegel) / 2]
            self.assertFalse([i for i in leise if {i + 1, i + 2, i + 3} <= set(leise)], (ganz, leise))  # höchstens 15 ms am Stück

    def test_ton_beginnt_am_anfang_mit_stille(self) -> None:
        """Was `atempo` vor dem Anfang der Datei bräuchte, ist Stille. Fehlte davon etwas, läge der ganze Ton zu früh und endete vor dem Bild."""
        piep = self.t / "piep.wav"
        for hertz in (48000, 96000):
            ffmpeg("-y", "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*2000*t)*between(t,1,1.05)':s={hertz}:d=2", piep)
            for tempo in (0.25, 0.5, 2, 4):
                werte = ton(self.wandle("wav", piep, tempo=0.5 if tempo < 1 else 2, eigen=((tempo / 0.5 if tempo < 1 else tempo / 2, 100, None),)))
                self.assertAlmostEqual(len(werte) / 48000, 2 / tempo, delta=0.001)
                self.assertAlmostEqual(next(i for i, w in enumerate(werte) if abs(w) > 5000) / 48000, 1 / tempo, delta=0.035)

    def test_zwanzig_stuecke_bleiben_gleich(self) -> None:
        """In jedem Stück blitzt und piept es einmal zugleich. Bild und Ton dürfen sich auch beim letzten nicht verschieben."""
        blitz = self.t / "blitz.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=black:s=160x90:r=60:d=12,drawbox=t=fill:color=white:enable='between(mod(t+0.001,0.5),0.2,0.3)'", "-f", "lavfi", "-i",
               "aevalsrc='0.5*sin(2*PI*880*t)*between(mod(t,0.5),0.2,0.3)':s=48000:d=12", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", blitz)
        stuecke = tuple((round(i * 0.5 + 0.0123, 4), round(i * 0.5 + 0.4789, 4)) for i in range(umwandler.MEISTE_STUECKE))
        for ganz in (1, 0.5):
            tempi = [umwandler.TEMPO[i % 4] for i in range(len(stuecke))]
            pfad = self.wandle("mp4", blitz, stuecke=stuecke, tempo=ganz, eigen=tuple((t, 100, None) for t in tempi), qualitaet="beste")
            grau = ffmpeg("-i", pfad, "-map", "0:v", "-vf", "fps=200,scale=2:2", "-f", "rawvideo", "-pix_fmt", "gray", "-")[::4]
            werte, zeit, abstaende = ton(pfad), 0.0, []
            laut = [max(map(abs, werte[i:i + 240]), default=0) > 6000 for i in range(0, len(werte), 240)]
            for (von, bis), t in zip(stuecke, tempi):
                ende = zeit + (bis - von) / t / ganz
                fenster = range(int(zeit * 200), min(int(ende * 200), len(grau), len(laut)))
                mitten = [sum(treffer) / len(treffer) for treffer in ([i for i in fenster if grau[i] > 128], [i for i in fenster if laut[i]])]
                abstaende.append((mitten[1] - mitten[0]) * 5)  # Millisekunden
                zeit = ende
            self.assertLess(max(map(abs, abstaende)), 30 if ganz == 1 else 45, abstaende)
            vorn, hinten = sum(abstaende[:8]) / 8, sum(abstaende[-8:]) / 8
            self.assertAlmostEqual(vorn, hinten, delta=6)
            self.assertAlmostEqual(len(werte) / 48000, zeit, delta=0.03)
            self.assertAlmostEqual(len(grau) / 200, zeit, delta=0.03)


# Nur die eigenen Tests, nicht noch einmal die geerbten
for _name in [n for n in dir(basis.Stuecke) if n.startswith("test_")]:
    setattr(Tempo, _name, None)


class Eigenes(basis.Basis):
    ZWEI = ((0.0, 1.0), (1.0, 2.0))

    def test_lautstaerke(self) -> None:
        werte = ton(self.wandle("wav", stuecke=((0.0, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.0)), eigen=((1, 50, None), (1, 0, None), NICHTS, (1, 150, None))))
        spitzen = [max(map(abs, werte[i * 24000 + 2400:i * 24000 + 21600])) for i in range(4)]
        for spitze, soll in zip(spitzen, (0.5, 0, 1, 1.5)):
            self.assertAlmostEqual(spitze / spitzen[2], soll, delta=0.03)
        laut = self.t / "laut.wav"
        ffmpeg("-f", "lavfi", "-i", "aevalsrc='0.9*sin(2*PI*440*t)':s=48000:d=1", laut)
        for ganz, erwartet in ((100, 0.95), (50, 0.9 * 1.5 / 2)):  # was für den ganzen Clip gilt, kommt vor der Grenze
            self.assertAlmostEqual(basis.spitze(self.wandle("wav", laut, lautstaerke=ganz, eigen=((1, 150, None),))), erwartet, delta=0.02)

    def farben(self, pfad: Path) -> list[str]:
        """Je Bild die Farbe oben links und unten rechts."""
        roh = ffmpeg("-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-vf", "scale=8:8:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
        return ["".join("rgb"[max(range(3), key=lambda k: roh[i + stelle + k])] for stelle in (0, 189)) for i in range(0, len(roh), 192)]

    def viertel(self, rate: int = 30, *wie: str) -> Path:
        """Links oben rot, rechts unten blau, sonst grün; 2 s."""
        quelle = self.t / "viertel.mkv"
        ffmpeg("-f", "lavfi", "-i", f"color=lime:s=160x90:r={rate}:d=2,drawbox=w=80:h=45:t=fill:color=red,drawbox=x=80:y=45:w=80:h=45:t=fill:color=blue",
               *basis.sinus(2), *(wie or ("-pix_fmt", "yuv420p")), "-c:v", "libx264", "-c:a", "flac", quelle)
        return quelle

    def test_zoom_auf_das_bild_genau(self) -> None:
        quelle = self.viertel()
        for mitte in (1.0, 1.0123, 0.99, 1.01667):  # auch wenn der Schnitt zwischen zwei Bilder des Ergebnisses fällt
            for eigen, erwartet in ((((1, 100, (0, 0, 2)), (1, 100, (1, 1, 2)), NICHTS), ("rr", "bb", "rb")), (((0.5, 100, None), (2, 100, (0, 0, 4)), (1, 100, (1, 1, 2.5))), ("rb", "rr", "bb"))):
                stuecke = ((0.2, mitte), (mitte, 1.5), (1.6, 2.0))
                with self.subTest(mitte=mitte, eigen=eigen):
                    pfad = self.wandle("mp4", quelle, stuecke=stuecke, eigen=eigen, qualitaet="beste")
                    self.assertEqual(self.mass(pfad), (160, 90))
                    rate, soll, ende = 60 if eigen[1][0] == 2 else 30, [], 0.0
                    for (von, bis), (tempo, _, _), farbe in zip(stuecke, eigen, erwartet):
                        ende += (bis - von) / tempo
                        soll += [farbe] * (int(ende * rate + 0.5 + 1e-6) - len(soll))
                    ist = self.farben(pfad)
                    self.assertAlmostEqual(len(ist), len(soll), delta=1)
                    self.assertEqual(ist, soll[:len(ist)])

    def test_zoom_und_das_gespeicherte_bild(self) -> None:
        """„Bild speichern“ zeigt denselben Ausschnitt wie der fertige Clip und die Vorschau."""
        bunt = self.t / "bunt.mp4"
        ffmpeg(*basis.bild("640x360", 1), "-c:v", "libx264", "-pix_fmt", "yuv420p", bunt)
        for werte in ({}, {"ausschnitt": "hochkant", "lage": 0.2}):
            for zoom in ((0.3, 0.8, 2.5), (1, 0, 1.1)):
                clip = self.wandle("mp4", bunt, eigen=((1, 100, zoom),), anfang=0.5, ende=0.9, qualitaet="beste", **werte)
                self.nummer += 1
                self.u.halte_fest(Auftrag(str(self.nummer), bunt, self.ziel, "aus (Bild)", "png", anfang=0.5, eigen=((1, 100, zoom),), **werte))
                art, daten = self.ende(str(self.nummer))
                self.assertEqual(art, "fertig", daten)
                self.assertEqual(self.mass(clip), (202, 360) if werte else (640, 360))
                bilder = [ffmpeg("-i", p, "-frames:v", "1", "-vf", "scale=64:36:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-") for p in (clip, daten["pfad"])]
                self.assertEqual(len(bilder[0]), 64 * 36)
                self.assertLess(sum(abs(a - b) for a, b in zip(*bilder)) / len(bilder[0]), 3)

    def test_wasserzeichen_zoomt_nicht_mit(self) -> None:
        grau = self.t / "grau.mkv"
        ffmpeg("-f", "lavfi", "-i", "color=gray:s=1280x720:r=10:d=0.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", grau)
        bilder = [ffmpeg("-i", self.wandle("mkv", grau, wasserzeichen=True, eigen=((1, 100, zoom),), qualitaet="beste"), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-")
                  for zoom in (None, (0, 1, 4))]
        self.assertGreater(max(bilder[0]), 180)
        self.assertLessEqual(max(abs(a - b) for a, b in zip(*bilder)), 12)

    def test_farben_bleiben_beim_zoom(self) -> None:
        for wie in (("-vf", "scale=out_range=pc,format=yuvj420p"), ("-pix_fmt", "yuv420p10le"), ("-pix_fmt", "yuv444p")):
            quelle = self.t / "stufe.mkv"
            ffmpeg("-f", "lavfi", "-i", "color=0x305070:s=160x90:r=10:d=0.5", *wie, "-c:v", "libx264", "-qp", "10", quelle)
            werte = [ffmpeg("-i", self.wandle("mkv", quelle, eigen=((1, 100, zoom),), blende=False, qualitaet="beste"), "-frames:v", "1", "-vf", "crop=2:2", "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-")[:3] for zoom in (None, (0.5, 0.5, 2))]
            self.assertLessEqual(max(abs(a - b) for a, b in zip(*werte)), 4, (wie, *map(list, werte)))

    def test_alle_formate_und_hoechstgroesse(self) -> None:
        eigen = ((0.5, 50, (0.2, 0.7, 2)), (2, 150, None))
        for format, (v, a) in basis.CODECS.items():
            with self.subTest(format):
                info = umwandler._untersuche(self.wandle(format, stuecke=((0.2, 0.7), (0.7, 1.7)), eigen=eigen))
                self.assertEqual((info["video_codec"], info["ton_codec"]), (v, a))
                self.assertAlmostEqual(info["dauer"], 1.5, delta=0.12)
        self.u._nvenc, self.u._andere = False, ""
        rauschen = self.t / "rauschen.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=480x270:r=30:d=4,noise=alls=60:allf=t", *basis.sinus(4), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", rauschen)
        with mock.patch.object(umwandler, "GROESSE", (0, 1)):
            pfad = self.wandle("mp4", rauschen, stuecke=((0.0, 1.0), (1.0, 4.0)), eigen=eigen, groesse=1)
        self.assertLessEqual(pfad.stat().st_size, 1_000_000)
        self.assertGreater(pfad.stat().st_size, 500_000)
        self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 3.5, delta=0.1)

    def test_nie_nur_kopiert(self) -> None:
        with mock.patch.object(umwandler, "_kopierbar", wraps=umwandler._kopierbar) as frage:
            for format in ("mkv", "m4a"):
                for eines in ((1, 95, None), (2, 100, None), (1, 100, (0.5, 0.5, 2))):
                    self.wandle(format, eigen=(eines,), qualitaet="beste")
                    self.assertFalse(umwandler._kopierbar(*frage.call_args[0]))
        self.assertTrue(all(aufruf[0][2] for aufruf in frage.call_args_list))

    def test_falsches(self) -> None:
        for werte in ({"stuecke": self.ZWEI, "eigen": (NICHTS,)}, {"eigen": (NICHTS, NICHTS)}, {"eigen": ((3, 100, None),)}, {"eigen": ((1, 151, None),)},
                      {"eigen": ((1, 100, (0.5, 0.5, 5)),)}, {"eigen": ((1, 100, (-0.1, 0.5, 2)),)}):
            self.assertEqual(self.scheitert("mp4", **werte), "Das Umwandeln ist nicht gelungen.")
        # Was hinter dem Ende liegt, fällt mit seinen Eigenschaften weg
        self.assertAlmostEqual(umwandler.lies(self.wandle("mp4", stuecke=((1.0, 1.5), (7.0, 8.0)), eigen=((0.5, 100, None), (2, 100, None))))["dauer"], 1.0, delta=0.05)

    def test_abbrechen_waehrend_der_suche(self) -> None:
        """Vor jedem Stück sucht FFmpeg das Bild davor. In einer großen Datei ohne Verzeichnis dauert das, „Abbrechen“ wirkt trotzdem gleich."""
        fragen = []

        def langsam(*frage: Any) -> Any:
            fragen.append(frage)
            time.sleep(0.2)
            return self.echte_paketzeiten(*frage)
        stuecke = tuple((round(0.05 + i * 0.09, 2), round(0.1 + i * 0.09, 2)) for i in range(20))
        with mock.patch.object(umwandler, "_paketzeiten", langsam):
            id = self.reihe_ein("mp4", stuecke=stuecke, eigen=(NICHTS,) * 20)
            while len(fragen) < 4:
                time.sleep(0.01)
            self.u.brich_ab(id)
            self.assertEqual(self.ende(id)[0], "abgebrochen")
        self.assertLess(len(fragen), 9)

    def test_unsinnige_bildrate(self) -> None:
        """Drei Bilder dicht beieinander und danach nur Ton: Die Datei nennt 90.001 Bilder je Sekunde, so viele soll der Clip nicht bekommen."""
        quelle = self.t / "dicht.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=64x64:r=90001:d=0.00003", *basis.sinus(1), "-video_track_timescale", "90001", "-c:v", "libx264", "-bf", "0", "-c:a", "aac", quelle)
        self.assertGreater(umwandler._untersuche(quelle)["fps"], 90_000)
        pfad = self.wandle("mp4", quelle, eigen=((1, 50, None),))
        self.assertLessEqual(basis.bilder(pfad), 1100)
        self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 1, delta=0.05)

    def test_befehl_bleibt_unter_windows_kurz_genug(self) -> None:
        befehle, echt = [], subprocess.Popen

        def merke(befehl: list[str], **werte: Any) -> Any:
            befehle.append(subprocess.list2cmdline(befehl))
            return echt(befehl, **werte)
        stuecke = tuple((round(i * 0.09 + 0.0123, 4), round(i * 0.09 + 0.0987, 4)) for i in range(umwandler.MEISTE_STUECKE))
        with mock.patch.object(umwandler.subprocess, "Popen", merke):
            self.wandle("mp4", stuecke=stuecke, tempo=0.5, eigen=((0.5, 145, (0.1234, 0.5678, 2.7)),) * len(stuecke))
        self.assertLess(max(map(len, befehle)) + 5 * 260 + 2000, 32_767)


class Pruefung(unittest.TestCase):
    """Was `schneiden` und `standbild` mitbringen dürfen."""

    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.clip = Path(t.name) / "a.mp4"
        self.clip.touch()
        self.arbeiter, self.saetze = mock.Mock(), []
        self.ordner = Path(t.name)

    def schneide(self, **mehr: Any) -> Any:
        """Der Auftrag, oder None, wenn die Werkbank ablehnt."""
        self.arbeiter.reset_mock()
        w = Werkbank(self.arbeiter, lambda: self.ordner, mock.Mock(), self.saetze.append, mock.Mock())
        w.schneide({"pfad": str(self.clip), "anfang": 0, "ende": 6, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original", "groesse": 0, **mehr})
        return self.arbeiter.starte.call_args[0][0] if self.arbeiter.starte.called else None

    def test_eigenes_kommt_an(self) -> None:
        a = self.schneide(stuecke=[[0, 2], [2, 4], [5, 6]], eigen=[[1, 100, None], [0.5, 0, [0.25, 1, 2.5]], [1, 100, None]])
        self.assertEqual(a.stuecke, ((0, 2), (2, 4), (5, 6)))
        self.assertEqual(a.eigen, ((1, 100, None), (0.5, 0, (0.25, 1, 2.5)), (1, 100, None)))
        a = self.schneide(stuecke=[[0, 6]], eigen=[[2, 50, None]])
        self.assertEqual((a.stuecke, a.eigen), (((0, 6),), ((2, 50, None),)))
        self.assertEqual(self.schneide(stuecke=[[0, 2], [3, 6]]).eigen, ())

    def test_nachbarn_nur_zusammen_wenn_gleich(self) -> None:
        langsam = [0.5, 100, None]
        a = self.schneide(stuecke=[[0, 2], [2, 4], [4, 5], [5, 6]], eigen=[langsam, langsam, [1, 100, None], [1, 100, None]])
        self.assertEqual((a.stuecke, a.eigen), (((0, 4), (4, 6)), ((0.5, 100, None), (1, 100, None))))

    def test_abgelehnt(self) -> None:
        gut, zwei = [1, 100, None], [[0, 2], [3, 6]]
        for eigen in ([gut], [gut] * 3, [], "ab", [gut, "abc"], [gut, [1, 100]], [gut, [3, 100, None]], [gut, [True, 100, None]], [gut, ["1", 100, None]], [gut, [1, 155, None]],
                      [gut, [1, 52, None]], [gut, [1, 50.5, None]], [gut, [1, -5, None]], [gut, [1, None, None]], [gut, [1, 100, []]], [gut, [1, 100, [0.5, 0.5]]],
                      [gut, [1, 100, [0.5, 0.5, 1]]], [gut, [1, 100, [0.5, 0.5, 4.1]]], [gut, [1, 100, [0.5, 1.1, 2]]], [gut, [1, 100, [0.5, 0.5, float("nan")]]],
                      [gut, [1, 10 ** 400, None]], [gut, [1, 100, [0.5, 0.5, 10 ** 400]]], [gut, [1, float("inf"), None]],
                      [gut, [1, 100, {"x": 1}]], [gut, [1, 100, [0.5, None, 2]]]):
            self.assertIsNone(self.schneide(stuecke=zwei, eigen=eigen), eigen)
        self.assertEqual(set(self.saetze), {"Dieser Clip lässt sich so nicht speichern."})

    def test_standbild(self) -> None:
        def halte_fest(**mehr: Any) -> Any:
            self.arbeiter.reset_mock()
            Werkbank(self.arbeiter, lambda: self.ordner, mock.Mock(), self.saetze.append, mock.Mock()).halte_fest(
                {"pfad": str(self.clip), "zeit": 1, "ausschnitt": "original", **mehr})
            return self.arbeiter.halte_fest.call_args[0][0].eigen if self.arbeiter.halte_fest.called else None
        self.assertEqual(halte_fest(), ())
        self.assertEqual(halte_fest(zoom=[0, 0.5, 3]), ((1, 100, (0, 0.5, 3)),))
        for zoom in ([0, 0.5], [0, 0.5, 9], ["a", 0, 2], [0, 0.5, 10 ** 400]):
            self.assertIsNone(halte_fest(zoom=zoom))


if __name__ == "__main__":
    unittest.main()

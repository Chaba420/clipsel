"""Das Wasserzeichen „made with Clipsel“ in fertigen Videos, nachgemessen an grauen Flächen (läuft unter Linux und Windows)."""
import re
import struct
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import umwandler, verbinden, wasserzeichen
from clipping.einstellungen import VORGABEN, Einstellungen, gueltig
from clipping.umwandler import Auftrag
from clipping.werkbank import Werkbank
from tests.test_umwandler import Basis, ffmpeg, sinus

X264 = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac"]
UI = Path(wasserzeichen.__file__).parent / "ui"
_ordner: tempfile.TemporaryDirectory


def setUpModule() -> None:
    global _ordner
    _ordner = tempfile.TemporaryDirectory()


def tearDownModule() -> None:
    _ordner.cleanup()


def grau(mass: str = "640x360", dauer: float = 1, farbe: str = "0x808080", ton: bool = True, name: str = "", mehr: list[str] = X264) -> Path:
    ziel = Path(_ordner.name) / (name or f"{farbe}-{mass}-{dauer}-{ton}.mp4")
    if not ziel.exists():
        ffmpeg("-f", "lavfi", "-i", f"color={farbe}:s={mass}:r=30:d={dauer}", *(sinus(dauer) if ton else []), *mehr, ziel)
    return ziel


class Gemessen(Basis):
    def zeichen_in(self, pfad: Path, blendet: bool = False) -> list[bool]:
        """Je Bild, ob das Zeichen genau dort steht, wo es hingehört. Steht irgendwo sonst etwas, scheitert der Test, und ohne `blendet` auch,
        wenn es nur halb zu sehen ist."""
        b, h = self.mass(pfad)
        roh = ffmpeg("-xerror", "-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-")
        stelle, aus = wasserzeichen.lage(b, h), []
        self.assertTrue(roh and len(roh) % (b * h) == 0)
        for n in range(0, len(roh), b * h):
            bild = roh[n:n + b * h]
            grund = bild[b - 1]  # oben rechts
            drin: list[int] = []
            if stelle:
                zb, zh, x, y = stelle
                self.assertTrue(x + zb <= b * 0.45 and y > h / 2 and y + zh <= h)
                for z in range(max(0, y - 8), min(h, y + zh + 8)):  # so weit verschmiert das Kodieren höchstens
                    von = z * b
                    if y <= z < y + zh:
                        drin += bild[von + x:von + x + zb]
                    bild = bild[:von] + bytes([grund]) * min(b, x + zb + 16) + bild[von + min(b, x + zb + 16):]
            self.assertLess(max(abs(w - grund) for w in (min(bild), max(bild))), 12, pfad.name)
            aus.append(bool(drin) and max(drin) > grund + 45 and min(drin) < grund - 15)
            if not aus[-1] and drin and not blendet:
                self.assertLess(max(drin) - min(drin), 25, pfad.name)
        return aus

    def pruefe(self, pfad: Path) -> Path:
        self.assertEqual(set(self.zeichen_in(pfad)), {True}, pfad.name)
        self.assertEqual(self.reste(), [])
        return pfad


class ImBild(Gemessen):
    def test_formate_und_qualitaet(self) -> None:
        for format in umwandler.VIDEO:
            for qualitaet in ("mittel", "beste"):
                with self.subTest(format, qualitaet=qualitaet):
                    pfad = self.pruefe(self.wandle(format, grau(), qualitaet=qualitaet, wasserzeichen=True))
                    self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 1, delta=0.1)
        self.assertEqual(set(self.zeichen_in(self.wandle("mp4", grau(), qualitaet="beste"))), {False})

    def test_schnitt_ausschnitt_tempo_stuecke(self) -> None:
        zwei = ((0.1, 0.3), (0.6, 0.9))
        for werte in ({"anfang": 0.2, "ende": 0.7}, {"ausschnitt": "quadrat", "lage": 0.0}, {"ausschnitt": "klassisch"}, {"tempo": 0.5}, {"tempo": 2, "stuecke": zwei},
                      {"stuecke": zwei, "lautstaerke": 0}, {"lautstaerke": 50}, {"stuecke": zwei, "format": "gif"}, {"stuecke": zwei, "format": "webm"},
                      {"stuecke": zwei, "format": "avi"}):
            with self.subTest(**werte):
                self.pruefe(self.wandle(werte.pop("format", "mp4"), grau(), wasserzeichen=True, **werte))
        hoch = self.pruefe(self.wandle("mp4", grau("960x540", 0.3), ausschnitt="hochkant", wasserzeichen=True))
        self.assertEqual(self.mass(hoch), (302, 540))
        self.pruefe(self.wandle("mp4", grau("270x480", 0.3), wasserzeichen=True))
        self.pruefe(self.wandle("mp4", grau("1920x1080", 0.2), qualitaet="klein", wasserzeichen=True))  # wird 720p

    def test_weit_auseinander(self) -> None:
        """Mehrere Eingaben derselben Datei: Das Zeichen muss trotzdem die richtige Nummer haben."""
        lang = grau("320x180", 30)
        for format in ("mp4", "gif"):
            self.pruefe(self.wandle(format, lang, stuecke=((0.0, 0.2), (14.0, 14.2), (29.0, 29.2)), wasserzeichen=True))

    def test_hoechstgroesse(self) -> None:
        for format in ("mp4", "webm"):
            for karte in (False, None):
                self.u._nvenc = karte
                self.pruefe(self.wandle(format, grau(), groesse=10, wasserzeichen=True))
        rauschen = self.t / "rauschen.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=8,noise=alls=60:allf=t", *X264, rauschen)  # so lang, dass schon der erste Plan kleiner ist
        filter_ = []
        echt = wasserzeichen.filter_dazu
        with mock.patch.object(umwandler, "GROESSE", (0, 1)), \
                mock.patch.object(wasserzeichen, "filter_dazu", side_effect=lambda *a: filter_.append(a[1:3]) or echt(*a)):
            pfad = self.wandle("mp4", rauschen, groesse=1, wasserzeichen=True)
        self.assertLess(self.mass(pfad)[1], 720)
        self.assertEqual(filter_[-1], self.mass(pfad))  # nach dem Verkleinern eingesetzt, nicht mit verkleinert

    def test_blende(self) -> None:
        """Das Zeichen blendet mit: Das erste und das letzte Bild sind ganz schwarz, die Mitte zeigt es voll."""
        for format in ("mp4", "gif", "avi"):
            with self.subTest(format):
                pfad = self.wandle(format, grau(dauer=2), blende=True, qualitaet="beste", wasserzeichen=True)
                b, h = self.mass(pfad)
                roh = ffmpeg("-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-")
                for bild in (roh[:b * h], roh[-b * h:]):
                    self.assertLess(max(bild), 10)  # die Palette von GIF trifft Schwarz nicht ganz
                an = self.zeichen_in(pfad, blendet=True)
                self.assertTrue(all(an[len(an) // 3:len(an) * 2 // 3]))

    def test_hdr(self) -> None:
        quelle = self.t / "hdr.mkv"
        ffmpeg("-f", "lavfi", "-i", "color=s=640x360:r=30:d=0.5", "-vf", "format=yuv420p10le,geq=lum=400:cb=512:cr=512,"
               "setparams=range=tv:colorspace=bt2020nc:color_primaries=bt2020:color_trc=smpte2084", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0",
               "-color_trc", "smpte2084", quelle)
        self.assertTrue(umwandler._untersuche(quelle)["hdr"])
        for format in ("mp4", "gif"):
            self.pruefe(self.wandle(format, quelle, wasserzeichen=True))

    def test_zu_klein_bleibt_wie_ohne(self) -> None:
        quelle = grau("160x90", ton=False)
        with mock.patch.object(umwandler, "_videoteil", side_effect=AssertionError("neu kodiert")):
            pfad = self.wandle("mp4", quelle, wasserzeichen=True)
        self.assertEqual(set(self.zeichen_in(pfad)), {False})
        gross = grau(ton=False)  # erst als GIF zu klein, dann kommt es ohne Zeichen
        with mock.patch.object(umwandler, "_GIF", ((160, 10),) * 3):
            self.assertEqual(self.mass(self.wandle("gif", gross, wasserzeichen=True)), (160, 90))

    def test_ton_und_standbild_bleiben_ohne(self) -> None:
        with mock.patch.object(wasserzeichen, "filter_dazu", side_effect=AssertionError("Zeichen")):
            ton = self.wandle("m4a", grau(), qualitaet="mittel", wasserzeichen=True)
            self.assertEqual(ffmpeg("-i", ton, "-c", "copy", "-f", "adts", "-"), ffmpeg("-i", grau(), "-map", "0:a", "-c", "copy", "-f", "adts", "-"))
            self.u.halte_fest(Auftrag(id="b", quelle=grau(), ordner=self.ziel, stamm="bild", format="png", wasserzeichen=True))
            self.assertEqual(self.ende("b")[0], "fertig")

    def test_rest_des_bildes_und_zeiten_bleiben(self) -> None:
        """Auch bei vollem Farbbereich, krummer und wechselnder Bildrate."""
        quelle = self.t / "q.mp4"
        for name, filter_ in (("tv", "null"), ("pc", "scale=out_range=pc,format=yuvj420p"), ("wechselnd", "select='lt(n,9)+not(mod(n,7))'")):
            with self.subTest(name):
                ffmpeg("-f", "lavfi", "-i", f"testsrc2=s=640x360:r=30000/1001:d=1.2,{filter_}", "-fps_mode", "vfr", "-c:v", "libx264", "-qp", "4", quelle)
                self.u._nvenc = False
                paar = [self.wandle("mp4", quelle, qualitaet="beste", ausschnitt="quadrat", stamm=f"{name}-{an}", wasserzeichen=an) for an in (False, True)]
                zeiten = [[z.split(b",")[1:4] for z in ffmpeg("-i", p, "-c", "copy", "-f", "framecrc", "-").splitlines() if z[:1] == b"0"] for p in paar]
                self.assertEqual(zeiten[0], zeiten[1])
                self.assertEqual(umwandler._untersuche(paar[0])["farbe"], umwandler._untersuche(paar[1])["farbe"])
                oben = [ffmpeg("-i", p, "-vf", "crop=360:300:0:0", "-f", "rawvideo", "-pix_fmt", "rgb24", "-") for p in paar]
                self.assertEqual(len(oben[0]), len(oben[1]))
                self.assertLess(sum(abs(x - y) for x, y in zip(*(o[::7] for o in oben))) / len(oben[0][::7]), 1.0)

    def test_scheitert_nicht_an_seltsamen_pfaden(self) -> None:
        ort = self.t / "a%d [b],c;d'e" / "z.png"
        ort.parent.mkdir()
        ort.write_bytes(wasserzeichen.DATEI.read_bytes())
        with mock.patch.object(wasserzeichen, "EINGABE", [*wasserzeichen.EINGABE[:-1], f"file:{ort}"]):
            self.pruefe(self.wandle("mp4", grau(), wasserzeichen=True))


class Zusammengefuegt(Gemessen):
    def fuege(self, *quellen: Path, **werte: Any) -> Path:
        return self.wandle("mp4", quellen[0], quellen=quellen, qualitaet="beste", **werte)

    def test_gleiche_clips(self) -> None:
        quellen = grau(name="a.mp4"), grau(name="b.mp4", dauer=0.5)
        with mock.patch.object(umwandler, "_videoteil", side_effect=AssertionError("neu kodiert")):
            self.assertEqual(set(self.zeichen_in(self.fuege(*quellen))), {False})
        for groesse in (0, 10):
            for karte in (None, False):
                self.u._nvenc = karte
                pfad = self.pruefe(self.fuege(*quellen, groesse=groesse, wasserzeichen=True))
                self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 1.5, delta=0.06)

    def test_verschiedene_masse(self) -> None:
        """Gleich groß und an derselben Stelle, obwohl ein Clip Balken bekommt."""
        quellen = grau("640x360", farbe="black"), grau("480x480", 0.5, "black"), grau("320x180", 0.4, "black", ton=False)
        pfad = self.fuege(*quellen, wasserzeichen=True)
        self.assertEqual(self.mass(pfad), (640, 360))
        roh = ffmpeg("-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-")
        bilder = [roh[n:n + 640 * 360] for n in range(0, len(roh), 640 * 360)]
        b, h, x, y = wasserzeichen.lage(640, 360)
        felder = [b"".join(bild[z * 640 + x:z * 640 + x + b] for z in range(y, y + h)) for bild in bilder]
        for bild, feld in zip(bilder, felder):
            self.assertGreater(max(feld), 100)
            self.assertLess(max(bild[:(y - 8) * 640]), 12)
            self.assertLess(sum(abs(p - q) for p, q in zip(feld, felder[0])) / len(feld), 6)

    def test_nur_einmal(self) -> None:
        aufrufe = []
        echt = wasserzeichen.filter_dazu
        self.u._nvenc = False  # unter Last kann die Karte ablehnen, dann folgt zu Recht ein zweiter Anlauf
        with mock.patch.object(wasserzeichen, "filter_dazu", side_effect=lambda *a: aufrufe.append(a) or echt(*a)):
            self.fuege(grau(name="a.mp4"), grau(name="b.mp4", dauer=0.5), groesse=10, wasserzeichen=True)
        self.assertEqual(len(aufrufe), 1)

    def test_zu_klein(self) -> None:
        quellen = grau("160x90", name="k1.mp4"), grau("160x90", name="k2.mp4")
        with mock.patch.object(umwandler, "_videoteil", side_effect=AssertionError("neu kodiert")):
            self.fuege(*quellen, wasserzeichen=True)


class Rechnen(unittest.TestCase):
    def test_lage(self) -> None:
        for b, h in ((3840, 2160), (2560, 1440), (1920, 1080), (1080, 1920), (606, 1080), (1280, 720), (640, 360), (480, 270), (360, 202), (240, 4000)):
            zb, zh, x, y = wasserzeichen.lage(b, h)
            kurz, schrift = min(b, h), zh / wasserzeichen.HOEHE * wasserzeichen.SCHRIFT
            self.assertEqual([w % 2 for w in (zb, zh, x, y)], [0] * 4)
            self.assertLessEqual(zb, b * 0.4)
            self.assertAlmostEqual(schrift, max(11, kurz * 0.025), delta=1)
            saum = wasserzeichen.SAUM * schrift / wasserzeichen.SCHRIFT
            for abstand in (x, h - y - zh):  # der Rand der Buchstaben, nicht der des weichen Saums
                self.assertAlmostEqual(abstand + saum, kurz * 0.025, delta=2)
        for b, h in ((160, 90), (200, 900), (2000, 100), (2, 2)):
            self.assertIsNone(wasserzeichen.lage(b, h))
            self.assertEqual(wasserzeichen.filter_dazu(1, b, h), "")

    def test_datei_und_seite_haben_dieselben_masse(self) -> None:
        kopf = wasserzeichen.DATEI.read_bytes()[:26]
        self.assertEqual(wasserzeichen.DATEI.parent, UI)  # dort nimmt sie auch das Windows-Paket mit
        self.assertEqual((kopf[:8], struct.unpack(">II", kopf[16:24]), kopf[24:]), (b"\x89PNG\r\n\x1a\n", (wasserzeichen.BREITE, wasserzeichen.HOEHE), b"\x08\x06"))
        seite = (UI / "bearbeiten.js").read_text("utf-8")
        masse = re.search(r"GIF_BREITE = (\d+), ZEICHEN = { breite: (\d+), hoehe: (\d+), schrift: (\d+), saum: (\d+) }", seite)
        self.assertEqual([int(z) for z in masse.groups()], [umwandler._GIF[-1][0], wasserzeichen.BREITE, wasserzeichen.HOEHE, wasserzeichen.SCHRIFT, wasserzeichen.SAUM])

    def test_nie_kopieren(self) -> None:
        a = Auftrag("1", Path("x"), Path("."), "x", "mp4")
        info = {"video_codec": "h264", "ton": False, "ton_codec": None, "breite": 640, "hoehe": 360, "yuv420p": True, "drehung": 0}
        self.assertTrue(umwandler._kopierbar(a, info, False))
        self.assertFalse(umwandler._kopierbar(umwandler.replace(a, wasserzeichen=True), info, False))

    def test_ohne_zeichen_bleibt_der_filter(self) -> None:
        info = {"hdr": "", "farbe": ("", "")}
        ohne = verbinden.bildfilter(["crop=640:360"], (640, 360), (640, 360), info, 0.0, 30, 9)
        mit = verbinden.bildfilter(["crop=640:360"], (640, 360), (640, 360), info, 0.0, 30, 9, wasserzeichen.filter_dazu(1, 640, 360))
        self.assertIn("format=yuv420p,setsar=1,", ohne)
        self.assertEqual(re.sub(r"\[ohne\];.*:format=yuv420(?=,)", "", mit), ohne)


class Einstellung(unittest.TestCase):
    def test_ab_werk_aus_und_geprueft(self) -> None:
        self.assertIs(VORGABEN["wasserzeichen"], False)
        for wert in (1, 0, "true", None, [True]):
            self.assertFalse(gueltig("wasserzeichen", wert), wert)
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t) / "e.json"
            for text, soll in (('{"laenge": 60}', False), ('{"wasserzeichen": "ja"}', False), ('{"wasserzeichen": 1}', False), ('{"wasserzeichen": true}', True)):
                datei.write_text(text, "utf-8")
                self.assertIs(Einstellungen(datei)["wasserzeichen"], soll, text)

    def test_werkbank(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            clips = [Path(t) / "a.mp4", Path(t) / "b.mp4"]
            for c in clips:
                c.touch()
            arbeiter, an, toast = mock.Mock(), [False], mock.Mock()
            w = Werkbank(arbeiter, lambda: Path(t), mock.Mock(), toast, mock.Mock(), lambda: an[0])
            schnitt = {"pfad": str(clips[0]), "anfang": 0, "ende": 9, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original"}

            def auftrag() -> Auftrag:
                return arbeiter.starte.call_args[0][0]
            for zustand in (False, True):
                an[0] = zustand
                w.schneide(schnitt)
                self.assertIs(auftrag().wasserzeichen, zustand)
                w.ereignis("abgebrochen", {"id": auftrag().id})
                w.fuege_zusammen(clips, 0)
                self.assertIs(auftrag().wasserzeichen, zustand)
                w.ereignis("abgebrochen", {"id": auftrag().id})
            # Nach dem Umschalten ist dieselbe Datei etwas Neues, außer bei reinem Ton
            w.hinzu([(clips[0], {"art": "video", "dauer": 2.0})])
            for format, zustand, neu in (("mp4", False, True), ("mp4", False, False), ("mp4", True, True), ("mp4", True, False), ("mp3", False, True), ("mp3", True, False)):
                an[0] = zustand
                arbeiter.starte.reset_mock()
                w.umwandeln(format, "beste", 0, [w._dateien[0]["id"]])
                self.assertEqual(arbeiter.starte.called, neu, (format, zustand))
                if neu:
                    self.assertIs(auftrag().wasserzeichen, zustand)
                    w.ereignis("fertig", {"id": auftrag().id, "pfad": clips[1]})


if __name__ == "__main__":
    unittest.main()

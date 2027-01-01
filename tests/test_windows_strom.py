"""Wege vom Bildschirm zum Encoder und das Ende von FFmpeg unter Windows (oder Wine)."""
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

E = {"fps": 60, "aufloesung": "original", "ton": True, "mikrofon": True, "ton_laut": 100, "mikrofon_laut": 100, "mikrofon_geraet": ""}


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class StromTest(unittest.TestCase):
    def geraet(self, klang, n: int = 480):
        """Hört wie ein echtes alle paar Millisekunden etwas, je `n` Abtastwerte. `klang` nennt den Wert zu einem Zeitpunkt auf `ton.uhr`."""
        import array

        from clipping.windows import ton

        class Geraet:
            def __init__(self, art: int, wunsch: str = "") -> None:
                self.bis = ton.uhr()

            def ist_noch_richtig(self, art: int, wunsch: str) -> bool:
                return True

            def schliesse(self) -> None:
                pass

            def pakete(self) -> list:
                liste = []
                while self.bis + n / 48000 <= ton.uhr():
                    laut = [klang(self.bis + i / 48000) for i in range(n)]
                    liste.append((self.bis, array.array("h", [w for v in laut for w in (v, v)]).tobytes()))
                    self.bis += n / 48000
                return liste
        return Geraet

    def flaeche(self, **werte):
        from clipping.windows.bildschirm import Windowsflaeche

        return Windowsflaeche(**{**dict(x=-2560, y=0, breite=2560, hoehe=1440, art="bildschirm", hmonitor=77, adapter=1, ausgang=2), **werte})

    def test_reihenfolge(self) -> None:
        from clipping.windows.strom import wege

        def namen(f, k):
            return [(w.quelle, w.direkt) for w in wege(f, k)]
        self.assertEqual(namen(self.flaeche(), "h264_nvenc"),
                         [("ddagrab", True), ("gfxcapture", True), ("ddagrab", False), ("gfxcapture", False), ("gdigrab", False)])
        self.assertEqual(namen(self.flaeche(art="fenster", hwnd=5), "h264_nvenc"),
                         [("gfxcapture", True), ("gfxcapture", False), ("gdigrab", False)])
        self.assertEqual(namen(self.flaeche(ausgang=-1), "libx264"), [("gfxcapture", False), ("gdigrab", False)])
        for kodierer in ("h264_amf", "h264_qsv"):  # zuletzt bleibt immer der Prozessor
            alle = wege(self.flaeche(), kodierer)
            self.assertEqual([(w.quelle, w.direkt) for w in alle[:5]], namen(self.flaeche(), "h264_nvenc"))
            self.assertEqual([(w.quelle, w.kodierer) for w in alle[5:]],
                             [("ddagrab", "libx264"), ("gfxcapture", "libx264"), ("gdigrab", "libx264")])

    def test_befehle(self) -> None:
        from clipping.windows.strom import Weg, puffer_befehl

        def befehl(quelle, direkt, e=E, ton=("p1", "p2"), kodierer="h264_nvenc", **werte):
            return " ".join(puffer_befehl(Weg(quelle, kodierer, direkt), self.flaeche(**werte), e, Path("x"), 1000.5, ton))
        ganz = befehl("ddagrab", True)
        for teil in ("d3d11va=karte:1", "ddagrab=output_idx=2:framerate=60,setpts=", "time(0)-1000.500000", "[ton0][ton1]amix", "-c:v h264_nvenc"):
            self.assertIn(teil, ganz)
        self.assertNotIn("hwdownload", ganz)
        self.assertNotIn("nostdin", ganz)  # beendet wird mit „q“
        self.assertIn(":offset_x=100:offset_y=50:video_size=640x360", befehl("ddagrab", True, art="bereich", links=100, oben=50, breite=640, hoehe=360))
        self.assertIn("scale_d3d11=width=1280:height=720", befehl("ddagrab", True, {**E, "aufloesung": "720"}))
        fenster = befehl("gfxcapture", False, {**E, "aufloesung": "720"}, art="fenster", hwnd=99)
        self.assertIn("gfxcapture=hwnd=99:width=-2:height=-2:max_framerate=60,hwdownload,format=bgra,scale=1280:-2", fenster)
        langsam = befehl("gdigrab", False, ton=("p1",))
        self.assertIn("-offset_x -2560 -offset_y 0 -video_size 2560x1440 -i desktop", langsam)
        self.assertIn("-filter_complex [1:a]asetpts=PTS+0.3/TB[ton] -map [ton]", langsam)
        self.assertNotIn("thread_queue_size", ganz + langsam)  # als Angabe für eine Eingabe bricht FFmpeg 9.1 daran ab
        self.assertNotIn("-c:a", befehl("ddagrab", True, ton=()))
        self.assertIn("-map [ton] -map [computer] -map [mikrofon] -c:v", befehl("ddagrab", True))
        self.assertIn("[2:a]asetpts=PTS+0.3/TB,asplit=3", befehl("gdigrab", False))
        self.assertEqual(befehl("ddagrab", True).count("asetpts=PTS+0.3/TB"), 2)
        for e in (E, {**E, "mikrofon": False}):  # Bild und Ton im selben Graphen: Der Ton hielte das Bild an
            self.assertEqual(befehl("ddagrab", True, e).count("[bild] -map [bild] -filter_complex [0:a]"), 1)
        self.assertNotIn("[computer]", befehl("ddagrab", True, {**E, "mikrofon": False}, ton=("p1",)))
        # Mit NVIDIA ändert sich nie unbemerkt etwas
        self.assertEqual(befehl("ddagrab", True, ton=()),
                         "ffmpeg -hide_banner -loglevel error -init_hw_device d3d11va=karte:1 -filter_hw_device karte -filter_complex "
                         "ddagrab=output_idx=2:framerate=60,setpts='(if(eq(N,0),st(0,time(0)-1000.500000-T),0)*0+T+ld(0))/TB'[bild] "
                         "-map [bild] -c:v h264_nvenc -preset p4 -rc vbr -cq 23 -b:v 0 -maxrate 50M -bufsize 100M -g 60 -bf 0 -fps_mode cfr "
                         f"-r 60 -f segment -segment_time 1 -segment_format mpegts -segment_format_options "
                         f"flush_packets=1:mpegts_flags=+initial_discontinuity {Path('x') / '%08d.ts'}")
        self.assertIn("framerate=60,scale_d3d11=format=nv12:extra_hw_frames=16,hwmap=derive_device=qsv,format=qsv,setpts=",
                      befehl("ddagrab", True, kodierer="h264_qsv"))
        self.assertIn("scale_d3d11=width=1280:height=720:format=nv12:extra", befehl("ddagrab", True, {**E, "aufloesung": "720"}, kodierer="h264_qsv"))
        self.assertIn("hwdownload,format=bgra,setpts=", befehl("ddagrab", False, kodierer="h264_qsv"))

    def test_farbangaben(self) -> None:
        """Wo `ddagrab` und `gfxcapture` nicht direkt an den Encoder liefern, fehlen sie sonst ganz oder halb. Ob sie stimmen, prüft test_aufnahme.Farben."""
        from clipping.windows.strom import Weg, bild_teile

        def ende(quelle, kodierer, direkt=False, aufloesung="original"):
            return bild_teile(Weg(quelle, kodierer, direkt), self.flaeche(), {**E, "aufloesung": aufloesung}, 0.0)[1].rpartition("/TB'")[2]
        srgb = "color_primaries=bt709:color_trc=iec61966-2-1[bild]"
        for quelle in ("ddagrab", "gfxcapture", "gdigrab"):
            for aufloesung in ("original", "720"):
                self.assertEqual(ende(quelle, "h264_nvenc", aufloesung=aufloesung), f",setparams={srgb}")
                self.assertEqual(ende(quelle, "libx264", aufloesung=aufloesung), f",format=yuv420p,setparams=colorspace=bt470bg:{srgb}")
                for kodierer in ("h264_amf", "h264_qsv"):
                    self.assertEqual(ende(quelle, kodierer, aufloesung=aufloesung), "[bild]")
        for kodierer in ("h264_nvenc", "h264_amf", "h264_qsv"):
            self.assertEqual(ende("ddagrab", kodierer, True), "[bild]")

    def test_gfxcapture_verkleinert_selbst(self) -> None:
        from unittest import mock

        from clipping.flaeche import Flaeche
        from clipping.windows import strom

        def kette(aufloesung="720", kodierer="h264_nvenc", direkt=True, **werte):
            return strom.bild_teile(strom.Weg("gfxcapture", kodierer, direkt), self.flaeche(**werte), {**E, "aufloesung": aufloesung}, 0.0)[1]
        ganz = kette()
        self.assertTrue(ganz.startswith("gfxcapture=hmonitor=77:width=1280:height=720:crop_right=0:crop_bottom=0:resize_mode=scale:max_framerate=60,setpts="), ganz)
        # Ein Bereich braucht alle vier Ränder: Verkleinert wird, was nach dem Abschneiden übrig ist
        bereich = dict(art="bereich", links=100, oben=50, breite=1600, hoehe=1200, rechts=860, unten=190)
        self.assertIn("hmonitor=77:width=960:height=720:crop_left=100:crop_top=50:crop_right=860:crop_bottom=190:resize_mode=scale:", kette(**bereich))
        self.assertIn("hmonitor=77:width=1600:height=1200:crop_left=100:crop_top=50:max_framerate", kette("original", **bereich))
        self.assertIn("extra_hw_frames=16,hwmap", kette(kodierer="h264_qsv"))
        for kodierer in ("h264_nvenc", "h264_amf", "h264_qsv"):  # `scale_d3d11` kennt kein „-2“
            for werte in ({}, bereich, dict(art="fenster", hwnd=99)):
                teil = kette(kodierer=kodierer, **werte).partition("scale_d3d11")[2]
                self.assertNotIn("height", teil)
                self.assertEqual(bool(teil), kodierer == "h264_qsv")
        with mock.patch.object(strom, "innenmass", return_value=Flaeche(0, 0, 2000, 1500)):  # ohne Titelleiste
            fenster = dict(art="fenster", hwnd=99, breite=2016, hoehe=1540)
            self.assertIn("gfxcapture=hwnd=99:width=960:height=720:resize_mode=scale_aspect:max", kette(**fenster))
            self.assertIn("gfxcapture=hwnd=99:width=-2:height=-2:max_framerate=60,hwdownload,format=bgra,scale=", kette(direkt=False, **fenster))
        for kodierer in ("h264_nvenc", "h264_amf", "h264_qsv"):  # schmaler als 145 Bildpunkte nimmt NVENC nicht
            schmal = dict(kodierer=kodierer, art="bereich", links=100, breite=200, hoehe=1440, rechts=2260)
            self.assertIn(":width=160:height=1152:crop_left=100:crop_top=0:crop_right=2260:crop_bottom=0:resize_mode=scale:", kette(**schmal))
        with mock.patch.object(strom, "innenmass", return_value=Flaeche(0, 0, 1999, 1501)):  # ungerade
            self.assertIn(":width=958:height=720:resize_mode=scale_aspect:", kette(art="fenster", hwnd=99, breite=2014, hoehe=1540))
        with mock.patch.object(strom, "innenmass", return_value=Flaeche(0, 0, 145, 1301)):
            self.assertIn(":width=-2:height=-2:max", kette(art="fenster", hwnd=99, breite=161, hoehe=1340))
        with mock.patch.object(strom, "innenmass", return_value=Flaeche(0, 0, 1280, 700)):  # innen schon klein genug
            self.assertIn("gfxcapture=hwnd=99:width=-2:height=-2:max", kette(art="fenster", hwnd=99, breite=1296, hoehe=740))

    def test_ton_aendern_ohne_neues_ffmpeg(self) -> None:
        from unittest import mock

        from clipping.windows import strom, ton

        s = strom.Strom()
        s._ton = [mock.Mock(art=ton.COMPUTER), mock.Mock(art=ton.MIKROFON)]
        neu = {**E, "ton_laut": 50, "mikrofon_laut": 150, "mikrofon_geraet": "usb"}
        s.stelle_ton(neu)
        s._ton[0].stelle.assert_called_once_with("", 50)
        s._ton[1].stelle.assert_called_once_with("usb", 150)
        self.assertEqual(s.tonart(neu), s.tonart(E))
        self.assertNotEqual(s.tonart({**E, "mikrofon": False}), s.tonart(E))

    def test_zweite_tonquelle_scheitert(self) -> None:
        """Sonst hielten Pipe, zwei Threads und das Tongerät bei jedem neuen Versuch bis zum Programmende."""
        from unittest import mock

        from clipping.einstellungen import VORGABEN
        from clipping.windows import strom

        erste = mock.Mock()
        s = strom.Strom(["-f", "lavfi", "-i", "color"])
        with mock.patch.object(strom, "Tonquelle", side_effect=[erste, OSError("keine Pipe")]), self.assertRaises(OSError):
            s.starte({**VORGABEN, "ton": True, "mikrofon": True}, strom.Windowsflaeche(0, 0, 640, 360), Path("."))
        erste.beende.assert_called_once_with()

    def test_grenze_aendert_nur_uebersteuertes(self) -> None:
        from clipping.windows.strom import Weg, puffer_befehl

        befehl = puffer_befehl(Weg("gdigrab", "libx264", False), self.flaeche(), E, Path("x"), 0.0, ("a", "b"))
        kette = befehl[befehl.index("[ton]") - 2].replace("[1:a]", "[0:a]").replace("[2:a]", "[1:a]")

        def mische(kette: str, hoehe: float) -> memoryview:
            ton = [t for f in (300, 410) for t in ("-f", "lavfi", "-i", f"aevalsrc={hoehe}*sin({f}*2*PI*t):s=48000:d=1,aformat=s16:channel_layouts=stereo")]
            # Auch die einzelnen Spuren brauchen ein Ziel, sonst bricht FFmpeg ab
            weg = [t for spur in ("[computer]", "[mikrofon]") if spur in kette for t in ("-map", spur, "-f", "null", "-")]
            return memoryview(subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *ton, "-filter_complex", kette, "-map", "[ton]", "-f", "f32le", "-", *weg],
                                             check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=30).stdout).cast("f")
        ohne = "[0:a][1:a]amix=inputs=2:normalize=0[ton]"
        self.assertEqual(mische(kette, 0.45), mische(ohne, 0.45))
        self.assertGreater(max(mische(ohne, 0.9)), 1.2)
        self.assertLessEqual(max(mische(kette, 0.9)), 1.001)

    def test_drei_tonspuren(self) -> None:
        """Mit echten Pipes; ohne Tongerät, wie unter Wine, kommt darin Stille an."""
        from clipping import aufnahme, umwandler
        from clipping.flaeche import Flaeche
        from clipping.windows.strom import Strom

        s = Strom(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30,realtime"])
        with tempfile.TemporaryDirectory() as t:
            p = s.starte({**E, "fps": 30}, Flaeche(0, 0, 320, 180), Path(t))
            time.sleep(5)
            self.assertIsNone(p.poll())
            s.stoppe(p)
            teile = aufnahme.stuecke(Path(t))
            self.assertGreaterEqual(len(teile), 3)
            self.assertEqual({aufnahme.zaehle_ton(teil) for teil in teile[:-1]}, {3})
            clip = aufnahme.zusammenfuegen(teile, Path(t), "Clip")
            self.assertTrue(umwandler._untersuche(clip)["einzeln"])
            laengen = [len(subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(clip), "-map", f"0:a:{i}", "-f", "s16le", "-"], check=True,
                                          capture_output=True, stdin=subprocess.DEVNULL, timeout=30).stdout) / 4 / 48000 for i in range(3)]
            self.assertLess(max(laengen) - min(laengen), 0.25, laengen)  # beim Beenden fehlt je Spur manchmal das letzte Häppchen (0,09 oder 0,17 s); gleichauf prüft test_tonvorsprung
            self.assertGreater(min(laengen), 2)

    def test_bild_und_ton_gleichauf(self) -> None:
        """Mit dem FFmpeg, das beiliegt, und allem, was wirklich dazwischen liegt: Blitz und Ton kommen zugleich, auch hinter dem Rauschfilter."""
        import functools
        import math
        import re
        from unittest import mock

        from clipping import aufnahme
        from clipping.flaeche import Flaeche
        from clipping.windows import strom, ton

        def klang(zeit: float) -> int:
            """Erst Stille, ab dem Blitz wie eine Stimme, sonst nähme ihn der Filter weg: Silben aus Obertönen mit wandernder Höhe."""
            x = zeit - blitz_uhr
            return tafel[int(x * 48000) % len(tafel)] if x >= 0 else 0

        def welle(x: float) -> float:
            f = 2 * math.pi * (140 * x + 6 * math.sin(2 * math.pi * 0.7 * x))
            return math.sqrt(max(0.0, math.sin(2 * math.pi * 1.5 * x))) * sum(math.sin(k * f) / k for k in range(1, 16))
        tafel = [int(8000 * welle(i / 48000)) for i in range(48000)]
        Geraet = self.geraet(klang)
        for mikrofon, rauschfilter in ((False, False), (True, False), (True, True)):
            blitz_um, blitz_uhr = time.time() + 4, ton.uhr() + 4
            s = strom.Strom(["-f", "lavfi", "-i", f"color=black:s=320x180:r=30,realtime,drawbox=c=white:t=fill:enable='gte(time(0),{blitz_um:.3f})'"])
            with self.subTest(mikrofon=mikrofon, rauschfilter=rauschfilter), tempfile.TemporaryDirectory() as t, \
                    mock.patch.object(strom, "Tonquelle", functools.partial(ton.Tonquelle, oeffne=Geraet)):
                p = s.starte({**E, "fps": 30, "mikrofon": mikrofon, "rauschfilter": rauschfilter}, Flaeche(0, 0, 320, 180), Path(t))
                self.assertEqual("arnndn" in " ".join(p.args), rauschfilter)
                time.sleep(7)
                s.stoppe(p)
                ganz = Path(t) / "ganz.ts"
                ganz.write_bytes(b"".join(teil.read_bytes() for teil in aufnahme.stuecke(Path(t))))

                def lies(*filter_: str) -> str:
                    return subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-copyts", "-i", str(ganz), *filter_, "-f", "null", "-"], check=True,
                                          capture_output=True, stdin=subprocess.DEVNULL, timeout=30).stderr.decode("utf-8", "replace")
                hell = float(re.findall(r"black_end:([\d.]+)", lies("-map", "0:v", "-vf", "blackdetect=d=0.5"))[0])
                for spur in range(3 if mikrofon else 1):
                    laut = float(re.findall(r"silence_end: ([\d.]+)", lies("-map", f"0:a:{spur}", "-af", "silencedetect=n=-30dB:d=0.5"))[0])
                    self.assertLess(abs(laut - hell), 0.08, (laut, hell))

    def test_rauschfilter_ueberlebt_jedes_ende(self) -> None:
        """Bricht das Mikrofon ab, las der Filter fremden Speicher: In 28 von 30 Läufen endete FFmpeg dann mit einem Fehler, auch mitten im Lauf."""
        import functools
        import math
        from unittest import mock

        from clipping.flaeche import Flaeche
        from clipping.windows import strom, ton

        Geraet = self.geraet(lambda zeit: int(3000 * math.sin(zeit * 6000)), 441)  # so geht das letzte Häppchen fast nie auf
        for computer in (False, True):
            s = strom.Strom(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30,realtime"])
            with self.subTest(computer=computer), tempfile.TemporaryDirectory() as t, \
                    mock.patch.object(strom, "Tonquelle", functools.partial(ton.Tonquelle, oeffne=Geraet)):
                p = s.starte({**E, "fps": 30, "ton": computer, "rauschfilter": True}, Flaeche(0, 0, 320, 180), Path(t))
                self.assertIn("arnndn", " ".join(p.args))
                time.sleep(2)
                s._ton[-1]._ende.set()
                time.sleep(2)
                self.assertIsNone(p.poll())
                s.stoppe(p)
                self.assertEqual((p.returncode, (Path(t) / "ffmpeg.log").read_text("utf-8")), (0, ""))

    def test_rauschfilter_nur_wenn_er_geht(self) -> None:
        from unittest import mock

        from clipping import aufnahme
        from clipping.flaeche import Flaeche
        from clipping.windows import strom

        s = strom.Strom(["-f", "lavfi", "-i", "color"])

        def ton(**werte) -> str:
            """Der Teil des Befehls für den Ton."""
            with mock.patch.object(strom, "Tonquelle"), mock.patch.object(strom, "_binde"), mock.patch.object(strom, "Meldungen"), \
                    mock.patch.object(strom.subprocess, "Popen") as start:
                s.starte({**E, **werte}, Flaeche(0, 0, 320, 180), Path("x"))
            befehl = start.call_args.args[0]
            return befehl[len(befehl) - 1 - befehl[::-1].index("-filter_complex") + 1]
        with mock.patch.object(aufnahme, "rauschfilter_da", return_value=True) as da:
            ohne = ton()
            self.assertEqual(ton(rauschfilter=True, mikrofon=False), ton(mikrofon=False))
            da.assert_not_called()
            mit = ton(rauschfilter=True)
            self.assertIn(f"[2:a]asetpts=PTS+0.3/TB,{aufnahme.rauschfilter()},asplit=3", mit)
            self.assertEqual(mit.replace("," + aufnahme.rauschfilter(), ""), ohne)
            da.return_value = False
            self.assertEqual(ton(rauschfilter=True), ohne)

    def test_anderer_weg_nach_schnellem_ende(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        s = strom.Strom()
        s.kodierer = "h264_nvenc"
        with mock.patch.object(strom, "pruefe_weg", return_value=None):
            s.weg = erster = s._waehle(E, self.flaeche())
            s.gescheitert(1.0, 1, "Conversion failed!")
            self.assertNotEqual(s._waehle(E, self.flaeche()), erster)
            s.von_vorn()
            self.assertEqual(s._waehle(E, self.flaeche()), erster)
            s.gescheitert(1.0, 1, "")
            zweiter = s._waehle(E, self.flaeche())
            with mock.patch.object(strom.time, "monotonic", return_value=time.monotonic() + strom.ERHOLUNG + 1):
                self.assertEqual(s._waehle(E, self.flaeche()), erster)  # nicht für immer auf dem schlechteren Weg
            self.assertNotEqual(zweiter, erster)

    def test_stoerung_von_aussen_ist_entschuldigt(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        for code, meldung in ((1, "[ddagrab] AcquireNextFrame failed: 887a0026\nConversion failed!"), (0, ""),
                              (3752568763, "[Parsed_ddagrab_0 @ 0] Failed to enumerate DXGI output 0\n[fc#0 @ 0] Task finished with error code: -542398533"),
                              (3752568763, "[Parsed_ddagrab_0 @ 0] Failed duplicating output\n[fc#0 @ 0] Task finished with error code: -542398533")):
            s = strom.Strom()
            s.kodierer = "h264_nvenc"
            self.assertEqual(s.umgeschaltet(meldung), bool(meldung))
            with mock.patch.object(strom, "pruefe_weg", return_value=None) as probe:
                s.weg = erster = s._waehle(E, self.flaeche())
                for _ in range(strom.NACHSICHT):
                    s.gescheitert(0.5, code, meldung)
                    self.assertEqual(s._waehle(E, self.flaeche()), erster)
                self.assertEqual(probe.call_count, 1)
                s.gescheitert(0.5, code, meldung)  # das ist kein Zufall mehr
                self.assertNotEqual(s._waehle(E, self.flaeche()), erster)

    def test_haengender_weg(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        s = strom.Strom()
        s.kodierer = "h264_nvenc"
        folge = []
        with mock.patch.object(strom, "pruefe_weg", return_value=None):
            for lief in (60.0, 60.0, 0.0, 60.0):  # einmal darf jeder; wer nie etwas lieferte, bekommt keine zweite Chance
                s.weg = s._waehle(E, self.flaeche())
                folge.append((s.weg.quelle, s.weg.direkt))
                s.gescheitert(lief, None, "")
        self.assertEqual(folge, [("ddagrab", True), ("ddagrab", True), ("gfxcapture", True), ("ddagrab", False)])

    def test_probe_scheitert(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        def pruefe(weg, _f, _e):
            return None if weg.quelle == "gdigrab" else "geht nicht"
        for art, proben in (("bildschirm", 5), ("fenster", 6)):  # bei einem Fenster lag es vielleicht nur an diesem
            s = strom.Strom()
            s.kodierer = "h264_nvenc"
            with mock.patch.object(strom, "pruefe_weg", side_effect=pruefe) as probe:
                for _ in range(2):
                    self.assertEqual(s._waehle(E, self.flaeche(art=art)).quelle, "gdigrab")
                self.assertEqual(probe.call_count, proben)

    def test_stehendes_bild(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        s = strom.Strom()
        s.weg = strom.Weg("ddagrab", "h264_nvenc", True)
        self.assertFalse(s.bild_ruht(self.flaeche()))  # liefert immer: eine Pause ist dort nie normal
        s.weg = strom.Weg("gfxcapture", "h264_nvenc", True)
        with mock.patch.object(strom.lage, "abdruck", side_effect=[b"a", b"a", b"b", None, b"b", b"c"]):
            self.assertEqual([s.bild_ruht(self.flaeche()) for _ in range(6)], [True, True, False, True, True, False])

    def test_umgestellte_uhr_und_fehlender_ton(self) -> None:
        from clipping.windows import strom

        s = strom.Strom()
        self.assertTrue(s.nach_computeruhr(False))  # `setpts` rechnet beim ersten Bild noch mit ihr
        for quelle in ("ddagrab", "gfxcapture", "gdigrab"):
            s.weg = strom.Weg(quelle, "h264_nvenc", False)
            self.assertTrue(s.nach_computeruhr(False))
            self.assertEqual(s.nach_computeruhr(True), quelle == "gdigrab", quelle)
        self.assertIs(s.hoerbar(E), E)  # `Tonquelle` liefert notfalls Stille
        self.assertFalse(s.ton_weg())
        self.assertEqual(s.gescheitert(5.0, 1, "Fehler"), "")

    def test_fehlendes_mikrofon_wird_einmal_gemeldet(self) -> None:
        """Mit gedachten Quellen: erst nach ein paar Sekunden, je Ausfall einmal, auch wenn FFmpeg dabei neu beginnt."""
        from unittest import mock

        from clipping.windows import strom, ton

        def quelle(art: int, fehlt: float, gehoert: bool = False):
            return mock.Mock(art=art, fehlt=mock.Mock(return_value=fehlt), gehoert=gehoert)
        s, lang = strom.Strom(["-f", "lavfi", "-i", "color"]), strom.AUSFALL_NACH
        self.assertEqual(s.neuer_ausfall(), "")
        s._ton = [quelle(ton.COMPUTER, 99.0)]  # ohne Lautsprecher ist Stille das Richtige
        self.assertEqual(s.neuer_ausfall(), "")
        meldungen = []
        for fehlt, gehoert in ((0.0, False), (lang - 1, False), (lang, False), (lang + 1, False), (0.0, False), (lang, False),  # ab hier neues FFmpeg
                               (0.0, True), (lang - 1, True), (lang, True), (lang + 1, True)):  # kam wieder, fehlt noch einmal
            s._ton = [quelle(ton.COMPUTER, 0.0), quelle(ton.MIKROFON, fehlt, gehoert)]
            meldungen.append(s.neuer_ausfall())
        self.assertEqual([bool(m) for m in meldungen], [False, False, True, False, False, False, False, False, True, False])
        self.assertIn("Mikrofon", meldungen[2])
        with mock.patch.object(strom, "Tonquelle", side_effect=OSError("keine Pipe")), self.assertRaises(OSError):
            s.starte({**E, "ton": True, "mikrofon": False}, strom.Windowsflaeche(0, 0, 640, 360), Path("."))
        s._ton = [quelle(ton.MIKROFON, lang)]  # aus und wieder an: Das ist eine neue Frage
        self.assertTrue(s.neuer_ausfall())

    def test_tonquelle_nennt_den_ausfall(self) -> None:
        """Mit einem Gerät, das es nicht gibt, bis zum fertigen Satz."""
        from unittest import mock

        from clipping.windows import strom, ton
        from clipping.windows.win32 import ComFehler

        da = []

        class Geraet:
            def ist_noch_richtig(self, *_: object) -> bool:
                return True

            def pakete(self) -> list:
                return [(ton.uhr(), bytes(480 * ton.RAHMEN))]

            def schliesse(self) -> None:
                pass

        def oeffne(_art: int, _wunsch: str):
            if not da:
                raise ComFehler("GetDefaultAudioEndpoint: 0x80070490")
            return Geraet()

        def warte(bedingung):
            ende = time.monotonic() + 10
            while not (wert := bedingung()) and time.monotonic() < ende:
                time.sleep(0.05)
            return wert
        s = strom.Strom(["-f", "lavfi", "-i", "color"])
        with mock.patch.object(strom, "AUSFALL_NACH", 0.5), self.assertLogs("clipping.windows.ton", "WARNING"):
            s._ton = [ton.Tonquelle(ton.MIKROFON, ton.uhr(), oeffne=oeffne)]
            try:
                self.assertTrue(warte(s.neuer_ausfall))
                self.assertEqual(s.neuer_ausfall(), "")
                da.append(True)
                self.assertTrue(warte(lambda: s._ton[0].gehoert and not s._ton[0].fehlt()))
                self.assertEqual(s.neuer_ausfall(), "")
                self.assertFalse(s._ausfall_gemeldet)
            finally:
                s._beende_ton()

    def test_computeruhr_langsam_nachgestellt(self) -> None:
        """`gdigrab` zählt nach ihr, der Ton nach einer anderen: Er folgt ihr, sonst läge er für den Rest des Laufs daneben."""
        from unittest import mock

        from clipping.windows import strom

        s = strom.Strom()
        s._ton, s._beginn = [mock.Mock()], (50.0, 1000.0)
        with mock.patch.object(strom, "uhr", return_value=3650.0), mock.patch.object(strom.time, "time", return_value=4600.25):
            for quelle in ("ddagrab", "gfxcapture"):
                s.weg = strom.Weg(quelle, "libx264", False)
                s.halte_gleichlauf()
            s._ton[0].versetze.assert_not_called()
            s.weg = strom.Weg("gdigrab", "libx264", False)
            s.halte_gleichlauf()
        s._ton[0].versetze.assert_called_once_with(0.25)

    def test_ddagrab_wartet_auf_das_erste_bild(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        s = strom.Strom()
        s.weg = strom.Weg("ddagrab", "h264_nvenc", True)
        with mock.patch.object(strom.lage, "abdruck", side_effect=[b"a", b"a", b"b", b"b", None]), \
                mock.patch.object(strom.lage, "stosse_an") as stoss:
            self.assertEqual([s.bild_ruht(self.flaeche(), False) for _ in range(5)], [True, True, False, True, False])
            self.assertEqual(stoss.call_count, 2)  # nur, wenn sich wirklich nichts bewegt
            self.assertFalse(s.bild_ruht(self.flaeche(), True))  # danach wiederholt es das letzte Bild
            s.weg = strom.Weg("gdigrab", "h264_nvenc", False)
            self.assertFalse(s.bild_ruht(self.flaeche(), False))

    def test_probe_bei_stehendem_bild(self) -> None:
        import itertools
        from unittest import mock

        from clipping.windows import strom

        weg, f = strom.Weg("ddagrab", "h264_nvenc", True), self.flaeche()

        def pruefe(abdruecke, antwort, dauer=2.3):
            def lauf(_befehl):
                time.sleep(dauer)
                return antwort
            with mock.patch.object(strom, "_probiere", side_effect=lauf), mock.patch.object(strom.lage, "stosse_an") as stoss, \
                    mock.patch.object(strom.lage, "abdruck", side_effect=abdruecke), mock.patch.object(strom, "BEWEGT_MINDESTENS", 0.5):
                return strom.pruefe_weg(weg, f, E), stoss.call_count
        self.assertEqual(pruefe(itertools.repeat(b"a"), strom.KEINE_ANTWORT), (strom.STEHT, 2))
        self.assertEqual(pruefe(itertools.count(), strom.KEINE_ANTWORT), (strom.KEINE_ANTWORT, 0))
        self.assertEqual(pruefe([b"a", b"a", b"b"], strom.KEINE_ANTWORT), (strom.STEHT, 1))  # erst im letzten Augenblick bewegt
        self.assertEqual(pruefe(itertools.repeat(b"a"), "kaputt")[0], "kaputt")
        self.assertIsNone(pruefe(itertools.repeat(b"a"), None, 0.0)[0])

        s = strom.Strom()
        s.kodierer = "h264_nvenc"
        with mock.patch.object(strom, "pruefe_weg", side_effect=[strom.STEHT, "geht nicht", None]) as probe:
            s.weg = s._waehle(E, f)
            self.assertEqual((s.weg, s._gewaehlt, s._schlecht), (weg, {}, {}))
            self.assertEqual(s._waehle(E, f).quelle, "gfxcapture")  # beim nächsten Start zählt die Probe
            self.assertEqual(probe.call_count, 3)

    def test_anstoss(self) -> None:
        """Das kleine Fenster ist danach weg, nimmt keinen Fokus und hinterlässt nichts."""
        from clipping.windows import lage

        hier = self.flaeche(x=0, y=0, breite=400, hoehe=300)
        vorher, vorn = lage.abdruck(hier), lage._GetForegroundWindow()
        lage.stosse_an(hier)
        self.assertEqual((lage.abdruck(hier), lage._GetForegroundWindow()), (vorher, vorn))

    def test_spiel_im_exklusiven_vollbild(self) -> None:
        """GDI liefert dort immer dasselbe Schwarz: kein Fenster über das Spiel legen und nicht endlos auf ein erstes Bild warten."""
        import ctypes
        from unittest import mock

        from clipping.windows import lage, strom

        def vollbild(zeiger):
            ctypes.cast(zeiger, ctypes.POINTER(ctypes.c_int))[0] = 3
            return 0
        self.assertFalse(lage._spiel_hat_den_bildschirm())
        s, hier = strom.Strom(), self.flaeche(x=0, y=0, breite=400, hoehe=300)
        s.weg = strom.Weg("ddagrab", "h264_nvenc", True)
        with mock.patch.object(lage, "_SHQueryUserNotificationState", side_effect=vollbild), mock.patch.object(lage, "stosse_an") as stoss:
            self.assertEqual([s.bild_ruht(hier, False) for _ in range(3)], [False] * 3)
            stoss.assert_not_called()

    def test_encoder_faellt_im_betrieb_aus(self) -> None:
        """Quick Sync besteht die Probe, liefert dann aber nie etwas: Am Ende kodiert der Prozessor."""
        from unittest import mock

        from clipping.windows import strom

        s, folge = strom.Strom(), []
        with mock.patch.object(strom, "_probiere", side_effect=lambda b: None if "h264_qsv" in b else "geht nicht"):
            self.assertEqual(strom.finde_kodierer(), "h264_qsv")
        s.kodierer = "h264_qsv"
        with mock.patch.object(strom, "pruefe_weg", return_value=None):
            for _ in range(3):
                s.weg = s._waehle(E, self.flaeche())
                folge.append(s.weg.kodierer)
                s.gescheitert(0.0, 1, "Error submitting the frame for encoding")
        self.assertEqual(folge, ["h264_qsv", "h264_qsv", "libx264"])

    def test_nvenc_faellt_ganz_aus(self) -> None:
        """Nach wiederholtem Scheitern übernimmt der nächste Encoder. Der bessere kommt erst zurück, wenn er mit dem echten Bild geht."""
        from unittest import mock

        from clipping.windows import strom

        s, geht, echt, uhr = strom.Strom(), {"h264_nvenc"}, True, [1000.0]

        def suche_fertig() -> bool:
            wechsel = s.nimm_besseren()
            if s._sucher:
                s._sucher.join()
            return wechsel
        with mock.patch.object(strom, "_probiere", side_effect=lambda b: None if geht.intersection(b) else "kein Treiber"), \
                mock.patch.object(strom, "pruefe_weg", side_effect=lambda w, *_: None if echt and w.kodierer in geht | {"libx264"} else "geht nicht"), \
                mock.patch.object(strom.time, "monotonic", side_effect=lambda: uhr[0]):
            s.weg = erster = s._waehle(E, self.flaeche())
            self.assertEqual(erster, strom.Weg("ddagrab", "h264_nvenc", True))
            self.assertFalse(suche_fertig())
            self.assertIsNone(s._sucher)  # mit dem besten Encoder gibt es nichts zu suchen
            geht.clear()
            s.gescheitert(3600.0, 1, "OpenEncodeSessionEx failed")
            folge = []
            for _ in range(strom.AUSWEICHEN_NACH):
                s.weg = s._waehle(E, self.flaeche())
                folge.append(s.weg.kodierer)
                s.gescheitert(0.1, 1, "")
                s._schlecht.clear()
            self.assertEqual(folge, ["h264_nvenc"] * (strom.AUSWEICHEN_NACH - 1) + ["libx264"])
            s.weg = s._waehle(E, self.flaeche())
            blicke = []
            for _ in range(4 * 3600):
                uhr[0] += 1
                vorher = s._sucher
                self.assertFalse(suche_fertig())
                if s._sucher is not vorher:
                    blicke.append(uhr[0])
            abstaende = [b - a for a, b in zip(blicke, blicke[1:])]
            self.assertEqual(abstaende[:7], [60, 120, 240, 480, 960, 1920, 3600])
            geht.add("h264_nvenc")
            echt = False  # allein geht er, mit diesem Bild nicht
            uhr[0] += 3600
            self.assertFalse(suche_fertig())
            self.assertFalse(suche_fertig())
            echt = True
            uhr[0] += 3600
            self.assertFalse(suche_fertig())
            self.assertTrue(suche_fertig())
            s.weg = s._waehle(E, self.flaeche())
            self.assertEqual(s.weg, erster)
            s.gescheitert(2.0, 1, "")  # besteht jede Probe und versagt doch: sofort zurück, nicht erst nach fünf Wegen
            self.assertEqual(s._waehle(E, self.flaeche()).kodierer, "libx264")

    def test_encoder_beim_anmelden_noch_nicht_bereit(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        s = strom.Strom()
        with mock.patch.object(strom, "_probiere", return_value="Cannot load nvcuda.dll"), mock.patch.object(strom, "pruefe_weg", return_value=None):
            self.assertEqual(s._waehle(E, self.flaeche()).kodierer, "libx264")
        with mock.patch.object(strom, "_probiere", return_value=None), mock.patch.object(strom, "pruefe_weg", return_value=None), \
                mock.patch.object(strom.time, "monotonic", return_value=time.monotonic() + strom.NACHSEHEN + 1):
            self.assertFalse(s.nimm_besseren())
            s._sucher.join()
            self.assertTrue(s.nimm_besseren())
            self.assertEqual(s._waehle(E, self.flaeche()).kodierer, "h264_nvenc")

    def test_nvenc_scheitert_nur_im_betrieb(self) -> None:
        """Jede Probe klappt, aufgenommen wird trotzdem nie etwas. Fünf Wege, dann der Prozessor."""
        from unittest import mock

        from clipping.windows import strom

        s, folge = strom.Strom(), []
        s.kodierer = "h264_nvenc"
        with mock.patch.object(strom, "pruefe_weg", return_value=None), mock.patch.object(strom, "_probiere", return_value="geht nicht"):
            for _ in range(6):
                s.weg = s._waehle(E, self.flaeche())
                folge.append(s.weg.kodierer)
                s.gescheitert(1.0, 1, "")
        self.assertEqual(folge, ["h264_nvenc"] * 5 + ["libx264"])

    def test_ausfall_liegt_nicht_am_encoder(self) -> None:
        from unittest import mock

        from clipping.windows import strom

        s = strom.Strom()
        s.kodierer = "h264_nvenc"
        with mock.patch.object(strom, "pruefe_weg", return_value="kein Bild"), mock.patch.object(strom, "_probiere", return_value=None):
            for _ in range(5):
                self.assertEqual(s._waehle(E, self.flaeche()), strom.Weg("gdigrab", "h264_nvenc", False))

    def test_gesperrt(self) -> None:
        from unittest import mock

        from clipping.windows import lage

        for offen, fehler, namen, erwartet in ((0, 5, (), True), (0, 6, (), False), (7, 0, ("Default", "Default"), False),
                                               (7, 0, ("Screen-saver", "Default"), True), (7, 0, ("", "Default"), False)):
            with mock.patch.object(lage, "_OpenInputDesktop", return_value=offen), mock.patch.object(lage, "_CloseDesktop"), \
                    mock.patch.object(lage.ctypes, "get_last_error", return_value=fehler), \
                    mock.patch.object(lage, "_name", side_effect=namen):
                self.assertIs(lage.gesperrt(), erwartet)

    def test_lage(self) -> None:
        from clipping.windows import lage
        from clipping.windows.malen import WS_EX_NOACTIVATE, Ebenenfenster, Leinwand

        self.assertFalse(lage.gesperrt())
        hier = self.flaeche(x=0, y=0, breite=400, hoehe=300)
        vorher = lage.abdruck(hier)
        self.assertEqual(len(vorher), 96 * 54 * 4)
        self.assertEqual(lage.abdruck(hier), vorher)
        self.assertIsNone(lage.abdruck(self.flaeche(art="fenster", hwnd=1)))
        fenster, l = Ebenenfenster("Probe", WS_EX_NOACTIVATE), Leinwand(200, 200)
        try:
            l.rund(0, 0, 200, 200, 4, 0xFFFF0000, 0xFFFF0000, 1)
            fenster.uebertrage(l, 50, 50)
            fenster.zeige_ohne_fokus()
            ende = time.monotonic() + 3
            while lage.abdruck(hier) == vorher and time.monotonic() < ende:
                time.sleep(0.05)
            self.assertNotEqual(lage.abdruck(hier), vorher)
        finally:
            l.frei()
            fenster.zerstoere()

    def test_ffmpeg_endet_mit_dem_programm(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            code = textwrap.dedent("""
                import os, sys, time
                from pathlib import Path
                from clipping.flaeche import Flaeche
                from clipping.windows.strom import Strom
                s = Strom(["-re", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30"])
                p = s.starte({"fps": 30, "aufloesung": "original", "ton": False, "mikrofon": False}, Flaeche(0, 0, 320, 180), Path(sys.argv[1]))
                time.sleep(2.5)
                assert p.poll() is None
                os._exit(7)
            """)
            self.assertEqual(subprocess.run([sys.executable, "-c", code, t], timeout=30, stdin=subprocess.DEVNULL).returncode, 7)
            time.sleep(0.5)
            vorher = sum(p.stat().st_size for p in Path(t).glob("*.ts"))
            self.assertGreater(vorher, 0)
            time.sleep(1.5)
            self.assertEqual(sum(p.stat().st_size for p in Path(t).glob("*.ts")), vorher)


if __name__ == "__main__":
    unittest.main()

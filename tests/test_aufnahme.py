"""Befehle, Aufräumen und Zusammenfügen ohne Bildschirm."""
import errno
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import aufnahme, prozess, umwandler
from clipping.flaeche import Flaeche
from clipping.einstellungen import VORGABEN

UMLAUF = 2 ** 33 / 90000  # Sekunden


def mache_stuecke(ordner: Path, anzahl: int = 2) -> list[Path]:
    """Echte 1-Sekunden-Stücke aus künstlichem Bild, so schnell wie die CPU kann."""
    ordner.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r=30:d={anzahl}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-f", "segment", "-segment_time", "1",
                    "-segment_format", "mpegts", str(ordner / "%08d.ts")], check=True, capture_output=True, timeout=20)
    return aufnahme.stuecke(ordner)


class Stuecke(unittest.TestCase):
    def setUp(self) -> None:
        self._t = tempfile.TemporaryDirectory()
        self.t = Path(self._t.name)

    def tearDown(self) -> None:
        self._t.cleanup()

    def _leere(self, anzahl: int, groesse: int = 100) -> None:
        for i in range(anzahl):
            (self.t / f"{i:08d}.ts").write_bytes(b"x" * groesse)

    def _nummern(self) -> list[int]:
        return [aufnahme.nummer(s) for s in aufnahme.stuecke(self.t)]

    def test_aufraeumen_behaelt_laenge_und_reserve(self) -> None:
        self._leere(30)
        self.assertEqual(aufnahme.aufraeumen(self.t, 15, None), 12)
        self.assertEqual(self._nummern(), list(range(12, 30)))

    def test_aufraeumen_schont_die_aufnahme(self) -> None:
        self._leere(30)
        aufnahme.aufraeumen(self.t, 15, 5)
        self.assertEqual(self._nummern(), list(range(5, 30)))

    def test_groessen(self) -> None:
        """Aus der Ordnerliste, das letzte Stück aber so, wie es gerade ist: Daran schreibt FFmpeg noch."""
        for i in range(12):
            (self.t / f"{i:08d}.ts").write_bytes(b"x" * i)
        (self.t / "ffmpeg.log").write_bytes(b"x" * 1000)
        with open(self.t / "00000012.ts", "wb", buffering=0) as f:
            f.write(b"x" * 500)
            with mock.patch.object(Path, "stat", autospec=True, side_effect=Path.stat) as stat:
                self.assertEqual([(aufnahme.nummer(s), g) for s, g in aufnahme.groessen(self.t)], [*((i, i) for i in range(12)), (12, 500)])
        self.assertEqual(stat.call_count, 1)  # unter Windows kostete jede Frage bis zu einer Millisekunde, bei 5 Minuten sind es 303
        self.assertEqual(aufnahme.belegt(self.t), 566)
        self.assertEqual((aufnahme.belegt(None), aufnahme.groessen(self.t / "weg")), (0, []))

    def test_obergrenze(self) -> None:
        self._leere(10)
        aufnahme.aufraeumen(self.t, 15, None, grenze=350)
        self.assertEqual(self._nummern(), [7, 8, 9])

    def test_nur_eigene_stuecke_zaehlen(self) -> None:
        self._leere(2)
        for name in ("00000000 - Kopie.ts", "0.txt", "x.ts", ".ts"):
            (self.t / name).write_bytes(b"x")
        self.assertEqual([aufnahme.nummer(s) for s in aufnahme.stuecke(self.t)], [0, 1])

    def test_mehr_als_acht_stellen(self) -> None:
        """Nach 99999999.ts zählt FFmpeg mit neun Stellen weiter. Als Text käme das zuerst, und der Puffer löschte nur noch das Neueste."""
        namen = [f"{n:08d}.ts" for n in range(99_999_990, 100_000_010)]
        for name in reversed(namen):
            (self.t / name).write_bytes(b"x")
        self.assertEqual([s.name for s in aufnahme.stuecke(self.t)], namen)
        self.assertEqual([s.name for s in aufnahme.stuecke(self.t, 1)], namen[-1:])
        aufnahme.aufraeumen(self.t, 10, None)
        self.assertEqual([s.name for s in aufnahme.stuecke(self.t)], namen[-(11 + aufnahme.RESERVE_STUECKE):])
        self.assertEqual(aufnahme.lueckenlos(aufnahme.stuecke(self.t)), aufnahme.stuecke(self.t))

    def test_festgehaltenes_stueck_staut_nichts(self) -> None:
        """Hält jemand das älteste offen, muss der Rest trotzdem weg: Sonst wüchse der Puffer, bis die Platte voll ist."""
        self._leere(20)
        echt = Path.unlink

        def unlink(pfad: Path, missing_ok: bool = False) -> None:
            if pfad.name == "00000000.ts":
                raise PermissionError(13, "wird von einem anderen Prozess verwendet")
            echt(pfad, missing_ok)
        with mock.patch.object(Path, "unlink", unlink):
            for erwartet in (13, 0):
                self.assertEqual(aufnahme.aufraeumen(self.t, 3, None), erwartet)
                self.assertEqual([aufnahme.nummer(s) for s in aufnahme.stuecke(self.t)], [0, *range(14, 20)])
        self.assertEqual([aufnahme.nummer(s) for s in aufnahme.lueckenlos(aufnahme.stuecke(self.t))], list(range(14, 20)))
        self.assertEqual(aufnahme.lueckenlos([]), [])

    def test_festhalten_kopiert_nur_das_letzte(self) -> None:
        self._leere(3)
        fest = aufnahme.festhalten(aufnahme.stuecke(self.t), self.t / "fest")
        self.assertEqual([os.stat(f).st_nlink for f in fest], [2, 2, 1])

    def test_gleichzeitig_zusammenfuegen(self) -> None:
        teile = mache_stuecke(self.t / "s")
        ergebnisse: list[Path] = []
        threads = [threading.Thread(target=lambda: ergebnisse.append(
            aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip"))) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(p.name for p in ergebnisse),
                         ["Clip (2).mp4", "Clip (3).mp4", "Clip (4).mp4", "Clip.mp4"])
        self.assertEqual(len(list((self.t / "ziel").iterdir())), 4)

    def test_ohne_harte_links_wird_nichts_ueberschrieben(self) -> None:
        teile = mache_stuecke(self.t / "s")
        frei = aufnahme.freier_name
        with mock.patch.object(aufnahme.os, "link", side_effect=PermissionError), \
                mock.patch.object(aufnahme, "freier_name") as name:
            def spaet(ordner: Path, stamm: str, endung: str = ".mp4") -> Path:
                ziel = frei(ordner, stamm, endung)
                if endung == ".mp4" and not (ordner / "Clip.mp4").exists():
                    ziel.write_bytes(b"fremd")  # ein anderer Clip kommt nach der Prüfung dazwischen
                return ziel
            name.side_effect = spaet
            pfad = aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
        self.assertEqual(pfad.name, "Clip (2).mp4")
        self.assertEqual((self.t / "ziel" / "Clip.mp4").read_bytes(), b"fremd")
        self.assertGreater(pfad.stat().st_size, 1000)

    def _lauf(self, name: str, bild: float, ton: float, ab: float = 0.0) -> list[Path]:
        """Jede Sekunde ein Blitz mit einem Ton. `ab`: So lange lief FFmpeg schon, bevor diese Stücke entstanden."""
        ordner = self.t / name
        ordner.mkdir()
        klang = ["-itsoffset", str(aufnahme.TONVORSPRUNG), "-f", "lavfi", "-i", f"aevalsrc='sin(2*PI*880*t)*lt(mod(t,1),0.1)*0.5':s=48000:d={ton}"] if ton else []  # wie in der Aufnahme
        ausgabe = aufnahme.stueckausgabe(ordner, bool(ton))
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                        f"color=black:s=320x180:r=30:d={bild},drawbox=c=white:t=fill:enable='lt(mod(t,1),0.1)'", *klang,
                        *aufnahme.kodieren("libx264", 30), *ausgabe[:-1], "-output_ts_offset", str(ab), ausgabe[-1]], check=True, timeout=30)
        return aufnahme.stuecke(ordner)

    @staticmethod
    def _anfaenge(pfad: Path, spur: str) -> list[float]:
        """Wann es nach mindestens 0,3 s Dunkel oder Stille hell oder laut wird."""
        if spur == "bild":
            filter_, wort = ["-an", "-vf", "blackdetect=d=0.3:pix_th=0.2"], "black_end:"
        else:
            filter_, wort = ["-vn", "-af", "silencedetect=n=-30dB:d=0.3"], "silence_end: "
        aus = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(pfad), *filter_, "-f", "null", "-"], check=True,
                             capture_output=True, text=True, timeout=30).stderr
        return [float(teil.split()[0]) for teil in aus.split(wort)[1:]]

    def test_nahtstellen(self) -> None:
        """Mehrere Läufe von FFmpeg in einer Datei: Bild und Ton bleiben zusammen, auch wenn eine der Spuren früher endete.

        Und auch, wenn FFmpeg vorher schon lange lief: Die Zeiten zählen nur bis 26,5 Stunden (`UMLAUF`) und beginnen dann wieder bei null."""
        for name, laeufe, laenge in (("gleich", ((3.5, 3.5), (2.5, 2.5)), 6), ("haenger", ((2.5, 16), (2.5, 2.5), (2.5, 2.5)), 21),
                                     ("tonkurz", ((3.5, 2.2), (2.5, 2.5)), 6), ("ohneton", ((2.5, 0), (2.5, 0)), 5),
                                     ("minuten", ((3.5, 3.5, 100), (2.5, 2.5)), 6), ("ohneton_minuten", ((2.5, 0, 100), (2.5, 0)), 5),
                                     ("tag", ((3.5, 3.5, UMLAUF - 200), (2.5, 2.5)), 6), ("umlauf", ((3.5, 3.5, UMLAUF - 2), (2.5, 2.5)), 6),
                                     ("umlauf_danach", ((1.5, 1.5), (1.5, 1.5, 100), (3.5, 3.5, UMLAUF - 2)), 6.5)):
            with self.subTest(name):
                teile, naehte = [], []
                for i, werte in enumerate(laeufe):
                    naehte.append(len(teile))
                    teile += self._lauf(f"{name}{i}", *werte)
                pfad = aufnahme.zusammenfuegen(teile, self.t / "ziel", name, naehte[1:])
                hell, laut = self._anfaenge(pfad, "bild"), self._anfaenge(pfad, "ton") if laeufe[0][1] else []
                self.assertGreaterEqual(len(hell), 4)
                self.assertAlmostEqual(hell[-1], laenge, delta=0.2)  # das Ende der Datei
                if laut:  # zu jedem Blitz gehört ein Ton, ausgenommen dort, wo keiner aufgenommen wurde
                    ohne = [h for h in hell[:-1] if min(abs(h - t) for t in laut) > 0.05]
                    # beim kurzen Ton fehlt einer, und dem ersten danach geht keine messbare Stille voraus
                    self.assertLessEqual(len(ohne), 2 if name == "tonkurz" else 0, (hell, laut))

    def test_luecke_in_demselben_lauf(self) -> None:
        """Läuft FFmpeg für eine Aufnahme weiter, während auf dem Desktop nichts in den Puffer darf, fehlt dem Clip danach die Zeit
        dazwischen. Sie darf auch nicht als Standbild darin stehen."""
        teile = self._lauf("lauf", 9, 9)
        pfad = aufnahme.zusammenfuegen(teile[:2] + teile[6:8], self.t / "ziel", "Clip", (2,))
        hell, laut = self._anfaenge(pfad, "bild"), self._anfaenge(pfad, "ton")
        self.assertAlmostEqual(hell[-1], 4, delta=0.35)
        self.assertEqual([h for h in hell[:-1] if min(abs(h - t) for t in laut) > 0.05], [])

    def test_verschiebe(self) -> None:
        """Hin und zurück ist dasselbe, auch über den Umlauf, und FFmpeg liest die neue Zeit."""
        roh = self._lauf("lauf", 1, 1)[0].read_bytes()
        um = round(UMLAUF * 90000) - 100_000
        neu = aufnahme.verschiebe(roh, um)
        self.assertEqual(aufnahme.verschiebe(neu, -um), roh)
        self.assertEqual(aufnahme.verschiebe(roh, 1 << 33), roh)
        for spur, zeit in aufnahme.anfaenge(roh).items():
            self.assertEqual(aufnahme.anfaenge(neu)[spur], (zeit + um) % (1 << 33))
        self.assertEqual((aufnahme.anfaenge(b""), aufnahme.enden(b"")), ({}, {}))
        bild = next(i for i in range(0, len(roh), 188) if roh[i + 1:i + 4:2] == b"\x41\x30")  # voller Datenträger: Mitten im Kopf ist Schluss
        for abgerissen in (100, 188 * 3 + 20, len(roh) - 100, *range(bild, bild + 30)):
            self.assertEqual(aufnahme.verschiebe(aufnahme.verschiebe(roh[:abgerissen], um), -um), roh[:abgerissen])
        zeiten = [subprocess.run(["ffmpeg", "-v", "error", "-copyts", "-f", "mpegts", "-i", "-", "-map", "0:v", "-c", "copy", "-f", "framecrc", "-"],
                                 input=daten, check=True, capture_output=True, timeout=20).stdout.splitlines()[-1].split(b",")[1] for daten in (roh, aufnahme.verschiebe(roh, 90_000))]
        self.assertEqual(int(zeiten[1]) - int(zeiten[0]), 90_000)

    def test_datentraeger_voll(self) -> None:
        """FFmpeg schließt mit einem allgemeinen Satz; erkannt werden muss der Grund davor."""
        teile = mache_stuecke(self.t / "s")
        ff = [os.sys.executable, "-c", "import sys; sys.stdin.buffer.read(); print('Error writing trailer: No space left on device\\nConversion failed!', "
              "file=sys.stderr); sys.exit(228)"]
        echt = subprocess.Popen
        with mock.patch.object(aufnahme.subprocess, "Popen", side_effect=lambda _b, **w: echt(ff, **w)), self.assertRaises(OSError) as grund:
            aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
        self.assertTrue(aufnahme.ist_voll(grund.exception))
        self.assertEqual(list((self.t / "ziel").iterdir()), [])

    def test_zu_gross_fuer_das_dateisystem(self) -> None:
        """Linux nennt den Grund. Windows meldet auf FAT32 einen vollen Datenträger, dann verrät es die Größe der halben Datei."""
        teile, echt, grenze, voll = mache_stuecke(self.t / "s"), subprocess.Popen, 3 * 1024 ** 2, "No space left on device"
        for meldung, groesse, zu_gross in (("File too large", 1000, True), (voll, grenze - 1, True), (voll, grenze - 70_000, True), (voll, 1000, False)):
            ff = [os.sys.executable, "-c", "import sys; sys.stdin.buffer.read(); open(sys.argv[1], 'wb').write(bytes(int(sys.argv[2]))); "
                  f"print('Error writing trailer: {meldung}', file=sys.stderr); sys.exit(1)"]
            with self.subTest(meldung, groesse=groesse), mock.patch.object(aufnahme, "FAT_GRENZE", grenze), \
                    mock.patch.object(aufnahme.subprocess, "Popen", side_effect=lambda b, **w: echt([*ff, b[-1], str(groesse)], **w)), \
                    self.assertRaises(OSError) as grund:
                aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
            self.assertEqual((aufnahme.ist_zu_gross(grund.exception), aufnahme.ist_voll(grund.exception)), (zu_gross, not zu_gross))
            self.assertEqual(list((self.t / "ziel").iterdir()), [])

    @unittest.skipUnless(shutil.which("prlimit"), "braucht prlimit")
    def test_ffmpeg_an_der_hoechstgroesse(self) -> None:
        """Mit einer Grenze je Datei bekommt FFmpeg unter Linux denselben Fehler wie auf FAT32 (EFBIG)."""
        teile = mache_stuecke(self.t / "s", 4)
        klein = ["env", "--ignore-signal=XFSZ", "prlimit", "--fsize=50000", *aufnahme._FF]
        with mock.patch.object(aufnahme, "_FF", klein), self.assertRaises(OSError) as grund:
            aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
        self.assertTrue(aufnahme.ist_zu_gross(grund.exception), grund.exception)

    def test_steht_auf_dem_datentraeger(self) -> None:
        """Erst der Inhalt, dann der Name. Ein Laufwerk ohne `fsync` hält nichts auf, ein Schreibfehler dabei schon."""
        teile, ziel = mache_stuecke(self.t / "s"), self.t / "ziel"
        stuecke = {"Clip.mp4": lambda: aufnahme.zusammenfuegen(teile, ziel, "Clip"), "Bild.png": lambda: aufnahme.lege_png_ab(b"png", ziel, "Bild")}
        for name, lege in stuecke.items():
            with self.subTest(name):
                with mock.patch.object(aufnahme, "sichere", side_effect=lambda p: gesehen.append((p.name, (ziel / name).exists()))):
                    gesehen: list[tuple[str, bool]] = []
                    lege()
                self.assertEqual(gesehen, [(f".{Path(name).stem}.teil", False), ("ziel", True)])
                (ziel / name).unlink()
                griff = "clipping.windows.win32.sichere_griff" if os.name == "nt" else "os.fsync"
                for nummer, winerror in ((errno.EINVAL, 1), (errno.ENOTSUP, 50)):
                    with mock.patch(griff, side_effect=OSError(nummer, "kenne ich nicht", None, winerror)):
                        lege().unlink()
                for nummer, winerror in ((errno.EIO, 1117), (errno.ENOSPC, 112)):
                    with mock.patch(griff, side_effect=OSError(nummer, "kaputt", None, winerror)), self.assertRaises(OSError) as grund:
                        lege()
                    self.assertEqual(aufnahme.ist_voll(grund.exception), nummer == errno.ENOSPC)
                    self.assertEqual(list(ziel.iterdir()), [])
                lege()  # und ohne Attrappe
                (ziel / name).unlink()
        with mock.patch.object(aufnahme, "sichere") as sichere, mock.patch.object(aufnahme, "SICHERE_JE", 1):
            stuecke["Clip.mp4"]()  # Großes schon unterwegs, sonst stünde der Puffer daneben am Ende still
        self.assertEqual([ruf.args[0].name for ruf in sichere.call_args_list], [".Clip.teil"] * 3 + ["ziel"])

    def test_ffmpeg_bricht_mitten_im_schreiben_ab(self) -> None:
        """Windows meldet eine Pipe ohne Leser als EINVAL, nicht als EPIPE. Zählen muss trotzdem, was FFmpeg dazu sagt."""
        for i in range(3):
            (self.t / f"{i:08d}.ts").write_bytes(bytes(1024 ** 2))
        echt = subprocess.Popen

        class Rohr:
            def __init__(self, rohr: Any) -> None:
                self._rohr, self.closed = rohr, False

            def write(self, _daten: bytes) -> int:
                raise OSError(errno.EINVAL, "Invalid argument")

            def close(self) -> None:
                self._rohr.close()

        def starte(code: int) -> Any:
            def f(b: list[str], **w: Any) -> Any:
                p = echt([os.sys.executable, "-c", "import sys; open(sys.argv[1], 'wb').write(b'halb'); "
                          f"print('No space left on device', file=sys.stderr); sys.exit({code})", b[-1]], **w)
                if os.name != "nt":
                    p.stdin = Rohr(p.stdin)
                return p
            return f
        teile = aufnahme.stuecke(self.t)
        with mock.patch.object(aufnahme.subprocess, "Popen", side_effect=starte(228)), self.assertRaises(OSError) as grund:
            aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
        self.assertTrue(aufnahme.ist_voll(grund.exception), grund.exception)
        # ohne Fehler geendet, aber nicht alles gelesen: Das ist kein fertiger Clip
        with mock.patch.object(aufnahme.subprocess, "Popen", side_effect=starte(0)), self.assertRaises(OSError):
            aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
        self.assertEqual(list((self.t / "ziel").iterdir()), [])

    def test_angekuendigter_ton_blieb_aus(self) -> None:
        """Endet der Tonserver, schreibt FFmpeg weiter Stücke mit leeren Tonspuren. Daraus wurde keine Datei, der Clip war verloren."""
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4", "-f", "lavfi", "-i", "sine=d=1",
                        *aufnahme.kodieren("libx264", 30), *aufnahme.stueckausgabe(self.t, True)], check=True, timeout=30)
        teile = aufnahme.stuecke(self.t)
        self.assertEqual([aufnahme.zaehle_ton(s) for s in teile], [1] * 4)
        for name, auswahl, spuren in (("ohne", teile[2:], ["Video"]), ("halb", teile, ["Video", "Audio"])):
            pfad = aufnahme.zusammenfuegen(auswahl, self.t / "ziel", name)
            aus = subprocess.run(["ffmpeg", "-nostdin", "-i", str(pfad)], capture_output=True, stdin=subprocess.DEVNULL, timeout=20).stderr
            self.assertEqual([z.split(b": ")[1].decode() for z in aus.splitlines() if z.strip().startswith(b"Stream #")], spuren)

    def test_abschnitt_endet_mitten_im_ton(self) -> None:
        """So hinterlässt ihn ein hart beendetes FFmpeg, etwa nach dem Ruhezustand oder einem Absturz."""
        ordner = self.t / "lauf"
        ordner.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2", "-f", "lavfi", "-i",
                        "sine=d=2:r=48000", *aufnahme.kodieren("libx264", 30), *aufnahme.stueckausgabe(ordner, True)], check=True, timeout=30)
        erstes, zweites = aufnahme.stuecke(ordner)[:2]
        roh = erstes.read_bytes()
        toene = [i for i in range(0, len(roh), 188) if roh[i + 1:i + 3] == b"\x41\x01"]  # hier beginnt je ein Tonpaket
        self.assertGreater(len(toene), 2)
        for i, stelle in enumerate(toene):
            for pakete in (3, 6):
                with self.subTest(stelle=stelle, pakete=pakete):
                    erstes.write_bytes(roh[:stelle + pakete * 188])
                    pfad = aufnahme.zusammenfuegen([erstes, erstes, zweites], self.t / "ziel", f"{i} {pakete}", (1,))
                    self.assertGreater(pfad.stat().st_size, 1000)

    def test_abschnitt_endet_mitten_im_bild(self) -> None:
        """Der Rest eines halben Bildes gäbe an der Naht einen sichtbaren Fehler."""
        ordner = self.t / "lauf"
        ordner.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2,noise=alls=30:allf=t", "-f", "lavfi",
                        "-i", "sine=d=2:r=48000", *aufnahme.kodieren("libx264", 30), *aufnahme.stueckausgabe(ordner, True)], check=True, timeout=30)
        erstes, zweites = aufnahme.stuecke(ordner)[:2]
        roh = erstes.read_bytes()
        bilder = [i for i in range(0, len(roh), 188) if roh[i + 1:i + 3] == b"\x41\x00"]
        for i in (3, 10, 20):
            with self.subTest(bild=i):
                halb = roh[:(bilder[i] + bilder[i + 1]) // 2]
                self.assertEqual(len(aufnahme.ohne_angefangenes(halb)) % 188, 0)
                erstes.write_bytes(halb)
                pfad = aufnahme.zusammenfuegen([erstes, zweites], self.t / "ziel", str(i), (1,))
                lesen = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(pfad), "-f", "null", "-"], capture_output=True, timeout=30)
                self.assertEqual(lesen.stderr, b"")
        ganz = aufnahme.ohne_angefangenes(roh)  # von einem sauber beendeten fehlt nur das letzte Bild, der Ton bleibt
        self.assertEqual(ganz, b"".join(p for p in (roh[i:i + 188] for i in range(0, len(roh), 188))
                                        if roh.find(p) < bilder[-1] or (p[1] & 0x1F) << 8 | p[2] != 0x100))

    def test_gerettete_aufnahme_endet_mitten_im_ton(self) -> None:
        """Nach einem Absturz ist oft nur das letzte Stück angerissen, eine Naht gibt es dann nicht."""
        ordner = self.t / "lauf"
        ordner.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2", "-f", "lavfi", "-i",
                        "sine=d=2:r=48000", *aufnahme.kodieren("libx264", 30), *aufnahme.stueckausgabe(ordner, True)], check=True, timeout=30)
        erstes, zweites = aufnahme.stuecke(ordner)[:2]
        roh = zweites.read_bytes()
        toene = [i for i in range(0, len(roh), 188) if roh[i + 1:i + 3] == b"\x41\x01"]
        self.assertGreater(len(toene), 2)
        for i, stelle in enumerate(toene):
            for pakete in (1, 3, 6):
                with self.subTest(stelle=stelle, pakete=pakete):
                    zweites.write_bytes(roh[:stelle + pakete * 188])
                    self.assertGreater(aufnahme.zusammenfuegen([erstes, zweites], self.t / "ziel", f"{i} {pakete}").stat().st_size, 1000)

    def test_prozentzeichen_im_pfad(self) -> None:
        """Der Puffer liegt im Ordner des Kontos, und dessen Name darf unter Windows ein Prozentzeichen enthalten."""
        ordner = self.t / "100%d %"
        ordner.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2",
                        *aufnahme.kodieren("libx264", 30), *aufnahme.stueckausgabe(ordner, False)], check=True, timeout=30)
        self.assertEqual([s.name for s in aufnahme.stuecke(ordner)], ["00000000.ts", "00000001.ts"])

    def test_teildatei_wird_festgehalten(self) -> None:
        """Unter Windows hält manchmal ein Virenscanner die Teildatei offen: Der fertige Clip gilt trotzdem als gespeichert."""
        teile, echt, versuche = mache_stuecke(self.t / "s"), Path.unlink, []

        def unlink(pfad: Path, missing_ok: bool = False) -> None:
            if pfad.suffix == ".teil" and len(versuche) < 3:
                versuche.append(pfad)
                raise PermissionError(13, "wird von einem anderen Prozess verwendet")
            echt(pfad, missing_ok=missing_ok)
        with mock.patch.object(Path, "unlink", unlink):
            pfad = aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
        self.assertEqual(list((self.t / "ziel").iterdir()), [pfad])

    def test_ohne_harte_links_bleibt_keine_leere_datei(self) -> None:
        teile = mache_stuecke(self.t / "s")
        with mock.patch.object(aufnahme.os, "link", side_effect=PermissionError), \
                mock.patch.object(aufnahme.os, "replace", side_effect=PermissionError), self.assertRaises(PermissionError):
            aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip")
        self.assertEqual(list((self.t / "ziel").iterdir()), [])

    def test_kaputte_stuecke_hinterlassen_nichts(self) -> None:
        self._leere(2)
        with self.assertRaises(RuntimeError):
            aufnahme.zusammenfuegen(aufnahme.stuecke(self.t), self.t / "ziel", "Clip")
        self.assertEqual(list((self.t / "ziel").iterdir()), [])


class NeuestesBild(unittest.TestCase):
    def setUp(self) -> None:
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.t = Path(ordner.name)

    def punkte(self, eingabe: list[str], daten: bytes = b"", filter_: str = "null") -> bytes:
        return subprocess.run(["ffmpeg", "-v", "error", *eingabe, "-vf", filter_ + ",format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-"],
                              input=daten, check=True, capture_output=True, timeout=20).stdout

    def test_das_letzte_ganze_bild(self) -> None:
        """Auch wenn das Stück gerade noch wächst: nie ein halbes Bild und nie eines von früher."""
        teile = mache_stuecke(self.t)
        roh = teile[1].read_bytes()
        anfaenge = [i for i in range(0, len(roh), 188) if roh[i + 1:i + 3] == b"\x41\x00"]
        self.assertEqual(len(anfaenge), 30)
        ganz = self.t / "ganz"
        ganz.write_bytes(roh)
        for laenge, bild in ((len(roh), 28), (anfaenge[10] + 188, 9), (anfaenge[11] - 100, 9), (anfaenge[1] + 188, 0)):
            teile[1].write_bytes(roh[:laenge])
            daten = aufnahme.bis_zum_neuesten_bild(teile)
            assert daten is not None
            self.assertEqual(daten[1], bild + 1)
            png = aufnahme.als_png(*daten)
            self.assertEqual(self.punkte(["-f", "png_pipe", "-i", "-"], png), self.punkte(["-i", str(ganz)], filter_=f"select=eq(n\\,{bild})"), bild)

    def test_stueck_gerade_erst_begonnen(self) -> None:
        teile = mache_stuecke(self.t)
        for inhalt in (b"", teile[1].read_bytes()[:188 * 4]):
            teile[1].write_bytes(inhalt)
            self.assertEqual((aufnahme.bis_zum_neuesten_bild(teile) or (b"", 0))[1], 30)
        self.assertIsNone(aufnahme.bis_zum_neuesten_bild(teile[1:]))
        self.assertIsNone(aufnahme.bis_zum_neuesten_bild([]))

    def test_unlesbares(self) -> None:
        with self.assertRaises(RuntimeError):
            aufnahme.als_png(b"x" * 1880, 1)

    def test_ueberschreibt_nichts(self) -> None:
        ziel = self.t / "neu"
        self.assertEqual([aufnahme.lege_png_ab(b"%d" % i, ziel, "Bild").name for i in range(2)], ["Bild.png", "Bild (2).png"])
        self.assertEqual({p.name: p.read_bytes() for p in ziel.iterdir()}, {"Bild.png": b"0", "Bild (2).png": b"1"})


class Befehl(unittest.TestCase):
    def test_zielmass(self) -> None:
        self.assertEqual(aufnahme.zielmass(Flaeche(0, 0, 2560, 1440), "1080"), (1920, 1080))
        self.assertIsNone(aufnahme.zielmass(Flaeche(0, 0, 800, 600), "1080"))
        self.assertIsNone(aufnahme.zielmass(Flaeche(0, 0, 2560, 1440), "original"))
        # Schmale Streifen: NVENC nimmt H.264 erst ab 145 x 49 Bildpunkten
        self.assertEqual(aufnahme.zielmass(Flaeche(0, 0, 200, 1440), "720"), (160, 1152))
        self.assertEqual(aufnahme.zielmass(Flaeche(0, 0, 3840, 120), "720"), (2880, 90))
        self.assertIsNone(aufnahme.zielmass(Flaeche(0, 0, 160, 2160), "720"))
        for breite in range(160, 5200, 238):
            for hoehe in range(90, 2900, 134):
                b, h = aufnahme.zielmass(Flaeche(0, 0, breite, hoehe), "720") or (breite, hoehe)
                self.assertTrue(b % 2 == h % 2 == 0 and b >= 160 and h >= 90, (breite, hoehe, b, h))
                self.assertLess(abs(b / breite - h / hoehe), 0.02)

    def test_puffer_befehl(self) -> None:
        e = {**VORGABEN, "mikrofon": True, "aufloesung": "720"}
        befehl = aufnahme.puffer_befehl(e, Flaeche(10, 20, 2560, 1440), Path("/x"), True)
        text = " ".join(befehl)
        for stueck in ("-f x11grab", "+10,20", "@DEFAULT_MONITOR@", "@DEFAULT_SOURCE@", "amix", "h264_nvenc",
                       "scale_cuda=1280:720", "flush_packets=1"):
            self.assertIn(stueck, text)
        self.assertNotIn("yuv420p", text)
        self.assertEqual(text.count("-fragment_size 3840 -i @DEFAULT_"), 2)
        ohne = aufnahme.puffer_befehl({**e, "ton": False, "mikrofon": False}, Flaeche(0, 0, 320, 180), Path("/x"), False)
        self.assertNotIn("pulse", ohne)

    def test_ton_behaelt_seinen_abstand_zum_bild(self) -> None:
        """Vor jedem Toneingang, aber nur bei echtem Bild: Ein künstliches zählt nicht nach derselben Uhr."""
        e, flaeche = {**VORGABEN, "ton": True, "mikrofon": True}, Flaeche(0, 0, 320, 180)
        for bild, isync, anzahl in ((None, True, 2), (None, False, 0), (["-f", "lavfi", "-i", "testsrc2"], True, 0)):
            befehl = aufnahme.puffer_befehl(e, flaeche, Path("/x"), False, bild, isync)
            stellen = [i for i, teil in enumerate(befehl) if teil == "-isync"]
            self.assertEqual(len(stellen), anzahl)
            for i in stellen:
                self.assertEqual((befehl[i + 1], befehl[befehl.index("-i", i) - 3]), ("0", "pulse"))

    def test_warteschlange_nur_wo_ffmpeg_sie_annimmt(self) -> None:
        """FFmpeg 9.1 bricht an ihr vor einer Eingabe ab, und unter Linux nähme Clipsel gar nichts mehr auf."""
        e, flaeche = {**VORGABEN, "ton": True, "mikrofon": True}, Flaeche(0, 0, 320, 180)
        for geht, anzahl in ((True, 3), (False, 0)):
            self.assertEqual(aufnahme.puffer_befehl(e, flaeche, Path("/x"), False, warteschlange=geht).count("-thread_queue_size"), anzahl)
        alt, neu = b"from the demuxer", b"per stream on the muxer"
        for hilfe, geht in ((b"-re\n-thread_queue_size  set the maximum number of queued packets " + alt + b"\n", True),
                            (b"-re\r\n-thread_queue_size  set the maximum number of queued packets " + neu + b"\r\n", False), (b"", True)):
            with mock.patch.object(aufnahme, "_hilfe", return_value=hilfe):
                self.assertEqual(aufnahme.warteschlange_da(), geht)
        lauf = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-thread_queue_size", "64", "-f", "lavfi", "-i", "color=d=0.1", "-f", "null", "-"],
                              capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
        self.assertEqual(lauf.returncode == 0, aufnahme.warteschlange_da())  # das FFmpeg, das hier wirklich liegt

    def test_qualitaet(self) -> None:
        self.assertEqual(" ".join(aufnahme.kodieren("h264_nvenc", 60)),  # die Vorgabe bleibt, wie sie immer war
                         "-c:v h264_nvenc -preset p4 -rc vbr -cq 23 -b:v 0 -maxrate 50M -bufsize 100M -g 60 -bf 0 -fps_mode cfr -r 60")
        self.assertIn("-b:v 25M -maxrate 50M", " ".join(aufnahme.kodieren("h264_amf", 60)))
        self.assertIn("-crf 23 ", " ".join(aufnahme.kodieren("libx264", 60)))
        for kodierer in ("h264_nvenc", "h264_amf", "h264_qsv", "libx264"):
            befehle = {q: aufnahme.kodieren(kodierer, 60, q) for q in ("klein", "mittel", "hoch")}
            self.assertEqual(len({" ".join(b) for b in befehle.values()}), 3, kodierer)
            self.assertIn("80M", befehle["hoch"])
        flaeche = Flaeche(0, 0, 1920, 1080)
        self.assertIn("28", aufnahme.puffer_befehl({**VORGABEN, "qualitaet": "klein"}, flaeche, Path("/x"), True))

    def test_puffergrenze(self) -> None:
        for laenge in (15, 30, 60, 120, 300):
            for q, rate in aufnahme.HOECHSTRATE.items():
                self.assertGreater(aufnahme.puffergrenze(laenge, q), rate * 1e6 / 8 * (laenge + 1))
        self.assertEqual(aufnahme.puffergrenze(300, "mittel"), aufnahme.GRENZE_BYTES)
        self.assertGreater(aufnahme.puffergrenze(300, "hoch"), 3e9)
    def test_lautstaerke_und_mikrofon(self) -> None:
        def filter_und_quellen(**werte) -> tuple[str, list[str]]:
            befehl = aufnahme.puffer_befehl({**VORGABEN, **werte}, Flaeche(0, 0, 320, 180), Path("/x"), False)
            return (befehl[befehl.index("-filter_complex") + 1] if "-filter_complex" in befehl else "",
                    [befehl[i + 4] for i, teil in enumerate(befehl) if teil == "pulse"])
        monitor, mikrofon = "@DEFAULT_MONITOR@", "@DEFAULT_SOURCE@"
        self.assertEqual(filter_und_quellen(), ("[1:a]asetpts=PTS+0.3/TB[ton]", [monitor]))
        # bei 100 Prozent ohne Begrenzer
        self.assertEqual(filter_und_quellen(mikrofon=True)[1], [monitor, mikrofon])
        self.assertIn("[ton0][ton1]amix=inputs=2:normalize=0:weights=1 1[ton];", filter_und_quellen(mikrofon=True)[0])
        self.assertEqual(filter_und_quellen(mikrofon=True, mikrofon_geraet="usb")[1], [monitor, "usb"])
        self.assertEqual(filter_und_quellen(ton_laut=50)[0], "[1:a]asetpts=PTS+0.3/TB,volume=0.5,alimiter=level=0:limit=1[ton]")
        self.assertIn("amix=inputs=2:normalize=0:weights=1 2,alimiter=level=0:limit=1[ton]", filter_und_quellen(mikrofon=True, mikrofon_laut=200)[0])

    def test_rauschfilter_nur_fuer_das_mikrofon(self) -> None:
        def filter_(**werte: Any) -> str:
            befehl = aufnahme.puffer_befehl({**VORGABEN, "rauschfilter": True, **werte}, Flaeche(0, 0, 320, 180), Path("/x"), False)
            return befehl[befehl.index("-filter_complex") + 1]
        rein = aufnahme.rauschfilter()
        with mock.patch.object(aufnahme, "rauschfilter_da", return_value=True) as da:
            self.assertEqual(filter_(), "[1:a]asetpts=PTS+0.3/TB[ton]")  # kein Mikrofon: niemand fragt nach dem Filter
            da.assert_not_called()
            self.assertEqual(filter_(ton=False, mikrofon=True, mikrofon_laut=50), f"[1:a]asetpts=PTS+0.3/TB,{rein},volume=0.5,alimiter=level=0:limit=1[ton]")
            beide = filter_(mikrofon=True)
            self.assertEqual(beide.count("arnndn"), 1)
            self.assertIn(f"[2:a]asetpts=PTS+0.3/TB,{aufnahme.GLEICHLAUF},{rein},asplit=3", beide)
            self.assertEqual(filter_(mikrofon=True, rauschfilter=False), beide.replace(f",{rein}", ""))
            da.return_value = False  # dann lieber mit Rauschen als gar nicht
            self.assertEqual(filter_(mikrofon=True), beide.replace(f",{rein}", ""))

    def test_rauschfilter_fehlt_oder_liegt_an_schwierigem_ort(self) -> None:
        if not aufnahme.rauschfilter_da():
            self.skipTest("FFmpeg ohne arnndn")
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t) / ("a b,[c];'d' ü Ł%1" if sys.platform == "win32" else "a b:c,'d'[e];f\\g\"h=%1 ü")
            ordner.mkdir()
            modell = ordner / "m.rnnn"
            shutil.copyfile(aufnahme.MODELL, modell)
            with mock.patch.object(aufnahme, "MODELL", modell):
                self.assertTrue(aufnahme.rauschfilter_da())
                befehl = [*aufnahme.tonteil(0, [100], rein=aufnahme.rauschfilter()), "-f", "null", "-"]  # derselbe Pfad auch hier
                subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "anullsrc=d=0.1", *befehl], check=True, timeout=20)
                with self.assertLogs(aufnahme._log, "WARNING"):
                    modell.write_text("kein Modell")
                    self.assertFalse(aufnahme.rauschfilter_da())
                    modell.unlink()
                    self.assertFalse(aufnahme.rauschfilter_da())
                    with mock.patch.dict(os.environ, PATH=t):
                        self.assertFalse(aufnahme.rauschfilter_da())

    def test_filter_begrenzt(self) -> None:
        """Zwei laute Töne: FFmpeg versteht die Kette, und das Ergebnis bleibt unter der Grenze, ohne platt zu sein."""
        ton = ["-f", "lavfi", "-i", "sine=f=300:d=1:r=48000,volume=16dB,aformat=channel_layouts=stereo"]
        roh = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *ton, *ton, *aufnahme.tonteil(0, [200, 200]), "-f", "f32le", "-"],
                             check=True, capture_output=True, timeout=20).stdout
        werte = memoryview(roh).cast("f")
        self.assertLessEqual(max(werte), 1.001)
        self.assertGreater(max(werte), 0.9)
        self.assertLess(sum(w > 0.99 for w in werte) / len(werte), 0.15)  # abgeschnitten wäre es fast die Hälfte


class Farben(unittest.TestCase):
    """Sagt die Aufnahme, wie ihre Farben gerechnet sind, und stimmt das auch? Ohne Angabe raten Browser falsch."""
    ORANGE = (255, 90, 77)

    def setUp(self) -> None:
        self._t = tempfile.TemporaryDirectory()
        self.t = Path(self._t.name)
        self.addCleanup(self._t.cleanup)

    def nimm_auf(self, name: str, nvenc: bool = False, angaben: bool = True, **werte: Any) -> list[Path]:
        """Der echte Befehl, nur kommt das Bild nicht vom Bildschirm. Wie bei x11grab ist es RGB ohne jede Angabe."""
        (self.t / name).mkdir()
        bild = ["-f", "lavfi", "-i", "color=0x{:02x}{:02x}{:02x}:s=1280x720:r=30:d=2,format=bgr0".format(*self.ORANGE)]
        befehl = aufnahme.puffer_befehl({**VORGABEN, "ton": False, "fps": 30, **werte}, Flaeche(0, 0, 1920, 1080), self.t / name, nvenc, bild)
        if not angaben:  # so nahm Clipsel bis 0.15 auf
            i = befehl.index("-vf")
            del befehl[i:i + 2]
        subprocess.run(befehl, check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        return aufnahme.stuecke(self.t / name)

    def yuv(self, pfad: Path, zeit: float = 0.5) -> tuple[int, ...]:
        """Die Werte, wie sie in der Datei stehen, ohne jede Umrechnung."""
        roh = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(pfad), "-ss", str(zeit), "-frames:v", "1", "-vf", "crop=2:2", "-f", "rawvideo", "-"],
                             check=True, capture_output=True, timeout=30).stdout
        return roh[0], roh[4], roh[5]

    def pruefe(self, pfad: Path) -> None:
        text = umwandler._frage(["-i", str(pfad)])
        self.assertRegex(text, r"yuv420p\(tv, bt470bg/bt709/iec61966-2-1[,)]")
        for ist, soll in zip(self.yuv(pfad), (134, 98, 201)):  # dieses Orange nach BT.601; nach BT.709 wären es 123, 106 und 201
            self.assertAlmostEqual(ist, soll, delta=2)

    def test_angaben_passen_zur_rechnung(self) -> None:
        for nvenc in (False, True):
            if nvenc and not aufnahme.nvenc_da():
                continue
            for aufloesung in ("original", "720"):
                with self.subTest(nvenc=nvenc, aufloesung=aufloesung):
                    teile = self.nimm_auf(f"{nvenc}{aufloesung}", nvenc, aufloesung=aufloesung)
                    self.pruefe(teile[0])
                    self.pruefe(aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip"))

    def test_mit_einer_alten_aufnahme_in_einer_datei(self) -> None:
        """Davor oder dahinter Stücke ohne Angaben, zusammengeklebt ohne neu zu kodieren: Jedes Bild bleibt, wie es war."""
        alt, neu = self.nimm_auf("alt", angaben=False), self.nimm_auf("neu")
        self.assertNotIn("bt470bg", umwandler._frage(["-i", str(alt[0])]))
        for name, teile in (("altneu", [*alt, *neu]), ("neualt", [*neu, *alt])):
            with self.subTest(name):
                pfad = aufnahme.zusammenfuegen(teile, self.t / "ziel", name, naehte=[2])
                bilder = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(pfad), "-f", "framemd5", "-"], check=True,
                                        capture_output=True, text=True, timeout=30).stdout.splitlines()
                self.assertGreaterEqual(len([z for z in bilder if z[:1] != "#"]), 118)
                for zeit in (0.5, 3.5):
                    self.assertEqual(self.yuv(pfad, zeit), self.yuv(neu[0]))


class Proben(unittest.TestCase):
    def test_haengende_probe_haelt_niemanden_auf(self) -> None:
        """Hängt FFmpeg im Grafiktreiber, endet es nach dem Abbrechen nicht gleich und hält seine Ausgabe offen. Hier tut das ein Enkel."""
        enkel = "import time; time.sleep(8)"
        kind = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {enkel!r}]); time.sleep(8)"
        beginn = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            prozess.probiere([sys.executable, "-c", kind], 1.5)
        self.assertLess(time.monotonic() - beginn, 6)

        class Haenger(subprocess.Popen):
            kill = mock.Mock()  # auch das System beendet es erst später

            def wait(self, timeout=None):
                if timeout is None:
                    raise AssertionError("wartet ohne Grenze")
                raise subprocess.TimeoutExpired("ffmpeg", timeout)
        haengt: list[Any] = []
        with mock.patch.object(prozess.subprocess, "Popen", Haenger), mock.patch.object(prozess, "_unbeendbar", haengt), \
                self.assertLogs(prozess._log, "ERROR"), self.assertRaises(subprocess.TimeoutExpired):
            prozess.probiere([sys.executable, "-c", ""], 0.1)
        Haenger.kill.assert_called_once_with()
        subprocess.Popen.wait(haengt[0], 20)

    def test_meldungen_und_code(self) -> None:
        lauf = prozess.probiere([sys.executable, "-c", "import sys; print('nichts'); sys.stderr.write('kein Treiber'); sys.exit(3)"], 20)
        self.assertEqual((lauf.returncode, lauf.stderr), (3, b"kein Treiber"))
        with self.assertRaises(OSError):
            prozess.probiere(["gibt-es-nicht-clipsel"], 1)


if __name__ == "__main__":
    unittest.main()

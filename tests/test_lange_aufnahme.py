"""Stundenlange Aufnahmen: Ihr Ende hält den Motor nicht auf, nach einem Absturz fehlt nichts, und das Speichern zeigt, wie weit es ist."""
import errno
import os
import shutil
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Callable, Optional
from unittest import mock

from clipping import aufnahme
from clipping import motor as motormodul
from clipping.abschnitte import vollstaendig
from clipping.flaeche import Flaeche
from tests import test_motor as basis
from tests.test_aufnahme import mache_stuecke

LANG = 700  # Stücke; mehr als der Puffer je hält


class Gestellt(unittest.TestCase):
    """Der Motor mit gedachter Zeit und ohne FFmpeg."""

    setUp, stelle_uhr, stueck = basis.Waechter.setUp, basis.Waechter.stelle_uhr, basis.Waechter.stueck

    def nimm_auf(self, stuecke: int) -> None:
        """Jede Sekunde ein Stück und eine Runde."""
        with mock.patch.object(self.m, "_frei", return_value=10 ** 12):
            if self.m._aufnahme is None:
                self.stueck()
                self.m._beginne_aufnahme()
            for _ in range(stuecke):
                self.stueck()
                self.m._runde()

    def neues_ffmpeg(self) -> None:
        self.m._brich_ab("")
        self.nummer = -1
        self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))

    def beende(self) -> list[tuple[Any, ...]]:
        with mock.patch.object(self.m, "_speichere") as speichere:
            self.m._beende_aufnahme()
        return [self.gelesen(ruf) for ruf in speichere.call_args_list]

    @staticmethod
    def gelesen(ruf: Any) -> tuple[list[int], list[int]]:
        """(Nummern der Stücke, die noch da sind, Nähte), wie sie der Speicher-Thread liest."""
        teile, naehte = vollstaendig(ruf.args[1], ruf.args[6], ruf.args[10])
        return [aufnahme.nummer(s) for s in teile if s.exists()], list(naehte)

    def nach_absturz(self, puffer: Path) -> list[tuple[list[int], list[int]]]:
        """Was der nächste Start speichert, wenn das Programm mit diesem Stand des Puffers gestorben ist."""
        m = motormodul.Motor(self.e, lambda *_: None, puffer, basis.BILD)
        with mock.patch.object(m, "_speichere") as speichere:
            m._beginne()
            for thread in list(m._speicher):
                thread.join()
        # was nicht gespeichert wird, ist weg
        quellen = [q for ruf in speichere.call_args_list for q in ruf.args[2]]
        self.assertEqual(sorted(puffer.iterdir()), sorted(quellen))
        self.assertTrue(all(ruf.args[0] == "aufnahme" for ruf in speichere.call_args_list))
        return [self.gelesen(ruf) for ruf in speichere.call_args_list]

    def test_das_ende_haelt_niemanden_auf(self) -> None:
        """Jeder Schritt am Ende kostet so viel wie bei einer kurzen Aufnahme: Bei 28 800 Stücken stand der Motor sonst zweimal zwei Sekunden."""
        self.nimm_auf(LANG)
        zaehler = [0]

        def zaehle(f: Callable[..., Any]) -> Callable[..., Any]:
            def g(*werte: Any, **mehr: Any) -> Any:
                zaehler[0] += 1
                return f(*werte, **mehr)
            return g
        with mock.patch.object(os, "link", zaehle(os.link)), mock.patch.object(os, "replace", zaehle(os.replace)), \
                mock.patch.object(Path, "unlink", zaehle(Path.unlink)), mock.patch.object(Path, "stat", zaehle(Path.stat)), \
                mock.patch.object(self.m, "_frei", return_value=10 ** 12), mock.patch.object(self.m, "_speichere") as speichere:
            for schritt in (self.m._beende_aufnahme, self.m._runde, self.m._runde):
                zaehler[0] = 0
                schritt()
                self.assertLess(zaehler[0], 6 * self.e["laenge"], schritt.__name__)
        self.assertEqual(self.gelesen(speichere.call_args), (list(range(LANG + 1)), []))
        self.assertLess(len(aufnahme.stuecke(self.m._ordner)), self.e["laenge"] + 5)

    def test_unterbrechung_haelt_niemanden_auf(self) -> None:
        self.nimm_auf(LANG)
        with mock.patch.object(Path, "stat", autospec=True, side_effect=Path.stat) as stat:
            self.neues_ffmpeg()
        self.assertLess(stat.call_count, 6 * self.e["laenge"])
        self.nimm_auf(60)
        self.assertEqual(self.beende(), [([*range(LANG + 1), *range(60)], [LANG + 1])])

    def test_clip_neben_einer_langen_aufnahme(self) -> None:
        self.nimm_auf(100)
        with mock.patch.object(self.m, "_speichere") as speichere:
            self.m._bearbeite("clip", (None, 0.0, motormodul.ohne_programm, 0))
            self.m._faellige_clips(float("inf"))
        self.assertEqual(self.gelesen(speichere.call_args), (list(range(100 - self.e["laenge"], 101)), []))

    def test_zwei_aufnahmen_nacheinander(self) -> None:
        self.nimm_auf(60)
        with mock.patch.object(self.m, "_speichere") as speichere:
            self.m._beende_aufnahme()
            with mock.patch.object(self.m, "_frei", return_value=10 ** 12):
                self.m._beginne_aufnahme()
            self.nimm_auf(60)
            self.m._beende_aufnahme()
        erste, zweite = speichere.call_args_list
        self.assertEqual([self.gelesen(erste)[0], self.gelesen(zweite)[0]], [list(range(61)), list(range(60, 121))])
        self.assertFalse(set(erste.args[2]) & set(zweite.args[2]))  # keine löscht der anderen etwas weg

    def test_absturz_an_jeder_stelle(self) -> None:
        """Beim Umziehen, bei einer Unterbrechung und am Ende: Der nächste Start hat jedes Stück genau einmal und in einer Datei."""
        self.assertTrue(self.e.setze("laenge", 15))
        staende: list[tuple[Path, list[int]]] = []
        davor: list[int] = []

        def kopiere(von: Any, nach: Any, **_: Any) -> None:
            Path(nach).write_bytes(Path(von).read_bytes())

        def merke() -> None:  # so sähe der Puffer aus, wenn das Programm jetzt weg wäre
            ziel = self.m._puffer.parent / f"stand{len(staende)}"
            shutil.copytree(self.m._puffer, ziel, copy_function=kopiere)
            staende.append((ziel, davor + list(range(self.nummer + 1))))

        def zwischen(f: Callable[..., Any]) -> Callable[..., Any]:
            def g(*werte: Any, **mehr: Any) -> Any:
                merke()
                wert = f(*werte, **mehr)
                merke()
                return wert
            return g

        def halb(von: Path, nach: Path) -> None:
            Path(nach).write_bytes(b"")
            merke()
            kopiere(von, nach)
            merke()
        self.nimm_auf(16)
        with mock.patch.object(os, "replace", zwischen(os.replace)), mock.patch.object(os, "link", zwischen(os.link)), \
                mock.patch.object(shutil, "copyfile", halb):
            self.nimm_auf(5)
            self.m._brich_ab("")
            merke()
            davor = list(range(self.nummer + 1))
            self.nummer = -1
            self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
            self.nimm_auf(20)
            self.beende()
            merke()
        self.assertGreater(len(staende), 60)
        for n, (stand, soll) in enumerate(staende):
            with self.subTest(n):
                self.assertEqual([nummern for nummern, _ in self.nach_absturz(stand)], [soll])

    def test_am_ende_ist_kein_platz(self) -> None:
        """Die letzten Stücke lassen sich nicht festhalten, nachdem einige schon in der Ablage liegen: Nichts fehlt, nichts ist doppelt."""
        self.nimm_auf(60)

        def voll(von: Path, nach: Path) -> None:
            Path(nach).write_bytes(b"")
            raise OSError(errno.ENOSPC, "voll")
        with mock.patch.object(shutil, "copyfile", voll), self.assertLogs(motormodul._log, "ERROR"):
            self.assertEqual(self.beende(), [(list(range(61)), [])])

    def test_ohne_eigenen_ordner(self) -> None:
        with mock.patch.object(Path, "mkdir", side_effect=OSError(errno.EIO, "kaputt")), self.assertLogs(motormodul._log, "WARNING") as log:
            self.nimm_auf(60)
        self.assertEqual(len(log.records), 1)  # nicht jede Sekunde
        self.assertEqual(self.beende(), [(list(range(61)), [])])

    def test_festgehaltenes_stueck(self) -> None:
        """Unter Windows sieht sich gerade jemand eines an: Es bleibt im Puffer liegen und steht trotzdem an seinem Platz."""
        echt = os.replace

        def replace(von: Path, nach: Path) -> None:
            if Path(von).name == aufnahme.stueckname(7):
                raise PermissionError(13, "wird von einem anderen Prozess verwendet")
            echt(von, nach)
        with mock.patch.object(os, "replace", replace):
            self.nimm_auf(60)
        self.assertEqual(aufnahme.nummer(aufnahme.stuecke(self.m._ordner)[0]), 7)
        self.assertEqual(self.beende(), [(list(range(61)), [])])

    def test_unlesbare_ablage_gilt_nicht_als_leer(self) -> None:
        """Sonst entstünde ein kurzer Clip, und danach verschwänden die Stücke."""
        self.nimm_auf(60)
        ablage = self.m._ablage
        with mock.patch.object(self.m, "_speichere") as speichere:
            self.m._beende_aufnahme()
        shutil.rmtree(ablage)
        with self.assertRaises(OSError):
            self.gelesen(speichere.call_args)

    def test_andere_clip_laenge_mittendrin(self) -> None:
        """Von fünf Minuten auf 15 Sekunden: Auch das verteilt sich."""
        self.assertTrue(self.e.setze("laenge", 300))
        self.nimm_auf(310)
        self.assertTrue(self.e.setze("laenge", 15))
        for uebrig in (211, 112, 18, 18):
            self.nimm_auf(1)
            self.assertAlmostEqual(len(aufnahme.stuecke(self.m._ordner)), uebrig, delta=8)
        self.assertEqual(self.beende(), [(list(range(315)), [])])

    def test_laengere_clips_mittendrin(self) -> None:
        """Die Anzeige zählt nur, was noch im Puffer ist: Ein Clip von fünf Minuten hätte jetzt 33 Sekunden."""
        self.assertTrue(self.e.setze("laenge", 30))
        self.nimm_auf(200)
        self.assertTrue(self.e.setze("laenge", 300))
        self.nimm_auf(1)
        da = len(aufnahme.stuecke(self.m._ordner))
        self.assertLess(da, 40)
        self.assertEqual(self.m._zustand()["gefuellt"], da - 1)
        self.assertEqual(self.beende(), [(list(range(202)), [])])

    def test_ohne_marke_verschwindet_nichts(self) -> None:
        """Lässt sie sich beim Fortsetzen nicht schreiben, hält der Puffer den Abschnitt nach der nächsten Unterbrechung nicht für seinen."""
        self.nimm_auf(20)
        with mock.patch.object(motormodul, "_versetze", side_effect=PermissionError(13, "hält jemand fest")), \
                self.assertLogs(motormodul._log, "ERROR"):
            self.neues_ffmpeg()
        self.nimm_auf(10)
        self.neues_ffmpeg()
        with mock.patch.object(self.m, "_spielzeit", return_value=self.m._spielzeit() + 60):  # zu alt für einen Clip
            self.nimm_auf(3)
        self.assertEqual(self.beende(), [([*range(21), *range(10), *range(3)], [21, 31])])

    def test_festgehaltener_zettel(self) -> None:
        """Lässt sich beim Start einer nicht löschen, wird trotzdem alles gerettet."""
        puffer = self.m._puffer.parent / "neu"
        (puffer / "aufnahme-1").mkdir(parents=True)
        (puffer / "aufnahme-1" / aufnahme.stueckname(0)).write_bytes(b"x")
        self.m._schreibe_marke(puffer / "aufnahme-1", 0, 1.0, 0, "")
        zettel = puffer / f"{motormodul.ZETTEL}alt.json"
        zettel.write_text("[]", "utf-8")
        m, echt = motormodul.Motor(self.e, lambda *_: None, puffer, basis.BILD), Path.unlink

        def unlink(pfad: Path, missing_ok: bool = False) -> None:
            if pfad == zettel:
                raise PermissionError(13, "wird von einem anderen Prozess verwendet")
            echt(pfad, missing_ok)
        with mock.patch.object(Path, "unlink", unlink), mock.patch.object(m, "_speichere") as speichere:
            m._beginne()
        self.assertEqual(self.gelesen(speichere.call_args), ([0], []))

    def test_start_mit_vielen_resten(self) -> None:
        """Starb das Programm beim Löschen einer langen Aufnahme, wartet der Puffer nicht, bis der Rest weg ist."""
        puffer, weiter = self.m._puffer.parent / "neu", threading.Event()
        (puffer / "aufnahme-1").mkdir(parents=True)
        for n in range(motormodul.MERKT_STUECKE + 1):
            (puffer / "aufnahme-1" / aufnahme.stueckname(n)).touch()
        m, echt = motormodul.Motor(self.e, lambda *_: None, puffer, basis.BILD), shutil.rmtree

        def langsam(*werte: Any, **mehr: Any) -> None:
            weiter.wait(10)
            echt(*werte, **mehr)
        with mock.patch.object(shutil, "rmtree", langsam):
            beginn = time.monotonic()
            m._beginne()
            self.assertLess(time.monotonic() - beginn, 5)
            weiter.set()
            for thread in list(m._speicher):
                thread.join()
        self.assertEqual(list(puffer.iterdir()), [])


class Echt(basis.Basis):
    """Mit echtem FFmpeg und einem Puffer von zwei Sekunden, damit die Ablage gleich gebraucht wird."""

    def setUp(self) -> None:
        super().setUp()
        p = mock.patch.object(motormodul, "pufferlaenge", return_value=2)
        p.start()
        self.addCleanup(p.stop)

    def ablage(self, anzahl: int) -> Optional[Path]:
        return next((o for o in (self.t / "puffer").glob("aufnahme-*") if len(aufnahme.stuecke(o)) >= anzahl), None)

    def test_ein_clip_ohne_luecke(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.ablage(2), 12)
        shutil.copytree(self.t / "puffer", self.t / "stand", copy_function=shutil.copyfile)
        seit = self.zustand()["aufnahme_seit"]
        self.m.aufnahme_umschalten()
        pfad = self.warte(lambda: self.von("gespeichert"))[0]["pfad"]
        self.assertAlmostEqual(self.dauer(pfad), time.time() - seit, delta=1.5)
        self.warte(lambda: [o.name[:5] for o in (self.t / "puffer").iterdir()] == ["lauf-"])
        gerettet = basis.MotorTest.nach_absturz(self, self.t / "stand")  # type: ignore[arg-type]
        self.assertEqual([d["art"] for d in gerettet], ["aufnahme"])
        self.assertAlmostEqual(self.dauer(gerettet[0]["pfad"]), self.dauer(pfad), delta=1.5)

    def test_fortschritt(self) -> None:
        """Dauert das Zusammenfügen, ist zu sehen, wie weit es ist, auch noch beim Beenden."""
        weiter, echt = threading.Event(), motormodul.aufnahme.zusammenfuegen

        def langsam(teile: list[Path], ordner: Path, name: str, naehte: Any, melde: Callable[[int], None]) -> Path:
            melde(sum(s.stat().st_size for s in teile) // 2)
            weiter.wait(20)
            return echt(teile, ordner, name, naehte, melde)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=langsam), mock.patch.object(motormodul, "FORTSCHRITT_AB", 0.3):
            self.m.clip()  # ein Clip ist gleich fertig, ihn sieht man daran nicht
            time.sleep(0.8)
            self.assertIsNone(self.zustand()["speichert"])
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.zustand()["aufnahme_seit"])
            time.sleep(1)
            self.m.aufnahme_umschalten()
            self.assertIn(self.warte(lambda: self.zustand()["speichert"]), (49, 50))
            self.meldungen.clear()
            ende = threading.Thread(target=self.m.beende)
            ende.start()
            time.sleep(1)
            self.assertTrue(ende.is_alive())
            weiter.set()
            ende.join(15)
        self.assertEqual(sorted(d["art"] for d in self.von("gespeichert")), ["aufnahme", "clip"])
        self.assertIsNone(self.m._speichert())

    def test_zusammenfuegen_meldet_jedes_stueck(self) -> None:
        mache_stuecke(self.t / "s")
        teile, getan = aufnahme.stuecke(self.t / "s"), []
        aufnahme.zusammenfuegen(teile, self.t / "ziel", "Clip", (1,), getan.append)
        self.assertEqual(getan, [sum(s.stat().st_size for s in teile[:n + 1]) for n in range(len(teile))])


if __name__ == "__main__":
    unittest.main()

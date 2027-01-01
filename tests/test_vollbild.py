"""„Nur im Vollbild“: Was vom Desktop darf nie in einen Clip kommen, und ein kurzes Alt+Tab kostet keinen Puffer.

`Welt` stellt Uhr, Bildschirm und FFmpeg nach, die Schleife des Motors ist die echte. Deshalb steht hier auch, was geschieht, wenn Windows den
Bildschirm wegnimmt (`Weggenommen`). Die letzte Klasse nimmt wirklich auf, aber nur einen
eigenen, künstlichen Bildschirm.
"""
import os
import queue
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator, Optional
from unittest import mock

from clipping import motor as motormodul
from clipping.abschnitte import vollstaendig
from clipping.einstellungen import Einstellungen
from clipping.flaeche import Flaeche, Monitor
from clipping.gemeinsam import beschriftung

TICK = 0.05  # Sekunden je Bild
JE_STUECK = 20
STAU = 6  # so viele Bilder stecken im Encoder


class Aufnahme:
    """Ein nachgestelltes FFmpeg: Jedes Bild ist ein Wort, „s“ für Spiel oder „d“ für Desktop und der Zeitpunkt."""

    def __init__(self, ordner: Path, im_encoder: int = STAU) -> None:
        self.ordner, self.stau, self.anzahl, self.code = ordner, [], 0, None
        self.im_encoder = im_encoder

    def bild(self, wort: str) -> None:
        self.stau.append(wort)
        for _ in range(min(3, len(self.stau) - self.im_encoder)):  # einen Rückstand holt es nur nach und nach auf
            self._schreibe()

    def _schreibe(self) -> None:
        with open(self.ordner / f"{self.anzahl // JE_STUECK:08d}.ts", "a", encoding="ascii") as f:
            f.write(self.stau.pop(0) + " ")
        self.anzahl += 1

    def poll(self) -> Optional[int]:
        return self.code

    returncode = property(lambda self: self.code)


class Welt:
    """Steht an der Stelle der Auftragsschlange: Wartet der Motor auf einen Auftrag, vergeht hier die Zeit."""

    def __init__(self, ordner: Path, ablauf: Callable[["Welt"], Iterator[float]], **werte: Any) -> None:
        self.jetzt, self.voll, self.zeigt, self.ffmpeg = 1000.0, True, "s", None
        self.ticks, self.blicke, self.starts = 0, 0, 0
        self.stau, self.steht = STAU, False  # `steht`: Es bewegt sich nichts, und wie bei `gfxcapture` kommt so lange kein Bild an
        self.gefragt: list[tuple[Any, ...]] = []
        self.auftraege: list[tuple[str, Any]] = []
        self.meldungen: list[tuple[str, dict]] = []
        self.gespeichert: list[tuple[str, list[str], int]] = []  # (Art, Bilder, Nähte)
        self.traege: Callable[[], float] = lambda: 0.0  # so viel länger als geplant dauert eine Runde
        self.e = Einstellungen(ordner / "e.json")
        for name, wert in {"mitschneiden": "vollbild", **werte}.items():
            assert self.e.setze(name, wert)
        self.puffer = ordner / "puffer"
        self.m = motormodul.Motor(self.e, lambda n, d: self.meldungen.append((n, d)), self.puffer, ["künstlich"])
        self.m._auftraege = self  # type: ignore[assignment]
        self.m._schirm = mock.Mock()
        self.strom = self.m._strom = mock.Mock()
        for name, wert in (("tonart", ()), ("bild_ruht", False), ("gesperrt", False), ("umgeschaltet", False), ("nimm_besseren", False), ("ton_weg", False), ("neuer_ausfall", ""),
                           ("gescheitert", ""), ("nach_computeruhr", False)):
            getattr(self.strom, name).return_value = wert
        self.strom.hoerbar.side_effect = lambda e: e
        self.strom.starte.side_effect = self._starte
        self.strom.stoppe.side_effect = self._stoppe
        self.ablauf = ablauf(self)
        self.weiter = self.jetzt

    def laufe(self) -> None:
        uhr = SimpleNamespace(monotonic=lambda: self.jetzt, time=lambda: self.jetzt, time_ns=time.time_ns, sleep=lambda s: None,
                              strftime=time.strftime, localtime=time.localtime)
        with mock.patch.object(motormodul, "time", uhr), mock.patch.object(motormodul, "_uhr", lambda: self.jetzt), \
                mock.patch.object(motormodul, "vollbild_vorn", self._vorn), mock.patch.object(self.m, "_frei", return_value=10 ** 12), \
                mock.patch.object(self.m, "_speichere_abschnitte", self._speichere):
            self.m._lauf()

    def get(self, timeout: float) -> tuple[str, Any]:
        ende = self.jetzt + timeout + self.traege()
        while True:
            while self.jetzt >= self.weiter - 1e-9:
                try:
                    self.weiter += next(self.ablauf)
                except StopIteration:
                    self.weiter = float("inf")
                    self.auftraege.append(("ende", None))
            if self.auftraege:
                return self.auftraege.pop(0)
            if self.jetzt >= ende:  # genau, sonst wartet der Motor auf einen Bruchteil, der nie vergeht
                raise queue.Empty
            self.jetzt += TICK
            self.ticks += 1
            if self.ffmpeg is not None and self.ffmpeg.code is None:
                wort = f"{self.zeigt}{self.ticks}"
                self.ffmpeg.stau.append(wort) if self.steht else self.ffmpeg.bild(wort)

    def put(self, auftrag: tuple[str, Any]) -> None:
        self.auftraege.append(auftrag)

    def _vorn(self, _schirm: Any, *frage: Any) -> bool:
        self.blicke += 1
        self.gefragt.append(frage)
        return self.voll

    def _starte(self, _e: Any, _f: Flaeche, ordner: Path) -> Aufnahme:
        self.starts += 1
        self.ffmpeg = Aufnahme(ordner, self.stau)
        return self.ffmpeg

    def _stoppe(self, prozess: Aufnahme, _geduld: float = 0.0) -> None:
        while prozess.stau and prozess.code is None:  # schließt sauber ab
            prozess._schreibe()
        prozess.code = 0

    def _speichere(self, art: str, _zeit: float, abschnitte: list, *_: Any, **__: Any) -> None:
        teile = [s for a in abschnitte for s in vollstaendig(a.teile, [], [a.ablage])[0]]
        self.gespeichert.append((art, [w for s in teile for w in s.read_text("ascii").split()], len(abschnitte) - 1))
        for ordner in {o for a in abschnitte for o in (a.ordner, a.ablage) if o is not None}:
            shutil.rmtree(ordner)

    def von(self, name: str) -> list[dict]:
        return [d for n, d in self.meldungen if n == name]

    def auf_der_platte(self) -> str:
        return "".join(s.read_text("ascii") for s in self.puffer.glob("*/*.ts"))

    def steckt(self, sekunden: float) -> None:
        """Einmal, beim nächsten Warten: So lange kommt der Motor nicht dran."""
        einmal = [sekunden]
        self.traege = lambda: einmal.pop() if einmal else 0.0

    def nimmt_weg(self, gesperrt: bool = False) -> None:
        """Windows schaltet den Bildschirm um, und FFmpeg endet."""
        self.strom.gesperrt.return_value, self.strom.umgeschaltet.return_value = gesperrt, True
        (self.ffmpeg.ordner / "ffmpeg.log").write_text(
            "[Parsed_ddagrab_0 @ 0] AcquireNextFrame failed: 887a0026\n"
            "[fc#0 @ 0] Error requesting a frame from the filtergraph: Generic error in an external library\n"
            "[fc#0 @ 0] Terminating thread with return code -542398533 (Generic error in an external library)\n", "utf-8")
        self.ffmpeg.code = 3752568763

    # Was der Nutzer tut

    def geht(self) -> Iterator[float]:
        """Alt+Tab: Die Umschaltung liegt schon über dem Spiel, während es noch vorn ist."""
        self.zeigt = "d"
        yield 0.6
        self.voll = False

    def kommt(self) -> Iterator[float]:
        """Zurück: Das Spiel ist sofort vorn, wird aber erst eingeblendet."""
        self.voll = True
        yield 0.25
        self.zeigt = "s"


class Basis(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)

    def spiele(self, ablauf: Callable[[Welt], Iterator[float]], **werte: Any) -> Welt:
        welt = Welt(self.t, ablauf, **werte)
        welt.laufe()
        self.assertEqual(list(welt.puffer.iterdir()), [])
        return welt

    def rein(self, worte: list[str]) -> None:
        self.assertEqual([w for w in worte if w[0] == "d"], [])
        zeiten = [int(w[1:]) for w in worte]
        self.assertEqual(zeiten, sorted(set(zeiten)))  # jedes Bild einmal und der Reihe nach


class Weggenommen(Basis):
    """UAC-Abfrage, Sperre oder ein Bildschirm, der wieder angeht, bei durchgehendem Puffer."""

    def luecken(self, worte: list[str]) -> list[float]:
        zeiten = [int(w[1:]) for w in worte]
        self.assertEqual(zeiten, sorted(set(zeiten)))
        return [round((b - a) * TICK, 2) for a, b in zip(zeiten, zeiten[1:]) if b - a > 1]

    def protokoll(self, ablauf: Callable[[Welt], Iterator[float]]) -> tuple[Welt, list[tuple[str, str]]]:
        with self.assertLogs(motormodul._log, "INFO") as log:
            w = self.spiele(ablauf, mitschneiden="immer")
        return w, [(z.levelname, z.getMessage()) for z in log.records]

    def test_zweimal_kurz_nacheinander(self) -> None:
        """So war es jedes Mal, wenn der Bildschirm wieder anging. Alles davor und dazwischen kommt mit in den Clip."""
        for phase in (0.0, 0.3, 0.6, 0.9):  # egal, wann die Runde des Motors zuletzt war
            with self.subTest(phase):
                def ablauf(w: Welt) -> Iterator[float]:
                    yield 40 + phase
                    w.nimmt_weg()
                    yield 2.5
                    self.assertEqual(w.starts, 2)
                    w.nimmt_weg()
                    yield 8
                    self.assertEqual(w.starts, 3)
                    w.m.clip()
                    yield 1
                w, zeilen = self.protokoll(ablauf)
                [(art, worte, naehte)] = w.gespeichert
                self.assertEqual((art, naehte), ("clip", 2))
                self.assertGreater(len(worte) * TICK, 28)
                luecken = self.luecken(worte)
                self.assertEqual(len(luecken), 2)
                self.assertLessEqual(max(luecken), 0.85 + STAU * TICK)  # was im Encoder steckte, geht mit verloren
                self.assertEqual([stufe for stufe, _ in zeilen], ["WARNING"] * 2)
                for _, text in zeilen:
                    self.assertIn("umgeschaltet", text)
                    self.assertIn("887a0026", text)
                    self.assertNotIn("Generic error", text)

    def test_uac_abfrage(self) -> None:
        for phase in (0.0, 0.3, 0.6, 0.9):
            with self.subTest(phase):
                def ablauf(w: Welt) -> Iterator[float]:
                    yield 40
                    w.nimmt_weg(gesperrt=True)
                    yield 6 + phase
                    self.assertEqual(w.starts, 1)
                    self.assertIn("gesperrten", w.von("zustand")[-1]["text"])
                    w.strom.gesperrt.return_value = False
                    yield 0.3
                    self.assertEqual(w.starts, 2)
                    yield 8
                    w.m.clip()
                    yield 1
                w, zeilen = self.protokoll(ablauf)
                [(_, worte, naehte)] = w.gespeichert
                self.assertEqual(naehte, 1)
                [luecke] = self.luecken(worte)
                self.assertLess(luecke, 6 + phase + 0.35 + STAU * TICK)
                self.assertGreater(len(worte) * TICK, 22)
                self.assertEqual([stufe for stufe, _ in zeilen], ["INFO", "INFO"])
                self.assertIn("wieder frei", zeilen[1][1])
                w.strom.gescheitert.assert_not_called()

    def test_gesperrt_kurz_nach_dem_ende(self) -> None:
        """FFmpeg merkt die Umschaltung vor Clipsel: Dann beginnt trotzdem kein neues, solange der Bildschirm gesperrt ist."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 40
            w.nimmt_weg()
            yield 0.3
            w.strom.gesperrt.return_value = True
            yield 12
            self.assertEqual(w.starts, 1)
            w.strom.gesperrt.return_value = False
            yield 0.3
            self.assertEqual(w.starts, 2)
            yield 1
        _, zeilen = self.protokoll(ablauf)
        self.assertEqual([stufe for stufe, _ in zeilen], ["WARNING", "INFO", "INFO"])


class Wechsel(Basis):
    def test_kurz_auf_dem_desktop(self) -> None:
        """Zwanzig Sekunden weg: Der Clip danach hat trotzdem volle Länge, aus beiden Teilen und mit einer Naht."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 40
            yield from w.geht()
            yield 1
            self.assertIsNotNone(w.ffmpeg.code)
            self.assertNotIn("d", w.auf_der_platte())
            self.assertEqual(w.von("zustand")[-1]["text"], "Wartet auf Vollbild")
            yield 19
            yield from w.kommt()
            yield 10
            self.assertEqual(w.von("zustand")[-1]["puffer"], "laeuft")
            w.m.clip()
            yield 1
        w = self.spiele(ablauf)
        [(art, worte, naehte)] = w.gespeichert
        self.rein(worte)
        self.assertEqual((art, naehte), ("clip", 1))
        self.assertGreater(len(worte) * TICK, 28.5)
        self.assertGreater(sum(int(b[1:]) - int(a[1:]) > 1 for a, b in zip(worte, worte[1:])), 0)

    def test_lange_auf_dem_desktop(self) -> None:
        def ablauf(w: Welt) -> Iterator[float]:
            yield 40
            yield from w.geht()
            yield 32
            self.assertEqual(w.auf_der_platte(), "")
            yield from w.kommt()
            yield 5
            w.m.clip()
            yield 1
        [(_, worte, naehte)] = self.spiele(ablauf).gespeichert
        self.rein(worte)
        self.assertEqual(naehte, 0)
        self.assertLess(len(worte) * TICK, 6)

    def test_tasten_waehrend_der_ruhe(self) -> None:
        def ablauf(w: Welt) -> Iterator[float]:
            yield 20
            yield from w.geht()
            yield 5
            w.m.foto()
            w.m.clip()  # die Sekunden vor dem Wechsel sind noch da
            yield 1
            self.assertEqual([m["art"] for m in w.von("gescheitert")], ["bild"])
            yield 30
            w.m.clip()
            yield 1
        w = self.spiele(ablauf)
        [(_, worte, _)] = w.gespeichert
        self.rein(worte)
        self.assertGreater(len(worte) * TICK, 16)
        self.assertEqual([m["text"] for m in w.von("gescheitert")], [
            "Clipsel wartet auf ein Programm im Vollbild. Es gibt gerade kein Bild zum Speichern.",
            "Clipsel wartet auf ein Programm im Vollbild. Es gibt gerade keinen Clip zum Speichern."])

    def test_gedrueckt_und_gleich_weg(self) -> None:
        """Zwischen Tastendruck und Festhalten kommt der Desktop: Der Clip entsteht, aber ohne ihn."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 10
            w.m.clip()
            w.voll, w.zeigt = False, "d"
            yield 2
        w = self.spiele(ablauf)
        self.assertEqual(w.von("gescheitert"), [])
        self.rein(w.gespeichert[0][1])
        self.assertGreater(len(w.gespeichert[0][1]) * TICK, 6)

    def test_bild_und_gleich_weg(self) -> None:
        """Lieber ein eine Sekunde älteres Bild als eines vom Desktop, aber keines aus dem Spiel von vorhin."""
        def ablauf(w: Welt) -> Iterator[float]:
            for dauer in (10, 1):
                yield dauer
                w.m.foto()
                w.voll, w.zeigt = False, "d"
                yield 3
                yield from w.kommt()
        gelesen: list[str] = []

        def bild(teile: list[Path]) -> Optional[tuple[bytes, int]]:
            gelesen.append("".join(s.read_text("ascii") for s in teile))
            return (b"", 1) if teile else None
        with mock.patch.object(motormodul.aufnahme, "bis_zum_neuesten_bild", bild), mock.patch.object(motormodul.Motor, "_speichere_foto") as speichere:
            w = self.spiele(ablauf)
        self.assertEqual((len(gelesen), speichere.call_count, [m["art"] for m in w.von("gescheitert")]), (1, 1, ["bild"]))
        self.assertNotIn("d", gelesen[0])

    def test_aufnahme_laeuft_weiter(self) -> None:
        """Die Aufnahme zeigt alles, der Clip aus denselben Stücken nichts vom Desktop."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 10
            w.m.aufnahme_umschalten()
            yield 10
            for _ in range(3):
                yield from w.geht()
                yield 5
                self.assertEqual((w.von("zustand")[-1]["puffer"], w.von("zustand")[-1]["ruht"]), ("wartet", True))
                self.assertIsNotNone(w.von("zustand")[-1]["aufnahme_seit"])
                w.m.clip()
                yield from w.kommt()
                yield 5
                w.m.clip()
            yield from w.geht()
            yield 5
            w.m.aufnahme_umschalten()
            yield 1
            self.assertIsNotNone(w.ffmpeg.code)  # niemand braucht es mehr
            w.m.clip()
            yield 1
            w.m.aufnahme_umschalten()  # auch vom Desktop aus
            yield 5
            w.m.aufnahme_umschalten()
            yield 1
        w = self.spiele(ablauf)
        self.assertEqual((w.starts, w.von("gescheitert")), (2, []))
        clips, aufnahmen = [[g for g in w.gespeichert if g[0] == art] for art in ("clip", "aufnahme")]
        self.assertEqual((len(clips), len(aufnahmen)), (7, 2))
        for _, worte, _ in clips:
            self.rein(worte)
            self.assertGreater(len(worte) * TICK, 12)
        zeiten = [int(b[1:]) for b in aufnahmen[0][1]]
        self.assertEqual(zeiten, list(range(zeiten[0], zeiten[-1] + 1)))
        self.assertIn("d", "".join(aufnahmen[0][1]))
        self.assertGreater(len(aufnahmen[1][1]) * TICK, 4)

    def test_umstellen(self) -> None:
        """Was mit „Immer“ in den Puffer kam, verschwindet beim Umstellen. Mit „Immer“ sieht niemand nach, was vorn ist."""
        def ablauf(w: Welt) -> Iterator[float]:
            w.voll, w.zeigt = False, "d"
            yield 10
            self.assertEqual((w.blicke, w.von("zustand")[-1]["puffer"]), (0, "laeuft"))
            w.e.setze("mitschneiden", "vollbild")
            yield 1
            self.assertEqual((w.auf_der_platte(), w.von("zustand")[-1]["puffer"]), ("", "wartet"))
            w.m.clip()
            w.m.pause(True)
            yield 1
            self.assertEqual(w.von("zustand")[-1]["puffer"], "pausiert")
            w.m.pause(False)
            yield 1
            self.assertEqual((w.starts, w.von("zustand")[-1]["puffer"]), (1, "wartet"))
            w.e.setze("mitschneiden", "immer")
            yield 5
            w.m.clip()
            yield 1
        w = self.spiele(ablauf, mitschneiden="immer")
        self.assertEqual([g[0] for g in w.gespeichert], ["clip"])
        self.assertEqual(len(w.von("gescheitert")), 1)

    def test_blick_scheitert(self) -> None:
        """Im Zweifel ruht der Puffer, und das Protokoll füllt sich nicht."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 5
        with mock.patch.object(Welt, "_vorn", side_effect=OSError("weg")), mock.patch.object(motormodul, "Bildschirm"), \
                self.assertLogs(motormodul._log, "ERROR") as log:
            w = self.spiele(ablauf)
        self.assertEqual((len(log.records), w.starts), (1, 0))

    def test_ffmpeg_endet_mit_dem_wechsel(self) -> None:
        """Verlässt ein Spiel das exklusive Vollbild, stirbt die Aufnahme oft im selben Augenblick."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 10
            w.zeigt = "d"
            yield 0.3
            w.voll, w.ffmpeg.code = False, 1
            yield 5
            yield from w.kommt()
            yield 5
            w.ffmpeg.code = 1  # und einmal mitten im Spiel
            yield 5
            w.m.clip()
            yield 1
        with self.assertLogs(motormodul._log, "ERROR"):
            w = self.spiele(ablauf)
        [(_, worte, naehte)] = w.gespeichert
        self.rein(worte)
        self.assertEqual(naehte, 2)

    def test_desktop_waehrend_der_motor_steckt(self) -> None:
        """Hält etwas den Motor auf, läuft FFmpeg weiter und nimmt den Desktop auf. Endet es dann, zählt nur, was vorher sicher war."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 10

            def steckt() -> bool:
                w.strom.ton_weg.side_effect = None
                w.voll = False
                for i in range(100):
                    w.ffmpeg.bild(f"d{i}")
                return True
            w.strom.ton_weg.side_effect = steckt
            yield 3
            w.m.clip()
            yield 1
        [(_, worte, naehte)] = self.spiele(ablauf).gespeichert
        self.rein(worte)
        self.assertEqual(naehte, 0)
        self.assertGreater(len(worte) * TICK, 6)

    def test_desktop_zwischen_zwei_blicken(self) -> None:
        """Kam der Motor lange nicht dran, war dazwischen vielleicht der Desktop zu sehen, auch wenn jetzt wieder das Spiel vorn ist."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 10
            w.steckt(3)
            yield 0.3
            w.voll, w.zeigt = False, "d"
            yield 1.5
            w.voll, w.zeigt = True, "s"
            yield 6
            w.m.clip()
            yield 1
        [(_, worte, _)] = self.spiele(ablauf).gespeichert
        self.rein(worte)
        self.assertGreater(len(worte) * TICK, 10)

    def test_gedrueckt_und_der_motor_haengt(self) -> None:
        """Endet FFmpeg, bevor der Motor wieder nachsehen konnte, was vorn ist, zählt für den offenen Clip dasselbe wie sonst."""
        def geschlafen(w: Welt) -> Iterator[float]:
            yield 10
            w.steckt(12)
            w.m.clip()
            yield TICK  # der Motor hat den Druck gesehen, und da war noch das Spiel vorn
            w.voll, w.zeigt = False, "d"
            yield 15

        def pausiert(w: Welt) -> Iterator[float]:
            w.stau = 0
            yield 10
            w.m.clip()
            yield TICK  # der Motor hat den Druck gesehen, und da war noch das Spiel vorn
            w.voll, w.zeigt = False, "d"
            yield 0.1
            w.m.pause(True)
            yield 1

        def beendet(w: Welt) -> Iterator[float]:
            yield 10
            w.m.clip()
            yield TICK  # der Motor hat den Druck gesehen, und da war noch das Spiel vorn
            w.voll, w.zeigt = False, "d"
            yield 0.1
        for ablauf in (geschlafen, pausiert, beendet):
            with self.subTest(ablauf.__name__):
                [(_, worte, _)] = self.spiele(ablauf).gespeichert
                self.rein(worte)
                self.assertGreater(len(worte) * TICK, 6)

    def test_nach_dem_ruhezustand(self) -> None:
        """Was vor Stunden im Puffer war, gehört nicht mehr zu den letzten Sekunden, auch wenn das Spiel noch vorn ist."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 20
            w.steckt(3600)
            w.m.clip()
            yield 3590
            w.zeigt = "n"
            yield 16
            w.m.clip()
            yield 1
        vorher, nachher = (worte for _, worte, _ in self.spiele(ablauf).gespeichert)
        self.assertGreater(len(vorher) * TICK, 16)
        self.assertEqual({w[0] for w in nachher} - {"n"}, set())

    def test_aufnahme_vom_desktop_aus(self) -> None:
        """Das Spiel kommt, bevor das erste Stück der Aufnahme auf der Platte liegt: Es beginnt trotzdem mit dem Desktop."""
        def ablauf(w: Welt) -> Iterator[float]:
            w.voll, w.zeigt, w.stau = False, "d", 20
            yield 5
            w.m.aufnahme_umschalten()
            yield from w.kommt()
            yield 6
            w.m.clip()
            yield 1
            w.m.aufnahme_umschalten()
        clip, _ = self.spiele(ablauf).gespeichert
        self.rein(clip[1])
        self.assertGreater(len(clip[1]) * TICK, 3)

    def test_standbild_vom_desktop(self) -> None:
        """`gfxcapture` meldet nur Änderungen. Mit der ersten füllt FFmpeg die ganze Ruhe mit dem Desktop auf, während schon das Spiel läuft."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 10
            w.m.aufnahme_umschalten()
            yield 5
            yield from w.geht()
            yield 2
            w.steht = True
            w.strom.bild_ruht.return_value = True
            yield 20
            w.steht = False
            w.strom.bild_ruht.return_value = False
            yield from w.kommt()
            yield 15
            w.m.clip(laenge=15)
            yield 1
            w.m.aufnahme_umschalten()
        clip, _ = self.spiele(ablauf).gespeichert
        self.rein(clip[1])
        self.assertGreater(len(clip[1]) * TICK, 10)

    def test_fragt_nach_dem_aufgenommenen_fenster(self) -> None:
        """Eine Aufnahme von „Aktives Fenster“ bleibt bei ihrem Fenster. Liegt ein anderes im Vollbild vorn, zeigt sie es trotzdem nicht."""
        def ablauf(w: Welt) -> Iterator[float]:
            yield 3
        for quelle, erwartet in (("fenster", Flaeche(0, 0, 320, 180)), ("bildschirm", None)):
            with self.subTest(quelle):
                w = self.spiele(ablauf, quelle=quelle)
                self.assertEqual((w.gefragt[0], w.gefragt[-1]), ((quelle, None, None), (quelle, None, erwartet)))

    def test_marke(self) -> None:
        self.assertEqual(beschriftung({"puffer": "wartet", "ruht": True}, 0), ("grau", "Wartet auf Vollbild"))
        self.assertEqual(beschriftung({"puffer": "wartet", "ruht": False}, 0), ("grau", "Wartet"))


class Zufall(Basis):
    """Schnelles Wechseln, Clips, Aufnahmen, Pausen und Abstürze in zufälliger Folge, der Motor mal pünktlich und mal spät."""

    def lauf(self, r: random.Random) -> None:
        pausiert, je_aufgenommen = False, False
        aufgehalten: list[float] = []

        def ablauf(w: Welt) -> Iterator[float]:
            nonlocal pausiert, je_aufgenommen
            for _ in range(60):
                blicke = w.blicke
                schritt = r.choice(["wechsel"] * 5 + ["clip"] * 4 + ["aufnahme", "pause", "absturz", "einstellung", "foto", "stecken", "standbild"])
                if schritt == "wechsel":
                    yield from w.geht() if w.voll else w.kommt()
                    if w.steht and w.voll:  # das Spiel bewegt sich, nach dem Stillstand vom Desktop kommt wieder etwas an
                        w.steht = w.strom.bild_ruht.return_value = False
                    yield 0 if w.voll else 0.6  # kürzer, als zwei Blicke auseinanderliegen, fiele der Desktop nicht auf
                elif schritt == "clip":
                    w.m.clip(laenge=r.choice((0, 15, 120)))
                elif schritt == "foto":
                    w.m.foto()
                elif schritt == "aufnahme":
                    w.m.aufnahme_umschalten()
                    je_aufgenommen = True
                elif schritt == "pause":
                    pausiert = not pausiert
                    w.m.pause(pausiert)
                elif schritt == "stecken":
                    aufgehalten.append(r.choice((2, 4, 12)))
                elif schritt == "standbild":
                    w.steht = w.strom.bild_ruht.return_value = not w.voll
                elif schritt == "einstellung":
                    w.e.setze("qualitaet", r.choice(("klein", "mittel")))
                    w.m.neu_einstellen()
                elif w.ffmpeg is not None and w.ffmpeg.code is None:
                    w.ffmpeg.code = 1
                yield r.choice((0.4, 0.5, 0.7, 1, 2, 3, 8, 25, 40)) * r.uniform(1, 1.3)
                # Stücke einer Aufnahme bleiben noch einige Sekunden neben dem Puffer liegen, und solange der Motor steckt, räumt niemand auf
                if not w.voll and not je_aufgenommen and not aufgehalten and w.blicke > blicke:
                    yield 1.5
                    self.assertNotIn("d", w.auf_der_platte())
        w = Welt(self.t / str(r.random()), ablauf)
        w.stau = r.choice((STAU, STAU, 15))  # nie 0, siehe „Eine Lücke bleibt unter X11“ in docs/ENTWICKLUNG.md
        w.traege = lambda: aufgehalten.pop() if aufgehalten else r.choice((0, 0, 0, 0.05, 0.1, 0.3))
        w.laufe()
        self.assertEqual(list(w.puffer.iterdir()), [])
        for art, worte, naehte in w.gespeichert:
            if art == "clip":
                self.rein(worte)
            else:
                zeiten = [int(b[1:]) for b in worte]
                self.assertEqual(zeiten, sorted(set(zeiten)))
                self.assertLessEqual(sum(b - a > 1 for a, b in zip(zeiten, zeiten[1:])), naehte)  # nur an einer Naht fehlt etwas

    def test_zufall(self) -> None:
        motormodul._log.disabled = True  # die Abstürze sind Absicht
        self.addCleanup(setattr, motormodul._log, "disabled", False)
        beginn = int(os.environ.get("CLIPSEL_ZUFALL", "0"))
        for zahl in range(beginn, beginn + (int(os.environ.get("CLIPSEL_LAEUFE", "3" if sys.platform == "win32" else "15")))):
            with self.subTest(CLIPSEL_ZUFALL=zahl):
                self.lauf(random.Random(zahl))


@unittest.skipUnless(sys.platform != "win32" and shutil.which("Xvfb") and shutil.which("ffmpeg"), "braucht Xvfb und FFmpeg")
class Echt(unittest.TestCase):
    """Echte Aufnahme und echte Erkennung auf einem eigenen X-Server: Der Desktop ist rot, das Spiel grün."""

    def setUp(self) -> None:
        from Xlib import X, Xatom, display
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        lesen, schreiben = os.pipe()
        xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(schreiben), "-screen", "0", "640x360x24", "-nolisten", "tcp"], pass_fds=[schreiben],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(xvfb.wait)
        self.addCleanup(xvfb.terminate)
        os.close(schreiben)
        with os.fdopen(lesen) as f:
            anzeige = ":" + f.readline().strip()
        umgebung = mock.patch.dict(os.environ, DISPLAY=anzeige)
        umgebung.start()
        self.addCleanup(umgebung.stop)
        self.d = d = display.Display()
        self.addCleanup(d.close)
        self.wurzel = d.screen().root
        self.wurzel.change_attributes(background_pixel=0xFF0000)
        self.wurzel.clear_area()
        self.spiel = self.wurzel.create_window(0, 0, 640, 360, 0, d.screen().root_depth, X.InputOutput, background_pixel=0x00FF00, override_redirect=True)
        self.spiel.change_property(d.intern_atom("_NET_WM_STATE"), Xatom.ATOM, 32, [d.intern_atom("_NET_WM_STATE_FULLSCREEN")])
        self.d.sync()

    def zeige(self, an: bool) -> None:
        """Was sonst der Fenstermanager tut."""
        from Xlib import Xatom
        (self.spiel.map if an else self.spiel.unmap)()
        self.d.sync()
        time.sleep(0 if an else 0.1)  # beim Wechsel ist das neue Bild oft schon da, bevor das Fenster vorn ist
        self.wurzel.change_property(self.d.intern_atom("_NET_ACTIVE_WINDOW"), Xatom.WINDOW, 32, [self.spiel.id if an else 0])
        self.d.sync()

    def farben(self, pfad: str) -> list[str]:
        roh = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", pfad, "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             check=True, capture_output=True, timeout=30).stdout
        return ["rot" if roh[i] > roh[i + 1] else "gruen" for i in range(0, len(roh), 3)]

    def motor(self, meldungen: list[tuple[str, dict]], **werte: Any) -> motormodul.Motor:
        e = Einstellungen(self.t / "e.json")
        for name, wert in {"ton": False, "fps": 30, "laenge": 15, "ordner": str(self.t / "clips"), "mitschneiden": "vollbild", **werte}.items():
            self.assertTrue(e.setze(name, wert))
        m = motormodul.Motor(e, lambda n, d: meldungen.append((n, d)), self.t / "puffer")
        m._strom.nvenc = False
        self.addCleanup(m.beende)
        return m

    def test_schreiben_auf_dem_zweiten_bildschirm(self) -> None:
        """Links das Spiel, rechts ein blauer Chat mit dem Fokus. Der Puffer läuft weiter, bis der Chat herüberragt."""
        from Xlib import X, Xatom
        d, namen = self.d, []
        zwei = [Monitor("LINKS", True, Flaeche(0, 0, 320, 360)), Monitor("RECHTS", False, Flaeche(320, 0, 320, 360))]  # Xvfb kennt nur einen
        monitore = mock.patch.object(motormodul.Bildschirm, "monitore", lambda _: zwei)
        monitore.start()
        self.addCleanup(monitore.stop)
        self.spiel.configure(width=320)
        chat = self.wurzel.create_window(340, 40, 280, 280, 0, d.screen().root_depth, X.InputOutput, background_pixel=0x0000FF, override_redirect=True)
        for fenster in (self.spiel, chat):
            fenster.map()
            namen.append(fenster.id)
        self.wurzel.change_property(d.intern_atom("_NET_CLIENT_LIST_STACKING"), Xatom.WINDOW, 32, namen)
        self.wurzel.change_property(d.intern_atom("_NET_ACTIVE_WINDOW"), Xatom.WINDOW, 32, [chat.id])
        d.sync()
        meldungen: list[tuple[str, dict]] = []
        m = self.motor(meldungen, quelle="bildschirm:LINKS")

        def warte(bedingung: Callable[[dict], Any]) -> None:
            ende = time.monotonic() + 15
            while not any(bedingung(z) for n, z in meldungen[-3:] if n == "zustand"):
                self.assertLess(time.monotonic(), ende, meldungen)
                time.sleep(0.02)
        m.starte()
        warte(lambda z: z["gefuellt"] >= 4)
        chat.configure(x=200)
        d.sync()
        warte(lambda z: z["ruht"])
        m.clip()
        ende = time.monotonic() + 15
        while not (pfade := [z["pfad"] for n, z in meldungen if n == "gespeichert"]):
            self.assertLess(time.monotonic(), ende, meldungen)
            time.sleep(0.02)
        roh = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", pfade[0], "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             check=True, capture_output=True, timeout=30).stdout
        self.assertGreater(len(roh) // 3, 60)
        self.assertLess(max(roh[2::3]), 30)  # nirgends etwas Blaues

    def test_nie_der_desktop(self) -> None:
        meldungen: list[tuple[str, dict]] = []
        m = self.motor(meldungen)

        def warte(bedingung: Callable[[], Any], dauer: float = 15.0) -> Any:
            ende = time.monotonic() + dauer
            while time.monotonic() < ende:
                if wert := bedingung():
                    return wert
                time.sleep(0.02)
            self.fail(f"Zeit abgelaufen: {meldungen}")

        def zustand() -> dict:
            return ([d for n, d in meldungen if n == "zustand"] or [{"puffer": None, "gefuellt": 0}])[-1]

        def gespeichert(art: str) -> list[str]:
            return [d["pfad"] for n, d in meldungen if n == "gespeichert" and d["art"] == art]
        self.zeige(False)
        m.starte()
        warte(lambda: zustand()["puffer"] == "wartet")
        for _ in range(2):
            self.zeige(True)
            warte(lambda: zustand()["gefuellt"] >= 4)
            self.zeige(False)
            warte(lambda: zustand()["puffer"] == "wartet")
        m.aufnahme_umschalten()
        warte(lambda: zustand()["aufnahme_seit"])
        time.sleep(1.5)
        self.zeige(True)
        warte(lambda: zustand()["gefuellt"] >= 1)
        m.clip()
        warte(lambda: gespeichert("clip"))
        self.zeige(False)
        time.sleep(1)
        m.aufnahme_umschalten()
        warte(lambda: gespeichert("aufnahme"))
        m.clip()
        warte(lambda: len(gespeichert("clip")) == 2)
        for clip in gespeichert("clip"):
            farben = self.farben(clip)
            self.assertEqual(set(farben), {"gruen"})
            self.assertGreater(len(farben), 5 * 30)  # aus allen Abschnitten
        self.assertEqual(set(self.farben(gespeichert("aufnahme")[0])), {"rot", "gruen"})


if __name__ == "__main__":
    unittest.main()

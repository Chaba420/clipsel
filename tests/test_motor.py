"""Der Motor mit künstlichem Bild: Clip, Aufnahme, Pause, Absturz, Wiederherstellen."""
import errno
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Callable, Optional
from unittest import mock

from clipping import aufnahme
from clipping import motor as motormodul
from clipping.abschnitte import vollstaendig
from clipping.bibliothek import Bibliothek
from clipping.einstellungen import Einstellungen
from clipping.flaeche import Flaeche
from tests.test_aufnahme import mache_stuecke

BILD = ["-re", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30"]
VERSIEGT = ["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30,realtime,select='lt(t,3.5)'"]  # lebt weiter, liefert aber nichts mehr


def prozesse(marke: str) -> list[str]:
    """PIDs, deren Befehlszeile die Marke enthält (nur lesend)."""
    if not Path("/proc").is_dir():  # echtes Windows; unter Wine gibt es /proc
        frage = 'Get-CimInstance Win32_Process | ForEach-Object { [Console]::Out.WriteLine("$($_.ProcessId) $($_.CommandLine)") }'
        alle = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", frage], check=True, capture_output=True,
                              text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=60).stdout
        return [zeile.split()[0] for zeile in alle.splitlines() if marke in zeile]
    treffer = []
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if marke.encode() in p.read_bytes():
                treffer.append(p.parent.name)
        except OSError:
            pass  # Prozess ist inzwischen weg
    return treffer


class Probe(motormodul.Motor):
    ohne_quelle = False
    flaeche: Optional[Flaeche] = None  # statt der Fläche des künstlichen Bilds

    def _quelle(self) -> Optional[Flaeche]:
        return None if self.ohne_quelle else self.flaeche or super()._quelle()


class Basis(unittest.TestCase):
    """Ein laufender Motor mit eigenem Ordner, auch für `test_laufwerk`."""

    def setUp(self) -> None:
        self._t = tempfile.TemporaryDirectory()
        self.t = Path(self._t.name)
        e = Einstellungen(self.t / "e.json")
        for name, wert in (("ton", False), ("fps", 30), ("laenge", 15), ("ordner", str(self.t / "clips"))):
            self.assertTrue(e.setze(name, wert))
        self.meldungen: list[tuple[str, dict]] = []
        self.m = Probe(e, lambda n, d: self.meldungen.append((n, d)), self.t / "puffer", BILD)
        self.m._strom.nvenc = False

    def tearDown(self) -> None:
        self.m.beende()
        self.assertEqual(prozesse(str(self.t)), [])
        self._t.cleanup()

    def warte(self, bedingung: Callable[[], Any], dauer: float = 8.0) -> Any:
        ende = time.monotonic() + dauer
        while time.monotonic() < ende:
            wert = bedingung()
            if wert:
                return wert
            time.sleep(0.02)
        self.fail(f"Zeit abgelaufen: {self.meldungen}")

    def von(self, name: str) -> list[dict]:
        return [d for n, d in list(self.meldungen) if n == name]

    def zustand(self) -> dict:
        return (self.von("zustand") or [{"puffer": None, "gefuellt": 0, "aufnahme_seit": None}])[-1]

    def dauer(self, pfad: str) -> float:
        lesen = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", pfad, "-f", "null", "-"],
                               capture_output=True, text=True, timeout=20)
        self.assertEqual(lesen.stderr, "")
        return (Bibliothek._lies_angaben(Path(pfad)) or (0.0, False))[0]


@unittest.skipIf(os.name == "nt", "unter Windows liegt FFmpeg dem Programm bei")
class OhneFfmpeg(Basis):
    def test_zustand_und_hinweis_nennen_ffmpeg(self) -> None:
        suche, da = shutil.which, threading.Event()
        with mock.patch.object(motormodul.shutil, "which", lambda name: None if name == "ffmpeg" and not da.is_set() else suche(name)):
            self.m.starte()
            self.warte(lambda: self.zustand().get("puffer") == "fehler")
            for wort in ("FFmpeg", "Installiere"):
                self.assertIn(wort, self.zustand()["text"])
            self.assertTrue(self.zustand()["ohne_ffmpeg"])  # dann zeigt die Seite keinen Knopf zu den Einstellungen
            self.m.clip()
            self.assertIn("FFmpeg", self.warte(lambda: self.von("gescheitert"))[0]["text"])
            time.sleep(1.5)  # nur einmal, nicht bei jeder Runde
            self.assertEqual([d["text"] for d in self.von("hinweis")], [str(self.zustand()["text"])])
            da.set()  # eben installiert
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.assertNotIn("ohne_ffmpeg", self.zustand())

    def ohne(self) -> Callable[[], None]:
        """Kein FFmpeg im Suchpfad, bis der Nutzer es mit dem Ergebnis „installiert“."""
        pfad = os.environ["PATH"]
        os.environ["PATH"] = str(self.t)
        self.addCleanup(os.environ.__setitem__, "PATH", pfad)
        self.m.starte()
        self.warte(lambda: self.zustand().get("ohne_ffmpeg"))
        return lambda: os.environ.__setitem__("PATH", pfad)

    def test_pausiert_laesst_sich_fortsetzen(self) -> None:
        installiere = self.ohne()
        self.m.pause(True)
        self.warte(lambda: self.zustand()["puffer"] == "pausiert")
        self.assertNotIn("ohne_ffmpeg", self.zustand())
        installiere()
        self.m.pause(False)
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)

    def test_aufnahme_ohne_ffmpeg_legt_nichts_lahm(self) -> None:
        installiere = self.ohne()
        self.m.aufnahme_umschalten()
        self.assertIn("FFmpeg fehlt", self.warte(lambda: self.von("gescheitert"))[0]["text"])
        installiere()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)

    def test_gescheiterter_start_laesst_kein_geschlossenes_protokoll(self) -> None:
        strom = self.m._strom
        strom.nvenc, strom._isync = False, False
        with mock.patch("clipping.strom.subprocess.Popen", side_effect=FileNotFoundError), self.assertRaises(FileNotFoundError):
            strom.starte(self.m._e.werte, motormodul.Flaeche(0, 0, 320, 180), self.t)
        strom.kuerze_meldungen()


class MotorTest(Basis):
    def test_clips_und_aufnahme_zugleich_dann_beenden(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        self.m.clip(12.5)
        self.m.clip()
        clips = self.warte(lambda: len(self.von("gespeichert")) == 2 and self.von("gespeichert"))
        self.assertEqual([c["art"] for c in clips], ["clip", "clip"])
        self.assertIn(12.5, [c["gedrueckt"] for c in clips])
        self.assertEqual(len({c["pfad"] for c in clips}), 2)
        for c in clips:
            self.assertGreater(self.dauer(c["pfad"]), 0.8)
        time.sleep(1.0)
        self.m.beende()  # speichert die laufende Aufnahme
        aufnahme = self.von("gespeichert")[-1]
        self.assertEqual(aufnahme["art"], "aufnahme")
        self.assertTrue(Path(aufnahme["pfad"]).name.startswith("Aufnahme "))
        self.assertGreater(self.dauer(aufnahme["pfad"]), 0.8)
        self.assertEqual(list((self.t / "puffer").iterdir()), [])
        self.assertEqual(self.von("gescheitert"), [])

    def test_ton_wirkt_ohne_neustart_wo_es_geht(self) -> None:
        with mock.patch.object(self.m._strom, "stelle_ton") as stelle, mock.patch.object(self.m._strom, "tonart", return_value=("gleich",)) as art:
            self.m.starte()
            self.warte(lambda: self.zustand()["puffer"] == "laeuft")
            erster = self.m._prozess
            self.assertTrue(self.m._e.setze("mikrofon_laut", 150))
            self.m.neu_einstellen()
            self.warte(lambda: stelle.called)
            self.assertEqual(stelle.call_args.args[0]["mikrofon_laut"], 150)
            time.sleep(0.3)
            self.assertIs(self.m._prozess, erster)
            self.assertTrue(self.m._e.setze("rauschfilter", True))  # wie das Mikrofon selbst nur mit einem neuen FFmpeg
            self.m.neu_einstellen()
            erster = self.warte(lambda: self.m._prozess is not erster and self.m._prozess)
            art.return_value = ("anders",)
            self.m.neu_einstellen()
            self.warte(lambda: self.m._prozess not in (None, erster))

    def test_pause(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.pause(True)
        self.warte(lambda: self.zustand()["puffer"] == "pausiert")
        self.assertEqual(prozesse(str(self.t)), [])
        self.m.clip()
        self.assertIn("pausiert", self.warte(lambda: self.von("gescheitert"))[0]["text"])
        self.m.aufnahme_umschalten()  # FFmpeg läuft nur für die Aufnahme
        self.warte(lambda: self.zustand()["aufnahme_seit"] and prozesse(str(self.t)))
        self.warte(lambda: list((self.t / "puffer").glob("lauf-*/00000001.ts")))
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.von("gespeichert"))
        self.warte(lambda: not prozesse(str(self.t)) and not list((self.t / "puffer").iterdir()))
        self.assertEqual(self.zustand()["puffer"], "pausiert")

    def test_absturz_sichert_und_startet_neu_dann_fehler(self) -> None:
        with mock.patch.object(motormodul, "NEUSTART_PAUSE", 0.05), mock.patch.object(motormodul, "NEUSTARTS", 1):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.zustand()["aufnahme_seit"])
            erster, seit = self.m._prozess, self.zustand()["aufnahme_seit"]
            erster.kill()
            self.assertIn("unterbrochen", self.warte(lambda: self.von("hinweis"))[0]["text"])
            self.assertIn("läuft wieder", self.warte(lambda: self.von("hinweis")[1:])[0]["text"])
            self.warte(lambda: self.zustand()["gefuellt"] >= 2)
            self.assertEqual(self.zustand()["aufnahme_seit"], seit)
            self.assertFalse(self.zustand()["stockt"])
            self.assertEqual(self.von("gespeichert"), [])
            erster = self.m._prozess
            self.m.aufnahme_umschalten()
            aufnahme = self.warte(lambda: self.von("gespeichert"))[0]  # beides zusammen in einem Clip
            self.assertEqual(aufnahme["art"], "aufnahme")
            self.assertGreater(self.dauer(aufnahme["pfad"]), 2.5)
            self.assertEqual(self.von("gescheitert"), [])
            # die Stücke von vor der Unterbrechung bleiben für den nächsten Clip, solange sie zu den letzten Sekunden gehören
            self.warte(lambda: [p.name[:5] for p in (self.t / "puffer").iterdir()] == ["lauf-"] * 2)
            self.assertEqual(list((self.t / "puffer").glob("*/" + motormodul.MARKE)), [])
            self.m._fehlstarts = 0
            erster.kill()
            zweiter = self.warte(lambda: self.m._prozess if self.m._prozess not in (None, erster) else None)
            zweiter.kill()
            self.warte(lambda: self.zustand()["puffer"] == "fehler")
            self.m.neu_einstellen()  # versucht es sofort wieder
            self.warte(lambda: self.zustand()["puffer"] in ("startet", "laeuft"))

    def test_gescheiterter_clip_wird_nachgeholt(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=OSError("Platte weg")):
            self.m.clip()
            self.warte(lambda: self.von("gescheitert"))
            self.m.beende()
        neu: list[tuple[str, dict]] = []
        zweiter = Probe(self.m._e, lambda n, d: neu.append((n, d)), self.t / "puffer", BILD)
        zweiter._strom.nvenc = False
        zweiter.starte()
        try:
            self.warte(lambda: [d for n, d in neu if n == "gespeichert"])
        finally:
            zweiter.beende()
        self.assertEqual(len(list((self.t / "clips").glob("*.mp4"))), 1)

    def test_marke_wird_festgehalten(self) -> None:
        """Der Clip ist fertig, nur seine Marke hält unter Windows gerade noch jemand offen: Gemeldet wird er trotzdem."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        echt = Path.unlink

        def unlink(pfad: Path, missing_ok: bool = False) -> None:
            if pfad.name == motormodul.MARKE:
                raise PermissionError(13, "wird von einem anderen Prozess verwendet")
            echt(pfad, missing_ok)
        with mock.patch.object(Path, "unlink", unlink):
            self.m.clip()
            self.warte(lambda: self.von("gespeichert"))
            self.warte(lambda: not list((self.t / "puffer").glob("sichern-*")))

    def test_unsinnige_marke_haelt_den_start_nicht_auf(self) -> None:
        alt = self.t / "puffer" / "aufnahme-alt"
        alt.mkdir(parents=True)
        (alt / motormodul.MARKE).write_text('{"ab": 0, "zeit": 1e300}', "utf-8")
        (alt / "00000000.ts").write_bytes(b"x")
        with self.assertLogs(motormodul._log, "ERROR"):
            self.m.starte()
            self.warte(lambda: self.zustand()["puffer"] == "laeuft")
        self.assertTrue(alt.is_dir())

    def test_ende_mitten_im_speichern(self) -> None:
        """Beim Abmelden wartet Windows nur wenige Sekunden: Der Clip darf dann nicht mit den Resten verschwinden."""
        weiter = threading.Event()
        echt, spaeter = motormodul.aufnahme.zusammenfuegen, self.t / "spaeter"

        def langsam(*werte: Any) -> Path:
            weiter.wait(10)
            return echt(*werte)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=langsam):
            self.m.clip()
            fest = self.warte(lambda: [t for t in self.m._speicher if t.is_alive()] and list((self.t / "puffer").glob("sichern-*")))[0]
            shutil.copytree(fest, spaeter / fest.name, copy_function=shutil.copyfile)  # so sähe der Puffer aus, wenn das Programm jetzt weg wäre
            weiter.set()
            self.warte(lambda: self.von("gespeichert"))
        neu: list[tuple[str, dict]] = []
        zweiter = Probe(self.m._e, lambda n, d: neu.append((n, d)), spaeter, BILD)
        zweiter.ohne_quelle = True
        zweiter.starte()
        try:
            self.warte(lambda: [d for n, d in neu if n == "gespeichert"])
        finally:
            zweiter.beende()
        self.assertEqual(list(spaeter.iterdir()), [])

    def nach_absturz(self, puffer: Path) -> list[dict]:
        """Was der nächste Start meldet, wenn das Programm mit diesem Stand des Puffers gestorben ist."""
        neu: list[tuple[str, dict]] = []
        zweiter = Probe(self.m._e, lambda n, d: neu.append((n, d)), puffer, BILD)
        zweiter.ohne_quelle = True
        zweiter.starte()
        try:
            self.warte(lambda: not list(puffer.iterdir()))
        finally:
            zweiter.beende()
        self.assertEqual([d for n, d in neu if n == "gescheitert"], [])
        return [d for n, d in neu if n == "gespeichert"]

    def test_absturz_gleich_nach_dem_tastendruck(self) -> None:
        """Vom Druck bis zum Speichern gibt es nach einem Absturz immer genau einen Clip, nie keinen und nie zwei."""
        staende: list[Path] = []

        def merke(*_: Any) -> None:  # so sähe der Puffer aus, wenn das Programm jetzt weg wäre
            staende.append(self.t / f"stand{len(staende)}")
            shutil.copytree(self.t / "puffer", staende[-1], copy_function=shutil.copyfile)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 2)
        halt, schreibe, ersetze, los = aufnahme.festhalten, self.m._schreibe_marke, os.replace, self.m._speichere_abschnitte

        def zwischen(f: Callable[..., Any]) -> Callable[..., Any]:
            def g(*werte: Any, **mehr: Any) -> Any:
                merke()
                wert = f(*werte, **mehr)
                merke()
                return wert
            return g
        with mock.patch.object(motormodul.aufnahme, "festhalten", zwischen(halt)), mock.patch.object(self.m, "_schreibe_marke", zwischen(schreibe)), \
                mock.patch.object(motormodul.os, "replace", zwischen(ersetze)), mock.patch.object(self.m, "_speichere_abschnitte", side_effect=los) as speichere:
            self.m.clip()
            self.warte(lambda: speichere.called)
        self.assertGreaterEqual(len(staende), 5)
        while not list(staende[0].glob(f"*/{motormodul.VORMERK}*.json")):  # vor der Marke, das sind wenige Millisekunden
            self.assertEqual(self.nach_absturz(staende.pop(0)), [])
        for n, stand in enumerate(staende):
            with self.subTest(n):
                clips = self.nach_absturz(stand)
                self.assertEqual([c["art"] for c in clips], ["clip"])
                self.assertGreater(self.dauer(clips[0]["pfad"]), 1.5)
                Path(clips[0]["pfad"]).unlink()

    def test_erst_auf_dem_datentraeger_dann_loeschen(self) -> None:
        """Nach einem Stromausfall kurz nach dem Speichern wären sonst der neue Clip und seine Stücke weg."""
        gesichert: set[int] = set()
        beim_loeschen: dict[str, bool] = {}
        sichere, loesche = aufnahme.sichere, motormodul._loesche

        def merke(pfad: Path) -> None:
            sichere(pfad)
            gesichert.add(pfad.stat().st_ino)  # bleibt beim Umbenennen gleich

        def sieh_nach(ordner: Path) -> None:
            art = ordner.name.partition("-")[0]
            if art in ("sichern", "aufnahme"):
                clips = list((self.t / "clips").glob({"sichern": "Clip*.mp4", "aufnahme": "Aufnahme*.mp4"}[art]))
                beim_loeschen[art] = len(clips) == 1 and {clips[0].stat().st_ino, clips[0].parent.stat().st_ino} <= gesichert
            loesche(ordner)
        with mock.patch.object(aufnahme, "sichere", merke), mock.patch.object(motormodul, "_loesche", sieh_nach):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten()
            self.m.clip()
            time.sleep(1.5)
            self.m.aufnahme_umschalten()
            self.warte(lambda: len(beim_loeschen) == 2)
        self.assertEqual(beim_loeschen, {"sichern": True, "aufnahme": True})

    def test_absturz_nach_mehreren_tasten(self) -> None:
        """Beide Clip-Tasten und die Aufnahme binnen einer Zehntelsekunde: Jeder Druck hat seine eigene Marke, keiner verdrängt die andere."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 4)
        stand = self.t / "stand"
        with mock.patch.object(motormodul, "CLIP_WARTEN", 60):
            self.m.clip(laenge=1)
            self.m.clip(laenge=15)
            self.m.aufnahme_umschalten()
            self.m.clip(laenge=1)
            self.warte(lambda: len(list((self.t / "puffer").glob(f"*/{motormodul.VORMERK}*.json"))) == 3)
            shutil.copytree(self.t / "puffer", stand, copy_function=shutil.copyfile)
            self.m.beende()
        da = self.von("gespeichert")
        neu = self.nach_absturz(stand)
        for clips in (da, neu):
            self.assertEqual(sorted(c["art"] for c in clips), ["aufnahme", "clip", "clip", "clip"])
        self.assertGreater(max(self.dauer(c["pfad"]) for c in neu if c["art"] == "clip"), 2.5)

    def test_volle_platte_leert_keine_marke(self) -> None:
        """Eine leere Marke machte beim nächsten Start aus dem Clip eine Aufnahme mit allem, was im Puffer lag."""
        ordner = self.t / "sichern-1"
        ordner.mkdir()
        self.m._schreibe_marke(ordner, 7, 1.0, 0, "x", art="clip")

        def voll(pfad: Path, *_: Any) -> None:
            pfad.touch()
            with open(pfad, "w"):
                raise OSError(28, "voll")
        with mock.patch.object(Path, "write_text", voll), self.assertRaises(OSError):
            self.m._schreibe_marke(ordner, 0, 1.0, 0, "x", art="clip")
        self.assertEqual(json.loads((ordner / motormodul.MARKE).read_text("utf-8"))["ab"], 7)

    def test_platz_nicht_festzustellen(self) -> None:
        """Verschwindet der Puffer-Datenträger gerade, erfährt es der Nutzer. Der Clip fällt nicht wortlos weg."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(self.m, "_zu_viel_wartet", side_effect=OSError(5, "Input/output error")):
            self.m.clip()
            self.assertIn("nicht gesichert", self.warte(lambda: self.von("gescheitert"))[0]["text"])

    def test_vormerkung_und_aufnahme(self) -> None:
        """Eine Aufnahme gleich nach dem Druck oder ein Druck während der Aufnahme: Keine Marke ersetzt die andere."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.clip()
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.von("gespeichert"))
        self.m.clip()
        self.warte(lambda: self.von("gespeichert")[1:])
        marke = json.loads((next((self.t / "puffer").glob("lauf-*")) / motormodul.MARKE).read_text("utf-8"))
        self.assertNotIn("art", marke)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.von("gespeichert")[2:])
        self.assertEqual([d["art"] for d in self.von("gespeichert")], ["clip", "clip", "aufnahme"])
        self.warte(lambda: not list((self.t / "puffer").glob("*/" + motormodul.MARKE)))

    def test_vormerkung_verschwindet_mit_dem_clip(self) -> None:
        """Ließ er sich nicht festhalten, hat der Nutzer das gelesen. Der nächste Start darf ihn dann nicht erfinden."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "festhalten", side_effect=OSError(28, "voll")):
            self.m.clip()
            self.m.clip()
            self.warte(lambda: self.von("gescheitert")[1:])
        self.assertEqual(list((self.t / "puffer").glob("*/*.json")), [])
        self.m.clip()
        self.m.clip()
        self.warte(lambda: self.von("gespeichert")[1:])
        self.warte(lambda: not list((self.t / "puffer").glob("*/" + motormodul.MARKE)))

    @unittest.skipIf(os.name == "nt", "dort liegt der Puffer im geschützten Ordner des Kontos")
    def test_puffer_nur_fuer_das_eigene_konto(self) -> None:
        (self.t / "puffer").mkdir(mode=0o755)
        self.m.ohne_quelle = True
        self.m.starte()
        self.warte(lambda: self.zustand()["puffer"])
        self.assertEqual((self.t / "puffer").stat().st_mode & 0o777, 0o700)

    def test_programmname(self) -> None:
        """Der Name steht vorn; ist er noch unbekannt oder nicht speicherbar, bleibt der alte."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)

        def clip(programm: Callable[[], str]) -> str:
            n = len(self.von("gespeichert"))
            self.m.clip(None, programm)
            return Path(self.warte(lambda: self.von("gespeichert")[n:])[0]["pfad"]).name
        self.assertRegex(clip(lambda: "Mein Spiel"), r"^Mein Spiel \d{4}-\d\d-\d\d \d\d-\d\d-\d\d( \(2\))?\.mp4$")
        self.assertRegex(clip(lambda: ""), r"^Clip \d{4}-")
        with self.assertLogs(motormodul._log, "WARNING"):
            self.assertRegex(clip(lambda: "x" * 300), r"^Clip \d{4}-")
        self.m.aufnahme_umschalten(lambda: "Erstes")
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        self.m.aufnahme_umschalten(lambda: "Zweites")  # beim Beenden zählt nicht mehr, wer vorn ist
        self.assertRegex(Path(self.warte(lambda: self.von("gespeichert")[3:])[0]["pfad"]).name, r"^Erstes Aufnahme \d{4}-")
        self.assertEqual(self.von("gescheitert"), [])

    def test_bild(self) -> None:
        """Als PNG in den Clip-Ordner; der Puffer läuft weiter, und jede Lage hat eine Antwort."""
        def antwort() -> dict:
            return self.warte(lambda: [d for n, d in list(self.meldungen) if n in ("gespeichert", "gescheitert") and d["art"] == "bild"][zaehler:])[0]
        zaehler = 0
        self.m.foto()
        self.m.starte()
        self.assertIn("Gerade wird nichts aufgenommen", antwort()["text"])
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        erster = self.m._prozess
        zaehler += 1
        self.m.foto(lambda: "Mein Spiel")
        pfad = Path(antwort()["pfad"])
        self.assertRegex(pfad.name, r"^Mein Spiel Bild \d{4}-\d\d-\d\d \d\d-\d\d-\d\d\.png$")
        self.assertEqual(pfad.parent, self.t / "clips")
        self.assertEqual(pfad.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(int.from_bytes(pfad.read_bytes()[16:20], "big"), 320)
        self.assertIs(self.m._prozess, erster)
        for fehler, satz in ((OSError(28, "voll"), "Datenträger ist voll"), (RuntimeError("x"), "ließ sich nicht speichern")):
            zaehler += 1
            with mock.patch.object(motormodul.aufnahme, "lege_png_ab", side_effect=fehler), self.assertLogs(motormodul._log, "ERROR"):
                self.m.foto()
                self.assertIn(satz, antwort()["text"])
        zaehler += 1
        with mock.patch.object(self.m, "_wache"):
            self.m._ohne = 100.0  # es kommt schon lange nichts mehr
            self.m.foto()
            self.assertIn("kein neues Bild", antwort()["text"])
            self.m._ohne = 0.0
        zaehler += 1
        self.m.foto(warten=5)
        self.m.pause(True)  # was vorher bestellt war, kommt noch
        self.assertTrue(antwort()["pfad"])
        zaehler += 1
        self.warte(lambda: self.zustand()["puffer"] == "pausiert")
        self.m.foto()
        self.assertEqual(antwort()["text"], "Der Puffer ist pausiert. Es gibt kein Bild zum Speichern.")
        self.m.aufnahme_umschalten()  # in der Pause läuft FFmpeg nur für die Aufnahme, das reicht
        self.warte(lambda: list((self.t / "puffer").glob("lauf-*/00000001.ts")))
        zaehler += 1
        self.m.foto()
        self.assertTrue(antwort()["pfad"])
        self.assertEqual([p.suffix for p in (self.t / "clips").iterdir()], [".png"] * 3)

    def test_wiederherstellen_und_wenig_platz(self) -> None:
        puffer = self.t / "puffer"
        mache_stuecke(puffer / "lauf-alt")
        (puffer / "lauf-alt" / motormodul.MARKE).write_text(json.dumps({"ab": 1, "zeit": 0}), "utf-8")
        for name in ("lauf-rest", "sichern-rest", "fremd"):
            (puffer / name).mkdir()
        self.m.ohne_quelle = True
        self.m._frei = lambda: 0  # type: ignore[method-assign]
        self.m.starte()
        gespeichert = self.warte(lambda: self.von("gespeichert"))[0]
        self.assertIn("(wiederhergestellt)", gespeichert["pfad"])
        self.assertAlmostEqual(self.dauer(gespeichert["pfad"]), 1.0, delta=0.2)
        self.warte(lambda: [p.name for p in puffer.iterdir()] == ["fremd"])
        self.assertEqual(self.zustand()["puffer"], "wartet")
        self.m.clip()
        self.m.aufnahme_umschalten()
        arten = self.warte(lambda: len(self.von("gescheitert")) == 2 and self.von("gescheitert"))
        self.assertIn("2 GB", arten[1]["text"])

    def test_kein_platz_fuer_die_aufnahme(self) -> None:
        """Ein Satz dazu, die Stücke bleiben, und gespeichert wird von selbst, sobald Platz ist."""
        frei = [1000]
        with mock.patch.object(motormodul.speicherplatz, "lies", side_effect=lambda _o: motormodul.speicherplatz.Platz(1, frei[0])), \
                mock.patch.object(motormodul, "NACHHOLEN", 0.2):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.zustand()["aufnahme_seit"])
            self.m.clip()
            self.warte(lambda: self.von("gescheitert"))
            time.sleep(1.0)
            self.m.aufnahme_umschalten()
            texte = [d["text"] for d in self.warte(lambda: self.von("gescheitert")[1:] and self.von("gescheitert"))]
            self.assertRegex(texte[0], "^Der Clip passt nicht .* von selbst gespeichert, sobald dort etwa 0,1 GB frei sind")
            self.assertRegex(texte[1], "^Die Aufnahme passt nicht .* von selbst gespeichert, sobald dort etwa 0,1 GB frei sind")
            time.sleep(1.5)
            self.assertEqual(len(self.von("gescheitert")), 2)  # nicht bei jedem Versuch wieder
            self.assertEqual(self.von("gespeichert"), [])
            self.assertFalse(list((self.t / "clips").glob("*")))
            marken = list((self.t / "puffer").glob("*/" + motormodul.MARKE))
            self.assertEqual(sorted(m.parent.name.split("-")[0] for m in marken), ["aufnahme", "sichern"])
            frei[0] = 10 ** 12
            self.warte(lambda: len(self.von("gespeichert")) == 2)
        self.assertEqual(sorted(d["art"] for d in self.von("gespeichert")), ["aufnahme", "clip"])
        for d in self.von("gespeichert"):
            self.assertGreater(self.dauer(d["pfad"]), 0.8)
        self.warte(lambda: len(list((self.t / "puffer").iterdir())) == 1)

    def test_kein_platz_dann_anderer_ordner_oder_neustart(self) -> None:
        voll = self.t / "clips"
        with mock.patch.object(motormodul.speicherplatz, "lies", side_effect=lambda o: motormodul.speicherplatz.Platz(1, 0 if o == voll else 10 ** 12)):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.clip()
            self.warte(lambda: self.von("gescheitert"))
            self.assertTrue(self.m._e.setze("ordner", str(self.t / "woanders")))
            self.m.neu_einstellen()
            self.assertEqual(Path(self.warte(lambda: self.von("gespeichert"))[0]["pfad"]).parent.name, "woanders")
            self.assertTrue(self.m._e.setze("ordner", str(voll)))
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.zustand()["aufnahme_seit"])
            time.sleep(1.0)
            self.m.beende()
        self.assertEqual(len(self.von("gespeichert")), 1)
        neu: list[tuple[str, dict]] = []
        zweiter = Probe(self.m._e, lambda n, d: neu.append((n, d)), self.t / "puffer", BILD)
        zweiter.ohne_quelle = True
        zweiter.starte()
        try:
            self.warte(lambda: [d for n, d in neu if n == "gespeichert"])
        finally:
            zweiter.beende()
        self.assertEqual(list((self.t / "puffer").iterdir()), [])

    def test_zu_gross_fuer_das_laufwerk(self) -> None:
        """FAT32 nimmt keine Datei über 4 GB. Ein Satz dazu, kein zweiter Versuch im selben Ordner, und ein anderer rettet sie sofort."""
        echt, fat, versuche = aufnahme.zusammenfuegen, self.t / "clips", []

        def fuege(teile: Any, ordner: Path, *mehr: Any) -> Path:
            versuche.append(ordner)
            if ordner == fat:
                raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
            return echt(teile, ordner, *mehr)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=fuege), mock.patch.object(motormodul, "NACHHOLEN", 0.2), \
                self.assertLogs(motormodul._log, "ERROR"):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten(lambda: "Spiel")
            time.sleep(1.5)
            self.m.aufnahme_umschalten()
            satz = self.warte(lambda: self.von("gescheitert"))[0]["text"]
            self.assertRegex(satz, "^Die Aufnahme ist zu groß für das Laufwerk .* sobald du einen Clip-Ordner auf einem anderen Laufwerk wählst")
            time.sleep(2.5)
            self.assertEqual((versuche, len(self.von("gescheitert"))), ([fat], 1))
            self.assertTrue(self.m._e.setze("ordner", str(self.t / "gross")))
            self.m.neu_einstellen()
            d = self.warte(lambda: self.von("gespeichert"), 3.0)[0]
        self.assertEqual((Path(d["pfad"]).parent, d["nachgeholt"]), (self.t / "gross", True))
        self.assertGreater(self.dauer(d["pfad"]), 1.0)
        self.warte(lambda: len(list((self.t / "puffer").iterdir())) == 1)

    def test_erst_zu_gross_dann_kein_platz(self) -> None:
        """Der Nutzer folgt dem Rat und wählt ein anderes Laufwerk. Reicht dort der Platz nicht, erfährt er auch das, aber nur einmal."""
        lies, voll = motormodul.speicherplatz.lies, self.t / "voll"
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=OSError(errno.EFBIG, "x")), \
                mock.patch.object(motormodul.speicherplatz, "lies", lambda o: motormodul.speicherplatz.Platz(1, 1000) if o == voll else lies(o)), \
                mock.patch.object(motormodul, "NACHHOLEN", 0.2), self.assertLogs(motormodul._log, "ERROR"):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten()
            time.sleep(1.2)
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.von("gescheitert"))
            self.assertTrue(self.m._e.setze("ordner", str(voll)))
            self.m.neu_einstellen()
            self.assertIn("passt nicht mehr", self.warte(lambda: self.von("gescheitert")[1:])[0]["text"])
            time.sleep(1.5)
            self.assertEqual(len(self.von("gescheitert")), 2)

    def test_puffer_ohne_platz_fuer_die_letzten_stuecke(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        time.sleep(1.0)
        with mock.patch.object(motormodul.aufnahme, "festhalten", side_effect=OSError(28, "voll")), self.assertLogs(motormodul._log, "ERROR"):
            self.m.aufnahme_umschalten()
            aufnahme = self.warte(lambda: self.von("gespeichert"))[0]
        self.assertGreater(self.dauer(aufnahme["pfad"]), 0.8)
        self.assertEqual(self.von("gescheitert"), [])
        self.warte(lambda: self.zustand()["puffer"] == "laeuft")

    def _haengt_in_aufnahme(self, anhalten: Callable[[], None]) -> None:
        with mock.patch.multiple(motormodul, STOCKT_NACH=1.5, HAENGT_NACH=3.0, NEUSTART_PAUSE=0.05):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.zustand()["aufnahme_seit"])
            erster = self.m._prozess
            self.warte(lambda: self.zustand()["gefuellt"] >= 2)
            anhalten()
            self.assertTrue(self.warte(lambda: self.zustand()["stockt"] and self.zustand())["aufnahme_seit"])
            self.assertIn("ins Stocken", self.warte(lambda: self.von("hinweis"), 12)[0]["text"])
            self.warte(lambda: self.m._prozess not in (None, erster))
            self.assertIsNotNone(erster.poll())
            self.warte(lambda: not self.zustand()["stockt"] and self.zustand()["aufnahme_seit"])
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten()
            gespeichert = self.warte(lambda: self.von("gespeichert"), 12)[0]
            self.assertEqual(gespeichert["art"], "aufnahme")
            self.assertGreater(self.dauer(gespeichert["pfad"]), 2.0)
            self.warte(lambda: self.zustand()["aufnahme_seit"] is None)

    def test_bild_versiegt_waehrend_der_aufnahme(self) -> None:
        self.m._strom._bild = VERSIEGT
        self._haengt_in_aufnahme(lambda: None)

    @unittest.skipUnless(hasattr(signal, "SIGSTOP"), "nur unter Linux")
    def test_angehaltenes_ffmpeg(self) -> None:
        """Reagiert auch nicht mehr auf die Bitte zu enden."""
        self._haengt_in_aufnahme(lambda: os.kill(self.m._prozess.pid, signal.SIGSTOP))

    def test_ruhezustand(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        erster, echte = self.m._prozess, motormodul._uhr
        sprung = iter([0.0, 3600.0])  # springt zwischen zwei aufeinanderfolgenden Fragen, egal bei welcher der Motor gerade ist
        with mock.patch.object(motormodul, "_uhr", lambda: echte() + next(sprung, 7200.0)):
            self.warte(lambda: self.m._prozess not in (None, erster))
        self.assertIn("Ruhezustand", self.von("hinweis")[0]["text"])
        self.assertEqual(self.m._fehlstarts, 0)
        self.assertTrue(self.zustand()["aufnahme_seit"])
        self.m.beende()  # auch mitten in der Unterbrechung geht nichts verloren
        self.assertEqual([d["art"] for d in self.von("gespeichert")], ["aufnahme"])
        self.assertEqual(self.von("gescheitert"), [])

    @unittest.skipIf(os.name == "nt", "dort zählt die Computeruhr nur bei gdigrab, siehe test_windows_strom")
    def test_uhr_umgestellt(self) -> None:
        """x11grab und pulse stempeln mit der Computeruhr: Vorgestellt füllte FFmpeg die Lücke mit einem Standbild, zurückgestellt stand das Bild."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        echte = time.time
        for sprung in (3600.0, 0.0):
            erster = self.m._prozess
            with mock.patch.object(time, "time", lambda: echte() + sprung):
                self.warte(lambda: self.m._prozess not in (None, erster), 3.0)
                self.warte(lambda: self.zustand()["gefuellt"] >= 1 and not self.zustand()["stockt"])
                zweiter = self.m._prozess
                time.sleep(0.5)
                self.assertIs(self.m._prozess, zweiter)
        self.assertIn("Uhr", self.von("hinweis")[0]["text"])
        self.assertEqual(self.m._fehlstarts, 0)
        self.m.clip()
        self.m.aufnahme_umschalten()
        self.warte(lambda: len(self.von("gespeichert")) == 2)
        self.assertEqual(self.von("gescheitert"), [])

    @unittest.skipIf(os.name == "nt", "dort schreibt `Tonquelle` Stille, wenn ein Gerät fehlt")
    def test_ohne_tonserver(self) -> None:
        """Dann nimmt Clipsel ohne Ton auf und sagt es einmal, statt gar nicht zu starten."""
        self.assertTrue(self.m._e.setze("ton", True) and self.m._e.setze("mikrofon", True))
        with mock.patch.dict(os.environ, PULSE_SERVER="unix:/gibt/es/nicht"):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 2)
            self.m.clip()
            pfad = self.warte(lambda: self.von("gespeichert"))[0]["pfad"]
            self.assertGreater(self.dauer(pfad), 0.8)
            erster = self.m._prozess
            self.assertTrue(self.m._e.setze("fps", 60))  # auch ein neuer Start scheitert nicht noch einmal daran
            self.m.neu_einstellen()
            self.warte(lambda: self.m._prozess not in (None, erster) and self.zustand()["gefuellt"] >= 1)
            self.m.beende()
        self.assertEqual([d["text"][:27] for d in self.von("hinweis")], ["Gerade ist kein Ton erreich"])
        self.assertEqual(self.von("gescheitert"), [])

    def test_unterbrochen_und_anders_weiter(self) -> None:
        """Passen die Abschnitte nicht zusammen, werden es nummerierte Clips."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        self.assertTrue(self.m._e.setze("qualitaet", "klein"))
        self.m.neu_einstellen()
        time.sleep(0.3)
        for _ in range(2):  # die ersten beiden Unterbrechungen: danach gilt „klein“, die letzten zwei Abschnitte passen zusammen
            vorher = self.m._prozess
            vorher.kill()
            self.warte(lambda: self.m._prozess not in (None, vorher) and self.zustand()["gefuellt"] >= 1 and not self.zustand()["stockt"])
        self.m.aufnahme_umschalten()
        self.warte(lambda: len(self.von("gespeichert")) == 2)
        namen = sorted(Path(d["pfad"]).name for d in self.von("gespeichert"))
        self.assertRegex(namen[0], r"^Aufnahme [\d -]+ Teil 1\.mp4$")
        self.assertRegex(namen[1], r"^Aufnahme [\d -]+ Teil 2\.mp4$")
        for d in self.von("gespeichert"):
            self.assertGreater(self.dauer(d["pfad"]), 0.5)

    def test_gesperrt_waehrend_der_aufnahme(self) -> None:
        zu = [False]
        self.m._strom.gesperrt = lambda: zu[0]  # type: ignore[method-assign]
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.pause(True)
        self.m.pause(False)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        self.m.pause(True)  # die Aufnahme geht trotzdem weiter
        zu[0] = True
        self.m._prozess.kill()
        self.warte(lambda: self.von("hinweis"))
        time.sleep(1.5)
        self.assertIsNone(self.m._prozess)
        self.assertTrue(self.zustand()["aufnahme_seit"] and self.zustand()["stockt"])
        zu[0] = False
        self.warte(lambda: len(self.von("hinweis")) == 2)
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.von("gespeichert"))
        self.warte(lambda: self.m._prozess is None and not list((self.t / "puffer").iterdir()))
        self.assertEqual(self.von("gescheitert"), [])

    def test_geht_nicht_weiter(self) -> None:
        with mock.patch.object(motormodul, "NEUSTART_PAUSE", 0.05), mock.patch.object(motormodul, "NEUSTARTS", 1):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 1)
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.zustand()["aufnahme_seit"])
            with mock.patch.object(self.m._strom, "starte", side_effect=OSError("weg")), self.assertLogs(motormodul._log):
                self.m._prozess.kill()
                self.assertIn("alle 30 Sekunden", self.warte(lambda: self.von("gescheitert"))[0]["text"])
                time.sleep(0.5)
            self.assertEqual(len(self.von("gescheitert")), 1)
            self.assertTrue(self.zustand()["aufnahme_seit"])
            self.m.aufnahme_umschalten()
            self.warte(lambda: self.von("gespeichert"))

    def test_abschnitte_nach_absturz(self) -> None:
        puffer = self.t / "puffer"
        for name, nummer, sorte in (("lauf-c", 0, "a"), ("aufnahme-a", 1, "a"), ("lauf-b", 2, "b"), ("lauf-d", 1, "a")):
            mache_stuecke(puffer / name)
            (puffer / name / motormodul.MARKE).write_text(json.dumps({"ab": 0, "zeit": 5.0, "nummer": nummer, "sorte": sorte}), "utf-8")
        self.m.ohne_quelle = True
        self.m.starte()
        self.warte(lambda: len(self.von("gespeichert")) == 3)
        dauern = {Path(d["pfad"]).stem.split(" Teil ")[1]: self.dauer(d["pfad"]) for d in self.von("gespeichert")}
        self.assertEqual(sorted(dauern), ["1 (wiederhergestellt)", "2 (wiederhergestellt)", "3 (wiederhergestellt)"])
        self.assertAlmostEqual(dauern["1 (wiederhergestellt)"], 4.0, delta=0.3)
        self.assertAlmostEqual(dauern["2 (wiederhergestellt)"], 2.0, delta=0.3)  # doppelt vorhanden: nicht hineingemischt
        self.warte(lambda: not list(puffer.iterdir()))

    def test_gesperrter_bildschirm(self) -> None:
        zu = [False]
        self.m._strom.gesperrt = lambda: zu[0]  # type: ignore[method-assign]
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        zu[0] = True
        with mock.patch.object(self.m._strom, "gescheitert", return_value="") as gescheitert:
            self.m._prozess.kill()
            self.assertIn("gesperrt", self.warte(lambda: self.zustand()["puffer"] == "wartet" and self.zustand()["text"]))
            time.sleep(1.5)
            self.assertIsNone(self.m._prozess)
            zu[0] = False
            self.warte(lambda: self.zustand()["puffer"] == "laeuft")
            gescheitert.assert_not_called()


class Waechter(unittest.TestCase):
    """Der Wächter allein, mit gedachter Zeit und ohne FFmpeg."""

    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.e = Einstellungen(Path(t.name) / "e.json")
        self.meldungen: list[tuple[str, dict]] = []
        self.m = motormodul.Motor(self.e, lambda n, d: self.meldungen.append((n, d)), Path(t.name) / "puffer", BILD)
        self.strom = self.m._strom = mock.Mock()
        self.strom.tonart.return_value = ()
        self.strom.bild_ruht.return_value = False
        self.strom.gesperrt.return_value = self.strom.umgeschaltet.return_value = False
        self.strom.nimm_besseren.return_value = False
        self.strom.ton_weg.return_value = False
        self.strom.neuer_ausfall.return_value = ""
        self.strom.gescheitert.return_value = ""
        self.strom.hoerbar.side_effect = lambda e: e
        self.strom.starte.return_value.poll.return_value = None
        self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
        self.stelle_uhr()

    def stelle_uhr(self) -> None:
        # Auf 1/1024 gerundet lassen sich ganze Sekunden fehlerfrei zählen. Sonst fehlte an der Grenze je nach Laufzeit des Rechners ein Hauch
        self.jetzt = self.m._gestartet = self.m._geprueft = round(self.m._gestartet * 1024) / 1024
        self.nummer = -1

    def stueck(self) -> None:
        self.nummer += 1
        (self.m._ordner / f"{self.nummer:08d}.ts").write_bytes(b"x")

    def sekunden(self, anzahl: float, schritt: float = 1.0) -> bool:
        """True, wenn FFmpeg danach noch läuft."""
        ende = self.jetzt + anzahl
        while self.jetzt < ende and self.m._prozess is not None:
            self.jetzt += schritt
            self.m._wache(self.jetzt)
        return self.m._prozess is not None

    def laeuft_an(self) -> None:
        for _ in range(3):
            self.stueck()
            self.assertTrue(self.sekunden(1))

    def test_haengt(self) -> None:
        self.laeuft_an()
        self.assertTrue(self.sekunden(motormodul.HAENGT_NACH - 1))
        self.assertTrue(self.m._zustand()["stockt"])
        self.assertFalse(self.sekunden(1))
        self.strom.stoppe.assert_called_once()
        lief, code, _ = self.strom.gescheitert.call_args.args
        self.assertIsNone(code)
        self.assertAlmostEqual(lief, 3, delta=0.1)
        self.assertFalse(self.m._zustand()["stockt"])

    def test_ton_bricht_ab(self) -> None:
        """Gleich neu, aber mit einer kleinen Pause: Meist startet der Tonserver nur neu. Der Bildweg kann nichts dafür."""
        self.laeuft_an()
        self.strom.ton_weg.return_value = True
        self.assertFalse(self.sekunden(1))
        self.strom.gescheitert.assert_not_called()
        self.assertEqual(self.m._fehlstarts, 0)
        self.assertAlmostEqual(self.m._fruehestens - time.monotonic(), motormodul.TON_PAUSE, delta=0.3)
        self.assertEqual(len(self.m._vorher), 1)  # ein Clip kurz danach hat auch die Sekunden davor
        self.assertEqual(self.meldungen, [])
        self.strom.ton_weg.return_value = False
        self.strom.neuer_ausfall.return_value = "Das Mikrofon fehlt."
        self.m._unterbrochen = True
        self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
        self.stelle_uhr()
        self.stueck()
        self.assertTrue(self.sekunden(1))
        self.assertEqual(self.meldungen, [("hinweis", {"text": "Das Mikrofon fehlt."})])

    def test_mikrofon_fehlt_erst_spaeter(self) -> None:
        """Windows öffnet es in einem eigenen Thread. Der Satz kommt dann mitten im Betrieb, und FFmpeg läuft weiter."""
        self.laeuft_an()
        self.strom.neuer_ausfall.side_effect = ["", "Das Mikrofon fehlt.", ""]
        for _ in range(3):
            self.stueck()
            self.m._runde()
        self.assertEqual([m for m in self.meldungen if m[0] == "hinweis"], [("hinweis", {"text": "Das Mikrofon fehlt."})])
        self.strom.stoppe.assert_not_called()

    def test_lange_aufnahme_liest_den_ordner_nicht_staendig(self) -> None:
        """Nach zehn Stunden liegen dort 36 000 Stücke, und den Ordner mehrmals je Sekunde zu lesen kostete ein Drittel eines Prozessorkerns."""
        self.laeuft_an()
        for ab in (0, 2):  # aus einer Unterbrechung weiter, und mit etwas Puffer davor
            self.m._aufnahme, self.m._ab = 1.0, ab
            for _ in range(self.e["laenge"] + 5):
                self.stueck()
                self.m._runde()
            with mock.patch.object(aufnahme, "stuecke", wraps=aufnahme.stuecke) as lies:
                for _ in range(20):
                    self.stueck()
                    self.m._runde()
                    self.assertEqual(self.m._zustand()["gefuellt"], self.e["laenge"])
                    self.assertEqual(self.m._stand, self.nummer)
                lies.assert_not_called()
            self.assertEqual(aufnahme.nummer(aufnahme.stuecke(self.m._ordner)[0]), ab)
        self.m._aufnahme = self.m._ab = None
        self.m._runde()
        self.assertEqual(len(aufnahme.stuecke(self.m._ordner)), self.e["laenge"] + 1 + aufnahme.RESERVE_STUECKE)
        self.assertEqual(self.m._zustand()["gefuellt"], self.e["laenge"])

    def test_warum_ein_clip_geteilt_ist(self) -> None:
        self.strom.sorte.return_value = "libx264"

        def sorte(breite: int, **werte: Any) -> str:
            for name, wert in werte.items():
                self.assertTrue(self.e.setze(name, wert))
            self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, breite, 180)))
            return self.m._sorte
        eine, einzeln = sorte(320, mikrofon=False), sorte(320, mikrofon=True)
        ohne, breit = sorte(320, ton=False, mikrofon=False), sorte(640, ton=False)
        self.assertEqual(len({eine, einzeln, ohne, breit}), 4)
        for sorten, wort in (((eine, einzeln), "Tonspuren"), ((eine, ohne, einzeln), "Tonspuren"), ((ohne, breit), "Bildformat"), ((eine, breit), "Bildformat"),
                             (("lauf-1", "lauf-2"), "Bildformat")):  # aus älteren Marken geht der Grund nicht hervor
            abschnitte = [motormodul.Abschnitt(Path("x"), [Path("x/0.ts")], s) for s in sorten]
            with mock.patch.object(self.m, "_speichere") as speichere:
                self.m._speichere_abschnitte("clip", 0.0, abschnitte, motormodul.ohne_programm)
            for nummer, aufruf in enumerate(speichere.call_args_list, 1):
                satz = aufruf.args[7]
                self.assertIn(wort, satz)
                self.assertTrue(satz.startswith(f"Teil {nummer} von {len(sorten)}, "))

    def test_ton_allein_ist_kein_lebenszeichen(self) -> None:
        self.laeuft_an()
        for _ in range(int(motormodul.HAENGT_NACH)):
            with open(self.m._ordner / f"{self.nummer:08d}.ts", "ab") as f:
                f.write(b"ton")
            self.sekunden(1)
        self.assertIsNone(self.m._prozess)

    def test_gerade_gestartet(self) -> None:
        self.assertTrue(self.sekunden(motormodul.ANLAUF - 1))
        self.assertFalse(self.m._zustand()["stockt"])  # sagt „Startet“
        self.assertFalse(self.sekunden(1))

    def test_kein_fehlalarm(self) -> None:
        self.laeuft_an()
        for name in ("bild_ruht", "gesperrt"):
            with self.subTest(name):
                getattr(self.strom, name).return_value = True
                self.m._gesperrt = name == "gesperrt"
                self.assertTrue(self.sekunden(7200))
                self.assertFalse(self.m._zustand()["stockt"])
                getattr(self.strom, name).return_value = self.m._gesperrt = False
                self.stueck()
                self.assertTrue(self.sekunden(1))
        self.assertTrue(self.sekunden(3600 * 5, 3600))  # die Zeit springt: der Rechner schlief, der Motor war aufgehalten

    def test_wartet_auf_das_erste_bild(self) -> None:
        self.strom.bild_ruht.return_value = True
        self.assertTrue(self.sekunden(600))
        self.assertEqual(self.strom.bild_ruht.call_args.args[1], False)
        self.strom.bild_ruht.return_value = False  # jetzt bewegt sich etwas, und es kommt trotzdem nichts
        self.assertTrue(self.sekunden(motormodul.ANLAUF - 1))
        self.assertFalse(self.sekunden(1))
        self.assertEqual(self.strom.gescheitert.call_args.args[:2], (0.0, None))
        self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
        self.stelle_uhr()
        self.stueck()
        self.sekunden(1)
        self.assertEqual(self.strom.bild_ruht.call_args.args[1], True)

    def test_zu_lange_still(self) -> None:
        """Nach einer so langen Lücke verwirft FFmpeg jedes weitere Bild: neu beginnen, ohne den Weg zu beschuldigen."""
        self.laeuft_an()
        self.strom.bild_ruht.return_value = True
        self.assertTrue(self.sekunden(motormodul.AUFHOLBAR / 60 + 5))
        self.strom.bild_ruht.return_value = False
        self.assertFalse(self.sekunden(1))
        self.strom.gescheitert.assert_not_called()
        self.assertEqual(self.m._fruehestens, 0.0)

    def test_aufnahme_eines_fensters(self) -> None:
        """Weiter geht es nur mit demselben Fenster. Ist es zu, endet die Aufnahme."""
        self.assertTrue(self.e.setze("quelle", "fenster"))
        self.m._bild, self.m._schirm = None, mock.Mock()
        fenster, anderes = Flaeche(0, 0, 320, 180), Flaeche(5, 5, 640, 360)
        self.m._schirm.quelle.return_value = anderes  # inzwischen vorn
        with mock.patch.object(self.m, "_speichere") as speichere, mock.patch.object(self.m, "_frei", return_value=motormodul.MINDEST_FREI):
            self.laeuft_an()
            self.m._beginne_aufnahme()
            self.stueck()
            self.m._schirm.gibt_es.return_value = True
            self.m._schirm.wieder.return_value = None  # gerade verkleinert
            self.m._brich_ab("Unterbrochen.")
            self.m._runde()
            self.assertIsNone(self.m._prozess)
            self.m._schirm.wieder.return_value = fenster
            self.m._runde()
            self.assertEqual(self.m._flaeche, fenster)
            speichere.assert_not_called()
            self.nummer = -1
            self.stueck()
            self.m._schirm.gibt_es.return_value = False
            self.m._brich_ab("Unterbrochen.")
            self.assertEqual(speichere.call_args.args[0], "aufnahme")
            self.assertEqual(len(speichere.call_args.args[2]), 2)
            self.assertEqual(len(speichere.call_args.args[6]), 1)  # eine Naht
        self.assertEqual([n for n, _ in self.meldungen], ["hinweis", "gescheitert"])
        self.assertIsNone(self.m._aufnahme)
        self.m._runde()
        self.assertEqual(self.m._flaeche, anderes)  # der Puffer folgt wieder dem Fenster vorn

    def test_einstellung_aendert_sich_beim_starten(self) -> None:
        """Das Prüfen der Bildwege dauert Sekunden. Die Sorte muss zu dem passen, womit FFmpeg wirklich läuft."""
        vorher = self.m._sorte
        prozess = self.strom.starte.return_value

        def starte(werte: dict, *_: Any) -> Any:
            self.assertEqual(werte["qualitaet"], "mittel")
            self.assertTrue(self.e.setze("qualitaet", "klein"))
            return prozess
        with mock.patch.object(self.strom, "starte", side_effect=starte):
            self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
        self.assertEqual(self.m._sorte, vorher)
        self.assertNotEqual(self.m._art, self.m._einstellung_art())  # der Puffer beginnt gleich noch einmal neu

    def test_andere_tonspuren_sind_eine_andere_sorte(self) -> None:
        """Abschnitte mit einer und mit drei Tonspuren passen nicht in eine Datei."""
        sorten = []
        for ton, mikrofon in ((False, True), (True, False), (True, True)):
            for name, wert in (("ton", ton), ("mikrofon", mikrofon)):
                self.assertTrue(self.e.setze(name, wert))
            self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
            sorten.append(self.m._sorte)
        self.assertEqual(sorten[0], sorten[1])  # ein Ton allein ist eine Spur
        self.assertNotEqual(sorten[1], sorten[2])

    def test_besserer_encoder_nie_waehrend_einer_aufnahme(self) -> None:
        self.m._schirm = mock.Mock()
        self.strom.nimm_besseren.return_value = True
        with mock.patch.object(self.m, "_frei", return_value=motormodul.MINDEST_FREI), mock.patch.object(self.m, "_speichere"):
            self.laeuft_an()
            self.m._runde()
            self.strom.nimm_besseren.assert_not_called()  # eben erst gestartet
            self.m._gestartet -= motormodul.GESUND_NACH + 1
            self.m._beginne_aufnahme()
            self.m._runde()
            self.strom.nimm_besseren.assert_not_called()
            self.stueck()
            self.m._beende_aufnahme()
            self.m._ordner.joinpath("alt").touch()
            self.m._runde()
        self.strom.nimm_besseren.assert_called_once()
        self.strom.stoppe.assert_called_once()
        self.assertIsNotNone(self.m._prozess)  # und gleich weiter
        self.assertFalse(self.m._ordner.joinpath("alt").exists())

    def test_langsame_platte(self) -> None:
        self.laeuft_an()
        with mock.patch.object(self.m, "_platte_antwortet", return_value=False), self.assertLogs(motormodul._log, "WARNING"):
            self.assertTrue(self.sekunden(40))
            self.stueck()
            self.assertTrue(self.sekunden(40))  # es kam doch etwas: die Geduld beginnt von vorn
            self.assertFalse(self.sekunden(60))  # aber nicht ewig
        self.m._ordner = self.m._puffer / "weg"
        self.assertFalse(self.m._platte_antwortet())

    def test_pausen_wachsen(self) -> None:
        pausen = []
        for _ in range(5):
            self.m._fehlstart()
            pausen.append(round(self.m._fruehestens - time.monotonic(), 1))
        self.assertEqual(pausen, [0.5, 2.0, 8.0, 30.0, 30.0])
        self.assertTrue(self.m._gescheitert)
        self.m._sofort()
        pausen.clear()
        for _ in range(5):
            self.m._fehlstart(umgeschaltet=True)
            pausen.append(round(self.m._fruehestens - time.monotonic(), 1))
        self.assertEqual(pausen, [0.5, 0.5, 2.0, 8.0, 30.0])

    def test_ursache_im_protokoll(self) -> None:
        """Mit dem Text, den FFmpeg 9.0.2 wirklich schreibt. Die letzten Zeilen sagen nie, woran es lag."""
        grund = "[Parsed_ddagrab_0 @ 0000019f06ce48c0] Failed to enumerate DXGI output 9"
        folgen = ["[Parsed_ddagrab_0 @ 0000019f06ce48c0] Failed to configure output pad on Parsed_ddagrab_0",
                  "[fc#0 @ 0000019f072c4540] Error configuring filter graph: Generic error in an external library",
                  "[fc#0 @ 0000019f072c4540] Task finished with error code: -542398533 (Generic error in an external library)",
                  "[vost#0:0/h264_nvenc @ 0000019f06f51940] [enc:h264_nvenc @ 0000019f06e6fcc0] Could not open encoder before EOF"]
        self.assertEqual(motormodul._ursache([grund, *folgen]), grund)
        self.assertEqual(motormodul._ursache(["alt", "davor", grund, *folgen]), f"davor / {grund}")
        self.assertEqual(motormodul._ursache(folgen[2:]), " / ".join(folgen[2:]))
        neun_eins = "[fc#0 @ 000001c96bac1640] Task finished with error: Generic error in an external library"
        self.assertEqual(motormodul._ursache([grund, neun_eins, *folgen[3:]]), grund)
        self.assertEqual((motormodul._ursache(["eine"]), motormodul._ursache([])), ("eine", ""))

    def test_lange_aufnahme_kostet_nicht_mehr(self) -> None:
        """Der Zustand wird mehrmals je Sekunde gefragt und darf nicht jedes Stück einer langen Aufnahme ansehen."""
        for _ in range(500):
            self.stueck()
        with mock.patch.object(Path, "stat", autospec=True, side_effect=Path.stat) as stat, \
                mock.patch.object(motormodul.aufnahme, "stuecke", side_effect=motormodul.aufnahme.stuecke) as stuecke:
            self.assertEqual(self.m._zustand()["gefuellt"], self.e["laenge"])
            self.m._wache(self.jetzt)
        self.assertLess(stat.call_count, self.e["laenge"] + 10)
        self.assertTrue(all(aufruf.args[1] for aufruf in stuecke.call_args_list))  # jeder nimmt nur die neuesten

    def test_clip_neben_langer_aufnahme(self) -> None:
        """Nach acht Stunden sind es 28 800 Stücke: Sieht ein Clip jedes an, steht der Motor unter Windows sekundenlang."""
        for _ in range(500):
            self.stueck()
        with mock.patch.object(Path, "stat", autospec=True, side_effect=Path.stat) as stat:
            abschnitte = self.m._letzte_sekunden(15)
        self.assertEqual([aufnahme.nummer(s) for s in abschnitte[0].teile], list(range(self.nummer - 15, self.nummer + 1)))
        self.assertLess(stat.call_count, 30)

    def test_clip_ueberspringt_keine_luecke(self) -> None:
        """Ein altes Stück, das sich nicht löschen ließ, gehört nicht in den Clip: Er hätte dort ein Loch von Minuten."""
        self.stueck()
        self.nummer = 500
        for _ in range(6):
            self.stueck()
        (self.m._ordner / "00000503.ts").write_bytes(b"")  # leer, etwa bei kurz voller Platte: kein Grund, alles davor wegzulassen
        with mock.patch.object(self.m, "_speichere") as speichere:
            self.m._bearbeite("clip", (None, 0.0, motormodul.ohne_programm, 60))
            self.m._faellige_clips(float("inf"))
        self.assertEqual([motormodul.aufnahme.nummer(s) for s in speichere.call_args.args[1]], [501, 502, 504, 505, 506])

    def test_langer_puffer_kostet_nicht_mehr(self) -> None:
        """Der Zustand wird mehrmals je Sekunde gefragt; bei 5 Minuten wären das unter Windows Tausende Dateifragen."""
        self.assertTrue(self.e.setze("laenge", 300))
        for _ in range(302):
            self.stueck()
        with mock.patch.object(Path, "stat", autospec=True, side_effect=Path.stat) as stat:
            self.assertEqual(self.m._zustand()["gefuellt"], 300)
        self.assertLess(stat.call_count, 10)
        for _ in range(2):  # eben begonnen, noch leer
            self.stueck()
            (self.m._ordner / f"{self.nummer:08d}.ts").write_bytes(b"")
        self.m._puffer_ab = 298
        self.assertEqual(self.m._zustand()["gefuellt"], 3)

    # ---- Der Puffer über einen Neustart von FFmpeg hinweg ----

    def vorlauf(self, stuecke: int = 10) -> Path:
        """FFmpeg hat so viele Stücke geschrieben und endet dann."""
        for _ in range(stuecke):
            self.stueck()
        self.m._ohne = 0.0
        ordner = self.m._ordner
        self.m._brich_ab("")
        self.nummer = -1
        return ordner

    def clip(self, laenge: int = 15) -> list[tuple[int, int]]:
        """Je Datei die Zahl der Stücke und der Nähte."""
        with mock.patch.object(self.m, "_speichere") as speichere:
            self.m._bearbeite("clip", (None, 0.0, motormodul.ohne_programm, laenge))
            self.m._faellige_clips(float("inf"))
        return [(len(ruf.args[1]), len(ruf.args[6])) for ruf in speichere.call_args_list]

    def test_vorlauf_zaehlt_nur_in_den_letzten_sekunden(self) -> None:
        ordner, uhr = self.vorlauf(), [motormodul._uhr()]
        with mock.patch.object(motormodul, "_uhr", lambda: uhr[0]):
            self.assertEqual(self.clip(), [(10, 0)])  # auch solange gar nichts läuft
            self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
            uhr[0] += 9
            for _ in range(9):
                self.stueck()
            self.assertEqual(self.clip(), [(16, 1)])  # gleiche Sorte: eine Datei mit einer Naht
            self.m._raeume_vorher()
            self.assertEqual(len(motormodul.aufnahme.stuecke(ordner)), 10)  # der Puffer hält 30 Sekunden
            uhr[0] += 16
            self.m._raeume_vorher()
            self.assertEqual(len(motormodul.aufnahme.stuecke(ordner)), 6)
            uhr[0] += 6
            self.m._raeume_vorher()
        self.assertFalse(ordner.exists())
        self.assertEqual(self.m._vorher, [])

    def test_vorlauf_in_anderer_groesse(self) -> None:
        self.vorlauf()
        self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 640, 360)))
        self.stueck()
        self.assertEqual(self.clip(), [(10, 0)])  # ein angefangenes Stück allein ist keine Datei wert
        self.stueck()
        self.assertEqual(self.clip(), [(10, 0), (2, 0)])
        self.vorlauf(3)  # gleich noch ein Wechsel, wie beim Start mancher Spiele
        self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
        self.stueck()
        self.stueck()
        self.assertEqual(len(self.clip()), 3)

    def test_vorlauf_verschwindet_wenn_er_nicht_mehr_gilt(self) -> None:
        """Pause und neue Einstellungen beginnen den Puffer weiter wirklich neu, das Ende räumt alles weg."""
        for name in ("pause", "einstellungen", "ende"):
            with self.subTest(name):
                ordner = self.vorlauf()
                self.assertTrue(ordner.exists())
                self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
                if name == "pause":
                    self.m._bearbeite("pause", True)
                    self.m._bearbeite("pause", False)
                elif name == "einstellungen":
                    self.assertTrue(self.e.setze("qualitaet", "klein"))
                    with mock.patch.object(self.m, "_frei", return_value=10 ** 12):
                        self.m._runde()
                else:
                    self.m._schluss()
                self.assertFalse(ordner.exists())
                self.assertEqual(self.m._vorher, [])
                if self.m._ordner is None:
                    self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))

    def test_vorlauf_anderes_fenster(self) -> None:
        self.assertTrue(self.e.setze("quelle", "fenster"))

        class Fenster(Flaeche):
            hwnd = 7

        class Anderes(Flaeche):
            hwnd = 8
        self.m._flaeche = Fenster(0, 0, 320, 180)
        self.vorlauf()
        self.assertTrue(self.m._starte_ffmpeg(Fenster(0, 0, 640, 360)))
        self.assertEqual(len(self.m._vorher), 1)
        self.assertTrue(self.m._starte_ffmpeg(Anderes(0, 0, 640, 360)))
        self.assertEqual(self.m._vorher, [])

    def test_vorlauf_braucht_nicht_mehr_platz(self) -> None:
        ordner = self.vorlauf(10)
        self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
        for _ in range(3):
            self.stueck()
        with mock.patch.object(self.m, "_grenze", return_value=8):
            self.m._raeume_vorher()
        self.assertEqual([motormodul.aufnahme.nummer(s) for s in motormodul.aufnahme.stuecke(ordner)], [5, 6, 7, 8, 9])

    def test_vorlauf_weicht_wenn_der_datentraeger_voll_ist(self) -> None:
        """Daran ist FFmpeg vielleicht gerade gescheitert. Sonst käme erst wieder eines hoch, wenn der Vorlauf zu alt ist."""
        ordner = self.vorlauf()
        with mock.patch.object(self.m, "_frei", return_value=motormodul.LUFT - 1):
            self.m._raeume_vorher()
        self.assertFalse(ordner.exists())
        self.assertEqual(self.m._vorher, [])

    def test_vorlauf_einer_aufnahme(self) -> None:
        """Seine Stücke gehören zugleich der Aufnahme und bleiben, bis sie gespeichert ist."""
        with mock.patch.object(self.m, "_frei", return_value=10 ** 12):
            self.stueck()
            self.m._beginne_aufnahme()
            ordner = self.vorlauf(5)
            self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
            self.stueck()
            self.assertEqual(self.clip(), [(7, 1)])
            with mock.patch.object(motormodul, "_uhr", lambda echt=motormodul._uhr: echt() + 1000):
                self.m._raeume_vorher()
            self.assertEqual(self.m._vorher, [])
            self.assertEqual(len(motormodul.aufnahme.stuecke(ordner)), 6)
            with mock.patch.object(self.m, "_speichere") as speichere:
                self.m._beende_aufnahme()
            self.assertEqual(len(speichere.call_args.args[1]), 7)

    def test_vorlauf_nach_dem_ende_der_aufnahme(self) -> None:
        """Das Speichern löscht die Stücke der Aufnahme in einem anderen Thread. Der nächste Clip braucht dieselben noch."""
        with mock.patch.object(self.m, "_frei", return_value=10 ** 12):
            self.stueck()
            self.m._beginne_aufnahme()
            self.vorlauf(5)
            self.assertTrue(self.m._starte_ffmpeg(Flaeche(0, 0, 320, 180)))
            self.stueck()
            with mock.patch.object(self.m, "_speichere") as speichere:
                self.m._beende_aufnahme()
            teile, quellen = speichere.call_args.args[1:3]
            self.assertEqual(len(teile), 7)
            self.assertTrue(all((q / motormodul.MARKE).exists() for q in quellen))
            for q in quellen:
                motormodul._loesche(q)
            self.assertEqual(self.clip(), [(7, 1)])
            with mock.patch.object(motormodul, "_uhr", lambda echt=motormodul._uhr: echt() + 1000):
                self.m._raeume_vorher()
            self.assertEqual(list(self.m._puffer.glob("*/" + motormodul.MARKE)), [d / motormodul.MARKE for d in self.m._puffer.glob("sichern-*")])
            self.assertEqual(len(list(self.m._puffer.glob("lauf-*"))), 1)

    def test_marke_der_aufnahme_wandert_in_einem_zug(self) -> None:
        """Bei einem Absturz am Ende der Aufnahme ist jedes Stück genau einmal vorgemerkt, nie doppelt und nie gar nicht."""
        with mock.patch.object(self.m, "_frei", return_value=10 ** 12):
            self.stueck()
            self.m._beginne_aufnahme()
            echt, da = motormodul.os.replace, []

            def replace(*werte: Path) -> None:
                da.append(len(list(self.m._puffer.glob("*/" + motormodul.MARKE))))
                echt(*werte)
                da.append(len(list(self.m._puffer.glob("*/" + motormodul.MARKE))))
            with mock.patch.object(motormodul.os, "replace", replace), mock.patch.object(self.m, "_speichere"):
                self.m._beende_aufnahme()
        self.assertEqual(da, [1, 1])

    def test_vorlauf_der_aufnahme_nicht_zu_trennen(self) -> None:
        """Etwa bei vollem Datenträger: Die Aufnahme geht vor, der nächste Clip ist dann kürzer."""
        with mock.patch.object(self.m, "_frei", return_value=10 ** 12):
            self.m._beginne_aufnahme()
            ordner = self.vorlauf(5)
            with mock.patch.object(motormodul.aufnahme, "festhalten", side_effect=OSError(28, "voll")), \
                    mock.patch.object(self.m, "_speichere") as speichere, self.assertLogs(motormodul._log, "WARNING"):
                self.m._beende_aufnahme()
        self.assertEqual(speichere.call_args.args[2], [ordner])
        self.assertTrue((ordner / motormodul.MARKE).exists())
        self.assertEqual(self.m._vorher, [])

    def test_vorlauf_mit_alten_einstellungen(self) -> None:
        """Mikrofon aus oder andere Quelle, während gerade kein FFmpeg läuft: Das Alte darf in keinen Clip von danach."""
        ordner = self.vorlauf()
        self.strom.tonart.return_value = ("anders",)
        with mock.patch.object(self.m, "_frei", return_value=10 ** 12), mock.patch.object(self.m, "_quelle", return_value=None):
            self.m._bearbeite("neu", None)
            self.m._runde()
        self.assertFalse(ordner.exists())
        self.m._bearbeite("clip", (None, 0.0, motormodul.ohne_programm, 0))
        self.assertIn("leer", self.meldungen[-1][1]["text"])

    def test_verschwundene_stuecke_verschlucken_keinen_clip(self) -> None:
        self.stueck()
        self.m._bearbeite("clip", (None, 0.0, motormodul.ohne_programm, 0))
        with mock.patch.object(self.m, "_teile", side_effect=FileNotFoundError(2, "weg")):
            self.m._faellige_clips(float("inf"))
        self.assertEqual(self.meldungen[-1], ("gescheitert", {"art": "clip", "text": "Der Clip konnte nicht gesichert werden: weg"}))

    def test_zweiter_clip_mit_eigener_laenge(self) -> None:
        """Der Puffer hält die längere Länge, aber nur mit belegter Taste; die erste speichert weiter genau ihre eigene."""
        def nummern() -> tuple[int, int]:
            with mock.patch.object(self.m, "_frei", return_value=motormodul.MINDEST_FREI):
                self.m._runde()
            stuecke = motormodul.aufnahme.stuecke(self.m._ordner)
            return motormodul.aufnahme.nummer(stuecke[0]), len(stuecke)

        def clips() -> list[int]:
            with mock.patch.object(self.m, "_speichere") as speichere:
                self.m.clip()
                self.m.clip(None, motormodul.ohne_programm, self.e["laenge2"])
                while not self.m._auftraege.empty():
                    self.m._bearbeite(*self.m._auftraege.get())
                self.m._faellige_clips(float("inf"))
            return [len(ruf.args[1]) for ruf in speichere.call_args_list]
        for name, wert in (("laenge", 15), ("laenge2", 60)):
            self.assertTrue(self.e.setze(name, wert))
        erster, reserve = self.m._prozess, 1 + motormodul.aufnahme.RESERVE_STUECKE
        for _ in range(100):
            self.stueck()
        self.assertEqual(self.m._zustand()["gefuellt"], 15)
        self.assertEqual(nummern(), (100 - 15 - reserve, 15 + reserve))  # nicht belegt: `laenge2` zählt nicht

        self.assertTrue(self.e.setze("taste_clip2", "Alt+F10"))
        self.m._bearbeite("neu", None)
        for _ in range(5):
            self.stueck()
        nummern()
        self.assertEqual(clips(), [16, 23])  # noch nicht so weit gefüllt: alles, was da ist
        self.assertEqual(self.m._zustand()["gefuellt"], 22)
        for _ in range(100):
            self.stueck()
        self.assertEqual(nummern()[1], 60 + reserve)
        self.assertEqual(clips(), [16, 61])
        self.assertEqual(self.m._zustand()["gefuellt"], 60)

        with mock.patch.object(self.m, "_frei", return_value=motormodul.MINDEST_FREI):
            self.m._beginne_aufnahme()
        ab = self.m._ab
        for _ in range(80):
            self.stueck()
        for name, wert in (("laenge2", 15), ("laenge2", 300), ("taste_clip2", "Alt+F11"), ("taste_clip2", "")):
            self.assertTrue(self.e.setze(name, wert))
            self.m._bearbeite("neu", None)
            nummern()
        self.assertEqual(nummern(), (ab + 80 - 15 - aufnahme.RESERVE_STUECKE, 15 + reserve))
        beides = vollstaendig(aufnahme.stuecke(self.m._ordner), [], [self.m._ablage])[0]
        self.assertEqual([aufnahme.nummer(s) for s in beides], list(range(ab, ab + 81)))  # die Aufnahme bleibt ganz, davor ist nichts mehr nötig
        self.assertIs(self.m._prozess, erster)
        self.strom.stoppe.assert_not_called()
        self.assertEqual([n for n, _ in self.meldungen if n == "hinweis"], [])

    def test_puffergrenze_rechnet_mit_dem_laengeren_clip(self) -> None:
        for name, wert in (("laenge", 30), ("laenge2", 300), ("qualitaet", "hoch")):
            self.assertTrue(self.e.setze(name, wert))
        grenze = motormodul.aufnahme.GRENZE_BYTES
        with mock.patch.object(self.m, "_frei", return_value=100 * grenze):
            self.assertEqual(self.m._grenze(), grenze)
            self.assertTrue(self.e.setze("taste_clip2", "Alt+F10"))
            self.assertEqual(self.m._grenze(), motormodul.aufnahme.puffergrenze(300, "hoch"))
        for _ in range(100):
            self.stueck()
        self.m._pruefe_laenge()
        self.assertIn("etwa 99 Sekunden", self.meldungen[0][1]["text"])

    def test_puffer_passt_nicht_auf_die_platte(self) -> None:
        for name, wert in (("laenge", 300), ("qualitaet", "hoch")):
            self.assertTrue(self.e.setze(name, wert))
        grenze = motormodul.aufnahme.GRENZE_BYTES
        soll = motormodul.aufnahme.puffergrenze(300, "hoch")
        for frei, erwartet in ((100 * grenze, soll), (grenze + motormodul.MINDEST_FREI + 5, grenze + 5), (0, grenze)):
            with mock.patch.object(self.m, "_frei", return_value=frei):
                self.assertEqual(self.m._grenze(), erwartet)
        for _ in range(10):
            self.stueck()
        self.m._pruefe_laenge()
        self.m._pruefe_laenge()
        self.assertEqual([n for n, _ in self.meldungen], ["hinweis"])  # nur einmal
        self.assertIn("etwa 9 Sekunden", self.meldungen[0][1]["text"])


if __name__ == "__main__":
    unittest.main()

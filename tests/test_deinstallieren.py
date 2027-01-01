"""„Clipsel deinstallieren“ mit einer Attrappe für `pkexec` und eigenen Ordnern. Das echte Paket, die echten Einstellungen und der echte
Puffer sind nie in Reichweite: Die Wache unten lässt in diesem Prozess keinen Befehl durch, der etwas entfernen könnte."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, Optional
from unittest import mock

from clipping import deinstallieren, linuxstart, pfade
from clipping.ablauf import Ablauf
from clipping.deinstallieren import BEFEHL, Deinstallation
from clipping.einstellungen import Einstellungen
from clipping.gemeinsam import pruefe_nachricht
from clipping.kleinkopie import Kleinkopie, _pruefsumme
from clipping.motor import Motor

WURZEL = Path(__file__).resolve().parent.parent
ECHT = ("pkexec", "sudo", "apt", "apt-get", "dpkg", "aptitude")


def verboten(teile: list[str]) -> bool:
    """Ein echter Befehl, der etwas entfernen könnte; erlaubt sind nur die Simulation und die Attrappe, sie startet selbst nichts."""
    if Path(teile[0]).is_relative_to(tempfile.gettempdir()) and teile[0].endswith("/attrappe/pkexec"):
        return False
    return "-s" not in teile and any(os.path.basename(t) in ECHT and (t.startswith(("/usr/", "/bin/", "/sbin/")) or "/" not in t) for t in teile)


def _wache(ereignis: str, werte: tuple) -> None:
    """Gilt bis zum Ende des Prozesses und für alles, was `subprocess` startet."""
    if ereignis == "subprocess.Popen" and verboten([str(werte[0]), *map(str, werte[1])]):
        raise AssertionError(f"echter Befehl: {werte[1]}")


sys.addaudithook(_wache)

# Löscht den nachgestellten Programmordner wie apt oder tut eben nichts; was sie tun soll, steht neben ihr
ATTRAPPE = """#!{python} -I
import json, os, pathlib, shutil, sys
hier = pathlib.Path(__file__).parent
wie = json.loads((hier / "wie.json").read_text())
with open(hier / "aufrufe", "a") as f:
    f.write(json.dumps([sys.argv[1:], os.getcwd(), os.getsid(0) == os.getpid()]) + "\\n")
if wie["weg"]:
    usr = hier.parent / "usr"  # nie ein Pfad von außen
    shutil.rmtree(usr / "share/clipsel")
    (usr / "bin/clipsel").unlink()
print("E: eine Meldung von apt", file=sys.stderr)
sys.exit(wie["code"])
"""


@unittest.skipIf(sys.platform == "win32", "nur Linux")
class Basis(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name).resolve()
        self.usr = self.t / "usr"
        self.programm = self.usr / "share/clipsel"
        self.schreibe(self.programm / "clipping/__init__.py")
        self.schreibe(self.usr / "bin/clipsel")
        self.attrappe = self.t / "attrappe/pkexec"
        self.schreibe(self.attrappe, ATTRAPPE.format(python=sys.executable))
        self.attrappe.chmod(0o755)
        umgebung = {"HOME": str(self.t / "heim"), "XDG_CONFIG_HOME": str(self.t / "config"), "XDG_CACHE_HOME": str(self.t / "cache"),
                    "XDG_DATA_HOME": str(self.t / "daten")}
        for ersatz in (mock.patch.dict(os.environ, umgebung), mock.patch.object(linuxstart, "WURZEL", self.programm),
                       mock.patch.object(deinstallieren, "ORT", self.programm),
                       mock.patch.object(deinstallieren, "BEFEHL", (str(self.attrappe), *BEFEHL[1:]))):
            ersatz.start()
            self.addCleanup(ersatz.stop)
        os.environ.pop("CLIPSEL_ORDNER", None)
        for pfad in (pfade.puffer(), pfade.webdaten(), pfade.einstellungsdatei(), pfade.sterne(), linuxstart._datei("autostart"), Path.home(),
                     Path(deinstallieren.BEFEHL[0])):
            self.assertTrue(pfad.is_relative_to(self.t), pfad)
        self.clips = self.t / "heim/Videos/Clips"
        self.clip = self.schreibe(self.clips / "Clip 2026-12-31 20-15-00.mp4", "clip")
        self.cache = self.t / "cache/clipsel"
        self.config = self.t / "config/clipsel"
        self.wie()

    def wie(self, weg: bool = True, code: int = 0) -> None:
        self.schreibe(self.attrappe.with_name("wie.json"), json.dumps({"weg": weg, "code": code}))

    def aufrufe(self) -> list:
        datei = self.attrappe.with_name("aufrufe")
        return [json.loads(z) for z in datei.read_text().splitlines()] if datei.exists() else []

    @staticmethod
    def schreibe(datei: Path, inhalt: str = "x") -> Path:
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(inhalt, "utf-8")
        return datei

    def inhalt(self, ordner: Path) -> set[str]:
        return {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if not p.is_dir() or p.is_symlink()}

    def lauf(self, name: str, *marken: str, zeit: float = 100.0, stueck: str = "bild", **mehr: Any) -> Path:
        """Ein Ordner im Puffer, die Marken schreibt der Motor."""
        ordner = pfade.puffer() / name
        self.schreibe(ordner / "00000007.ts", stueck)
        self.schreibe(ordner / "ffmpeg.log")
        for marke in marken:
            Motor._schreibe_marke(ordner, 7, zeit, 0, "sorte", marke, **mehr)
        return ordner

    def klein(self, clipordner: Optional[Path] = None) -> Kleinkopie:
        einstellungen = mock.Mock(ordner=lambda: clipordner or self.clips)
        return Kleinkopie(mock.Mock(), pfade.klein(), einstellungen, mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock())


class Wache(unittest.TestCase):
    def test_erkennt_echte_befehle(self) -> None:
        """Nur die Regel. Zum Ausprobieren wird hier nie einer gestartet, sonst hinge alles an der Wache, die geprüft wird."""
        for befehl in (BEFEHL, ["pkexec", "true"], ["sudo", "true"], ["/usr/bin/apt-get", "remove", "x"], ["env", "apt", "remove", "x"]):
            self.assertTrue(verboten(list(befehl)), befehl)
            with self.assertRaises(AssertionError):
                _wache("subprocess.Popen", (befehl[0], list(befehl), None, None))
        self.assertFalse(verboten(["/usr/bin/apt-get", "-s", "remove", "clipsel"]))
        self.assertFalse(verboten([f"{tempfile.gettempdir()}/x/attrappe/pkexec", *BEFEHL[1:]]))


class Befehl(Basis):
    def test_fest_und_absolut(self) -> None:
        self.assertEqual(BEFEHL, ("/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/apt-get", "--assume-yes", "--no-purge",
                                  "--no-auto-remove", "remove", "clipsel"))

    def test_entfernt_genau_clipsel(self) -> None:
        """Nur die Simulation von apt, auch gegen eine apt.conf, die aufräumen und alles löschen will."""
        if not shutil.which("apt-get") or subprocess.run(["dpkg-query", "-W", "clipsel"], capture_output=True).returncode:
            self.skipTest("Clipsel ist hier nicht installiert")
        aus = subprocess.run(["/usr/bin/apt-get", "-s", "-o", "APT::Get::AutomaticRemove=true", "-o", "APT::Get::Purge=true", *BEFEHL[3:]],
                             capture_output=True, text=True, check=True, env={**os.environ, "LC_ALL": "C"}).stdout
        taten = [z.split()[:2] for z in aus.splitlines() if z.startswith(("Remv", "Purg", "Inst", "Conf"))]
        self.assertEqual(taten, [["Remv", "clipsel"]])

    def test_nur_vom_installierten_paket(self) -> None:
        self.assertTrue(deinstallieren.moeglich())
        with mock.patch.object(deinstallieren, "ORT", Path("/usr/share/clipsel")):  # nur entpackt
            self.assertTrue(linuxstart.aus_paket())
            self.assertFalse(deinstallieren.moeglich())
            self.assertEqual(deinstallieren.entferne(), "gescheitert")
        with mock.patch.dict(os.environ, {"CLIPSEL_ORDNER": str(self.t / "probe")}):
            self.assertFalse(deinstallieren.moeglich())
            self.assertEqual(deinstallieren.entferne(), "gescheitert")
        with mock.patch.object(linuxstart, "WURZEL", WURZEL):  # aus dem Quelltext
            self.assertFalse(deinstallieren.moeglich())
            self.assertEqual(deinstallieren.entferne(), "gescheitert")
        self.assertEqual(self.aufrufe(), [])

    def test_ergebnis(self) -> None:
        for code, was in ((126, "abgebrochen"), (127, "verboten"), (100, "gescheitert"), (0, "gescheitert")):
            self.wie(weg=False, code=code)
            with self.assertLogs("clipping.deinstallieren", "WARNING") as log:
                self.assertEqual(deinstallieren.entferne(), was, code)
            self.assertIn("eine Meldung von apt", log.output[0])
        self.assertEqual(self.aufrufe(), [[list(BEFEHL[1:]), "/", True]] * 4)
        self.wie(code=100)  # entfernt, erst danach ging etwas anderes schief
        self.assertEqual(deinstallieren.entferne(), "weg")

    def test_ohne_pkexec(self) -> None:
        self.attrappe.unlink()
        self.assertEqual(deinstallieren.entferne(), "fehlt")
        self.schreibe(self.attrappe, "#!/gibt/es/nicht\n").chmod(0o755)
        with self.assertLogs("clipping.deinstallieren", "ERROR"):
            self.assertEqual(deinstallieren.entferne(), "gescheitert")


class Aufraeumen(Basis):
    def fuelle(self) -> None:
        """Alles, was Clipsel bei den Zwischendaten anlegt."""
        self.lauf("lauf-1-2-3")
        self.schreibe(pfade.puffer() / "lauf-1-2-3/erledigt")
        self.schreibe(pfade.puffer() / "gespeichert-weg.json", '["sichern-schon-weg"]')
        for name in ("vorschau.json", "vorschau.teil", "programm.log", "fenster.json", f"vorschau/{'a' * 24}.jpg", f"vorschau/{'b' * 24}.140.teil"):
            self.schreibe(self.cache / name)
        self.schreibe(pfade.klein() / ("c" * 16 + _pruefsumme("Clip.mp4", 8)) / "Clip.mp4")
        for name in ("cache/WebKitCache/Version 17/salt", "cache/hsts-storage.sqlite", "mediakeys/v1/salt", "storage/salt", "hsts-storage.sqlite"):
            self.schreibe(pfade.webdaten() / name)

    def raeume(self, clipordner: Optional[Path] = None) -> None:
        deinstallieren.raeume_zwischendaten(clipordner or self.clips, self.klein(clipordner))

    def test_nichts_bleibt(self) -> None:
        self.fuelle()
        self.raeume()
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.clip.read_text(), "clip")
        self.raeume()  # noch einmal, es gibt nichts mehr

    def test_fremdes_bleibt(self) -> None:
        self.fuelle()
        fremd = {"notiz.txt", "vorschau/urlaub.jpg", "klein/brief.mp4", f"klein/{'d' * 24}/brief.mp4", "puffer/anderes/00000001.ts", "web/eigenes/a.txt"}
        for name in fremd:
            self.schreibe(self.cache / name)
        self.raeume()
        self.assertEqual(self.inhalt(self.cache), fremd)

    def test_kein_verweis_nach_draussen(self) -> None:
        self.fuelle()
        draussen = {self.schreibe(self.t / "draussen" / n) for n in ("a.txt", "00000001.ts", f"{'a' * 24}.jpg")}
        for name in ("puffer/lauf-9-9-9", "puffer/lauf-1-2-3/verweis", "web/storage/verweis", "web/databases", f"klein/{'e' * 24}", "web/cache/datei"):
            (self.cache / name).symlink_to(self.t / "draussen" / ("a.txt" if name.endswith("datei") else ""))
        self.raeume()
        self.assertTrue(all(d.read_text() == "x" for d in draussen))

    def test_ganze_ordner_sind_verweise(self) -> None:
        for name in ("puffer", "vorschau", "klein", "web", ""):
            self.fuelle()
            ort, ziel = self.cache / name, self.t / f"platte-{name}"
            ort.rename(ziel)
            ort.symlink_to(ziel)
            vorher = self.inhalt(ziel)
            self.raeume()
            self.assertEqual(self.inhalt(ziel), vorher, name)
            ort.unlink()

    def test_clips_zwischen_den_zwischendaten(self) -> None:
        """Der Clip-Ordner darf überall liegen, auch ein früherer, den niemand mehr kennt."""
        for ort in ("web", "web/storage", "web/storage/Clips", "vorschau", "klein", "klein/" + "c" * 24, "puffer", "puffer/lauf-1-2-3", "puffer/Clips", ""):
            for jetziger in (True, False):
                with self.subTest(ort=ort, jetziger=jetziger):
                    self.fuelle()
                    clips = {self.schreibe(self.cache / ort / n, n) for n in ("Clip 2026-12-31 20-15-00.mp4", "Bild.PNG", "a.webm", "b.gif", "c.mp3")}
                    self.raeume(self.cache / ort if jetziger else None)
                    for clip in clips:
                        self.assertEqual(clip.read_text(), clip.name)
                    shutil.rmtree(self.cache)

    def test_leerer_clipordner_und_was_daneben_liegt(self) -> None:
        ordner = pfade.webdaten() / "storage/Clips"
        ordner.mkdir(parents=True)
        self.raeume(ordner)
        self.assertTrue(ordner.is_dir())
        notiz = self.schreibe(ordner / "notiz.txt")
        self.raeume(ordner)
        self.assertTrue(notiz.exists())

    def test_ungespeichertes_bleibt(self) -> None:
        self.fuelle()
        clip = self.lauf("sichern-1-2-4", "aufnahme.json", art="clip")
        vorgemerkt = self.lauf("lauf-1-2-5", "clip-200.0.json", zeit=200.0, art="clip", bis=8)
        aufnahme = self.lauf("lauf-1-2-6", "aufnahme.json", zeit=300.0, ablage="aufnahme-1-2-7")
        ablage = self.lauf("aufnahme-1-2-7")
        unlesbar = self.lauf("aufnahme-1-2-8")
        self.schreibe(unlesbar / "aufnahme.json", "{")
        self.lauf("sichern-1-2-9", "aufnahme.json", zeit=400.0)  # laut Zettel gespeichert, nur noch nicht gelöscht
        self.schreibe(pfade.puffer() / "gespeichert-sichern-1-2-9.json", '["sichern-1-2-9", 5]')
        self.lauf("lauf-1-3-0", "aufnahme.json", zeit=500.0, stueck="")  # nur eine Marke, kein Bild
        offen = deinstallieren.ungespeichert(pfade.puffer())
        self.assertEqual({k: v for k, v in offen.items() if k[0] < 1000},
                         {(100.0, "clip"): {clip}, (200.0, "clip"): {vorgemerkt}, (300.0, "aufnahme"): {aufnahme, ablage}})
        self.assertEqual(len(offen), 4)
        bleibt = {f"puffer/{o.name}/{n}" for o in (clip, vorgemerkt, aufnahme, ablage, unlesbar) for n in self.inhalt(o)}
        self.raeume()
        self.assertEqual(self.inhalt(self.cache), bleibt)

    def test_puffer_nicht_lesbar(self) -> None:
        """Dann weiß niemand, was darin wartet, und er bleibt ganz."""
        self.lauf("sichern-1-2-4", "aufnahme.json")
        vorher = self.inhalt(self.cache)
        with mock.patch.object(deinstallieren, "stuecke", side_effect=PermissionError), self.assertRaises(PermissionError):
            self.raeume()
        self.assertEqual(self.inhalt(self.cache), vorher)

    def test_einstellungen(self) -> None:
        namen = ("einstellungen.json", "einstellungen.teil", "einstellungen.defekt.json", "sterne.json", "sterne.defekt.json", "sterne.defekt2.json")
        for name in namen:
            self.schreibe(self.config / name)
        alt = self.schreibe(self.t / "config/clippingtool/einstellungen.json")
        self.assertTrue(deinstallieren.raeume_einstellungen(self.clips))
        self.assertFalse(self.config.exists() or alt.parent.exists())
        self.schreibe(self.config / "sterne.json")
        fremd = {self.schreibe(self.config / "notiz.json"), self.schreibe(self.config / "Clip.mp4")}
        self.assertTrue(deinstallieren.raeume_einstellungen(self.config))  # sogar hier könnte jemand seine Clips haben
        self.assertEqual(set(self.config.iterdir()), fremd)

    def test_einstellungen_hinter_einem_verweis(self) -> None:
        echt = self.schreibe(self.t / "dotfiles/clipsel/einstellungen.json")
        self.config.parent.mkdir()
        self.config.symlink_to(echt.parent)
        self.assertFalse(deinstallieren.raeume_einstellungen(self.clips))
        self.assertTrue(echt.exists())

    def test_autostart(self) -> None:
        datei = linuxstart._datei("autostart")
        self.assertTrue(linuxstart.stelle("autostart", True))
        shutil.rmtree(self.usr)
        self.assertFalse(linuxstart.stelle("autostart", False))  # ohne Starter geht es auf diesem Weg nicht
        linuxstart.vergiss_autostart()
        self.assertFalse(datei.exists())
        for fremd in ("[Desktop Entry]\nExec=anderes\n", "[Desktop Entry]\nX-Clipsel-Start=/quelle/start.sh\n"):
            self.schreibe(datei, fremd)
            linuxstart.vergiss_autostart()
            self.assertEqual(datei.read_text(), fremd)


class Weg(Basis):
    """Vom Klick bis zum Ende, mit dem echten `Ablauf.beende`."""

    def setUp(self) -> None:
        super().setUp()
        self.a: Any = Ablauf.__new__(Ablauf)
        self.gesendet: list[dict] = []
        self.a.endet, self.a.im_hauptthread = False, lambda f, *werte: f(*werte)
        self.a.fenster = mock.Mock(sende=self.gesendet.append)
        self.a.einstellungen = Einstellungen(pfade.einstellungsdatei())
        self.a.einstellungen.setze("ordner", str(self.clips))
        self.schreibe(pfade.sterne(), "[]")
        self.a.klein = self.klein()
        self.a.werkbank = mock.Mock(laufende=mock.Mock(return_value=[]))
        self.a.arbeiter, self.a.bildner = mock.Mock(), mock.Mock()
        for name in ("motor", "umwandler", "tonwelle", "platz", "tasten", "toast", "stelle_pegelmesser", "verlasse", "schliesse_seite", "sage_zuletzt"):
            setattr(self.a, name, mock.Mock())
        warte = mock.patch("clipping.ablauf.wait")
        self.warte = warte.start()
        self.addCleanup(warte.stop)
        self.a.motor.beende.side_effect = lambda: self.assertFalse(self.programm.exists())
        self.d = Deinstallation(self.a)

    def stand(self) -> Any:
        return [n["deinstallieren"] for n in self.gesendet if "deinstallieren" in n][-1]

    def klicke(self, einstellungen: bool = False) -> None:
        self.d.nachricht("deinstallieren", {})
        self.assertEqual(self.stand()["zustand"], "frage")
        self.d.nachricht("deinstallieren_doch", {"einstellungen": einstellungen})
        self.warte_threads()

    def warte_threads(self) -> None:
        for name in ("deinstallieren", "schluss"):
            for thread in [th for th in threading.enumerate() if th.name == name]:
                thread.join(30)

    def test_ganzer_weg(self) -> None:
        linuxstart.stelle("autostart", True)
        self.lauf("lauf-1-2-3")
        self.d.nachricht("bereit", {})
        self.assertEqual(self.stand(), {"zustand": "bereit"})
        self.klicke()
        self.assertEqual([n["deinstallieren"]["zustand"] for n in self.gesendet if "deinstallieren" in n], ["bereit", "frage", "laeuft", "weg"])
        self.assertEqual(self.aufrufe(), [[list(BEFEHL[1:]), "/", True]])
        self.a.motor.beende.assert_called_once_with()
        self.warte.assert_called_once()
        self.a.verlasse.assert_called_once_with()
        self.a.sage_zuletzt.assert_not_called()
        self.assertFalse(self.cache.exists() or linuxstart._datei("autostart").exists())
        self.assertEqual(self.inhalt(self.config), {"einstellungen.json", "sterne.json"})
        self.assertEqual(self.clip.read_text(), "clip")

    def test_mit_haken(self) -> None:
        self.klicke(einstellungen=True)
        self.a.verlasse.assert_called_once_with()
        self.assertFalse(self.config.exists())
        self.assertEqual(self.clip.read_text(), "clip")

    def test_nicht_entfernt_nichts_geaendert(self) -> None:
        linuxstart.stelle("autostart", True)
        self.lauf("lauf-1-2-3")
        vorher = self.inhalt(self.t) - {"attrappe/aufrufe"}
        for code, zustand in ((126, "bereit"), (127, "fehler"), (100, "fehler"), (0, "fehler")):
            self.wie(weg=False, code=code)
            with self.assertLogs("clipping.deinstallieren", "WARNING"):
                self.klicke(einstellungen=True)
            self.assertEqual(self.stand()["zustand"], zustand, code)
            if zustand == "fehler":
                self.assertEqual(self.stand()["befehl"], "sudo apt remove clipsel")
                self.d.nachricht("deinstallieren_nicht", {})
            self.assertEqual(self.stand(), {"zustand": "bereit"})
        self.a.toast.assert_called_once_with("Abgebrochen. Clipsel bleibt installiert.")
        self.assertEqual(self.inhalt(self.t) - {"attrappe/aufrufe"}, vorher)
        self.assertFalse(self.a.endet)
        self.a.motor.beende.assert_not_called()

    def test_wartet_nie_im_hauptthread(self) -> None:
        with mock.patch.object(deinstallieren, "entferne") as entferne, mock.patch.object(deinstallieren.threading, "Thread") as thread:
            self.d.nachricht("deinstallieren", {})
            for _ in range(2):  # auch ein doppelter Klick fragt nur einmal nach dem Passwort
                self.d.nachricht("deinstallieren_doch", {"einstellungen": False})
            entferne.assert_not_called()
            thread.assert_called_once()
        self.assertTrue(self.d.laeuft())
        self.d.nachricht("deinstallieren_nicht", {})
        self.assertTrue(self.d.laeuft())

    def test_nichts_ohne_rueckfrage(self) -> None:
        self.d.nachricht("deinstallieren_doch", {"einstellungen": True})
        self.d.nachricht("deinstallieren", {})
        self.d.nachricht("deinstallieren_nicht", {})
        self.d.nachricht("deinstallieren_doch", {"einstellungen": True})
        self.warte_threads()
        self.assertEqual(self.aufrufe(), [])

    def test_ohne_paket_gibt_es_das_nicht(self) -> None:
        """Aus dem Quelltext. `Ablauf` allein kennt das Ereignis nicht, erst das Programm reicht es weiter."""
        with mock.patch.object(linuxstart, "WURZEL", WURZEL):
            d = Deinstallation(self.a)
            for typ in ("bereit", "deinstallieren", "deinstallieren_doch", "deinstallieren_nicht"):
                d.nachricht(typ, {"einstellungen": True})
            d.auftrag_neu()
        for typ in ("deinstallieren", "deinstallieren_doch", "deinstallieren_nicht"):
            self.a.nachricht(typ, {"einstellungen": True})
        self.warte_threads()
        self.assertEqual((self.gesendet, self.aufrufe()), ([], []))

    def test_laufender_auftrag(self) -> None:
        self.a.werkbank.laufende.return_value = ["a entsteht", "b entsteht"]
        self.d.nachricht("deinstallieren", {})
        self.assertEqual(self.stand(), {"zustand": "frage", "unfertig": ["a entsteht", "b entsteht"], "saetze": []})
        self.a.werkbank.laufende.return_value = ["b entsteht"]
        self.d.auftrag_neu()
        self.assertEqual(self.stand()["unfertig"], ["b entsteht"])
        self.a.werkbank.laufende.return_value = ["b entsteht", "c entsteht"]  # davon weiß der Nutzer noch nichts
        self.d.nachricht("deinstallieren_doch", {"einstellungen": False})
        self.assertEqual((self.stand()["zustand"], self.stand()["unfertig"], self.aufrufe()), ("frage", ["b entsteht", "c entsteht"], []))
        self.d.nachricht("deinstallieren_doch", {"einstellungen": False})
        self.warte_threads()
        self.a.verlasse.assert_called_once_with()

    def test_laufende_aufnahme_wird_noch_gespeichert(self) -> None:
        self.a._zustand = {"aufnahme_seit": 100.0}
        aufnahme = self.lauf("lauf-1-2-3", "aufnahme.json")
        self.a.motor.beende.side_effect = lambda: shutil.rmtree(aufnahme)
        self.d.nachricht("deinstallieren", {})
        self.assertEqual(self.stand()["saetze"], ["Deine laufende Aufnahme endet dabei und wird gespeichert."])
        self.d.nachricht("deinstallieren_doch", {"einstellungen": False})
        self.warte_threads()
        self.a.sage_zuletzt.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_aufnahme_laesst_sich_nicht_speichern(self) -> None:
        self.a._zustand = {"aufnahme_seit": 100.0}
        aufnahme = self.lauf("lauf-1-2-3", "aufnahme.json")
        self.klicke()
        self.a.verlasse.assert_not_called()
        satz = self.a.sage_zuletzt.call_args.args[0]
        self.assertIn(str(pfade.puffer()), satz)
        self.assertTrue((aufnahme / "00000007.ts").exists())

    def test_rest_von_frueher_wird_vorher_genannt(self) -> None:
        rest = self.lauf("sichern-1-2-3", "aufnahme.json", art="clip")
        self.lauf("lauf-1-2-3")
        self.d.nachricht("deinstallieren", {})
        self.assertEqual(len(self.stand()["saetze"]), 1)
        self.assertIn("Ein Clip ist noch nicht gespeichert.", self.stand()["saetze"][0])
        self.assertIn(str(pfade.puffer()), self.stand()["saetze"][0])
        self.d.nachricht("deinstallieren_doch", {"einstellungen": False})
        self.warte_threads()
        self.a.sage_zuletzt.assert_not_called()  # das stand schon da
        self.a.verlasse.assert_called_once_with()
        self.assertEqual(self.inhalt(pfade.puffer()), {f"{rest.name}/{n}" for n in ("aufnahme.json", "ffmpeg.log", "00000007.ts")})

    def test_ein_fehler_beim_aufraeumen_haelt_das_ende_nicht_auf(self) -> None:
        with mock.patch.object(deinstallieren, "_Besen", side_effect=ValueError), self.assertLogs("clipping.deinstallieren", "ERROR"):
            self.klicke(einstellungen=True)
        self.assertIn("ließen sich nicht löschen", self.a.sage_zuletzt.call_args.args[0])

    def test_ende_waehrend_der_frage_nach_dem_passwort(self) -> None:
        """Etwa beim Abmelden: Dann räumt niemand mehr auf, und gespeichert ist alles wie bei jedem Ende."""
        self.d.nachricht("deinstallieren", {})
        self.a.endet = True
        self.d._ergebnis("weg", True)
        self.assertEqual(self.inhalt(self.config), {"einstellungen.json", "sterne.json"})


class Geladen(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "nur Linux")
    def test_alle_module_sind_beim_start_geladen(self) -> None:
        """Nach dem Entfernen gibt es ihre Dateien nicht mehr. `protokoll` braucht nur Windows."""
        probe = ("import pkgutil, sys, clipping, clipping.programm\n"
                 "print(sorted({m.name for m in pkgutil.iter_modules(clipping.__path__)} - {'windows', '__main__', 'protokoll'}\n"
                 "             - {n[9:] for n in sys.modules if n.startswith('clipping.')}))\n")
        try:
            import gi  # noqa: F401
        except ImportError:
            self.skipTest("ohne GTK")
        lauf = subprocess.run([sys.executable, "-c", probe], cwd=WURZEL, capture_output=True, text=True, timeout=60)
        self.assertEqual(lauf.stdout.strip(), "[]", lauf.stderr)


class Nachricht(unittest.TestCase):
    def test_nachrichten(self) -> None:
        self.assertEqual(pruefe_nachricht('{"typ": "deinstallieren", "befehl": "fremd"}'), ("deinstallieren", {}))
        self.assertEqual(pruefe_nachricht('{"typ": "deinstallieren_doch", "einstellungen": true, "paket": "fremd"}'),
                         ("deinstallieren_doch", {"einstellungen": True}))
        for falsch in ('{"typ": "deinstallieren_doch"}', '{"typ": "deinstallieren_doch", "einstellungen": 1}',
                       '{"typ": "deinstallieren_doch", "einstellungen": "ja"}'):
            self.assertIsNone(pruefe_nachricht(falsch))


if __name__ == "__main__":
    unittest.main()

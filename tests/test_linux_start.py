"""Unter Linux: „Beim Anmelden starten“, der Eintrag im Anwendungsmenü und das Ende, wenn das Terminal zugeht.
Alles in eigenen Ordnern; die echten unter ~/.config und ~/.local bleiben unberührt."""
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from clipping.gemeinsam import pruefe_nachricht

if sys.platform != "win32":
    import pty

    from clipping import linuxstart

WURZEL = Path(__file__).resolve().parent.parent
# Alles, was in „Exec=“ maskiert werden muss
SCHLIMM = "Ein Ordner \"mit\" 'allem' 100% %f $HOME `x` \\ und \\\\ ; & (ja)"
ARTEN = ("autostart", "menue")


def warte_auf(datei: Path) -> str:
    ende = time.monotonic() + 30
    while not datei.exists():
        assert time.monotonic() < ende, f"{datei.name} kam nicht"
        time.sleep(0.05)
    return datei.read_text("utf-8")


@unittest.skipIf(sys.platform == "win32", "nur Linux")
class Eintraege(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name)
        self.programm = self.ordner / SCHLIMM
        self.programm.mkdir()
        (self.programm / "start.sh").write_text('#!/bin/sh\nprintf \'%s\\n\' "$0" "$@" > "$AUS.teil" && mv "$AUS.teil" "$AUS"\n')
        self.umgebung = {"HOME": str(self.ordner / "heim"), "XDG_CONFIG_HOME": str(self.ordner / "config"),
                         "XDG_DATA_HOME": str(self.ordner / "daten"), "AUS": str(self.ordner / "aus")}
        for ersatz in (mock.patch.dict(os.environ, self.umgebung), mock.patch.object(linuxstart, "WURZEL", self.programm)):
            ersatz.start()
            self.addCleanup(ersatz.stop)
        os.environ.pop("CLIPSEL_ORDNER", None)
        self.datei = {"autostart": self.ordner / "config/autostart/clipsel.desktop",
                      "menue": self.ordner / "daten/applications/clipsel.desktop"}

    def test_an_und_aus(self) -> None:
        for art in ARTEN:
            self.assertIs(linuxstart.stand(art), False)
            self.assertFalse(self.datei[art].exists())  # Fragen legt nichts an
            self.assertTrue(linuxstart.stelle(art, True))
            self.assertIs(linuxstart.stand(art), True)
            self.assertTrue(self.datei[art].is_file())
            self.assertTrue(linuxstart.stelle(art, False))
            self.assertIs(linuxstart.stand(art), False)
            self.assertFalse(self.datei[art].exists())
            self.assertTrue(linuxstart.stelle(art, False))  # war schon aus

    def test_ohne_xdg_variablen_im_heimordner(self) -> None:
        for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):
            os.environ[name] = "nicht/absolut"  # gilt laut Vorgabe wie nicht gesetzt
        for art in ARTEN:
            self.assertTrue(linuxstart.stelle(art, True))
        self.assertTrue((self.ordner / "heim/.config/autostart/clipsel.desktop").is_file())
        self.assertTrue((self.ordner / "heim/.local/share/applications/clipsel.desktop").is_file())

    def test_befehl_kommt_genau_so_heraus(self) -> None:
        try:
            from gi.repository import Gio
        except ImportError:
            self.skipTest("ohne GTK")
        for art, dazu in (("autostart", ["--leise"]), ("menue", [])):
            self.assertTrue(linuxstart.stelle(art, True))
            app = Gio.DesktopAppInfo.new_from_filename(str(self.datei[art]))
            self.assertIsNotNone(app, self.datei[art].read_text("utf-8"))
            Path(self.umgebung["AUS"]).unlink(missing_ok=True)
            self.assertTrue(app.launch([], None))
            self.assertEqual(warte_auf(Path(self.umgebung["AUS"])).splitlines(), [str(self.programm / "start.sh"), *dazu])
            self.assertEqual(app.get_name(), "Clipsel")
            self.assertTrue(app.get_description())
            self.assertIn("clipsel.png", app.get_icon().to_string())

    def test_datei_ist_gueltig(self) -> None:
        pruefer = shutil.which("desktop-file-validate")
        if not pruefer:
            self.skipTest("ohne desktop-file-validate")
        for art in ARTEN:
            linuxstart.stelle(art, True)
            lauf = subprocess.run([pruefer, str(self.datei[art])], capture_output=True, text=True)
            self.assertEqual((lauf.returncode, lauf.stdout), (0, ""))
            text = self.datei[art].read_text("utf-8")
            self.assertIn("\nComment=", text)
            self.assertIn("\nComment[de]=", text)

    def test_in_den_systemeinstellungen_abgeschaltet(self) -> None:
        for art, zeile in (("autostart", "Hidden=true"), ("autostart", "X-GNOME-Autostart-enabled=false"),
                           ("menue", "Hidden=true"), ("menue", "NoDisplay=true")):
            linuxstart.stelle(art, True)
            with open(self.datei[art], "a", encoding="utf-8") as f:
                f.write(zeile + "\n")
            self.assertIs(linuxstart.stand(art), False, zeile)
            self.assertTrue(linuxstart.stelle(art, True))  # der Schalter schaltet es wieder ein
            self.assertIs(linuxstart.stand(art), True, zeile)

    def test_verschobener_programmordner_zaehlt_als_aus(self) -> None:
        linuxstart.stelle("autostart", True)
        neu = self.programm.rename(self.ordner / "woanders")
        with mock.patch.object(linuxstart, "WURZEL", neu):
            self.assertIs(linuxstart.stand("autostart"), False)
            self.assertTrue(linuxstart.stelle("autostart", True))
            self.assertIs(linuxstart.stand("autostart"), True)

    def test_fremde_datei_bleibt(self) -> None:
        fremd = b"[Desktop Entry]\nType=Application\nName=Anderes\nExec=anderes\n\xff\n"
        for inhalt in (fremd, fremd[:-2]):
            for art in ARTEN:
                self.datei[art].parent.mkdir(parents=True, exist_ok=True)
                self.datei[art].write_bytes(inhalt)
                self.assertIs(linuxstart.stand(art), False)
                self.assertFalse(linuxstart.stelle(art, True))
                self.assertTrue(linuxstart.stelle(art, False))
                self.assertEqual(self.datei[art].read_bytes(), inhalt)

    def test_nicht_in_proben(self) -> None:
        with mock.patch.dict(os.environ, {"CLIPSEL_ORDNER": str(self.ordner)}):
            for art in ARTEN:
                self.assertIsNone(linuxstart.stand(art))
                self.assertFalse(linuxstart.stelle(art, True))
                self.assertFalse(self.datei[art].exists())

    def test_nicht_beschreibbar(self) -> None:
        with mock.patch.object(Path, "write_text", side_effect=PermissionError), self.assertLogs("clipping.linuxstart", "ERROR"):
            self.assertFalse(linuxstart.stelle("autostart", True))


@unittest.skipIf(sys.platform == "win32", "nur Linux")
class Paket(unittest.TestCase):
    """Aus dem .deb (tools/linux_paket.py): Programm in share/clipsel ohne start.sh, der Starter in bin."""

    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name)
        self.programm = self.ordner / "usr/share/clipsel"
        self.programm.mkdir(parents=True)
        self.starter = self.ordner / "usr/bin/clipsel"
        self.starter.parent.mkdir()
        self.starter.write_text('#!/bin/sh\n')
        self.quelle = self.ordner / "quelle"
        self.quelle.mkdir()
        (self.quelle / "start.sh").write_text('#!/bin/sh\n')
        for ersatz in (mock.patch.dict(os.environ, {"HOME": str(self.ordner / "heim"), "XDG_CONFIG_HOME": str(self.ordner / "config"),
                                                    "XDG_DATA_HOME": str(self.ordner / "daten")}),
                       mock.patch.object(linuxstart, "WURZEL", self.programm)):
            ersatz.start()
            self.addCleanup(ersatz.stop)
        os.environ.pop("CLIPSEL_ORDNER", None)
        self.autostart = self.ordner / "config/autostart/clipsel.desktop"
        self.menue = self.ordner / "daten/applications/clipsel.desktop"

    def aus_dem_quelltext(self, *arten: str) -> None:
        with mock.patch.object(linuxstart, "WURZEL", self.quelle):
            for art in arten:
                self.assertTrue(linuxstart.stelle(art, True))

    def test_beim_anmelden_starten(self) -> None:
        self.assertTrue(linuxstart.aus_paket())
        self.assertIs(linuxstart.stand("autostart"), False)
        self.assertTrue(linuxstart.stelle("autostart", True))
        self.assertIs(linuxstart.stand("autostart"), True)
        text = self.autostart.read_text("utf-8")
        self.assertIn(f'\nExec="{self.starter}" --leise\n', text)
        self.assertIn("\nIcon=clipsel\n", text)
        self.assertTrue(linuxstart.stelle("autostart", False))
        self.assertFalse(self.autostart.exists())

    def test_kein_schalter_fuers_menue(self) -> None:
        self.assertIsNone(linuxstart.stand("menue"))
        self.assertFalse(linuxstart.stelle("menue", True))
        self.assertFalse(self.menue.exists())

    def test_eintraege_aus_dem_quelltext_gehen_ans_paket(self) -> None:
        self.aus_dem_quelltext("autostart", "menue")
        linuxstart.uebernimm_eintraege()
        self.assertFalse(self.menue.exists())  # sonst verdeckte er den Eintrag des Pakets oder stünde doppelt da
        self.assertIs(linuxstart.stand("autostart"), True)
        text = self.autostart.read_text("utf-8")
        self.assertIn(f'\nExec="{self.starter}" --leise\n', text)
        self.assertNotIn("start.sh", text)

    def test_abgeschalteter_autostart_bleibt_aus(self) -> None:
        self.aus_dem_quelltext("autostart")
        with open(self.autostart, "a", encoding="utf-8") as f:
            f.write("X-GNOME-Autostart-enabled=false\n")
        linuxstart.uebernimm_eintraege()
        self.assertIs(linuxstart.stand("autostart"), False)
        text = self.autostart.read_text("utf-8")
        self.assertIn("X-GNOME-Autostart-enabled=false\n", text)
        self.assertNotIn("start.sh", text)

    def test_ohne_eintraege_entsteht_keiner(self) -> None:
        linuxstart.uebernimm_eintraege()
        self.assertFalse(self.autostart.exists() or self.menue.exists())

    def test_fremde_eintraege_bleiben(self) -> None:
        fremd = "[Desktop Entry]\nType=Application\nName=Anderes\nExec=anderes\n"
        for datei in (self.autostart, self.menue):
            datei.parent.mkdir(parents=True)
            datei.write_text(fremd, "utf-8")
        linuxstart.uebernimm_eintraege()
        self.assertEqual([d.read_text("utf-8") for d in (self.autostart, self.menue)], [fremd, fremd])

    def test_aus_dem_quelltext_wird_nichts_uebernommen(self) -> None:
        self.aus_dem_quelltext("autostart", "menue")
        vorher = [d.read_bytes() for d in (self.autostart, self.menue)]
        with mock.patch.object(linuxstart, "WURZEL", self.quelle):
            self.assertFalse(linuxstart.aus_paket())
            linuxstart.uebernimm_eintraege()
        self.assertEqual([d.read_bytes() for d in (self.autostart, self.menue)], vorher)

    def test_nicht_in_proben(self) -> None:
        self.aus_dem_quelltext("menue")
        with mock.patch.dict(os.environ, {"CLIPSEL_ORDNER": str(self.ordner)}):
            linuxstart.uebernimm_eintraege()
        self.assertTrue(self.menue.exists())


# Läuft in einem eigenen Terminal, das gleich zugeht
_PROBE = r"""
import logging, os, subprocess, sys, threading, time
sys.path.insert(0, sys.argv[1])
from clipping import linuxstart
ende = threading.Event()
linuxstart.beim_auflegen(ende.set)
kind = subprocess.Popen(["sleep", "30"])  # wie FFmpeg: Es darf nicht mit dem Terminal enden
print("bereit", flush=True)
if not ende.wait(20):
    sys.exit(3)
logging.error("ins verschwundene Terminal")
print("auch das", flush=True)
sys.stderr.write("und das\n")
time.sleep(0.3)
open(sys.argv[2] + ".teil", "w").write("lebt" if kind.poll() is None else "tot")
os.replace(sys.argv[2] + ".teil", sys.argv[2])
kind.kill()
"""


@unittest.skipIf(sys.platform == "win32", "nur Linux")
class Auflegen(unittest.TestCase):
    def test_terminal_geht_zu(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            aus = Path(t) / "aus"
            pid, griff = pty.fork()
            if pid == 0:
                os.execv(sys.executable, [sys.executable, "-c", _PROBE, str(WURZEL), str(aus)])
            gelesen = b""
            while b"bereit" not in gelesen:
                self.assertTrue(select.select([griff], [], [], 20)[0], gelesen)
                gelesen += os.read(griff, 1000)
            os.close(griff)  # das Terminal ist weg
            code = os.waitpid(pid, 0)[1]
            self.assertEqual(os.waitstatus_to_exitcode(code), 0)
            self.assertEqual(aus.read_text(), "lebt")


class Nachricht(unittest.TestCase):
    def test_menue(self) -> None:
        self.assertEqual(pruefe_nachricht('{"typ":"menue","an":false}'), ("menue", {"an": False}))
        self.assertIsNone(pruefe_nachricht('{"typ":"menue","an":1}'))


if __name__ == "__main__":
    unittest.main()

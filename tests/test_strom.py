"""FFmpeg unter Linux: was geschieht, wenn der Ton fehlt, abbricht oder wiederkommt, und ob er zum Bild passt."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from clipping import aufnahme, ton
from clipping.einstellungen import VORGABEN
from clipping.flaeche import Flaeche

BEIDE = {**VORGABEN, "ton": True, "mikrofon": True}
FLAECHE = Flaeche(0, 0, 320, 180)


def laeuft(nummer: int) -> bool:
    """Ein Zombie ist beendet: In einem Container räumt Prozess 1 verwaiste oft nicht ab, und sie bleiben in `/proc` stehen."""
    try:
        return Path(f"/proc/{nummer}/stat").read_text(errors="replace").rpartition(") ")[2][:1] not in ("Z", "X")
    except (FileNotFoundError, ProcessLookupError):
        return False


@unittest.skipIf(sys.platform == "win32" or not shutil.which("setpriv"), "nur unter Linux mit setpriv")
class Absturz(unittest.TestCase):
    def test_kein_ffmpeg_bleibt_zurueck(self) -> None:
        """Mit `TERM` blieb es hängen: Jeder sterbende Thread schickt das Signal, FFmpeg bekam es also mehrmals."""
        kind = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(flush=True); time.sleep(60)"
        vater = f"""if True:
            import subprocess, sys, threading, time
            from clipping.prozess import mit_uns
            for _ in range(8):
                threading.Thread(target=time.sleep, args=(60,), daemon=True).start()
            k = subprocess.Popen(mit_uns([sys.executable, "-c", {kind!r}]), stdout=subprocess.PIPE)
            k.stdout.readline()
            print(k.pid, flush=True)
            time.sleep(60)"""
        with subprocess.Popen([sys.executable, "-c", vater], stdout=subprocess.PIPE, cwd=Path(__file__).resolve().parent.parent) as p:
            nummer = int(p.stdout.readline())
            p.kill()
        ende = time.monotonic() + 5
        while laeuft(nummer) and time.monotonic() < ende:
            time.sleep(0.02)
        if laeuft(nummer):
            os.kill(nummer, signal.SIGKILL)
            self.fail("läuft nach dem Absturz weiter")


@unittest.skipIf(sys.platform == "win32", "nur unter Linux")
class Tonausfall(unittest.TestCase):
    def setUp(self) -> None:
        from clipping.strom import Strom
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        self.s = Strom()
        self.s.nvenc, self.s._isync = False, False
        for name, ersatz in (("mikrofonquelle", mock.Mock(return_value="")), ("Mikrofonwache", mock.Mock(side_effect=lambda geraet, da: mock.Mock(da=da)))):
            flicken = mock.patch.object(ton, name, ersatz)
            flicken.start()
            self.addCleanup(flicken.stop)

    def starte(self, e: dict = BEIDE) -> str:
        """Der Befehl; FFmpeg läuft dabei nicht."""
        with mock.patch.object(subprocess, "Popen") as popen:
            self.s.starte(e, FLAECHE, self.t)
            self.addCleanup(self.s._meldungen.schliesse)
        return " ".join(popen.call_args.args[0])

    def test_nur_was_fehlt_bleibt_weg(self) -> None:
        for geht, satz, da, weg in (("@DEFAULT_SOURCE@", "Der Ton des Computers", "@DEFAULT_SOURCE@", "@DEFAULT_MONITOR@"),
                                    ("", "Gerade ist kein Ton", "x11grab", "pulse")):
            self.setUp()
            befehl = self.starte()
            self.assertIn("@DEFAULT_MONITOR@", befehl)
            self.assertIn("@DEFAULT_SOURCE@", befehl)
            with mock.patch.object(ton, "erreichbar", lambda quelle: quelle == geht):
                self.assertTrue(self.s.gescheitert(0.1, 1, "Error opening input file @DEFAULT_MONITOR@.").startswith(satz))
            befehl = self.starte()
            self.assertIn(da, befehl)
            self.assertNotIn(weg, befehl)
            self.assertFalse(self.s.hoerbar(BEIDE)["ton"])
            self.assertEqual(self.s.gescheitert(0.1, 1, "x11grab: Error opening input"), "")  # daran war der Ton nicht schuld
            self.assertIn("@DEFAULT_MONITOR@", self.starte({**BEIDE, "ton_laut": 50}))  # geänderte Toneinstellung: noch einmal von vorn

    def test_kommt_von_selbst_wieder(self) -> None:
        self.starte()
        self.assertFalse(self.s.nimm_besseren())
        with mock.patch.object(ton, "erreichbar", return_value=False) as erreichbar:
            self.s.gescheitert(0.1, 1, "@DEFAULT_MONITOR@: Connection refused")
            erreichbar.reset_mock()
            self.assertFalse(self.s.nimm_besseren())
            erreichbar.assert_not_called()  # nicht gleich
            abstaende = []
            for _ in range(8):
                abstaende.append(self.s._nachsehen_um - time.monotonic())
                self.s._nachsehen_um = 0.0
                self.assertFalse(self.s.nimm_besseren())
                self.s._sucher.join(5)
                self.assertFalse(self.s.nimm_besseren())
            self.assertEqual([round(a) for a in abstaende], [5, 10, 20, 40, 80, 160, 300, 300])
        self.s.von_vorn()  # der Nutzer hat etwas umgestellt
        with mock.patch.object(ton, "erreichbar", return_value=True):
            self.assertFalse(self.s.nimm_besseren())
            self.s._sucher.join(5)
        self.assertTrue(self.s.nimm_besseren())
        self.assertFalse(self.s.nimm_besseren())
        self.assertIn("@DEFAULT_MONITOR@", self.starte())

    def test_mitschnitt_ist_kein_mikrofon(self) -> None:
        """Ohne Mikrofon ist in PipeWire der Mitschnitt der Ausgabe das Standardgerät: Der Computerton käme doppelt."""
        ton.mikrofonquelle.return_value = None
        befehl = self.starte()
        self.assertNotIn("@DEFAULT_SOURCE@", befehl)
        self.assertNotIn("amix", befehl)
        self.assertIn("@DEFAULT_MONITOR@", befehl)
        self.assertFalse(self.s.hoerbar(BEIDE)["mikrofon"])
        self.assertTrue(self.s.neuer_ausfall().startswith("Das Mikrofon ist gerade nicht erreichbar."))
        self.assertEqual(self.s.neuer_ausfall(), "")  # nur einmal
        self.assertFalse(self.s.ton_weg())
        self.starte()
        self.assertEqual(self.s.neuer_ausfall(), "")
        with mock.patch.object(ton, "erreichbar", return_value=True):  # auch der Mitschnitt liefert Ton
            self.s._nachsehen_um = 0.0
            self.s.nimm_besseren()
            self.s._sucher.join(5)
            self.assertFalse(self.s.nimm_besseren())
            ton.mikrofonquelle.return_value = ""
            self.s._wache.da = True  # angesteckt: nicht erst nach Minuten nachsehen
            self.s.nimm_besseren()
            self.s._sucher.join(5)
            self.assertTrue(self.s.nimm_besseren())
        self.assertIn("@DEFAULT_SOURCE@", self.starte())

    def test_abgezogenes_mikrofon(self) -> None:
        self.starte()
        wache = self.s._wache
        self.assertFalse(self.s.ton_weg())
        wache.da = False
        self.assertTrue(self.s.ton_weg())
        self.s.stoppe(mock.Mock())
        wache.beende.assert_called_once_with()
        self.starte({**BEIDE, "mikrofon": False})
        self.assertIsNone(self.s._wache)

    def test_abbruch_steht_im_protokoll(self) -> None:
        self.starte()
        for zeile, weg in (("[libx264 @ 0x1] irgendwas", False), ("[in#1/pulse @ 0x1] Error during demuxing: Generic error in an external library", True),
                           ("@DEFAULT_SOURCE@: Input/output error", True)):
            self.s._meldungen.strom.write(zeile.encode() + b"\n")
            self.assertEqual(self.s.ton_weg(), weg, zeile)
            self.assertFalse(self.s.ton_weg())  # jede Meldung zählt nur einmal
        self.s._meldungen.strom.write(b"x" * 1_000_001 + b"\n")
        self.assertFalse(self.s.ton_weg())
        self.s.kuerze_meldungen()
        self.assertFalse(self.s.ton_weg())
        self.s._meldungen.strom.write(b"[in#1/pulse @ 0x1] weg\n")
        self.assertTrue(self.s.ton_weg())

    @unittest.skipUnless(shutil.which("pulseaudio") and os.environ.get("DISPLAY"), "braucht pulseaudio und einen Bildschirm")
    def test_spaeter_ton_kommt_auch_spaeter(self) -> None:
        """Ist alles still, liefert der Tonserver erst nach etwa einer Sekunde. Dieser Abstand ging verloren, und der Ton kam zu früh."""
        if not aufnahme.isync_da():
            self.skipTest("dieses FFmpeg kennt -isync nicht")
        adresse = f"unix:{self.t}/ton"
        umgebung = {**os.environ, "HOME": str(self.t), "XDG_RUNTIME_DIR": str(self.t), "PULSE_SERVER": adresse}
        server = subprocess.Popen(["pulseaudio", "-n", "--daemonize=no", "--exit-idle-time=-1", "-L", "module-null-sink", "-L",
                                   f"module-native-protocol-unix socket={self.t}/ton auth-anonymous=1"], env=umgebung, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        ende = time.monotonic() + 5
        while not (self.t / "ton").exists() and time.monotonic() < ende:
            time.sleep(0.05)
        stuecke = self.t / "stuecke"
        stuecke.mkdir()
        self.s._isync = None
        with mock.patch.dict(os.environ, umgebung):
            p = self.s.starte({**VORGABEN, "fps": 30}, FLAECHE, stuecke)
        time.sleep(3.5)
        p.send_signal(signal.SIGINT)
        p.wait(10)
        self.s.stoppe(p)

        def beginn(spur: str) -> float:
            for stueck in aufnahme.stuecke(stuecke):
                aus = subprocess.run(["ffprobe", "-v", "error", "-select_streams", spur, "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(stueck)],
                                     check=True, capture_output=True, text=True, timeout=20).stdout.split()
                if aus:
                    return float(aus[0].strip(","))
            self.fail("keine Pakete: " + (stuecke / "ffmpeg.log").read_text())
        self.assertGreater(beginn("a:0") - beginn("v:0"), 0.3)


if __name__ == "__main__":
    unittest.main()

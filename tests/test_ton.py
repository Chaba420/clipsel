"""Mikrofone unter Linux und der Weg von den Einstellungen bis zu Pegel und Aufnahme, mit nachgestellten Geräten."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Callable
from unittest import mock

from clipping import ablauf
from clipping.einstellungen import Einstellungen

QUELLEN = """Source #0
\tState: IDLE
\tName: ausgabe.monitor
\tDescription: Monitor of Lautsprecher
\tMonitor of Sink: ausgabe
Source #4
\tState: RUNNING
\tName: alsa_input.usb
\tDescription: Mikrofon: grün
\tMonitor of Sink: n/a
\tProperties:
\t\tdevice.description = "falsch"
\tPorts:
\t\tName: falsch
"""


@unittest.skipIf(sys.platform == "win32", "nur unter Linux")
class Linux(unittest.TestCase):
    def test_quellen_ohne_mitschnitte(self) -> None:
        from clipping.ton import lies_quellen

        self.assertEqual(lies_quellen(QUELLEN), [{"id": "alsa_input.usb", "name": "Mikrofon: grün"}])
        self.assertEqual(lies_quellen(""), [])

    def test_fehlendes_geraet_wird_zum_standard(self) -> None:
        from clipping import ton

        with mock.patch.object(ton, "mikrofone", return_value=[{"id": "a", "name": "A"}]) as liste, \
                mock.patch.object(ton, "_standard", return_value="a") as standard:
            self.assertEqual([ton.mikrofonquelle(g) for g in ("a", "weg", "")], ["a", "", ""])
            standard.return_value = "ausgabe.monitor"  # so steht es in PipeWire, wenn kein Mikrofon da ist
            self.assertEqual([ton.mikrofonquelle(g) for g in ("a", "weg", "")], ["a", None, None])
            standard.return_value = ""
            self.assertEqual(ton.mikrofonquelle(""), "")
            liste.return_value = None  # kein pactl: FFmpeg soll es versuchen
            self.assertEqual(ton.mikrofonquelle("a"), "")

    def test_wache_fragt_nur_wenn_sich_ein_geraet_aendert(self) -> None:
        """Ein nachgestelltes pactl meldet, was PipeWire beim Abziehen und Anstecken meldet."""
        from clipping import ton

        with tempfile.TemporaryDirectory() as t:
            falsch = Path(t) / "pactl"
            falsch.write_text(f"#!/bin/sh\nexec /bin/cat {t}/meldungen\n")
            falsch.chmod(0o755)
            os.mkfifo(f"{t}/meldungen")
            with mock.patch.dict(os.environ, PATH=f"{t}:{os.environ['PATH']}"), mock.patch.object(ton, "BERUHIGT", 0.0), \
                    mock.patch.object(ton, "mikrofonquelle", return_value="") as quelle:
                w = ton.Mikrofonwache("a", True)
                self.addCleanup(w.beende)

                def nach(zeile: str, anfragen: int) -> bool:
                    quelle.reset_mock()
                    meldungen.write(zeile + "\n")
                    meldungen.flush()
                    ende = time.monotonic() + 5
                    while quelle.call_count < anfragen and time.monotonic() < ende:
                        time.sleep(0.01)
                    time.sleep(0.05)
                    self.assertEqual(quelle.call_count, anfragen, zeile)
                    return w.da

                with open(f"{t}/meldungen", "w") as meldungen:
                    self.assertTrue(nach("Event 'new' on client #1", 1))  # die erste immer: Was vorher geschah, sah niemand
                    self.assertTrue(nach("Event 'change' on source #4\nEvent 'new' on source-output #7\nEvent 'change' on sink-input #8", 0))
                    quelle.return_value = None
                    self.assertFalse(nach("Event 'remove' on source #4", 1))
                    quelle.return_value = ""
                    self.assertTrue(nach("Event 'change' on server #4294967295", 1))
                    quelle.assert_called_with("a")
                    w.beende()
                    self.assertIsNotNone(w._prozess)
                    w._prozess.wait(5)

    def test_ohne_pactl(self) -> None:
        from clipping.ton import mikrofone

        with mock.patch.dict(os.environ, PATH="/gibt/es/nicht"):
            self.assertIsNone(mikrofone())

    def test_pegelmesser(self) -> None:
        """Ein nachgestelltes FFmpeg liefert Ton, bis der Messer endet."""
        from clipping import ton

        with tempfile.TemporaryDirectory() as t:
            falsch = Path(t) / "ffmpeg"
            falsch.write_text("#!/bin/sh\nexec " + sys.executable + " -c 'import sys, time\nwhile True:\n"
                              " sys.stdout.buffer.write(b\"\\0\\x40\" * 800); sys.stdout.flush(); time.sleep(.02)'\n")
            falsch.chmod(0o755)
            gehoert: list[float] = []
            with mock.patch.dict(os.environ, PATH=t):
                m = ton.Pegelmesser("", gehoert.append)
                ende = time.monotonic() + 10
                while len(gehoert) < 3 and time.monotonic() < ende:
                    time.sleep(0.02)
            m.beende()
            self.assertAlmostEqual(gehoert[0], 0.5, delta=0.001)
            assert m._prozess is not None
            m._prozess.wait(5)
            for faden in threading.enumerate():
                if faden.name == "pegel":
                    faden.join(5)


class Probe(ablauf.Ablauf):
    """Der Ablauf ohne Fenster und Motor."""

    def __init__(self, datei: Path) -> None:
        self.gesendet: list[dict[str, Any]] = []
        self.fenster = mock.Mock(sende=self.gesendet.append)
        self.einstellungen = Einstellungen(datei)
        self.motor = mock.Mock()
        self.endet = self.einstellungen_offen = False
        self.pegelmesser, self.pegel = None, 0
        self.platz = mock.Mock()

    def im_hauptthread(self, f: Callable[..., None], *werte: Any) -> None:
        f(*werte)


class ImAblauf(unittest.TestCase):
    def test_nur_mithoeren_wenn_die_seite_offen_ist(self) -> None:
        messer: list[mock.Mock] = []

        def neuer(geraet: str, melde: Callable[[float], None]) -> mock.Mock:
            messer.append(mock.Mock(geraet=geraet, melde=melde))
            return messer[-1]
        liste = [{"id": "a", "name": "A"}]
        with tempfile.TemporaryDirectory() as t, mock.patch.object(ablauf, "Pegelmesser", neuer), \
                mock.patch.object(ablauf, "mikrofone", return_value=liste) as lies, mock.patch.object(ablauf, "rauschfilter_da", return_value=False):
            p = Probe(Path(t) / "e.json")
            p.nachricht("einstellungen_offen", {"an": True})
            for faden in threading.enumerate():
                if faden.name == "mikrofone":
                    faden.join(5)
            self.assertIn({"typ": "stand", "mikrofone": liste}, p.gesendet)
            self.assertIn({"typ": "stand", "rauschfilter": False}, p.gesendet)  # ohne diese Nachricht fehlt der Schalter
            self.assertEqual(messer, [])  # Mikrofon aus: niemand hört zu
            p.nachricht("setze", {"name": "mikrofon", "wert": True})
            p.nachricht("setze", {"name": "mikrofon_geraet", "wert": "a"})
            self.assertEqual([m.geraet for m in messer], ["", "a"])
            messer[0].beende.assert_called_once_with()
            p.gesendet.clear()
            messer[0].melde(1.0)  # verspätet, zählt nicht mehr
            for laut in (0.1, 0.1, 0.0):
                messer[1].melde(laut)
            self.assertEqual(p.gesendet, [{"typ": "pegel", "wert": 67}, {"typ": "pegel", "wert": 0}])
            p.nachricht("setze", {"name": "mikrofon_laut", "wert": 200})
            self.assertEqual(len(messer), 2)
            self.assertEqual(p.motor.neu_einstellen.call_count, 3)
            p.nachricht("setze", {"name": "rauschfilter", "wert": True})
            self.assertEqual((p.motor.neu_einstellen.call_count, len(messer)), (4, 2))
            p.nachricht("einstellungen_offen", {"an": False})
            messer[1].beende.assert_called_once_with()
            self.assertIsNone(p.pegelmesser)
            self.assertEqual(lies.call_count, 1)


if __name__ == "__main__":
    unittest.main()

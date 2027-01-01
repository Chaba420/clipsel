"""Aufräumen nach einem Absturz: nur eigene, alte Zwischendateien; alles andere bleibt."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from clipping import reste
from clipping.bibliothek import BILD_BLEIBT, Bibliothek, _marke

ALT, NEU = 2 * reste.ALT, reste.ALT / 2


def lege(pfad: Path, alter: float = ALT) -> Path:
    pfad.write_bytes(b"x")
    os.utime(pfad, (time.time() - alter,) * 2)
    return pfad


class Reste(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name) / "clips"
        self.ordner.mkdir()

    def arbeitsordner(self, name: str, alter: float) -> Path:
        pfad = self.ordner / name
        pfad.mkdir()
        lege(pfad / "0.mp4", alter)
        os.utime(pfad, (time.time() - ALT,) * 2)
        return pfad

    def test_nur_eigenes_und_altes(self) -> None:
        weg = [lege(self.ordner / f".{'a1' * 16}.teil"), lege(self.ordner / ".Clip 2026-12-29.teil"), self.arbeitsordner(f".{'b2' * 16}.teil", ALT)]
        bleibt = [lege(self.ordner / f".{'c3' * 16}.teil", NEU), lege(self.ordner / f".{'c4' * 16}.teil", -ALT), lege(self.ordner / "Mein.teil"),
                  lege(self.ordner / ".Kapitel 3.teil"),  # versteckt, aber nicht von Clipsel
                  lege(self.ordner / "Clip.mp4"), lege(self.ordner / ".versteckt"), self.arbeitsordner(".Mein Ordner.teil", ALT),
                  self.arbeitsordner(f".{'d4' * 16}.teil", NEU)]  # daran schreibt vielleicht noch jemand
        self.assertEqual(reste.raeume(self.ordner), 3)
        self.assertEqual([p.name for p in weg if p.exists()], [])
        self.assertEqual([p.name for p in bleibt if not p.exists()], [])

    def test_laufender_auftrag(self) -> None:
        """Ein langer erster Durchgang oder der Ruhezustand: Seit Stunden hat sich nichts geändert, gebraucht wird es trotzdem."""
        datei, ordner = lege(self.ordner / f".{'f6' * 16}.teil"), self.arbeitsordner(f".{'a7' * 16}.teil", ALT)
        with mock.patch.object(reste, "in_arbeit", {datei.name, ordner.name}):
            self.assertEqual(reste.raeume(self.ordner), 0)
        self.assertEqual(reste.raeume(self.ordner), 2)

    def test_uhr_des_laufwerks(self) -> None:
        """Netzlaufwerk: Die Uhr des anderen Rechners geht zwei Stunden nach, eben Geschriebenes sieht nach der eigenen alt aus."""
        frisch = lege(self.ordner / f".{'b8' * 16}.teil", 2 * 3600)
        echt = os.lstat

        def nach(pfad: Path) -> os.stat_result:
            s = echt(pfad)
            return s if time.time() - s.st_mtime > 60 else os.stat_result([*s[:7], s.st_atime, s.st_mtime - 2 * 3600, s.st_ctime])
        with mock.patch.object(reste.os, "lstat", nach):
            reste.raeume(self.ordner)
        self.assertEqual(list(self.ordner.iterdir()), [frisch])  # auch die Probe ist wieder weg

    def test_alte_zeit_aus_dem_verzeichnis(self) -> None:
        """Windows trägt die Zeit einer offenen Datei erst beim Schließen ins Verzeichnis ein; `scandir` nennt so lange die alte."""
        arbeit = self.arbeitsordner(f".{'c9' * 16}.teil", 0)
        echt = os.scandir

        def veraltet(pfad: Path) -> list:
            return [mock.Mock(path=e.path, stat=mock.Mock(return_value=mock.Mock(st_mtime=time.time() - ALT)), **{"is_dir.return_value": e.is_dir()})
                    for e in echt(pfad)] if Path(pfad) == arbeit else list(echt(pfad))
        with mock.patch.object(reste.os, "scandir", veraltet), mock.patch.object(reste.shutil, "rmtree") as loesche:
            reste.raeume(self.ordner)
        loesche.assert_not_called()

    @unittest.skipIf(os.name == "nt", "Verknüpfungen brauchen unter Windows besondere Rechte")
    def test_folgt_keiner_verknuepfung(self) -> None:
        fremd = self.arbeitsordner("fremd", ALT)
        os.symlink(fremd, self.ordner / f".{'e5' * 16}.teil")
        os.utime(self.ordner / f".{'e5' * 16}.teil", (time.time() - ALT,) * 2, follow_symlinks=False)
        reste.raeume(self.ordner)
        self.assertTrue((fremd / "0.mp4").exists())

    def test_ohne_ordner(self) -> None:
        self.assertEqual(reste.raeume(self.ordner / "fehlt"), 0)

    def test_vorschaubilder(self) -> None:
        bilder = self.ordner.parent / "vorschau"
        bilder.mkdir()
        clip = lege(self.ordner / "Clip.mp4")
        da = lege(bilder / f"{_marke(clip, clip.stat())}.jpg", 2 * BILD_BLEIBT)
        verwaist, jung = lege(bilder / "0123.jpg", 2 * BILD_BLEIBT), lege(bilder / "4567.jpg", BILD_BLEIBT / 2)
        teil = lege(bilder / "0123.77.teil")
        b = Bibliothek(bilder)
        b.raeume(self.ordner / "fehlt")  # Laufwerk nicht da: Bilder behalten
        self.assertTrue(verwaist.exists())
        b.raeume(self.ordner)
        self.assertEqual([p.exists() for p in (clip, da, jung, verwaist, teil)], [True, True, True, False, False])


if __name__ == "__main__":
    unittest.main()

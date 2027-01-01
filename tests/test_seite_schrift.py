"""Mit einer breiten Schrift bricht nichts um. Debian ohne weitere Schriften und die Läufe auf GitHub nehmen DejaVu Sans, und die ist breiter als Ubuntu.

Dafür bekommt fontconfig eine eigene Einrichtung, die nur DejaVu kennt: Chromium und Pango rechnen dann damit.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import test_seite_bearbeiten as basis
from tests import test_seite_gestaltung as gestaltung

WURZEL = Path(__file__).resolve().parent.parent


def dejavu() -> str:
    """Der Ordner der Schrift, leer ohne sie."""
    if sys.platform == "win32" or not shutil.which("fc-match"):
        return ""
    datei = Path(subprocess.run(["fc-match", "-f", "%{file}", "DejaVu Sans"], capture_output=True, text=True).stdout)
    return str(datei.parent) if datei.name.startswith("DejaVu") else ""


def nur_dejavu(ordner: str) -> dict:
    """Umgebung für einen Prozess, der nur diese Schrift kennt."""
    datei = Path(ordner) / "fonts.conf"
    datei.write_text(f'<?xml version="1.0"?><fontconfig><dir>{dejavu()}</dir><cachedir>{ordner}/cache</cachedir>'
                     '<alias><family>sans-serif</family><prefer><family>DejaVu Sans</family></prefer></alias></fontconfig>', encoding="utf-8")  # sonst vielleicht Serif
    return {"FONTCONFIG_FILE": str(datei)}


def mit_dejavu(vorlage: type, cls: type) -> None:
    """`setUpClass` der Vorlage, nur kennt ihr Chromium allein diese Schrift."""
    ablage = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    cls.addClassCleanup(ablage.cleanup)
    with mock.patch.dict(os.environ, nur_dejavu(ablage.name)):
        vorlage.setUpClass.__func__(cls)


@unittest.skipUnless(dejavu() and basis.CHROME and shutil.which("ffmpeg"), "braucht DejaVu, Chromium und FFmpeg")
class Bearbeiten(unittest.TestCase):
    js, warte, sende, breite, reiter, setUp = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite", "reiter", "setUp"))
    tearDownClass = classmethod(basis.Bearbeiten.tearDownClass.__func__)
    test_im_ersten_fenster_verdeckt_speichern_nichts = basis.Bearbeiten.test_im_ersten_fenster_verdeckt_speichern_nichts

    @classmethod
    def setUpClass(cls) -> None:
        mit_dejavu(basis.Bearbeiten, cls)


@unittest.skipUnless(dejavu() and basis.CHROME and shutil.which("ffmpeg"), "braucht DejaVu, Chromium und FFmpeg")
class Gestaltung(unittest.TestCase):
    js, warte, sende, breite, setUp, stelle = (getattr(gestaltung.Gestaltung, n) for n in ("js", "warte", "sende", "breite", "setUp", "stelle"))
    tearDownClass = classmethod(gestaltung.Gestaltung.tearDownClass.__func__)
    test_800_keiner_allein = gestaltung.Gestaltung.test_800_keiner_allein

    @classmethod
    def setUpClass(cls) -> None:
        mit_dejavu(gestaltung.Gestaltung, cls)


# Wie breit die Karte mindestens sein müsste und wie breit sie ist, in beiden Sprachen und mit beiden vierten Knöpfen
KARTE = """
import json
from clipping import clipfenster, sprache
from clipping.gemeinsam import CLIP_BREITE
f, aus = clipfenster.Clipfenster(lambda was, clip: None), []
for wahl in ("de", "en"):
    for klein in (False, True):
        sprache.stelle(wahl)
        f.zeige({"pfad": "/x/a.mp4", "dauer": 83, "bild": None, "klein": klein}, False)
        aus.append([wahl, klein, f.inhalt.get_preferred_width()[0], CLIP_BREITE + 2 * f.inhalt.get_margin_start()])
print(json.dumps(aus))
"""


@unittest.skipUnless(dejavu() and shutil.which("broadwayd"), "braucht DejaVu und broadwayd")
class Clipfenster(unittest.TestCase):
    def test_die_knoepfe_passen_in_die_karte(self) -> None:
        """GTK liest die Schriften beim Start, darum ein eigener Prozess auf einer gedachten Anzeige."""
        nummer = 70 + os.getpid() % 30
        with tempfile.TemporaryDirectory() as t:
            umgebung = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            # Adwaita wie ohne jede Einstellung: Das Farbschema dieses Rechners soll nicht entscheiden, ob die Knöpfe passen
            umgebung.update(nur_dejavu(t), GDK_BACKEND="broadway", BROADWAY_DISPLAY=f":{nummer}", GTK_THEME="Adwaita", XDG_CONFIG_HOME=t)
            anzeige = subprocess.Popen(["broadwayd", "--unixsocket", f"{t}/http", f":{nummer}"],
                                       env=umgebung, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                ende = time.monotonic() + 30
                while not Path(t, "http").exists() and time.monotonic() < ende:
                    time.sleep(0.05)
                time.sleep(0.5)
                lauf = subprocess.run([sys.executable, "-c", KARTE], cwd=WURZEL, env=umgebung, capture_output=True, text=True, timeout=60)
            finally:
                anzeige.terminate()
                anzeige.wait(timeout=10)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        breiten = json.loads(lauf.stdout)
        self.assertEqual([b for b in breiten if b[2] > b[3]], [], "Sprache, mit „Klein kopieren“, gebraucht, vorhanden")
        self.assertEqual(len(breiten), 4)


if __name__ == "__main__":
    unittest.main()

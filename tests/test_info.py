"""„Info zu Clipsel“: was kopiert wird, und wann es gesammelt wird. Die Zwischenablage ist eine eigene auf einer gedachten Anzeige."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import VERSION, info, sprache
from clipping.ablauf import Ablauf
from clipping.gemeinsam import pruefe_nachricht

WURZEL = Path(__file__).resolve().parent.parent


def ffmpeg_sagt(ausgabe: bytes) -> Any:
    return mock.patch("clipping.info.subprocess.run", return_value=subprocess.CompletedProcess([], 0, ausgabe, b""))


class Angaben(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(sprache.stelle, "de")

    def test_text(self) -> None:
        with ffmpeg_sagt(b"ffmpeg version 7.1.1-1+b1 Copyright (c) 2000-2025\nconfiguration: --prefix=/home/jemand\n"), \
                mock.patch("clipping.info.grafikkarte_da", return_value=True), mock.patch("clipping.info._system", return_value="Debian, X11"):
            angaben = info.angaben()
        self.assertEqual(info.text(angaben), f"Clipsel {VERSION}\nSystem: Debian, X11\nFFmpeg: 7.1.1-1+b1\nGrafikkarten-Encoder: ja")
        sprache.stelle("en")
        self.assertEqual(info.text({**angaben, "karte": False, "ffmpeg": ""}),
                         f"Clipsel {VERSION}\nSystem: Debian, X11\nFFmpeg: not found\nGraphics card encoder: no")

    def test_ohne_ffmpeg(self) -> None:
        with mock.patch("clipping.info.subprocess.run", side_effect=FileNotFoundError), mock.patch("clipping.info.grafikkarte_da", return_value=False):
            self.assertEqual(info.angaben()["ffmpeg"], "")

    def test_system_nennt_keine_namen(self) -> None:
        with mock.patch("sys.platform", "linux"), mock.patch("platform.freedesktop_os_release", return_value={"PRETTY_NAME": "Debian 13"}, create=True), \
                mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11"}):
            self.assertEqual(info._system(), "Debian 13, X11")
        with mock.patch("sys.platform", "win32"), mock.patch("sys.getwindowsversion", return_value=(10, 0, 22631), create=True):
            self.assertEqual(info._system(), "Windows 11 (10.0.22631)")
        with mock.patch("sys.platform", "win32"), mock.patch("sys.getwindowsversion", return_value=(10, 0, 19045), create=True):
            self.assertEqual(info._system(), "Windows 10 (10.0.19045)")


class Nachrichten(unittest.TestCase):
    def setUp(self) -> None:
        self.a: Any = Ablauf.__new__(Ablauf)
        self.a.endet = False
        self.gesendet: list = []
        self.gelegt: list = []
        self.toasts: list = []
        self.a.fenster = mock.Mock(sende=self.gesendet.append)
        self.a.ablage = mock.Mock(lege_text=lambda text: self.gelegt.append(text) or True)
        self.a.toast = self.toasts.append
        self.a.im_hauptthread = lambda f, *werte: f(*werte)

    def test_erst_beim_oeffnen_und_erst_auf_den_knopf(self) -> None:
        self.assertEqual([pruefe_nachricht('{"typ": "info"}'), pruefe_nachricht('{"typ": "info_kopieren", "text": "fremd"}')],
                         [("info", {}), ("info_kopieren", {})])
        angaben = {"system": "S", "ffmpeg": "7", "karte": False}
        with mock.patch("clipping.ablauf.info.angaben", return_value=angaben) as sammle, mock.patch("clipping.ablauf.threading.Thread") as thread:
            self.a.nachricht("info_kopieren", {})  # noch nichts gesammelt
            sammle.assert_not_called()
            self.a.nachricht("info", {})
            thread.call_args.kwargs["target"]()
        self.assertEqual([n["info"] for n in self.gesendet], [{"version": VERSION, "bereit": False}, {"version": VERSION, "bereit": True}])
        self.assertEqual(self.gelegt, [])  # Öffnen allein verdrängt nichts
        self.a.nachricht("info_kopieren", {})
        self.assertEqual((self.gelegt, self.toasts), ([info.text(angaben)], ["In die Zwischenablage kopiert"]))


# Legt Text in eine eigene Auswahl und liest ihn wie ein einfügendes Programm wieder
ABLAGE = """
import sys
from pathlib import Path
from clipping.zwischenablage import Zwischenablage
from gi.repository import Gdk, Gtk
a = Zwischenablage("CLIPSEL_PROBE_INFO")
assert a.lege([Path(sys.argv[1])]) and a.enthaelt(Path(sys.argv[1]))
vorher = a.stand()
assert a.lege_text("Clipsel ü\\nzwei")
assert a.stand() != vorher and not a.enthaelt(Path(sys.argv[1]))
wer = Gtk.Clipboard.get(Gdk.Atom.intern("CLIPSEL_PROBE_INFO", False))
print(repr(wer.wait_for_text()), wer.wait_for_uris())
"""


@unittest.skipUnless(sys.platform != "win32" and shutil.which("broadwayd"), "braucht broadwayd")
class Zwischenablage(unittest.TestCase):
    def test_text(self) -> None:
        nummer = 40 + os.getpid() % 30
        with tempfile.TemporaryDirectory() as t:
            umgebung = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            umgebung.update(GDK_BACKEND="broadway", BROADWAY_DISPLAY=f":{nummer}")
            anzeige = subprocess.Popen(["broadwayd", "--unixsocket", f"{t}/http", f":{nummer}"], env=umgebung,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                ende = time.monotonic() + 30
                while not Path(t, "http").exists() and time.monotonic() < ende:
                    time.sleep(0.05)
                time.sleep(0.5)
                lauf = subprocess.run([sys.executable, "-c", ABLAGE, __file__], cwd=WURZEL, env=umgebung, capture_output=True, text=True, timeout=60)
            finally:
                anzeige.terminate()
                anzeige.wait(timeout=10)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertEqual(lauf.stdout.strip(), "'Clipsel ü\\nzwei' []")


if __name__ == "__main__":
    unittest.main()

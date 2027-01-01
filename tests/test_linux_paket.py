"""Das .deb: Inhalt, Rechte, Abhängigkeiten, gleiche Datei bei jedem Bau und ein Programm, das aus dem Paket heraus lädt."""
import gzip
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "tools"))
from clipping import VERSION  # noqa: E402

if sys.platform != "win32":
    import linux_paket


def dpkg(*argumente: str) -> str:
    return subprocess.run(["dpkg-deb", *argumente], check=True, capture_output=True, text=True).stdout


@unittest.skipUnless(sys.platform != "win32" and shutil.which("dpkg-deb"), "braucht dpkg-deb")
class Paket(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        cls.ordner = Path(t.name)
        with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "1800000000"}):
            cls.deb = linux_paket.baue(cls.ordner / "eins")
        cls.baum = cls.ordner / "baum"
        dpkg("-x", str(cls.deb), str(cls.baum))
        dpkg("-e", str(cls.deb), str(cls.baum / "DEBIAN"))

    def test_name_und_angaben(self) -> None:
        self.assertEqual(self.deb.name, f"clipsel_{VERSION}_all.deb")
        for feld, wert in (("Package", "clipsel"), ("Version", VERSION), ("Architecture", "all")):
            self.assertEqual(dpkg("-f", str(self.deb), feld).strip(), wert)
        self.assertGreater(int(dpkg("-f", str(self.deb), "Installed-Size")), 500)
        abhaengig = dpkg("-f", str(self.deb), "Depends")
        for name in ("python3 ", "python3-gi", "python3-gi-cairo", "gir1.2-gtk-3.0", "gir1.2-webkit2-4.1", "python3-xlib", "ffmpeg",
                     "pulseaudio-utils", "pipewire-pulse | pulseaudio", "gstreamer1.0-plugins-good", "gstreamer1.0-libav", "ca-certificates",
                     "xdg-utils | libglib2.0-bin"):
            self.assertIn(name, abhaengig)

    def test_inhalt(self) -> None:
        dateien = {p.relative_to(self.baum).as_posix() for p in self.baum.rglob("*") if p.is_file() and "DEBIAN" not in p.parts}
        programm = {f"usr/share/clipsel/clipping/{p.relative_to(WURZEL / 'clipping').as_posix()}" for p in (WURZEL / "clipping").rglob("*")
                    if p.is_file() and not {"windows", "__pycache__"} & set(p.parts) and p.suffix != ".ico"}
        self.assertEqual(dateien - programm, {
            "usr/bin/clipsel", "usr/share/applications/lokal.clipsel.Programm.desktop", "usr/share/icons/hicolor/256x256/apps/clipsel.png",
            "usr/share/doc/clipsel/copyright", "usr/share/doc/clipsel/changelog.gz"})
        self.assertLessEqual(programm, dateien)

    @unittest.skipUnless((WURZEL / ".git").exists(), "nur mit Git")
    def test_nur_was_in_git_steht(self) -> None:
        with tempfile.NamedTemporaryFile(dir=WURZEL / "clipping", prefix="notiz-", suffix=".txt") as notiz:
            namen = {p.name for p in linux_paket.quelldateien()}
        self.assertNotIn(Path(notiz.name).name, namen)
        self.assertIn("motor.py", namen)

    def test_rechte_und_besitzer(self) -> None:
        for zeile in dpkg("-c", str(self.deb)).splitlines():
            rechte, besitzer = zeile.split()[:2]
            self.assertEqual(besitzer, "root/root", zeile)
            self.assertEqual(rechte, "drwxr-xr-x" if rechte[0] == "d" else "-rwxr-xr-x" if zeile.endswith("usr/bin/clipsel") else "-rw-r--r--", zeile)
        for name in ("postinst", "prerm"):
            skript = self.baum / "DEBIAN" / name
            self.assertTrue(os.access(skript, os.X_OK))
            subprocess.run(["sh", "-n", str(skript)], check=True)

    def test_pruefsummen(self) -> None:
        subprocess.run(["md5sum", "--quiet", "--strict", "-c", "DEBIAN/md5sums"], cwd=self.baum, check=True)

    def test_texte(self) -> None:
        doku = self.baum / "usr/share/doc/clipsel"
        self.assertIn("/usr/share/common-licenses/GPL-3", (doku / "copyright").read_text("utf-8"))
        urheber = (doku / "copyright").read_text("utf-8")
        self.assertIn("Files: usr/share/clipsel/clipping/rauschfilter.rnnn\nCopyright: 2017, Mozilla\n", urheber)
        self.assertNotRegex(urheber.split("License: BSD-3-clause\n")[-1], r"(?m)^(?! )(?!$)|^ *$\n")  # jede Zeile eingerückt, leere mit Punkt
        lizenz = (WURZEL / "tools/lizenzen/RNNoise.txt").read_text("ascii")
        self.assertEqual(" ".join(urheber.split("License: BSD-3-clause\n")[-1].replace("\n .\n", "\n").split()),
                         " ".join(lizenz.split("\n\n", 1)[1].split()))
        self.assertIn(lizenz, (self.baum / "usr/share/clipsel/clipping/rauschfilter.rnnn").read_text("ascii"))  # reist auch mit dem Modell mit
        changelog = gzip.decompress((doku / "changelog.gz").read_bytes()).decode("utf-8")
        self.assertTrue(changelog.startswith(f"clipsel ({VERSION}) unstable; urgency=medium\n\n"), changelog[:200])
        if shutil.which("dpkg-parsechangelog"):
            lauf = subprocess.run(["dpkg-parsechangelog", "-l-", "--all"], input=changelog, capture_output=True, text=True, check=True)
            self.assertEqual(lauf.stderr, "")
        if shutil.which("desktop-file-validate"):
            lauf = subprocess.run(["desktop-file-validate", str(self.baum / "usr/share/applications/lokal.clipsel.Programm.desktop")],
                                  capture_output=True, text=True)
            self.assertEqual((lauf.returncode, lauf.stdout), (0, ""))

    def test_gleiche_datei_bei_jedem_bau(self) -> None:
        # Andere Zeiten auf der Platte und eine andere Maske für neue Dateien dürfen nichts ändern
        alt = os.umask(0o077)
        self.addCleanup(os.umask, alt)
        with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "1800000000"}):
            zwei = linux_paket.baue(self.ordner / "zwei")
        self.assertEqual(zwei.read_bytes(), self.deb.read_bytes())

    def test_programm_laedt_aus_dem_paket(self) -> None:
        """Alle Module ohne `windows/`, aus einem Ordner, in den nichts geschrieben wird, und der Starter weiß, dass er aus dem Paket kommt."""
        probe = ("import importlib, pkgutil, sys\n"
                 "sys.path.insert(0, sys.argv[1])\n"
                 "import clipping\n"
                 "assert clipping.__file__.startswith(sys.argv[1])\n"
                 "for m in pkgutil.iter_modules(clipping.__path__):\n"
                 "    if m.name != '__main__': importlib.import_module('clipping.' + m.name)\n"
                 "from clipping import linuxstart\n"
                 "print(linuxstart.aus_paket(), linuxstart.stand('menue'))\n")
        umgebung = {k: v for k, v in os.environ.items() if k != "CLIPSEL_ORDNER"}
        umgebung["HOME"] = str(self.ordner / "heim")
        try:
            import gi  # noqa: F401
        except ImportError:
            self.skipTest("ohne GTK")
        lauf = subprocess.run([sys.executable, "-B", "-c", probe, str(self.baum / "usr/share/clipsel")], env=umgebung, cwd=self.ordner,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(lauf.stdout.strip(), "True None", lauf.stderr)


if __name__ == "__main__":
    unittest.main()

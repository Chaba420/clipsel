"""Das Windows-Paket: Herkunft und Lizenz aller fremden Teile, Prüfsummen und gleiche Dateien bei jedem Bau."""
import hashlib
import io
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "tools"))
import fremde_teile  # noqa: E402
import windows_paket  # noqa: E402
from fremde_teile import BAUSTEINE, GEFUNDEN, GENANNT, OHNE_FASSUNG, TEXTE  # noqa: E402

FASSUNGEN = {"aom": "v3.15.0-25-g023743a7d7", "VAAPI": "2.25.0."}


def readme(namen=GENANNT, commit=fremde_teile.FFMPEG_COMMIT[:10]) -> str:
    """So aufgebaut wie das README im Paket von gyan.dev."""
    return ("FFmpeg 64-bit static Windows build from www.gyan.dev\n\nVersion: 9.0.2-essentials_build-www.gyan.dev\n\nLicense: GPL v3\n\n"
            f"Source Code: https://github.com/FFmpeg/FFmpeg/commit/{commit}\n\nrelease-essentials build configuration: \n\nARCH  x86 (generic)\n\n"
            "release-essentials external libraries' versions: \n\n" + "".join(f"{n} {FASSUNGEN.get(n, '1.0')}\n" for n in namen) + "\n").replace("\n", "\r\n")


def exe(namen=GEFUNDEN, schalter="--enable-gpl --enable-version3 --enable-static") -> bytes:
    pfade = "".join(f"../../{n}-1.2.3/src/a.c\0" for n in namen)
    return f"MZ\0\xff{schalter}\0gcc 16.2.0 (Rev3, Built by MSYS2 project)\0{pfade}../../lame-3.100/b.c\0".encode("latin-1")


class Herkunft(unittest.TestCase):
    def test_jeder_baustein_ist_festgelegt(self) -> None:
        for name, baustein in BAUSTEINE.items():
            self.assertRegex(baustein.sha256, r"^[0-9a-f]{64}$", name)
            self.assertTrue(baustein.adresse.startswith("https://"), name)
            self.assertIn(baustein.fassung, baustein.adresse, name)  # keine Adresse, hinter der sich der Inhalt ändert
            text = fremde_teile.uebersicht("1.2.3")
            for angabe in (baustein.fassung, baustein.adresse, baustein.sha256):
                self.assertIn(angabe, text, name)

    def test_jedes_teil_hat_lizenz_und_herkunft(self) -> None:
        for teil in fremde_teile.ffmpeg_teile():
            self.assertTrue(teil.lizenz and teil.texte, teil)
            self.assertTrue(teil.quelle.startswith("https://"), teil)
            for text in teil.texte:
                self.assertGreater((TEXTE / text).stat().st_size, 400, text)

    def test_kein_lizenztext_ohne_teil(self) -> None:
        benutzt = {text for teil in fremde_teile.ffmpeg_teile() for text in teil.texte} | fremde_teile.WEITERE_TEXTE
        self.assertEqual({p.relative_to(TEXTE).as_posix() for p in TEXTE.rglob("*") if p.is_file()}, benutzt)

    def test_texte_kommen_ins_paket(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            fremde_teile.lege_texte_ab(Path(t))
            da = {p.relative_to(t).as_posix() for p in Path(t).rglob("*") if p.is_file()}
        verwiesen = set(re.findall(r"(?:ffmpeg|texte)/[\w.-]+\.txt", fremde_teile.ffmpeg_text(fremde_teile.lies_bau(readme(), exe()))))
        self.assertEqual(da, verwiesen | {"Python-Bestandteile.txt"})

    def test_nsis(self) -> None:
        text = fremde_teile.nsis_text("v3.09")
        self.assertIn("NSIS v3.09", text)
        self.assertIn("SPECIAL EXCEPTION FOR LZMA", text)


class FFmpegBau(unittest.TestCase):
    def test_angaben_kommen_aus_dem_bau(self) -> None:
        bau = fremde_teile.lies_bau(readme(), exe())
        text = fremde_teile.ffmpeg_text(bau)
        self.assertIn("https://aomedia.googlesource.com/aom, Commit 023743a7d7\n", text)
        self.assertIn("VAAPI 2.25.0\n", text)
        self.assertIn("openssl 1.2.3\n", text)
        self.assertIn("./configure --enable-gpl --enable-version3 --enable-static\n", text)
        self.assertIn(fremde_teile.FFMPEG_COMMIT, text)
        self.assertIn(BAUSTEINE["ffmpeg.zip"].sha256, text)
        for name in (*GENANNT, *GEFUNDEN, *OHNE_FASSUNG):
            self.assertRegex(text, rf"(?m)^{re.escape(name)}(?: |$)")

    def test_abweichungen_brechen_den_bau_ab(self) -> None:
        for was, args in {
            "neue Bibliothek": (readme([*GENANNT, "neu"]), exe()), "fehlende Bibliothek": (readme([*GENANNT][1:]), exe()),
            "neu in der exe": (readme(), exe([*GEFUNDEN, "neu"])), "fehlt in der exe": (readme(), exe([*GEFUNDEN][1:])),
            "anderer Commit": (readme(commit="0123456789"), exe()), "leeres README": ("", exe()),
            "nicht weitergebbar": (readme(), exe(schalter="--enable-gpl --enable-version3 --enable-nonfree")),
            "ohne GPL 3": (readme(), exe(schalter="--enable-gpl --enable-static")),
        }.items():
            with self.subTest(was), self.assertRaisesRegex(SystemExit, "FFmpeg-Bau"):
                fremde_teile.lies_bau(*args)


class Bau(unittest.TestCase):
    def test_pruefsummen(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t)
            with mock.patch.dict(BAUSTEINE, {"a": fremde_teile.Baustein("1", "", hashlib.sha256(b"gut").hexdigest())}, clear=True):
                with self.assertRaisesRegex(SystemExit, "fehlt"):
                    windows_paket.pruefe(ordner)
                (ordner / "a").write_bytes(b"schlecht")
                with self.assertRaisesRegex(SystemExit, "falsche Prüfsumme"):
                    windows_paket.pruefe(ordner)
                (ordner / "a").write_bytes(b"gut")
                windows_paket.pruefe(ordner)

    def test_archiv_haengt_nur_vom_inhalt_ab(self) -> None:
        archive = []
        with tempfile.TemporaryDirectory() as t:
            for nummer, namen in enumerate((("b/x.txt", "a.txt"), ("a.txt", "b/x.txt"))):
                ordner = Path(t) / str(nummer) / "Clipsel"
                for name in namen:
                    datei = ordner / name
                    datei.parent.mkdir(parents=True, exist_ok=True)
                    datei.write_text(name, "utf-8")
                    os.utime(datei, (1e9 + nummer * 1e6,) * 2)
                    datei.chmod(0o600 if nummer else 0o644)
                windows_paket.packe_archiv(ordner, ordner.parent / "z.zip")
                archive.append((ordner.parent / "z.zip").read_bytes())
        self.assertEqual(*archive)
        with zipfile.ZipFile(io.BytesIO(archive[0])) as z:
            self.assertEqual(z.namelist(), ["Clipsel/a.txt", "Clipsel/b/x.txt"])
            self.assertIsNone(z.testzip())

    def test_zeitpunkt_steht_im_changelog(self) -> None:
        zeit = windows_paket.zeitpunkt(b"a")
        self.assertGreaterEqual(zeit.year, 2026)
        self.assertEqual(zeit, windows_paket.zeitpunkt(b"a"))
        self.assertNotEqual(zeit, windows_paket.zeitpunkt(b"b"))  # sonst hielte Python ein altes __pycache__ für aktuell
        with mock.patch.object(windows_paket, "VERSION", "99.0.0"), self.assertRaisesRegex(SystemExit, "99.0.0"):
            windows_paket.zeitpunkt(b"")

    def test_installation_folgt_keinem_verweis(self) -> None:
        """„RMDir /r“ löscht auch, was hinter einer Junction liegt."""
        skript = (WURZEL / "tools" / "clipsel.nsi").read_text("utf-8")
        self.assertEqual([z for z in skript.splitlines() if z.strip().lower().startswith("rmdir /r")], [])
        entfernen = skript[skript.index('Section "Uninstall"'):]
        self.assertRegex(entfernen, r'FileExists} "\$INSTDIR\\programm\\clipping\\\*\.\*".*\n +Call un\.loescheTeile')  # nie neben fremden Ordnern
        danach = entfernen[entfernen.index("${EndIf}"):]
        self.assertEqual(re.findall(r'Delete "\$INSTDIR\\(.*)"', danach), ["Deinstallieren.exe"])  # eine fremde LIES-MICH.txt daneben bleibt

    def test_neue_fassung_ersetzt_die_alte(self) -> None:
        """Dorthin, wo sie ist, auch in einen eigenen Ordner; der Autostart zeigt danach auf sie, und ein gelöschtes Symbol bleibt weg."""
        skript = (WURZEL / "tools" / "clipsel.nsi").read_text("utf-8")
        beginn = skript[skript.index("Function .onInit"):skript.index('Section "Uninstall"')]
        self.assertRegex(beginn, r'ReadRegStr \$1 HKCU "\$\{DEINSTALLATION\}" "InstallLocation"')
        self.assertIn("StrCpy $INSTDIR $1", beginn)
        self.assertIn("!insertmacro UnselectSection ${desktopsymbol}", beginn)
        installieren = skript[skript.index('Section "Clipsel"'):skript.index('Section "$(DESKTOP)"')]
        self.assertRegex(installieren, r'ReadRegStr \$0 HKCU "\$\{AUTOSTART\}" "Clipsel"\n +\$\{If\} \$0 != ""\n +WriteRegStr HKCU "\$\{AUTOSTART\}"')
        self.assertNotIn("FREIGABE", installieren)  # im Task-Manager abgeschaltet bleibt abgeschaltet
        entfernen = skript[skript.index('Section "Uninstall"'):]
        self.assertRegex(entfernen, r'\$\{IfNot\} \$\{FileExists\} "\$0".*\n +DeleteRegValue HKCU "\$\{AUTOSTART\}"')  # nicht den einer ZIP-Fassung

    @unittest.skipUnless(os.environ.get("CLIPSEL_BAUSTEINE") and sys.version_info[:2] == (3, 13), "braucht CLIPSEL_BAUSTEINE und Python 3.13")
    def test_zwei_baue_sind_gleich(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            summen = []
            for name in ("a", "b"):
                (Path(t) / name).mkdir()
                archiv = windows_paket.baue(Path(os.environ["CLIPSEL_BAUSTEINE"]), Path(t) / name)
                summen.append(hashlib.sha256(archiv.read_bytes()).hexdigest())
            self.assertEqual(*summen)
            self.assertTrue((Path(t) / "a" / "Clipsel" / "programm" / "clipping" / "ui" / "wasserzeichen.png").is_file())
            lizenzen = Path(t) / "a" / "Clipsel" / "lizenzen"
            for datei in ("LIZENZEN.txt", "GPL-3.0.txt", "FFmpeg-Quellen.txt", "FFmpeg-README.txt", "Python.txt", "Python-Bestandteile.txt",
                          "WebView2Loader.txt", "WebView2-NOTICE.txt"):
                self.assertTrue((lizenzen / datei).is_file(), datei)


if __name__ == "__main__":
    unittest.main()

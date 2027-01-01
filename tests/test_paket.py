"""Das Windows-Paket: Herkunft und Lizenz aller fremden Teile, Prüfsummen und gleiche Dateien bei jedem Bau."""
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "tools"))
import fremde_teile  # noqa: E402
import rauschmodell  # noqa: E402
import windows_paket  # noqa: E402
from fremde_teile import BAUSTEINE, GENANNT, MITGELIEFERT, NICHT_DABEI, TEXTE  # noqa: E402

ALLE = (*GENANNT, *NICHT_DABEI)


def skripte(namen=ALLE, stand="a" * 40) -> bytes:
    """So aufgebaut wie die Bauskripte von BtbN. Eine zweite Quelle steht im Skript der ersten."""
    strom = io.BytesIO()
    with zipfile.ZipFile(strom, "w") as z:
        z.writestr("x/scripts.d/15-base.sh", 'SCRIPT_SKIP="1"\n')
        for name in namen:
            if name[-1] in "23" and name[:-1] in namen:
                continue
            zeilen = [f'SCRIPT_REPO{n}="https://example.org/{name}{n}.git"\nSCRIPT_COMMIT{n}="{stand}"\n' for n in ("", "2", "3") if not n or name + n in namen]
            if name == "xvid":
                zeilen = ['SCRIPT_REPO="https://svn.example.org/xvid"\nSCRIPT_REV="2204"\n']
            z.writestr(f"x/scripts.d/50-{name}.sh", "#!/bin/bash\n" + "".join(zeilen))
    return strom.getvalue()


def exe(fassung=BAUSTEINE["ffmpeg.zip"].fassung, schalter="--enable-gpl --enable-version3 --disable-libfdk-aac --disable-libzvbi", compiler=fremde_teile.CROSSTOOL_COMMIT[:7]) -> bytes:
    return f"MZ\0\xff\0{fassung}-20261031\0--prefix=/x {schalter}\0gcc 16.2.0 (crosstool-NG 1.29.0.7_{compiler})\0".encode("latin-1")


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
            for text in teil.texte:
                self.assertGreater((TEXTE / text).stat().st_size, 400, text)

    def test_kein_lizenztext_ohne_teil(self) -> None:
        benutzt = {text for teil in fremde_teile.ffmpeg_teile() for text in teil.texte} | fremde_teile.WEITERE_TEXTE
        self.assertEqual({p.relative_to(TEXTE).as_posix() for p in TEXTE.rglob("*") if p.is_file()}, benutzt)

    def test_texte_kommen_ins_paket(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            fremde_teile.lege_texte_ab(Path(t))
            da = {p.relative_to(t).as_posix() for p in Path(t).rglob("*") if p.is_file()}
        verwiesen = set(re.findall(r"(?:ffmpeg|texte)/[\w.-]+\.txt", fremde_teile.ffmpeg_text(fremde_teile.lies_bau(skripte(), exe()))))
        self.assertEqual(da, verwiesen | {"Python-Bestandteile.txt", "RNNoise.txt"})

    def test_modell_gegen_stoergeraeusche(self) -> None:
        modell, lizenz = (WURZEL / "clipping" / "rauschfilter.rnnn").read_bytes(), (TEXTE / "RNNoise.txt").read_bytes()
        self.assertTrue(modell.endswith(lizenz))  # dieselbe wie im Paket
        teil, text = fremde_teile.RNNOISE, fremde_teile.uebersicht("1.2.3")
        self.assertEqual(teil.sha256, rauschmodell.QUELLE)
        for angabe in (f"RNNoise {teil.fassung}, BSD-3-Clause", teil.adresse, teil.sha256, "programm\\clipping\\rauschfilter.rnnn", "RNNoise.txt"):
            self.assertIn(angabe, text)
        self.assertIn(hashlib.sha256(modell).hexdigest(), (WURZEL / "docs" / "ENTWICKLUNG.md").read_text("utf-8"))

    def test_nsis(self) -> None:
        text = fremde_teile.nsis_text("v3.09")
        self.assertIn("NSIS v3.09", text)
        self.assertIn("SPECIAL EXCEPTION FOR LZMA", text)


class FFmpegBau(unittest.TestCase):
    def test_angaben_kommen_aus_dem_bau(self) -> None:
        text = fremde_teile.ffmpeg_text(fremde_teile.lies_bau(skripte(), exe()))
        self.assertIn(f"https://example.org/aom.git, Commit {'a' * 40}\n", text)
        self.assertIn("https://svn.example.org/xvid, Revision 2204\n", text)
        self.assertIn("./configure --prefix=/x --enable-gpl --enable-version3 --disable-libfdk-aac --disable-libzvbi\n", text + "\n")
        for angabe in (fremde_teile.FFMPEG_COMMIT, *(w for n in ("ffmpeg.zip", "btbn.zip") for w in (BAUSTEINE[n].adresse, BAUSTEINE[n].sha256))):
            self.assertIn(angabe, text)
        for name in (*GENANNT, *MITGELIEFERT):
            self.assertRegex(text, rf"(?m)^{re.escape(name)}$")
        for name in NICHT_DABEI:
            self.assertNotRegex(text, rf"(?m)^{re.escape(name)}$")

    def test_abweichungen_brechen_den_bau_ab(self) -> None:
        for was, args in {
            "neue Bibliothek": (skripte([*ALLE, "neu"]), exe()), "fehlende Bibliothek": (skripte([n for n in ALLE if n != "aom"]), exe()),
            "ohne Stand": (skripte(stand=""), exe()), "andere Fassung": (skripte(), exe("n9.1-71-g0123456789")), "anderer Compiler": (skripte(), exe(compiler="0123456")),
            "nicht weitergebbar": (skripte(), exe(schalter="--enable-gpl --enable-version3 --enable-nonfree --disable-libfdk-aac --disable-libzvbi")),
                "mit zvbi, das nur unter der GPL 2 steht": (skripte(), exe(schalter="--enable-gpl --enable-version3 --disable-libfdk-aac --enable-libzvbi")),
            "ohne GPL 3": (skripte(), exe(schalter="--enable-gpl --disable-libfdk-aac --disable-libzvbi")), "leer": (skripte(), b""),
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

    def test_erst_nachsehen_dann_ersetzen(self) -> None:
        """Hält jemand eine Datei fest, endet das Setup mit Fehler, bevor es etwas löscht. Ohne „off“ gälte sie mit /S als übergangen, Code 0."""
        skript = (WURZEL / "tools" / "clipsel.nsi").read_text("utf-8")
        self.assertRegex(skript, r"(?m)^AllowSkipFiles off\b")
        self.assertLess(skript.index("AllowSkipFiles off"), skript.index("File /r"))
        self.assertRegex(skript, r"  Call beendeClipsel\n  Call warteAufDateien\n(?: *;.*\n)*  Call loescheTeile\n")
        oben = set(re.findall(r"!insertmacro BESETZT \"?([^\"\n]+)", skript))
        self.assertEqual(oben, {"python", "programm", "lizenzen", "LIES-MICH.txt", f"{windows_paket.NAME} starten.cmd", "Selbsttest.cmd", "Deinstallieren.exe"})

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
                fertig = (archiv, windows_paket.baue_setup(Path(t) / name))
                summen.append([hashlib.sha256(datei.read_bytes()).hexdigest() for datei in fertig if datei])  # ohne NSIS nur das Archiv
            self.assertEqual(*summen)
            self.assertTrue((Path(t) / "a" / "Clipsel" / "programm" / "clipping" / "ui" / "wasserzeichen.png").is_file())
            lizenzen = Path(t) / "a" / "Clipsel" / "lizenzen"
            for datei in ("LIZENZEN.txt", "GPL-3.0.txt", "FFmpeg-Quellen.txt", "FFmpeg-Bauskripte.zip", "Python.txt", "Python-Bestandteile.txt",
                          "WebView2Loader.txt", "WebView2-NOTICE.txt", "RNNoise.txt"):
                self.assertTrue((lizenzen / datei).is_file(), datei)


class Zusatz(unittest.TestCase):
    def test_steht_ueberall_gleich(self) -> None:
        """Die zusätzliche Erlaubnis nach § 7 der GPL: im Paket und in beiden READMEs derselbe Wortlaut."""
        self.assertIn(fremde_teile.ZUSATZ, " ".join(fremde_teile.uebersicht("1.0").split()))
        for name in ("README.md", "README.en.md"):
            self.assertIn("\n> " + fremde_teile.ZUSATZ + "\n", (WURZEL / name).read_text("utf-8"), name)


def wirkungslos(skript: str) -> str:
    """Dasselbe Setup ohne Wirkung auf den PC: keine Registrierung, kein Startmenü, kein Desktop, und es beendet kein laufendes Clipsel."""
    skript = re.sub(r"(?m)^ *(?:Write|Delete)Reg.*\n", "", skript)
    skript = re.sub(r"(?m)^( *)ReadRegStr (\$\d) .*DEINSTALLATION.*$", r'\1StrCpy \2 "${BISHER}"', skript)
    skript = re.sub(r"(?m)^( *)ReadRegStr (\$\d) .*$", r'\1StrCpy \2 ""', skript)
    skript = re.sub(r"(?m)^!define (?:DEINSTALLATION|AUTOSTART|FREIGABE) .*\n", "", skript)
    for alt, neu in (("$SMPROGRAMS", "${MENUE}"), ("$DESKTOP", "${SCHREIBTISCH}"), ("$LOCALAPPDATA\\Programs", "${PROGRAMME}"),
                     ("ClipselSchleife", "${KLASSE}")):
        skript = skript.replace(alt, neu)
    rest = re.search(r"HK[A-Z]{2}|Reg(?:Str|DWORD|Key|Value)|\$(?:SM|DESKTOP|APPDATA|LOCALAPPDATA|PROGRAMFILES|DOCUMENTS|PROFILE)|ClipselSchleife|Software\\", skript)
    if rest:
        raise AssertionError(f"Das Skript wirkt noch auf den PC: {rest[0]}")
    return skript


class Setup(unittest.TestCase):
    def test_zeichensatz_ist_genannt(self) -> None:
        with mock.patch.object(windows_paket, "finde_makensis", return_value="makensis"), mock.patch.object(windows_paket.subprocess, "run") as lauf:
            windows_paket.rufe_makensis(Path("a.nsi"), VERSION="1.0")
        self.assertEqual(lauf.call_args[0][0], ["makensis", "-V2", "-INPUTCHARSET", "UTF8", "-DVERSION=1.0", "a.nsi"])

    def test_wirkt_nur_wo_erlaubt(self) -> None:
        wirkungslos((WURZEL / "tools" / "clipsel.nsi").read_text("utf-8"))  # sonst dürfte `Ablauf` das Skript nicht ausführen

    @unittest.skipUnless(windows_paket.finde_makensis(), "braucht NSIS")
    def test_laesst_sich_bauen(self) -> None:
        """NSIS für Windows kennt nur x86, die Pakete von Linux auch amd64. Zweimal gebaut, ist es dieselbe Datei."""
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "Clipsel" / "programm").mkdir(parents=True)
            (Path(t) / "Clipsel" / "programm" / "a.txt").write_bytes(b"a")
            inhalte = [windows_paket.baue_setup(Path(t)).read_bytes() for _ in range(2)]
        self.assertEqual(*inhalte)
        kopf = int.from_bytes(inhalte[0][60:64], "little")
        self.assertEqual(inhalte[0][kopf:kopf + 6], b"PE\0\0\x4c\x01")  # i386
        self.assertIn(b'level="asInvoker"', inhalte[0])  # sonst hielte Windows ein x86-Setup für eines, das Administratorrechte braucht


@unittest.skipUnless(sys.platform == "win32" and windows_paket.finde_makensis(), "braucht Windows und NSIS")
class Ablauf(unittest.TestCase):
    """Installieren und entfernen in einem eigenen Ordner, mit dem Skript aus `wirkungslos`."""

    def setUp(self) -> None:
        ablage = tempfile.TemporaryDirectory()
        self.addCleanup(ablage.cleanup)
        self.t = Path(ablage.name).resolve() / "Prüf ordner’"
        self.klasse = f"ClipselPruefung{os.getpid()}"
        self.ordner, self.menue, self.schreibtisch, self.programme = (self.t / n for n in ("paket", "menue", "schreibtisch", "Programs"))
        for name in ("python/pythonw.exe", "programm/clipping/ui/clipsel.ico", "lizenzen/LIZENZEN.txt", "LIES-MICH.txt"):
            (self.ordner / name).parent.mkdir(parents=True, exist_ok=True)
            (self.ordner / name).write_bytes(b"neu")
        for ordner in (self.menue, self.schreibtisch):
            ordner.mkdir()

    def baue(self, bisher: str = "", aendere=lambda skript: skript) -> Path:
        skript, setup = self.t / "pruefung.nsi", self.t / "Pruef-Setup.exe"
        skript.write_text(aendere(wirkungslos((WURZEL / "tools" / "clipsel.nsi").read_text("utf-8"))), "utf-8")
        windows_paket.rufe_makensis(skript, VERSION="1.2.3", KENNUNG="Clipsel.Pruefung", ORDNER=self.ordner, ZIEL=setup, NSISTEXT=TEXTE / "NSIS.txt",
                                    SYMBOL=WURZEL / "clipping" / "ui" / "clipsel.ico", BISHER=bisher, KLASSE=self.klasse, MENUE=self.menue,
                                    SCHREIBTISCH=self.schreibtisch, PROGRAMME=self.programme)
        return setup

    def rufe(self, datei: Path, zusatz: str = "") -> int:
        return subprocess.run(f'"{datei}" /S {zusatz}', timeout=60).returncode  # NSIS liest /D= und _?= ohne Anführungszeichen

    def test_neu_installieren_und_entfernen(self) -> None:
        from clipping.windows.win32 import com_start
        from windows_proben import _kennung_der_verknuepfung

        com_start()
        ziel = self.programme / "Clipsel"
        self.assertEqual(self.rufe(self.baue()), 0)
        self.assertEqual((ziel / "python" / "pythonw.exe").read_bytes(), b"neu")
        for datei in (self.menue / "Clipsel.lnk", self.schreibtisch / "Clipsel.lnk"):
            self.assertEqual(_kennung_der_verknuepfung(datei), "Clipsel.Pruefung")  # geschrieben mit 32 Bit, gelesen mit 64
            self.assertIn("pythonw.exe".encode("utf-16-le"), datei.read_bytes())
        self.assertEqual(_kennung_der_verknuepfung(self.menue / "Clipsel Selbsttest.lnk"), "")
        fremd = self.t / "fremd"  # dorthin zeigt ein Verweis im Programmordner; was dahinter liegt, bleibt
        fremd.mkdir()
        (fremd / "bleibt.txt").write_bytes(b"x")
        subprocess.run(["cmd", "/c", "mklink", "/J", str(ziel / "programm" / "verweis"), str(fremd)], check=True, capture_output=True)
        (ziel / "eigenes.txt").write_bytes(b"x")
        self.assertEqual(self.rufe(ziel / "Deinstallieren.exe", f"_?={ziel}"), 0)
        self.assertEqual({p.name for p in ziel.iterdir()}, {"eigenes.txt", "Deinstallieren.exe"})  # mit _?= läuft es selbst noch von dort
        self.assertEqual([*self.menue.iterdir(), *self.schreibtisch.iterdir()], [])
        self.assertTrue((fremd / "bleibt.txt").is_file())

    def test_ueber_die_alte_fassung(self) -> None:
        """Sie bleibt in ihrem Ordner, Reste verschwinden, und das gelöschte Symbol auf dem Desktop kommt nicht wieder."""
        alt = self.t / "woanders"
        (alt / "programm" / "clipping").mkdir(parents=True)
        (alt / "programm" / "clipping" / "rest.py").write_bytes(b"alt")
        (alt / "Deinstallieren.exe").write_bytes(b"alt")
        self.assertEqual(self.rufe(self.baue(str(alt))), 0)
        self.assertFalse(self.programme.exists())
        self.assertFalse((alt / "programm" / "clipping" / "rest.py").exists())
        self.assertEqual((alt / "python" / "pythonw.exe").read_bytes(), b"neu")
        self.assertEqual((alt / "Deinstallieren.exe").read_bytes()[:2], b"MZ")
        self.assertEqual([*self.schreibtisch.iterdir()], [])

    def lege_alte_an(self) -> Path:
        alt = self.t / "woanders"
        for name in ("python/pythonw.exe", "programm/clipping/tief/alt.py", "lizenzen/LIZENZEN.txt", "LIES-MICH.txt", "Deinstallieren.exe"):
            (alt / name).parent.mkdir(parents=True, exist_ok=True)
            (alt / name).write_bytes(b"alt")
        return alt

    def test_besetzte_datei(self) -> None:
        """Code 2, und die alte Fassung bleibt ganz, egal wo die Datei liegt. Ein Schreibschutz stört nicht."""
        alt = self.lege_alte_an()
        setup = self.baue(str(alt))
        vorher = {p: p.read_bytes() for p in alt.rglob("*") if p.is_file()}
        for name in ("programm/clipping/tief/alt.py", "LIES-MICH.txt"):
            with open(alt / name, "rb"):
                self.assertEqual(self.rufe(setup), 2, name)
            self.assertEqual({p: p.read_bytes() for p in alt.rglob("*") if p.is_file()}, vorher, name)
            self.assertEqual([*self.menue.iterdir()], [])
        (alt / "LIES-MICH.txt").chmod(0o444)
        self.assertEqual(self.rufe(setup), 0)
        self.assertEqual((alt / "LIES-MICH.txt").read_bytes(), b"neu")
        self.assertFalse((alt / "programm" / "clipping" / "tief").exists())

    def test_kurz_besetzte_datei(self) -> None:
        """Etwa von einem Virenscanner: Darauf wartet das Setup."""
        alt = self.lege_alte_an()
        setup = self.baue(str(alt))
        with open(alt / "python" / "pythonw.exe", "rb"):
            lauf = subprocess.Popen(f'"{setup}" /S')
            with self.assertRaises(subprocess.TimeoutExpired):
                lauf.wait(2)
        self.assertEqual(lauf.wait(60), 0)
        self.assertEqual((alt / "python" / "pythonw.exe").read_bytes(), b"neu")

    def test_erst_beim_schreiben_besetzt(self) -> None:
        """Kommt jemand nach dem Nachsehen dazwischen, ist die Fassung halb, aber das Setup meldet es."""
        alt = self.lege_alte_an()
        setup = self.baue(str(alt), lambda skript: skript.replace("  Call warteAufDateien\n", ""))
        import _winapi

        # `open` ließe andere schreiben, dann gelänge das Ersetzen. So ist es wie bei einem laufenden Programm: GENERIC_READ, FILE_SHARE_READ
        griff = _winapi.CreateFile(str(alt / "python" / "pythonw.exe"), 0x80000000, 1, 0, 3, 0, 0)
        try:
            self.assertEqual(self.rufe(setup), 2)
        finally:
            _winapi.CloseHandle(griff)
        self.assertEqual([*self.menue.iterdir()], [])
        self.assertEqual(self.rufe(setup), 0)  # noch einmal, und alles ist da
        self.assertEqual((alt / "python" / "pythonw.exe").read_bytes(), b"neu")

    def test_gewaehlter_ordner_mit_fremdem_inhalt(self) -> None:
        ziel = self.t / "voll"
        ziel.mkdir()
        (ziel / "python").write_bytes(b"fremd")
        self.assertEqual(self.rufe(self.baue(), f"/D={ziel}"), 0)
        self.assertEqual((ziel / "python").read_bytes(), b"fremd")
        self.assertTrue((ziel / "Clipsel" / "python" / "pythonw.exe").is_file())

    def test_beendet_ein_laufendes_clipsel(self) -> None:
        """Das Setup läuft mit 32 Bit, das Fenster gehört einem Prozess mit 64 Bit."""
        from clipping.windows.schleife import Schleife

        class Laufend(Schleife):
            KLASSE = self.klasse
            gebeten = False

            def nachricht(self, msg, wparam, lparam):
                if msg == 0x10:  # WM_CLOSE
                    Laufend.gebeten = True
                    self.beende()
                    return 0
                return super().nachricht(msg, wparam, lparam)

        setup = self.baue()
        fenster = Laufend()
        uhr = fenster.nach(30, fenster.beende)
        lauf = subprocess.Popen(f'"{setup}" /S')
        fenster.laufe()
        fenster.stopp(uhr)
        fenster.zerstoere()
        self.assertEqual(lauf.wait(60), 0)
        self.assertTrue(Laufend.gebeten)
        self.assertTrue((self.programme / "Clipsel" / "python" / "pythonw.exe").is_file())

    def test_bricht_auf_falschem_windows_ab(self) -> None:
        """Ein 32-Bit-Windows ist nicht zur Hand: Das Skript bekommt hier gesagt, es sei eines."""
        self.assertEqual(self.rufe(self.baue(aendere=lambda s: s.replace("${RunningX64}", "1 = 0"))), 2)
        self.assertFalse(self.programme.exists())

    def test_umlaute(self) -> None:
        texte = self.t / "texte.txt"
        ende = f'  FileOpen $0 "{texte}" w\n  FileWriteUTF16LE /BOM $0 "$(LAEUFT)$(ZU_ALT)"\n  FileClose $0\n  Quit\n'
        self.rufe(self.baue(aendere=lambda s: s.replace("  Call pruefeWindows\n", ende)))
        self.assertRegex(texte.read_text("utf-16"), "läuft noch.*läuft es nicht|doesn’t help.*can’t run")


if __name__ == "__main__":
    unittest.main()

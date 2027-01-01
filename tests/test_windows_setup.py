"""Die echte Prüfung des Setups (tools/windows_setup_pruefung.py) weigert sich überall, wo Clipsel nicht verloren gehen darf. Dazu ihre
Werkzeuge, jedes für sich. Installiert oder entfernt wird hier nie etwas, auch nicht auf GitHub."""
import base64
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "tools"))
import windows_setup_pruefung as pruefung  # noqa: E402
from fremde_teile import Baustein  # noqa: E402

VON_GITHUB = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}
WINDOWS = sys.platform == "win32"


class Weigerung(unittest.TestCase):
    def test_ausserhalb_von_github(self) -> None:
        """Das ganze Skript, so wie es jemand aus Versehen startet. Ohne die beiden Angaben, auch wenn dieser Test selbst auf GitHub läuft."""
        ohne = {n: w for n, w in os.environ.items() if n not in VON_GITHUB}
        with tempfile.TemporaryDirectory() as t:
            ablage = Path(t) / "ablage"
            for umgebung in (ohne, {**ohne, "GITHUB_ACTIONS": "true"}, {**ohne, "GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "self-hosted"}):
                for angaben in ([str(ablage)], []):
                    lauf = subprocess.run([sys.executable, str(WURZEL / "tools" / "windows_setup_pruefung.py"), *angaben], env={**umgebung, "PYTHONUTF8": "1"},
                                          stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=60)
                    self.assertEqual(lauf.returncode, 1, lauf.stderr)
                    self.assertIn("Abgebrochen, nichts wurde geändert.", lauf.stderr)
                    self.assertEqual(lauf.stdout, "")
            self.assertFalse(ablage.exists())

    def test_nur_von_github_gestellt(self) -> None:
        with mock.patch.object(pruefung, "spuren", return_value=[]), mock.patch.object(pruefung.sys, "platform", "win32"):
            self.assertEqual(pruefung.hindernisse(VON_GITHUB), [])
            for name in VON_GITHUB:
                for wert in ("", "false", "self-hosted"):
                    self.assertEqual(len(pruefung.hindernisse({**VON_GITHUB, name: wert})), 1)
        with mock.patch.object(pruefung.sys, "platform", "linux"):
            self.assertEqual(pruefung.hindernisse(VON_GITHUB), ["Das ist kein Windows."])

    def test_auch_dort_nicht_neben_einem_clipsel(self) -> None:
        with mock.patch.object(pruefung, "spuren", return_value=["läuft gerade"]), mock.patch.object(pruefung.sys, "platform", "win32"), \
                mock.patch.object(pruefung, "_frei", False), mock.patch.dict(os.environ, VON_GITHUB):
            with self.assertRaisesRegex(SystemExit, "Hier gibt es schon ein Clipsel: läuft gerade."):
                pruefung.gib_frei()
            self.assertFalse(pruefung._frei)

    @unittest.skipUnless(WINDOWS, "nur unter Windows")
    def test_jede_spur_zaehlt(self) -> None:
        """Im leeren Konto keine, und jede einzelne genügt. Die Registrierung ist hier eine Attrappe."""
        import winreg

        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, LOCALAPPDATA=f"{t}\\L", APPDATA=f"{t}\\R"), \
                mock.patch.object(pruefung.Path, "home", return_value=Path(t)), mock.patch.object(pruefung, "lies", return_value=None) as wert, \
                mock.patch.object(pruefung, "SCHLEIFE", "ClipselGibtEsNicht"), mock.patch.object(pruefung, "SPERRE", "Local\\ClipselGibtEsNicht"), \
                mock.patch.object(pruefung, "INSTALLIERT", r"Software\ClipselTest-gibt-es-nicht"):
            self.assertEqual(pruefung.spuren(), [])
            for ort in ("L/Programs/Clipsel", "L/clipsel", "R/clipsel", "R/clippingtool", "Desktop/Clipsel.lnk",
                        "R/Microsoft/Windows/Start Menu/Programs/Clipsel.lnk"):
                (Path(t) / ort).mkdir(parents=True)
                self.assertEqual(len(pruefung.spuren()), 1, ort)
                (Path(t) / ort).rmdir()
            wert.return_value = '"C:\\x\\python\\pythonw.exe" -m clipping --leise'
            self.assertEqual(pruefung.spuren(), ["startet mit Windows"])
            wert.return_value = None
            with mock.patch.object(winreg, "OpenKey", return_value=mock.Mock()), mock.patch.object(winreg, "CloseKey"):
                self.assertEqual(pruefung.spuren(), ["installiert (HKCU)", "installiert (HKLM)"])
            with mock.patch.object(pruefung, "SPERRE", f"Local\\ClipselTest{os.getpid()}"):
                from clipping.windows.programm import _CreateMutexW
                sperre = _CreateMutexW(None, False, pruefung.SPERRE)
                self.assertEqual(pruefung.spuren(), ["läuft gerade"])
                pruefung._CloseHandle(sperre)

    def test_ohne_freigabe_aendert_nichts_etwas(self) -> None:
        """Auch einzeln gerufen: Was installiert, entfernt, klickt, beendet oder in die Registrierung schreibt, fragt zuerst."""
        self.assertFalse(pruefung._frei)
        for f, angaben in ((pruefung.rufe, ("gibt-es-nicht.exe /S",)), (pruefung.setze, (r"Software\ClipselTest", "x")), (pruefung.starte_aus_menue, ()),
                           (pruefung.klicke_durch, (lambda _: False,)), (pruefung.klicke_deinstallieren, (None,)), (pruefung.raeume_auf, ((),)),
                           (pruefung.beende_hart, (0,)), (pruefung.schalte_werkzeuge_ein, (1,)),
                           (pruefung.oeffne_deinstallation, (None, Path("gibt-es-nicht"))), (pruefung.Eigenes, (Path("gibt-es-nicht"),)),
                           (pruefung.oeffne_clipordner, (None,)), (pruefung.wenn_eine_datei_besetzt_ist, (None, None, Path("gibt-es-nicht")))):
            with self.assertRaisesRegex(RuntimeError, "Nicht freigegeben", msg=f):
                f(*angaben)
        quelle = (WURZEL / "tools" / "windows_setup_pruefung.py").read_text("utf-8")
        self.assertRegex(quelle, r'if __name__ == "__main__":\n    gib_frei\(\)')  # vor allem anderen
        self.assertEqual(quelle.count("_frei = True"), 1)

    def test_namen_stimmen_mit_dem_programm(self) -> None:
        """Sonst suchte die Sperre nach etwas, das es nicht gibt."""
        nsi = (WURZEL / "tools" / "clipsel.nsi").read_text("utf-8")
        for name, wert in (("DEINSTALLATION", pruefung.INSTALLIERT), ("AUTOSTART", pruefung.START), ("FREIGABE", pruefung.FREIGABE)):
            self.assertIn(f'!define {name} "{wert}"', nsi)
        self.assertIn(f'FindWindow $0 "{pruefung.SCHLEIFE}"', nsi)
        programm = (WURZEL / "clipping" / "windows" / "programm.py").read_text("utf-8")
        self.assertIn(f'_KENNUNG = "{pruefung.SPERRE.removeprefix("Local" + chr(92))}"', programm)
        self.assertIn('"Local\\\\" + _KENNUNG', programm)


class Workflow(unittest.TestCase):
    def test_eingebaut(self) -> None:
        text = (WURZEL / ".github" / "workflows" / "tests.yml").read_text("utf-8")
        self.assertIn("python tools/windows_setup_pruefung.py", text)
        self.assertEqual(re.findall(r"(?m)^ *permissions:\n((?: +.+\n)+)", text), ["  contents: read\n"])
        self.assertNotIn("secrets.", text)
        self.assertEqual({a.split("/")[0] for a in re.findall(r"uses: (\S+)", text)}, {"actions"})
        for aktion in re.findall(r"uses: (\S+)", text):
            self.assertRegex(aktion, r"@[0-9a-f]{40}$")  # ein Name könnte morgen auf etwas anderes zeigen


class Vergleich(unittest.TestCase):
    def test_reste_und_fremdes(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            ort = Path(t)
            soll = pruefung.lege(ort, {"a/x.py": "1", "b.txt": "2"})
            pruefung.lege(ort, {"a/__pycache__/x.cpython-313.pyc": "übersetzt"})
            self.assertEqual(pruefung.unterschiede(soll, pruefung.dateien(ort)), [])
            pruefung.lege(ort, {"a/__pycache__/weg.cpython-313.pyc": "ohne Quelle", "b.txt": "3"})
            (ort / "a" / "x.py").unlink()
            self.assertEqual(pruefung.unterschiede(soll, pruefung.dateien(ort)),
                             ["fehlt: a/x.py", "zu viel: a/__pycache__/weg.cpython-313.pyc", "zu viel: a/__pycache__/x.cpython-313.pyc", "anders: b.txt"])

    def test_protokoll(self) -> None:
        zeile = "2027-01-01 12:00:00,000 INFO clipping.windows.programm: "
        text = (f"{zeile}Clipsel 0.14.0, Windows 10.0.26100\n{zeile}Beendet\n{zeile}Clipsel 0.15.0, Windows 10.0.26100\n"
                f"{zeile}Beendet, obwohl noch etwas hängt: x\n")
        with mock.patch.object(pruefung, "protokoll", return_value=text):
            self.assertEqual(pruefung.laeufe(), [("0.14.0", True), ("0.15.0", False)])
        quelle = (WURZEL / "clipping" / "windows" / "programm.py").read_text("utf-8")
        for stelle in ('_log.info("%s %s, Windows %d.%d.%d", NAME, VERSION', '_log.info("Beendet")', '"%(asctime)s %(levelname)s %(name)s: %(message)s"'):
            self.assertIn(stelle, quelle)

    def test_nachgestellte_aeltere_fassung(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            quelle = pruefung.stelle_aelteren_nach(Path(t) / "alt")
            lauf = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import windows_paket as p; print(p.VERSION, p.zeitpunkt(b'').year)",
                                   str(quelle / "tools")], capture_output=True, text=True)
            self.assertEqual(lauf.stdout.split(), ["0.0.1", "2026"], lauf.stderr)
            self.assertTrue((quelle / "clipping" / "nur_frueher.py").is_file())

    def test_bausteine_laden(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            quelle = Path(t) / "q"
            quelle.write_bytes(b"gut")
            gut = Baustein("1", quelle.as_uri(), hashlib.sha256(b"gut").hexdigest())
            for _ in range(2):  # beim zweiten Mal liegt alles schon da
                pruefung.hole({"a.zip": gut}, Path(t) / "lager", Path(t) / "ziel")
                self.assertEqual((Path(t) / "ziel" / "a.zip").read_bytes(), b"gut")
                quelle.unlink(missing_ok=True)
            quelle.write_bytes(b"schlecht")
            with mock.patch.object(pruefung.time, "sleep"), self.assertRaisesRegex(OSError, "falsche Prüfsumme"):
                pruefung.hole({"b.zip": gut._replace(sha256="0" * 64)}, Path(t) / "lager", Path(t) / "ziel")
            self.assertFalse((Path(t) / "ziel" / "b.zip").exists())


class Gespraech(unittest.TestCase):
    """Mit einem kleinen Gegenüber statt WebView2: lange Nachrichten, mehrere Stücke, Ping und fremde Ereignisse."""

    def test_seite(self) -> None:
        horcher = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(horcher.close)
        tor, gehoert = horcher.getsockname()[1], []

        def rahmen(inhalt: bytes, kopf: int = 0x81) -> bytes:
            n = len(inhalt)
            return bytes([kopf]) + (bytes([n]) if n < 126 else b"\x7e" + n.to_bytes(2) if n < 65536 else b"\x7f" + n.to_bytes(8)) + inhalt

        def gegenueber() -> None:
            s, _ = horcher.accept()
            with s:
                s.recv(4096)
                liste = json.dumps([{"type": "other"}, {"type": "page", "webSocketDebuggerUrl": f"ws://127.0.0.1:{tor}/devtools/page/7"}]).encode()
                s.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(liste) + liste)
            s, _ = horcher.accept()
            with s, s.makefile("rb") as strom:
                gehoert.append(strom.readline())
                schluessel = b""
                while (zeile := strom.readline()).strip():
                    schluessel = zeile.split()[1] if zeile.lower().startswith(b"sec-websocket-key") else schluessel
                gehoert.append(len(base64.b64decode(schluessel)))
                s.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n\r\n")
                for antwort in ({"result": {"result": {"value": "a" * 70000}}}, {"result": {"result": {}}}, {"result": {"result": {}, "exceptionDetails": {}}}):
                    laenge = strom.read(2)[1] & 0x7F
                    laenge = int.from_bytes(strom.read(2)) if laenge == 126 else laenge
                    self.assertEqual(strom.read(4), bytes(4))
                    frage = json.loads(strom.read(laenge))
                    gehoert.append(frage["params"]["expression"])
                    s.sendall(rahmen(b"", 0x89) + rahmen(b'{"method": "fremd"}'))
                    daten = json.dumps({"id": frage["id"], **antwort}).encode()
                    s.sendall(rahmen(daten[:10], 0x01) + rahmen(daten[10:], 0x80))
        faden = threading.Thread(target=gegenueber, daemon=True)
        faden.start()
        seite = pruefung.Seite(tor)
        self.assertEqual(seite.js("kurz"), "a" * 70000)
        self.assertIsNone(seite.js("l" * 300))
        with self.assertRaises(RuntimeError):
            seite.js("kaputt")
        seite.schliesse()
        faden.join(10)
        self.assertEqual(gehoert, [b"GET /devtools/page/7 HTTP/1.1\r\n", 16, "kurz", "l" * 300, "kaputt"])

    def grund(self, tor: int) -> str:
        """Was `oeffne_seite` beim Scheitern nennt."""
        with mock.patch.object(pruefung, "pruefe") as gemeldet, mock.patch.object(pruefung, "webview_prozesse", return_value="WEBVIEW"):
            self.assertIsNone(pruefung.oeffne_seite(tor, 0))
        gut, _, sonst = gemeldet.call_args[0]
        self.assertFalse(gut)
        self.assertIn("WebView2: WEBVIEW", sonst)
        return sonst

    def test_sagt_woran_es_liegt(self) -> None:
        horcher = socket.create_server(("127.0.0.1", 0))
        tor = horcher.getsockname()[1]

        def gegenueber() -> None:
            s, _ = horcher.accept()
            with s:
                s.recv(4096)
                s.sendall(b'HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n[{"type": "worker", "url": "x:fremd"}]')
        faden = threading.Thread(target=gegenueber, daemon=True)
        faden.start()
        self.assertRegex(self.grund(tor), "gibt es keine Seite.*x:fremd")
        faden.join(10)
        horcher.close()
        self.assertRegex(self.grund(tor), f"An Tor {tor} meldet sich niemand")
        seite = mock.Mock()
        with mock.patch.object(pruefung, "Seite", return_value=seite):
            seite.js.return_value = '{"adresse": "file:///x", "geladen": "complete", "app": true, "laenge": null}'
            self.assertRegex(self.grund(tor), "ohne Einstellungen vom Programm.*complete")
            seite.js.side_effect = RuntimeError("kaputter Ausdruck")
            self.assertIn("kaputter Ausdruck", self.grund(tor))
            self.assertEqual(seite.schliesse.call_count, 2)

    def test_ersatz_fuer_den_knopf(self) -> None:
        """Ohne Seite öffnet das installierte Python das Deinstallationsprogramm, und der Bericht verschweigt das nicht."""
        lauf = mock.Mock(returncode=0, stderr="")
        with mock.patch.object(pruefung, "_frei", True), mock.patch.object(pruefung.subprocess, "run", return_value=lauf) as gerufen, \
                mock.patch("builtins.print") as gesagt, mock.patch.object(pruefung, "fehler", []) as fehler:
            with mock.patch.object(pruefung, "klicke_deinstallieren"):
                self.assertTrue(pruefung.oeffne_deinstallation(mock.Mock(), Path("ort")))
            gerufen.assert_not_called()
            self.assertFalse(pruefung.oeffne_deinstallation(None, Path("ort")))
            self.assertEqual(gerufen.call_args[0][0][0], str(Path("ort", "python", "python.exe")))
            self.assertIn("NICHT geprüft", str(gesagt.call_args_list))
            self.assertEqual(fehler, [])
            with mock.patch.object(pruefung, "klicke_deinstallieren", side_effect=RuntimeError("weg")):
                self.assertFalse(pruefung.oeffne_deinstallation(mock.Mock(), Path("ort")))
            self.assertEqual(fehler, ["der Knopf in den Einstellungen geht"])
            lauf.returncode = 3
            with self.assertRaises(pruefung.Abbruch):
                pruefung.oeffne_deinstallation(None, Path("ort"))

    def test_clipordner_im_explorer(self) -> None:
        """Mit und ohne Fenster kein Fehler, aber der Bericht sagt, ob es eines gab."""
        for folge, satz in (([[1], [1, 2]], "ist im Explorer offen"), ([[1], [1]], "NICHT geprüft")):
            seite = mock.Mock()
            with mock.patch.object(pruefung, "_frei", True), mock.patch.object(pruefung, "fenster", side_effect=folge), \
                    mock.patch.object(pruefung, "warte", lambda bedingung, _: bedingung()), mock.patch("builtins.print") as gesagt:
                pruefung.oeffne_clipordner(seite)
            seite.js.assert_called_once_with("App.senden('ordner_oeffnen')")
            self.assertIn(satz, str(gesagt.call_args_list))

    def test_knopf_steht_so_in_der_seite(self) -> None:
        quelle = (WURZEL / "clipping" / "ui" / "einstellungen.js").read_text("utf-8")
        self.assertIn("wegKnopf.id = 'e-weg'", quelle)
        self.assertIn("neu('dialog', { className: 'frage weg' }", quelle)
        self.assertRegex(quelle, r"frage: \(\) => \[nein, knopf\(t\('Deinstallieren'\), \(\) => App\.senden\('deinstallieren_doch'")  # der letzte in der Reihe
        self.assertIn('data-seite="einstellungen"', (WURZEL / "clipping" / "ui" / "index.html").read_text("utf-8"))


@unittest.skipUnless(WINDOWS, "nur unter Windows")
class Fenster(unittest.TestCase):
    """Mit eigenen Fenstern, die nie gezeigt werden. Gesucht wird nur in diesem Prozess."""

    def setUp(self) -> None:
        for name, wert in (("_frei", True), ("DIALOG", f"ClipselPruefdialog{os.getpid()}"), ("_IsWindowVisible", lambda _: True)):
            ersatz = mock.patch.object(pruefung, name, wert)
            ersatz.start()
            self.addCleanup(ersatz.stop)

    def dialog(self, knoepfe: dict[int, str], geklickt: list[int], bei_klick) -> object:
        import ctypes

        from clipping.windows import schleife

        class Dialog(schleife.Fenster):
            KLASSE = pruefung.DIALOG

            def nachricht(self, msg: int, wparam: int, lparam: int):
                if msg == pruefung.WM_COMMAND:
                    geklickt.append(wparam)
                    bei_klick(self)
                    return 0
                return None
        d = Dialog("Clipsel deinstallieren")
        for nummer, text in knoepfe.items():
            self.assertTrue(schleife._CreateWindowExW(0, "Button", text, 0x40000000, 0, 0, 10, 10, d.hwnd, ctypes.c_void_p(nummer), None, None))
        return d

    def waehrend(self, f) -> list:
        """`f` in einem Thread, hier laufen so lange die Nachrichten."""
        from clipping.windows.schleife import Schleife

        with mock.patch.object(Schleife, "KLASSE", f"ClipselPruefschleife{os.getpid()}"):
            schleife, ergebnis = Schleife(), []

        def laufe() -> None:
            try:
                f()
                ergebnis.append("fertig")
            except pruefung.Abbruch as e:
                ergebnis.append(str(e))
            schleife.im_hauptthread(schleife.beende)
        threading.Thread(target=laufe, daemon=True).start()
        uhr = schleife.nach(30, schleife.beende)
        with mock.patch("builtins.print"), mock.patch.object(pruefung, "fehler", []):
            schleife.laufe()
        schleife.stopp(uhr)
        schleife.zerstoere()
        return ergebnis

    def eigenes(self, programm: str) -> bool:
        return programm == pruefung.programm_von(os.getpid()).lower()

    def test_klickt_bis_zum_ende(self) -> None:
        """„Weiter“ ist zwischendurch grau: So lange wartet es."""
        import ctypes

        geklickt: list[int] = []

        def bei_klick(d) -> None:
            ctypes.windll.user32.EnableWindow(pruefung._GetDlgItem(d.hwnd, 1), False)
            zeiten.append(time.monotonic())
            if len(geklickt) == 2:
                d.zerstoere()
            else:
                threading.Timer(1.2, lambda: ctypes.windll.user32.EnableWindow(pruefung._GetDlgItem(d.hwnd, 1), True)).start()
        zeiten: list[float] = []
        d = self.dialog({1: "Weiter", 2: "Abbrechen", 1028: "Clipsel 1.2.3"}, geklickt, bei_klick)
        self.assertIn(d.hwnd, pruefung.fenster(pruefung.DIALOG))
        self.assertEqual(pruefung.prozess_von(d.hwnd), os.getpid())
        self.assertEqual(self.waehrend(lambda: pruefung.klicke_durch(self.eigenes)), ["fertig"])
        self.assertEqual(geklickt, [1, 1])
        self.assertGreater(zeiten[1] - zeiten[0], 1.0)

    def test_meldung_zaehlt_als_fehler(self) -> None:
        geklickt: list[int] = []
        self.dialog({4: "Wiederholen", 2: "Abbrechen"}, geklickt, lambda d: d.zerstoere())
        self.assertEqual(self.waehrend(lambda: pruefung.klicke_durch(self.eigenes)), ["das Installationsprogramm meldet nichts Unerwartetes"])
        self.assertEqual(geklickt, [2])

    def test_wartet_beim_entpacken(self) -> None:
        """Das kleine Fenster am Anfang hat weder Knöpfe noch Fußzeile."""
        d = self.dialog({1030: "unpacking data: 30%"}, [], lambda d: None)
        zeit = threading.Timer(1.0, lambda: pruefung._PostMessageW(d.hwnd, 0x10, 0, 0))
        zeit.start()
        self.assertEqual(self.waehrend(lambda: pruefung.klicke_durch(self.eigenes)), ["fertig"])

    def test_texte_und_antwort(self) -> None:
        d = self.dialog({1: "Weiter äöü"}, [], lambda d: None)
        self.assertEqual(pruefung.texte(d.hwnd), ["Clipsel deinstallieren", "Weiter äöü"])
        self.assertTrue(pruefung.antwortet(d.hwnd))
        d.zerstoere()
        self.assertFalse(pruefung.antwortet(d.hwnd))

    def test_prozesse(self) -> None:
        ich = Path(pruefung.programm_von(os.getpid()))
        self.assertEqual(ich.name.lower(), "python.exe")
        self.assertIn(os.getpid(), pruefung.laufende(ich.parent))
        self.assertNotIn(os.getpid(), pruefung.laufende(ich.parent / "py"))

    def test_deinstallierer(self) -> None:
        for name, seins in ((r"d:\prüf ordner\clipsel\deinstallieren.exe", True), (r"c:\users\x\temp\~nsu1a.tmp\un.exe", True),
                            (r"c:\x\python.exe", False), (r"c:\x\unins000.exe", False), ("", False)):
            self.assertEqual(bool(pruefung.DEINSTALLIERER.fullmatch(name)), seins, name)

    def test_verknuepfung(self) -> None:
        """Gelesen wird, was Windows selbst geschrieben hat, in einen Testordner."""
        from clipping.windows.win32 import com_objekt, com_start, pruefe
        from ctypes import wintypes as w
        import ctypes

        com_start()
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t).resolve() / "Prüf ß.lnk"
            link = com_objekt("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046")
            for stelle, wert in ((20, f"{t}\\python\\pythonw.exe"), (9, t), (11, "-m clipping")):
                pruefe(link.rufe(stelle, [w.LPCWSTR], wert), "setzen")
            pruefe(link.rufe(17, [w.LPCWSTR, ctypes.c_int], f"{t}\\a.ico", 0), "setzen")
            ablage = link.frage("0000010b-0000-0000-C000-000000000046")
            pruefe(ablage.rufe(6, [w.LPCWSTR, w.BOOL], str(datei), True), "speichern")
            ablage.frei()
            link.frei()
            self.assertEqual(pruefung.verknuepfung(datei), {"ziel": f"{t}\\python\\pythonw.exe", "ordner": t, "argumente": "-m clipping",
                                                             "symbol": f"{t}\\a.ico", "kennung": ""})


if __name__ == "__main__":
    unittest.main()

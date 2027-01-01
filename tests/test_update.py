"""„Nach Updates suchen“: nur auf den Klick, gegen einen eigenen Server auf 127.0.0.1 und nie gegen das echte Internet."""
import ast
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import VERSION, update
from clipping.ablauf import Ablauf
from clipping.gemeinsam import pruefe_nachricht

WURZEL = Path(__file__).resolve().parent.parent
PROXY = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


class Server:
    """Antwortet auf jede Anfrage gleich und merkt sich, was ankam."""

    def __init__(self, fall: unittest.TestCase, status: int = 200, inhalt: bytes = b"", kopf: Any = (), warte: float = 0.0) -> None:
        anfragen: list = []
        self.anfragen = anfragen
        frei = threading.Event()

        class Antwort(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                anfragen.append((self.path, dict(self.headers)))
                frei.wait(warte)
                try:
                    self.send_response(status)
                    for name, wert in kopf:
                        self.send_header(name, wert)
                    self.send_header("Content-Length", str(len(inhalt)))
                    self.end_headers()
                    self.wfile.write(inhalt)
                except OSError:
                    pass  # der Frager ist schon weg

            def log_message(self, *werte: Any) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Antwort)
        server.daemon_threads, server.block_on_close = True, False
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        self.adresse = f"http://127.0.0.1:{server.server_port}/neueste"
        fall.addCleanup(server.server_close)
        fall.addCleanup(server.shutdown)
        fall.addCleanup(frei.set)


def version(text: str) -> bytes:
    return json.dumps({"tag_name": text, "html_url": "fremd", "name": "egal"}).encode()


def ohne_proxy(fall: unittest.TestCase) -> None:
    umgebung = mock.patch.dict(os.environ)
    umgebung.start()
    fall.addCleanup(umgebung.stop)
    for name in PROXY:
        os.environ.pop(name, None)


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipIf(sys.platform == "win32", "die Suche nach Updates gibt es nur unter Linux")
class Suche(unittest.TestCase):
    def setUp(self) -> None:
        ohne_proxy(self)
        stand = mock.patch("clipping.update.VERSION", "0.9.0")
        stand.start()
        self.addCleanup(stand.stop)

    def frage(self, **antwort: Any) -> tuple:
        return update.suche(Server(self, **antwort).adresse)

    def test_versionen_als_zahlen(self) -> None:
        for tag, ergebnis in (("v0.10.0", ("neu", "0.10.0")), ("0.10.0", ("neu", "0.10.0")), ("v1.0.0", ("neu", "1.0.0")),
                              ("v0.9.1", ("neu", "0.9.1")), ("v0.9.0", ("aktuell", None)), ("0.8.12", ("aktuell", None))):
            self.assertEqual(self.frage(inhalt=version(tag)), ergebnis, tag)

    def test_unlesbares(self) -> None:
        for inhalt in (b"", b"kein json", b"[1]", b"{}", b'{"tag_name": 1}', b"[" * 100_000, version("neu"), version("v1.0"),
                       version("v1.0.0-rc1"), version("v1.0.0\n"), version("v\u0661.0.0"), version("v1234567.0.0"), b"\xff\xfe\x00",
                       version("v1.0.0") + b" " * update.GROESSE):
            self.assertEqual(self.frage(inhalt=inhalt), ("stumm", None), inhalt[:40])

    def test_antworten_des_servers(self) -> None:
        self.assertEqual(self.frage(status=404), ("leer", None))
        for status in (403, 429, 500, 503, 401):
            self.assertEqual(self.frage(status=status, inhalt=version("v9.0.0")), ("stumm", None), status)

    def test_keine_verbindung(self) -> None:
        self.assertEqual(update.suche(f"http://127.0.0.1:{freier_port()}/"), ("offline", None))

    def test_zeitgrenze(self) -> None:
        server = Server(self, inhalt=version("v9.0.0"), warte=30)
        beginn = time.monotonic()
        self.assertEqual(update.suche(server.adresse, frist=0.5), ("stumm", None))
        self.assertLess(time.monotonic() - beginn, 5)

    def test_mitgeschickt_wird_nur_das_noetige(self) -> None:
        server = Server(self, inhalt=version("v9.0.0"), kopf=(("Set-Cookie", "a=b"),))
        update.suche(server.adresse)
        update.suche(server.adresse)
        for pfad, kopf in server.anfragen:
            namen = {n.lower() for n in kopf}
            self.assertEqual(pfad, "/neueste")
            self.assertEqual((kopf["User-Agent"], kopf["Accept"]), ("Clipsel", "application/vnd.github+json"))
            # der Rest gehört zum Protokoll; keine Cookies, keine Version, keine Kennung
            self.assertLessEqual(namen, {"user-agent", "accept", "host", "accept-encoding", "connection"})
            self.assertNotIn(VERSION, " ".join(kopf.values()))
        self.assertEqual(len(server.anfragen), 2)

    def test_keine_weiterleitung_auf_http(self) -> None:
        ziel = Server(self, inhalt=version("v9.0.0"))
        self.assertEqual(self.frage(status=302, kopf=(("Location", ziel.adresse),)), ("stumm", None))
        self.assertEqual(ziel.anfragen, [])

    def test_feste_adressen(self) -> None:
        self.assertEqual((update.API.split("/", 2)[2], update.SEITE.split("/", 2)[2]),
                         ("api.github.com/repos/Chaba420/clipsel/releases/latest", "github.com/Chaba420/clipsel/releases/latest"))
        self.assertTrue(update.API.startswith("https:") and update.SEITE.startswith("https:"))
        with mock.patch("webbrowser.open", return_value=True) as oeffne:
            self.assertTrue(update.oeffne_seite())
        oeffne.assert_called_once_with(update.SEITE)


class Ereignis(unittest.TestCase):
    def setUp(self) -> None:
        self.a: Any = Ablauf.__new__(Ablauf)
        self.a.endet = False
        self.gesendet: list = []
        self.a.fenster = mock.Mock(sende=self.gesendet.append)
        self.a.im_hauptthread = lambda f, *werte: f(*werte)
        self.a.toast = mock.Mock()
        moeglich = mock.patch("clipping.update.MOEGLICH", True)
        moeglich.start()
        self.addCleanup(moeglich.stop)

    def bereit(self) -> None:
        for name in ("tasten", "sende_stand", "werkbank", "klein", "zeige_einstellungen", "lade_clips", "sammle_angaben"):
            setattr(self.a, name, mock.Mock())
        self.a.nachricht("bereit", {})

    def test_zeile_erst_mit_dem_stand(self) -> None:
        self.bereit()
        self.assertEqual([n["update"] for n in self.gesendet], [{"zustand": "bereit", "version": None}])

    def test_unter_windows_gibt_es_das_nicht(self) -> None:
        """Keine Zeile auf der Seite, und die Ereignisse tun nichts."""
        with mock.patch("clipping.update.MOEGLICH", False), mock.patch("clipping.ablauf.update.suche") as suche, \
                mock.patch("clipping.ablauf.update.oeffne_seite") as oeffne, mock.patch("clipping.ablauf.threading.Thread") as thread:
            self.bereit()
            self.a.nachricht("update_suchen", {})
            self.a.nachricht("update_seite", {})
        for nie in (suche, oeffne, thread, self.a.toast):
            nie.assert_not_called()
        self.assertEqual(self.gesendet, [])

    def test_nachrichten(self) -> None:
        self.assertEqual(pruefe_nachricht('{"typ": "update_suchen", "adresse": "fremd"}'), ("update_suchen", {}))
        self.assertEqual(pruefe_nachricht('{"typ": "update_seite", "adresse": "fremd"}'), ("update_seite", {}))

    def test_eine_suche_zur_zeit(self) -> None:
        with mock.patch("clipping.ablauf.update.suche", return_value=("neu", "9.0.0")) as suche, \
                mock.patch("clipping.ablauf.threading.Thread") as thread:
            self.a.nachricht("update_suchen", {})
            self.a.nachricht("update_suchen", {})
            suche.assert_not_called()  # nie im Hauptthread
            thread.assert_called_once()
            self.assertTrue(thread.call_args.kwargs["daemon"])  # Beenden wartet nicht darauf
            thread.call_args.kwargs["target"]()
            self.a.nachricht("update_suchen", {})
            self.assertEqual(thread.call_count, 2)
        sucht = {"zustand": "sucht", "version": None}
        self.assertEqual([n["update"] for n in self.gesendet], [sucht, {"zustand": "neu", "version": "9.0.0"}, sucht])

    def test_nach_dem_ende_kommt_nichts_mehr(self) -> None:
        with mock.patch("clipping.ablauf.update.suche", return_value=("aktuell", None)), mock.patch("clipping.ablauf.threading.Thread") as thread:
            self.a.nachricht("update_suchen", {})
            self.a.endet = True
            thread.call_args.kwargs["target"]()
        self.assertEqual(len(self.gesendet), 1)

    def test_download_seite(self) -> None:
        with mock.patch("clipping.ablauf.update.oeffne_seite", return_value=True) as oeffne:
            self.a.nachricht("update_seite", {})
        oeffne.assert_called_once_with()
        self.a.toast.assert_not_called()
        with mock.patch("clipping.ablauf.update.oeffne_seite", return_value=False):
            self.a.nachricht("update_seite", {})
        self.a.toast.assert_called_once_with("Die Download-Seite ließ sich nicht öffnen.")

    def test_ohne_den_klick_nie(self) -> None:
        with mock.patch("clipping.ablauf.update.suche") as suche, mock.patch.object(socket.socket, "connect") as verbinde:
            self.bereit()
            for typ, daten in (("einstellungen_offen", {"an": True}), ("info", {}), ("einstellungen_offen", {"an": False})):
                self.a.nachricht(typ, daten)
        suche.assert_not_called()
        verbinde.assert_not_called()

    def test_nur_ein_weg_zur_suche(self) -> None:
        """Im ganzen Programm ruft genau die Nachricht der Seite die Suche auf, und nur update.py kennt die Netzteile."""
        aufrufe, netz = [], set()
        for datei in sorted((WURZEL / "clipping").rglob("*.py")):
            name = datei.relative_to(WURZEL / "clipping").as_posix()
            for k in ast.walk(ast.parse(datei.read_text("utf-8"))):
                if isinstance(k, ast.Attribute) and k.attr in ("suche", "suche_update") and isinstance(k.value, ast.Name) \
                        and k.value.id in ("update", "self"):
                    aufrufe.append(f"{name}:{k.attr}")
                if isinstance(k, (ast.Import, ast.ImportFrom)):
                    geholt = [a.name for a in k.names] + [getattr(k, "module", None) or ""]
                    if any(g.split(".")[0] in ("urllib", "http", "socket", "ssl", "webbrowser") and g != "urllib.parse" for g in geholt):
                        netz.add(name)
        self.assertEqual(sorted(aufrufe), ["ablauf.py:suche", "ablauf.py:suche_update"])
        self.assertEqual(netz, {"update.py"})

    def test_beim_start_wird_nichts_geladen(self) -> None:
        code = "import sys, clipping.ablauf; print([m for m in ('urllib.request', 'http.client', 'ssl', 'webbrowser') if m in sys.modules])"
        lauf = subprocess.run([sys.executable, "-c", code], cwd=WURZEL, capture_output=True, text=True, timeout=60)
        self.assertEqual((lauf.returncode, lauf.stdout.strip()), (0, "[]"), lauf.stderr)

    def test_beenden_waehrend_der_suche(self) -> None:
        """Ein Server, der schweigt, hält das Ende des Programms nicht auf."""
        ohne_proxy(self)
        server = Server(self, warte=60)
        code = ("import sys, threading, time; from clipping import update; "
                "threading.Thread(target=update.suche, args=(sys.argv[1],), daemon=True).start(); time.sleep(0.5)")
        beginn = time.monotonic()
        subprocess.run([sys.executable, "-c", code, server.adresse], cwd=WURZEL, check=True, timeout=60)
        self.assertLess(time.monotonic() - beginn, update.FRIST)
        self.assertEqual(len(server.anfragen), 1)


@unittest.skipUnless(os.name == "posix" and shutil.which("make"), "braucht make und grep")
class Pruefung(unittest.TestCase):
    """Die Suche nach Internetadressen in `make check`, auf einem nachgestellten Ordner."""

    def findet(self, datei: str, zeile: str) -> bool:
        regel = re.search(r"^\t.*https\?(?:.*\\\n)*.*", (WURZEL / "Makefile").read_text("utf-8"), re.M)[0]
        with tempfile.TemporaryDirectory() as t:
            Path(t, "clipping/windows").mkdir(parents=True)
            Path(t, "clipping", datei).write_text(zeile + "\n", "utf-8")
            Path(t, "Makefile").write_text("pruefe:\n" + regel + "\n", "utf-8")
            return subprocess.run(["make", "-s", "pruefe"], cwd=t, capture_output=True).returncode != 0

    def test_nur_die_zwei_zeilen_in_update_py(self) -> None:
        erlaubt = [z for z in (WURZEL / "clipping/update.py").read_text("utf-8").splitlines() if re.search("https?://", z)]
        self.assertEqual(len(erlaubt), 2)
        for zeile in erlaubt:
            self.assertFalse(self.findet("update.py", zeile), zeile)
            for datei in ("ablauf.py", "windows/update.py"):
                self.assertTrue(self.findet(datei, zeile), datei)
            self.assertTrue(self.findet("update.py", zeile + "  # und " + zeile.split('"')[1]))
        for fremd in ('API = "https://example.org/"', 'ANDERS = "https://github.com/Chaba420/clipsel/releases/latest"',
                      '# http://api.github.com', 'SEITE = "https://github.com/jemand/anderes/releases/latest"'):
            self.assertTrue(self.findet("update.py", fremd), fremd)


if __name__ == "__main__":
    unittest.main()

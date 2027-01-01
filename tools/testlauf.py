"""Startet die Tests nebeneinander: je Modul ein eigener Prozess, die langsamsten zuerst.

    python3 tools/testlauf.py                      alles, so viele Prozesse wie Kerne
    python3 tools/testlauf.py -j 1                 eins nach dem anderen
    python3 tools/testlauf.py test_motor test_umwandler.Hdr     nur diese

Jeder Prozess hat seinen eigenen Ordner für Zwischendateien und eine Zeitgrenze. Am Ende stehen die Zahlen, die Gründe für
Übersprungenes und die ganze Ausgabe von allem, was gescheitert ist. Der Rückgabewert ist nur dann 0, wenn jeder gefundene
Test gelaufen oder mit Grund übersprungen ist.
"""
import argparse
import faulthandler
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path
from typing import Any, Iterator, Optional

WURZEL = Path(__file__).resolve().parent.parent
GRENZE = 600.0  # Sekunden je Prozess; auf einem ruhigen Rechner braucht der langsamste unter 120
# Gemessene Sekunden, nur für die Reihenfolge und um lange Module nach Klassen zu teilen. Was fehlt, gilt als kurz.
DAUERN = {"test_motor": 110, "test_laufwerk": 84, "test_umwandler.Quellen": 90, "test_umwandler.Stuecke": 60, "test_umwandler.Hoechstgroesse": 45,
          "test_verbinden": 31, "test_wasserzeichen": 40, "test_hauptfenster": 36, "test_vollbild": 30, "test_tonspuren": 28, "test_umwandler.Lage": 20, "test_umwandler.Lautstaerke": 20,
          "test_seite_bearbeiten": 16, "test_umwandler.Blende": 15, "test_aufnahme": 13, "test_tonvorsprung": 11, "test_umwandler.AndereKarten": 10,
          "test_verwalten": 8, "test_umwandler.Formate": 7, "test_seite_sprache": 6, "test_seite_ordnung": 6, "test_umwandler.Ablauf": 6,
          "test_umwandler.Hdr": 6, "test_seite_einstellungen": 5, "test_umwandler.Schnitt": 4, "test_seite_verwalten": 4, "test_strom": 4,
          "test_kleinkopie": 3, "test_umwandler.Standbild": 3, "test_system": 3}
# Nehmen in echter Zeit auf: Sie warten fast nur, darum laufen zwei davon neben den anderen her. Die anderen lassen ihnen den Vortritt
# (`nice`), sonst fehlten der Aufnahme unter Last Bilder.
IN_ECHTZEIT = {"test_motor", "test_laufwerk", "test_vollbild", "test_tonvorsprung", "test_strom", "test_system"}
NEBENHER = 2


# --- im Prozess einer Einheit

class Ergebnis(unittest.TextTestResult):
    """Zählt selbst mit: Ob `testsRun` Übersprungenes enthält, hängt von der Fassung von Python ab."""

    def __init__(self, *werte: Any, **mehr: Any) -> None:
        super().__init__(*werte, **mehr)
        self.gesehen: set[str] = set()
        self.ganz_uebersprungen = False  # aus `setUpClass` oder `setUpModule`: Die Tests darin tauchen einzeln nicht auf

    def startTest(self, test: unittest.TestCase) -> None:
        self.gesehen.add(test.id())
        super().startTest(test)

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        test = getattr(test, "test_case", test)  # bei `subTest` zählt der Test darum
        if isinstance(test, unittest.TestCase):
            self.gesehen.add(test.id())
        else:
            self.ganz_uebersprungen = True
        super().addSkip(test, reason)


def fuehre_aus(name: str, ziel: Path, grenze: float) -> int:
    faulthandler.dump_traceback_later(grenze)  # wo es hängt, gleich danach beendet der äußere Prozess alles
    if hasattr(os, "nice") and name.split(".")[0] not in IN_ECHTZEIT:
        os.nice(10)
    sys.path[0] = str(WURZEL)
    e = unittest.TextTestRunner(verbosity=2, resultclass=Ergebnis).run(unittest.defaultTestLoader.loadTestsFromName("tests." + name))
    ziel.write_text(json.dumps({"tests": len(e.gesehen), "fehler": len(e.failures) + len(e.errors) + len(e.unexpectedSuccesses),
                                "gruende": [grund for _, grund in e.skipped], "ganz": e.ganz_uebersprungen}), "utf-8")
    return 0 if e.wasSuccessful() else 1


# --- der äußere Prozess

def einzeln(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from einzeln(t)
        else:
            yield t


def finde(namen: list[str]) -> dict[str, int]:
    """Was zu starten ist, mit der Zahl der Tests darin. Ein Modul, das sich nicht laden lässt, bleibt ganz und scheitert für sich."""
    geteilt = {n.split(".")[0] for n in DAUERN if "." in n}
    einheiten: Counter[str] = Counter()
    for name in namen or sorted(p.stem for p in (WURZEL / "tests").glob("test_*.py")):
        name = name.removeprefix("tests.").removesuffix(".py").removeprefix("tests/")
        try:
            tests = list(einzeln(unittest.defaultTestLoader.loadTestsFromName("tests." + name)))
        except (Exception, SystemExit):  # ein Syntaxfehler verdeckte sonst alle anderen, und `sys.exit(0)` beim Laden sähe gelungen aus
            einheiten[name] += 1
            continue
        if not tests:
            einheiten[name] = 0  # fällt auf, statt still zu fehlen
        for test in tests:
            klasse = type(test)
            teilbar = name in geteilt and klasse.__module__ == "tests." + name
            einheiten[f"{name}.{klasse.__qualname__}" if teilbar else name] += 1
    return dict(sorted(einheiten.items(), key=lambda e: -DAUERN.get(e[0], 1)))


class Einheit:
    def __init__(self, name: str, tests: int, ordner: Path, grenze: float) -> None:
        self.name, self.tests, self.grenze = name, tests, grenze
        self.gruende: list[str] = []
        self.fehler = ""
        self.dauer = 0.0
        self._ergebnis, self._ausgabe = ordner / "ergebnis.json", ordner / "ausgabe.txt"
        eigen = ordner / "t"  # kurz, denn Unix-Sockets darin dürfen nur 107 Zeichen lang heißen
        eigen.mkdir(parents=True)
        self._beginn = time.monotonic()
        with self._ausgabe.open("wb") as aus:
            # Eine eigene Prozessgruppe, um nach der Zeitgrenze auch FFmpeg und Chromium zu beenden, aber keine eigene Sitzung:
            # Zwischen Sitzungen wirkt `nice` unter Linux nicht (`sched_autogroup_enabled`)
            self._p = subprocess.Popen(
                [sys.executable, "-W", "error::ResourceWarning", str(Path(__file__).resolve()), "--einheit", name, "--ergebnis", str(self._ergebnis),
                 "--grenze", str(grenze)], cwd=WURZEL, stdin=subprocess.DEVNULL, stdout=aus, stderr=subprocess.STDOUT,
                env={**os.environ, "TMPDIR": str(eigen), "TEMP": str(eigen), "TMP": str(eigen)}, **({} if os.name == "nt" else {"process_group": 0}))

    def fertig(self) -> bool:
        self.dauer = time.monotonic() - self._beginn
        if self._p.poll() is None:
            if self.dauer < self.grenze + 2:  # so lange darf der Prozess noch aufschreiben, wo er hängt
                return False
            self.beende()
            self.fehler = f"nach {self.grenze:.0f} s abgebrochen"
        elif not self._ergebnis.is_file():
            self.fehler = f"ohne Ergebnis beendet, Rückgabewert {self._p.returncode}"
        else:
            e = json.loads(self._ergebnis.read_text("utf-8"))
            self.gruende = e["gruende"]
            if e["fehler"]:
                self.fehler = f"{e['fehler']} gescheitert"
            elif self._p.returncode:
                self.fehler = f"Rückgabewert {self._p.returncode}"
            elif not self.tests:
                self.fehler = "enthält keine Tests"
            elif e["tests"] != self.tests and not e["ganz"]:
                self.fehler = f"nur {e['tests']} von {self.tests} Tests gelaufen"
        return True

    def beende(self) -> None:
        if self._p.poll() is None:
            if os.name == "nt":
                self._p.kill()
            else:
                os.killpg(self._p.pid, signal.SIGKILL)
            self._p.wait()

    def ausgabe(self) -> str:
        return self._ausgabe.read_text("utf-8", "replace")


def starte(namen: list[str], kerne: int, grenze: float) -> int:
    sys.path[0] = str(WURZEL)
    einheiten = finde(namen)
    echtzeit = [n for n in einheiten if kerne > 1 and n.split(".")[0] in IN_ECHTZEIT]
    rechnend = [n for n in einheiten if n not in echtzeit]
    wartend = list(echtzeit)
    laufend: list[Einheit] = []
    fertig: list[Einheit] = []
    beginn = time.monotonic()

    def naechste() -> Optional[str]:
        nebenher = sum(e.name in echtzeit for e in laufend)
        if rechnend and len(laufend) - nebenher < kerne:
            return rechnend.pop(0)
        if wartend and nebenher < (NEBENHER if rechnend or len(laufend) > nebenher else kerne):
            return wartend.pop(0)
        return None
    with tempfile.TemporaryDirectory(prefix="clipsel-", ignore_cleanup_errors=True) as t:
        try:
            while rechnend or wartend or laufend:
                while name := naechste():
                    laufend.append(Einheit(name, einheiten[name], Path(t) / str(len(fertig) + len(laufend)), grenze))
                time.sleep(0.02)
                for e in [e for e in laufend if e.fertig()]:
                    laufend.remove(e)
                    fertig.append(e)
                    print(f"{e.dauer:6.1f} s  {e.tests:3} {'Test ' if e.tests == 1 else 'Tests'}  {e.name}{'  ' + e.fehler.upper() if e.fehler else ''}", flush=True)
        finally:  # auch nach Strg+C bleibt nichts zurück
            for e in laufend:
                e.beende()
        schlecht = [e for e in fertig if e.fehler]
        for e in schlecht:
            print(f"\n{'=' * 20} {e.name}: {e.fehler} {'=' * 20}\n{e.ausgabe()}")
    gruende = Counter(g for e in fertig for g in e.gruende)
    print(f"\n{sum(e.tests for e in fertig)} Tests in {time.monotonic() - beginn:.0f} s, {sum(gruende.values())} übersprungen, "
          f"{len(schlecht)} von {len(fertig)} Modulen gescheitert")
    for grund, zahl in gruende.most_common():
        print(f"  übersprungen {zahl:3} × {grund}")
    for e in schlecht:
        print(f"  GESCHEITERT {e.name}: {e.fehler}")
    return 1 if schlecht or not fertig else 0


def main() -> int:
    kerne = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    p = argparse.ArgumentParser(description="Startet die Tests nebeneinander.")
    p.add_argument("namen", nargs="*", metavar="MODUL", help="etwa test_motor oder test_umwandler.Hdr; ohne Angabe alle")
    p.add_argument("-j", type=int, default=kerne, metavar="ZAHL", help="wie viele rechnende Prozesse zugleich (Vorgabe: Kerne, hier %(default)s)")
    p.add_argument("--grenze", type=float, default=GRENZE, metavar="SEKUNDEN", help="Zeitgrenze je Prozess (Vorgabe: %(default).0f)")
    p.add_argument("--einheit", help=argparse.SUPPRESS)
    p.add_argument("--ergebnis", type=Path, help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.einheit:
        return fuehre_aus(a.einheit, a.ergebnis, a.grenze)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # räumt wie Strg+C erst auf
    try:
        return starte(a.namen, max(1, a.j), a.grenze)
    except KeyboardInterrupt:
        print("abgebrochen")
        return 130


if __name__ == "__main__":
    sys.exit(main())

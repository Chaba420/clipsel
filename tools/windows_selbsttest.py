"""Prüft auf dem echten Windows-PC, was sich beim Bauen nicht prüfen ließ, und schreibt einen Bericht ohne Bildinhalte.

Start: „Selbsttest.cmd“ im Programmordner oder „Clipsel Selbsttest“ im Startmenü. Diese Datei führt nur durch den Test: Jeder Abschnitt
aus `windows_proben.py` läuft in einem eigenen Prozess mit harter Zeitgrenze, damit ein Hänger oder Absturz die anderen nicht aufhält.
Einstellungen, Puffer und Browserdaten liegen in einem eigenen Ordner, der am Ende verschwindet; ein laufendes Clipsel stört nicht, nur ob
seine Tasten frei wären, bleibt dann offen.

--mikrofon   prüft bei der Aufnahme den Ton vom Mikrofon statt vom Computer
--nur a,b    nur diese Abschnitte
--ohne-anzeige   zeigt den fertigen Bericht nicht im Explorer
"""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes as w
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, Optional

WURZEL = Path(__file__).resolve().parent.parent
PROBEN = Path(__file__).resolve().with_name("windows_proben.py")
VORSATZ = "clipseltest-"  # so heißen die eigenen Ordner; Reste eines abgebrochenen Tests räumt der nächste weg
GESAMT = 172.0  # Sekunden für alles, auch wenn mehreres hängt: mit dem Aufräumen unter drei Minuten
MINDESTENS = 4.0  # mit weniger Rest fängt kein Abschnitt mehr an
GUT, AUFFAELLIG, FEHLER, ENTFAELLT = "gut", "auffällig", "fehlgeschlagen", "entfällt"
REIHENFOLGE = (FEHLER, AUFFAELLIG, GUT, ENTFAELLT)
MEISTE_PROTOKOLLZEILEN = 15


class Abschnitt(NamedTuple):
    name: str
    titel: str
    grenze: float  # Sekunden


# Zuerst das Schnelle, dann die offenen Fragen: Wird die Zeit knapp, fehlt am Ende nur, was frühere Berichte schon beantwortet haben.
ABSCHNITTE = (
    Abschnitt("rechner", "Rechner und Bildschirme", 10),
    Abschnitt("system", "Taskleiste, Symbol, Tasten", 12),
    Abschnitt("fenster", "Kleine Fenster", 10),
    Abschnitt("lecks", "Lecks bei Fenstern", 15),
    Abschnitt("mikrofon", "Mikrofon", 12),
    Abschnitt("papierkorb", "Papierkorb", 12),
    Abschnitt("ruhe", "Erstes Bild bei ruhigem Bildschirm", 15),
    Abschnitt("bildwege", "Bildwege und Encoder", 40),
    Abschnitt("schirme", "Maß und Ausschnitt je Bildschirm", 30),
    Abschnitt("aufnahme", "Aufnahme", 55),
    Abschnitt("auswertung", "Auswertung der Aufnahme", 20),
    Abschnitt("vergleich", "Bildfolge ohne und mit Ton", 65),
    Abschnitt("seite", "Fenster und Seite", 35),
    Abschnitt("programm", "Das ganze Programm", 45),
    Abschnitt("qualitaet", "Qualitätsstufen", 25),
    Abschnitt("fortsetzen", "Aufnahme nach einem Absturz von FFmpeg", 40),
    Abschnitt("umwandeln", "Umwandeln und Bearbeiten", 45),
)


@dataclass
class Ergebnis:
    titel: str
    dauer: float = 0.0
    punkte: list[tuple[str, str, str]] = field(default_factory=list)  # (Stand, Name, Text)
    zeilen: list[str] = field(default_factory=list)


def _persoenliches() -> list[tuple[str, str]]:
    """(Text, Ersatz), Langes zuerst: Pfade, Benutzer- und Computername."""
    ordner = {str(WURZEL.parent): "<Programm>", str(WURZEL): "<Programm>", tempfile.gettempdir(): "<Temp>", str(Path.home()): "<Benutzer>"}
    for name in ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "OneDrive"):
        if os.environ.get(name):
            ordner.setdefault(os.environ[name], "<Benutzer>")
    paare = [(p, ersatz) for p, ersatz in ordner.items() if len(p) > 3]
    paare += [(p.replace("\\", art), ersatz) for p, ersatz in paare for art in ("/", "\\\\") if "\\" in p]
    return sorted(paare, key=lambda p: -len(p[0]))


def saeubere(text: str) -> str:
    """Ohne volle Pfade, Benutzer- und Computernamen; Meldungen von Windows und FFmpeg können beides enthalten."""
    for alt, ersatz in _persoenliches():
        text = re.sub(re.escape(alt), lambda _: ersatz, text, flags=re.I)
    text = re.sub(r"([\"'])(?:[A-Za-z]:|\\\\)[\\/].*?\1", "<Pfad>", text)  # in Anführungszeichen auch mit Leerzeichen
    text = re.sub(r"(?:\\\\\?\\)?\b[A-Za-z]:[\\/][^\s\"'<>|]*", "<Pfad>", text)
    text = re.sub(r"(?<![\w\\])\\\\[^\s\"'<>|\\]+\\[^\s\"'<>|]*", "<Pfad>", text)  # Netzlaufwerk ohne Buchstaben
    text = re.sub(r"\bS-1-5-21-[\d-]+", "<Kennung>", text)
    text = re.sub(r" @ [0-9a-fA-F]{8,}(?=\])", "", text)  # Speicheradressen in den Meldungen von FFmpeg
    for name in {os.environ.get(n, "") for n in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")} | {Path.home().name}:
        if name.strip():
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "<Name>", text, flags=re.I)
    return " ".join(text.split())


def zahl(wert: float, stellen: int = 1) -> str:
    return f"{wert:.{stellen}f}".replace(".", ",")


def bericht(kopf: list[str], ergebnisse: list[Ergebnis], fertig: bool = True) -> str:
    """Zuerst das Wichtigste: alles Fehlgeschlagene und Auffällige, dann der Rest, darunter die Einzelheiten."""
    punkte = [p for e in ergebnisse for p in e.punkte]
    zaehlung = ", ".join(f"{sum(p[0] == stand for p in punkte)} {stand}" for stand in (GUT, AUFFAELLIG, FEHLER, ENTFAELLT))
    zeilen = kopf + [f"Ergebnis: {zaehlung}"] + ([] if fertig else ["UNVOLLSTÄNDIG: Der Test lief nicht bis zum Ende."])
    zeilen += ["", "== Zusammenfassung"]
    zeilen += [f"{stand:15} {name}: {text}" for wahl in REIHENFOLGE for stand, name, text in punkte if stand == wahl]
    zeilen += ["", "== Einzelheiten"]
    for e in ergebnisse:
        zeilen += [f"-- {e.titel} ({zahl(e.dauer)} s)"] + [f"   {z}" for z in e.zeilen]
    return "\n".join(zeilen) + "\n"


class _Grenzen(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("zeit_prozess", ctypes.c_int64), ("zeit_auftrag", ctypes.c_int64), ("schalter", w.DWORD),
                ("kleinster", ctypes.c_size_t), ("groesster", ctypes.c_size_t), ("prozesse", w.DWORD), ("kerne", ctypes.c_size_t),
                ("vorrang", w.DWORD), ("plan", w.DWORD), ("zaehler", ctypes.c_uint64 * 6), ("speicher", ctypes.c_size_t * 4)]


class _Marke(ctypes.Structure):  # CONSOLE_CURSOR_INFO
    _fields_ = [("groesse", w.DWORD), ("sichtbar", w.BOOL)]


def _kernel(name: str, ergebnis: Any, *argumente: Any, dll: str = "kernel32") -> Any:
    f = getattr(ctypes.WinDLL(dll, use_last_error=True), name)  # type: ignore[attr-defined]
    f.restype, f.argtypes = ergebnis, list(argumente)
    return f


class Auftrag:
    """Ein Auftragsobjekt von Windows: Mit ihm endet alles, was ein Abschnitt gestartet hat, auch FFmpeg und der Browser."""

    def __init__(self) -> None:
        self._griff = _kernel("CreateJobObjectW", w.HANDLE, ctypes.c_void_p, w.LPCWSTR)(None, None)
        grenzen = _Grenzen(schalter=0x2000)  # KILL_ON_JOB_CLOSE: auch wenn jemand dieses Fenster schließt
        _kernel("SetInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)(
            self._griff, 9, ctypes.byref(grenzen), ctypes.sizeof(grenzen))

    def nimm(self, prozess: "subprocess.Popen[bytes]") -> None:
        _kernel("AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)(self._griff, int(prozess._handle))  # type: ignore[attr-defined]

    def beende(self) -> None:
        griff, self._griff = self._griff, None
        if griff:
            _kernel("TerminateJobObject", w.BOOL, w.HANDLE, w.UINT)(griff, 1)
            _kernel("CloseHandle", w.BOOL, w.HANDLE)(griff)


def zeige_marke(an: bool) -> None:
    """Die blinkende Schreibmarke wäre Bewegung auf dem Bildschirm, und ein Abschnitt braucht ihn ganz ruhig."""
    konsole = _kernel("GetStdHandle", w.HANDLE, w.DWORD)(0xFFFFFFF5)  # STD_OUTPUT_HANDLE
    _kernel("SetConsoleCursorInfo", w.BOOL, w.HANDLE, ctypes.POINTER(_Marke))(konsole, ctypes.byref(_Marke(25, an)))


class Lauf:
    def __init__(self, ordner: Path, ziel: Path, kopf: list[str], mikrofon: bool) -> None:
        self.ordner, self.ziel, self.kopf, self.mikrofon = ordner, ziel, kopf, mikrofon
        self.ergebnisse: list[Ergebnis] = []
        self.beginn = time.monotonic()
        self._auftrag: Optional[Auftrag] = None
        self._sperre = threading.Lock()
        self.geschlossen = False  # jemand hat das Fenster zugemacht

    def fuehre(self, a: Abschnitt, nummer: int, alle: int) -> None:
        e = Ergebnis(a.titel)
        self.ergebnisse.append(e)
        grenze = min(a.grenze, GESAMT - (time.monotonic() - self.beginn))
        print(f"\n[{nummer}/{alle}] {a.titel} …", flush=True)
        if grenze < MINDESTENS:
            self._punkt(e, FEHLER, a.titel, "nicht geprüft, die Zeit für den ganzen Test war aufgebraucht")
            return
        beginn = time.monotonic()
        try:
            self._starte(a, e, grenze)
        except OSError as fehler:
            self._punkt(e, FEHLER, a.titel, f"ließ sich nicht starten: {fehler}")
        finally:
            e.dauer = time.monotonic() - beginn
        self.schreibe(fertig=False)

    def _starte(self, a: Abschnitt, e: Ergebnis, grenze: float) -> None:
        eigen = self.ordner / "temp"
        eigen.mkdir(exist_ok=True)
        umgebung = {**os.environ, "CLIPSEL_ORDNER": str(self.ordner / "daten"), "CLIPSEL_SPRACHE": "de", "TEMP": str(eigen), "TMP": str(eigen)}
        befehl = [sys.executable, str(PROBEN), a.name, str(self.ordner), f"{grenze:.1f}"] + (["--mikrofon"] if self.mikrofon else [])
        self._auftrag = Auftrag()
        with open(self.ordner / f"{a.name}.log", "wb") as fehlerausgabe:
            prozess = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=fehlerausgabe, env=umgebung,
                                       creationflags=subprocess.CREATE_NO_WINDOW)  # type: ignore[attr-defined]
        self._auftrag.nimm(prozess)
        nachrichten: "queue.Queue[Optional[bytes]]" = queue.Queue()

        def lies() -> None:
            assert prozess.stdout is not None
            with prozess.stdout:
                for zeile in prozess.stdout:
                    nachrichten.put(zeile)
            nachrichten.put(None)
        leser = threading.Thread(target=lies, daemon=True)
        leser.start()
        try:
            self._verfolge(a, e, grenze, prozess, nachrichten)
        finally:
            self._auftrag.beende()
            self._auftrag = None
            with contextlib.suppress(subprocess.TimeoutExpired):  # steckt er im Treiber fest, beendet ihn auch Windows erst später
                prozess.wait(3)
            leser.join(1)

    def _verfolge(self, a: Abschnitt, e: Ergebnis, grenze: float, prozess: "subprocess.Popen[bytes]",
                  nachrichten: "queue.Queue[Optional[bytes]]") -> None:
        beginn, zuletzt, fertig, haengt, protokoll = time.monotonic(), "", False, False, 0
        ende = beginn + grenze
        while True:
            try:
                roh = nachrichten.get(timeout=max(0.0, ende - time.monotonic()))
            except queue.Empty:
                haengt = True
                break
            if roh is None:
                break
            try:
                n = json.loads(roh)
                art, text = n["art"], str(n.get("text", ""))
            except (ValueError, KeyError, TypeError):
                continue
            if art == "punkt":
                self._punkt(e, n["stand"], n["name"], text)
            elif art == "zeile":
                e.zeilen.append(saeubere(text))
            elif art == "schritt":
                zuletzt = text
                print(f"      {text} …", flush=True)
            elif art == "protokoll" and protokoll < MEISTE_PROTOKOLLZEILEN:
                protokoll += 1
                e.zeilen.append("Protokoll: " + saeubere(text)[:400])
            elif art == "ende":
                fertig = True
                ende = min(ende, time.monotonic() + 5)  # was dann noch läuft, hängt beim Aufräumen
        if fertig:
            return
        bei = f", zuletzt: {zuletzt}" if zuletzt else ""
        if haengt:
            self._punkt(e, FEHLER, a.titel, f"hing und wurde nach {time.monotonic() - beginn:.0f} s abgebrochen{bei}")
            return
        with contextlib.suppress(subprocess.TimeoutExpired):
            prozess.wait(2)
        self._punkt(e, FEHLER, a.titel, f"abgestürzt mit Code 0x{(prozess.returncode or 0) & 0xFFFFFFFF:X}{bei}")
        try:
            e.zeilen += [saeubere(z) for z in (self.ordner / f"{a.name}.log").read_text("utf-8", "replace").strip().splitlines()[-6:]]
        except OSError:
            pass

    def _punkt(self, e: Ergebnis, stand: str, name: str, text: str) -> None:
        text = saeubere(text)
        e.punkte.append((stand, name, text))
        e.zeilen.append(f"{stand}: {name}: {text}")
        print(f"  {stand:15} {name}: {text}", flush=True)

    def schreibe(self, fertig: bool) -> None:
        """Nach jedem Abschnitt, damit auch nach einem Absturz des ganzen Rechners etwas da ist."""
        text = bericht(self.kopf + [f"Dauer: {time.monotonic() - self.beginn:.0f} s"], self.ergebnisse, fertig)
        try:
            self.ziel.write_text(text, "utf-8-sig")
        except OSError:  # etwa auf einem schreibgeschützten Stick
            neu = Path(tempfile.gettempdir()) / self.ziel.name
            if neu != self.ziel:
                self.ziel = neu
                self.schreibe(fertig)

    def melde_aufgeraeumt(self, ablage_gleich: bool) -> None:
        beginn, e = time.monotonic(), Ergebnis("Aufräumen")
        self.ergebnisse.append(e)
        weg = self.raeume_auf()
        self._punkt(e, GUT if weg else AUFFAELLIG, "Aufräumen", "alle Testdateien und eigenen Prozesse sind weg" if weg
                    else "Einige Testdateien ließen sich noch nicht löschen. Der nächste Selbsttest holt es nach.")
        # nicht unbedingt der Test: Der Nutzer oder ein anderes Programm kann währenddessen etwas kopiert haben
        e.zeilen.append(f"Zwischenablage: {'unverändert' if ablage_gleich else 'hat sich während des Tests geändert, der Test selbst kopiert nichts'}")
        e.dauer = time.monotonic() - beginn

    def raeume_auf(self) -> bool:
        """True, wenn nichts zurückbleibt. Auch aus dem Thread, der das Schließen des Fensters meldet."""
        with self._sperre:
            if self._auftrag:
                self._auftrag.beende()
            return loesche(self.ordner)


def loesche(ordner: Path) -> bool:
    for _ in range(25):  # der eben beendete Browser gibt seine Dateien erst etwas später frei
        shutil.rmtree(ordner, ignore_errors=True)
        if not ordner.exists():
            return True
        time.sleep(0.2)
    return False


def version() -> str:
    try:
        treffer = re.search(r'^VERSION = "([^"]+)"', (WURZEL / "clipping" / "__init__.py").read_text("utf-8"), re.M)
    except OSError:
        treffer = None
    return treffer[1] if treffer else "?"


def main(argumente: list[str]) -> int:
    sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]  # umgeleitet kennt die Ausgabe nicht jedes Zeichen
    nur = argumente[argumente.index("--nur") + 1].split(",") if "--nur" in argumente else []
    abschnitte = [Abschnitt(n, n, 6) for n in nur if n.startswith("_")] + [a for a in ABSCHNITTE if not nur or a.name in nur]
    sperre = _kernel("CreateMutexW", w.HANDLE, ctypes.c_void_p, w.BOOL, w.LPCWSTR)(None, False, "Local\\lokal.clipsel.Selbsttest")
    if ctypes.get_last_error() == 183:  # type: ignore[attr-defined]
        print("Der Selbsttest läuft schon in einem anderen Fenster.")
        return 1
    print("Clipsel-Selbsttest: dauert zwei bis drei Minuten.\n"
          "Es erscheinen kurz einige Fenster, manche mit flackerndem Muster, und neben der Uhr ein zweites Clipsel. Es piept dreimal.\n"
          "Bitte solange Maus und Tastatur in Ruhe lassen. Am genauesten wird es, wenn dein Clipsel vorher beendet ist.\n"
          "Der Bildschirm wird für einige Sekunden aufgenommen und das Mikrofon kurz geöffnet. Beides bleibt hier und wird gleich gelöscht.\n"
          "Deine Einstellungen und Clips bleiben, wie sie sind.", flush=True)
    for alt in Path(tempfile.gettempdir()).glob(VORSATZ + "*"):
        shutil.rmtree(alt, ignore_errors=True)
    ziel = Path(os.environ.get("CLIPSEL_BERICHT") or WURZEL.parent / "Selbsttest-Bericht.txt")
    kopf = ["Clipsel-Selbsttest", f"Clipsel {version()}, {time.strftime('%Y-%m-%d %H:%M')}"]
    lauf = Lauf(Path(tempfile.mkdtemp(prefix=VORSATZ)), ziel, kopf, "--mikrofon" in argumente)

    @ctypes.WINFUNCTYPE(w.BOOL, w.DWORD)  # type: ignore[attr-defined]
    def geschlossen(was: int) -> int:
        if was < 2:  # Strg+C kommt als KeyboardInterrupt an
            return 0
        lauf.geschlossen = True
        lauf.raeume_auf()  # Windows lässt dafür etwa fünf Sekunden
        return 0
    _kernel("SetConsoleCtrlHandler", w.BOOL, ctypes.c_void_p, w.BOOL)(ctypes.cast(geschlossen, ctypes.c_void_p), True)
    fertig = False
    ablage = _kernel("GetClipboardSequenceNumber", w.DWORD, dll="user32")  # zählt jede Änderung, der Inhalt bleibt ungelesen
    vorher = ablage()
    zeige_marke(False)
    try:
        for nummer, a in enumerate(abschnitte, 1):
            lauf.fuehre(a, nummer, len(abschnitte))
            if lauf.geschlossen:
                raise KeyboardInterrupt
        fertig = True
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
    finally:
        zeige_marke(True)
        lauf.melde_aufgeraeumt(ablage() == vorher)
        lauf.schreibe(fertig)
    print(f"\n{'Fertig' if fertig else 'Unvollständig'}. Bitte diese Datei zurückschicken:\n{lauf.ziel}")
    if "--ohne-anzeige" not in argumente and lauf.ziel.is_file():
        # mit vollem Pfad: Sonst suchte Windows ihn zuerst im aktuellen Ordner, etwa in „Downloads“
        explorer = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe"
        subprocess.Popen(f'"{explorer}" /select,"{lauf.ziel}"', cwd=explorer.parent)  # im Programmordner gestartet, hielte er ihn fest
        print("Sie ist im Explorer markiert.")
    _kernel("CloseHandle", w.BOOL, w.HANDLE)(sperre)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

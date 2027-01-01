#!/usr/bin/env python3
"""Baut die Windows-Fassung mit Python, FFmpeg und dem Programm: als ZIP-Datei und, wenn makensis da ist, als Installationsprogramm.

Aufruf: python3.13 tools/windows_paket.py BAUSTEINE ZIEL
BAUSTEINE enthält die Dateien aus tools/fremde_teile.py (Adressen und Prüfsummen stehen dort); fehlt eine oder weicht sie ab, bricht der
Bau ab. ZIEL darf den Ordner schon enthalten, er wird ersetzt. Gleicher Quelltext ergibt mit gleichen Werkzeugen gleiche Dateien.
"""
from __future__ import annotations

import hashlib
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "tools"))
import fremde_teile  # noqa: E402
from clipping import KENNUNG, NAME, VERSION  # noqa: E402
from fremde_teile import BAUSTEINE  # noqa: E402

PYTHON_DATEIEN = ("python.exe", "pythonw.exe", "python3.dll", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll",
                  "DLLs/_ctypes.pyd", "DLLs/libffi-8.dll", "DLLs/_queue.pyd", "DLLs/_socket.pyd", "DLLs/select.pyd", "DLLs/winsound.pyd",
                  "DLLs/unicodedata.pyd")
OHNE = {"test", "idlelib", "tkinter", "ensurepip", "turtledemo", "pydoc_data", "site-packages", "sqlite3", "venv", "asyncio",
        "multiprocessing", "unittest", "xmlrpc", "wsgiref", "curses", "dbm", "lib2to3", "__pycache__"}

START = """@echo off
if not exist "%~dp0python\\pythonw.exe" (
  echo Bitte zuerst den ganzen Ordner entpacken und dann hier noch einmal starten.
  pause
  exit /b 1
)
start "" "%~dp0python\\pythonw.exe" -m clipping
"""
SELBSTTEST = """@echo off
title Clipsel-Selbsttest
if not exist "%~dp0python\\python.exe" (
  echo Bitte zuerst den ganzen Ordner entpacken und dann hier noch einmal starten.
  pause
  exit /b 1
)
"%~dp0python\\python.exe" "%~dp0programm\\tools\\windows_selbsttest.py"
pause
"""
LIES_MICH = f"""{NAME} {VERSION} für Windows 10 und 11

Starten:   "Clipsel starten.cmd" doppelt anklicken. Es muss nichts installiert werden.
           Warnt Windows vor einem unbekannten Herausgeber: Das Programm ist nicht signiert. "Weitere Informationen", "Trotzdem ausführen".
Clip:      Alt + F9 speichert die letzten 30 Sekunden. Alt + Umschalt + F9 startet und stoppt eine lange Aufnahme.
Clips:     liegen im Ordner Videos\\Clips. Alles andere stellst du im Programm unter "Einstellungen" ein.
Beenden:   Das Fenster schließen lässt das Programm weiterlaufen. Ganz beenden: Rechtsklick auf das Symbol neben der Uhr, "Clipsel beenden".
Selbsttest: "Selbsttest.cmd" prüft in zwei bis drei Minuten Aufnahme, Ton, Umwandeln und Fenster und schreibt "Selbsttest-Bericht.txt"
           ohne Bildinhalte. Einstellungen und Clips bleiben unverändert.
Entfernen: Mit Clipsel-Setup installiert: in den Windows-Einstellungen unter "Apps". Sonst in den Einstellungen von Clipsel "Mit
           Windows starten" ausschalten, das Programm beenden und diesen Ordner löschen.
           Einstellungen und Puffer liegen in %APPDATA%\\clipsel und %LOCALAPPDATA%\\clipsel.
Lizenzen:  Clipsel steht unter der GPL 3. Lizenzen und Quellen aller Teile liegen im Ordner "lizenzen".

Alles bleibt auf diesem Computer. Das Programm lädt nichts hoch und greift nicht in Spiele ein.

English:   Double-click "Clipsel starten.cmd" to start. Alt + F9 saves the last 30 seconds, Alt + Shift + F9 starts and stops a long
           recording. Clips go to Videos\\Clips. The app follows the language of Windows, you can change it in the settings.
"""


def pruefe(ordner: Path) -> None:
    for name, baustein in BAUSTEINE.items():
        datei = ordner / name
        if not datei.is_file():
            sys.exit(f"Baustein fehlt: {datei}")
        if hashlib.sha256(datei.read_bytes()).hexdigest() != baustein.sha256:
            sys.exit(f"Baustein hat eine falsche Prüfsumme: {datei}")


def zeitpunkt(inhalt: bytes) -> datetime:
    """Der Tag dieser Version im CHANGELOG und eine Uhrzeit aus dem Inhalt. Mit der Zeit des Baus wäre jedes Paket ein anderes. Mit einer
    festen Zeit hielte Python nach dem Entpacken über eine ältere Fassung deren __pycache__ für aktuell: Es vergleicht nur Zeit und Größe."""
    tag = re.search(rf"^## {re.escape(VERSION)} \((\d{{4}}-\d\d-\d\d)\)", (WURZEL / "CHANGELOG.md").read_text("utf-8"), re.MULTILINE)
    if not tag:
        sys.exit(f"CHANGELOG.md nennt kein Datum für {VERSION}.")
    uhrzeit = int.from_bytes(hashlib.sha256(inhalt).digest()[:8]) % 43200 * 2  # ZIP kennt nur gerade Sekunden
    return datetime.fromisoformat(tag[1]).replace(tzinfo=timezone.utc) + timedelta(seconds=uhrzeit)


def lege_ab(archiv: zipfile.ZipFile, name: str, inhalt: bytes, stufe: int = 6) -> None:
    eintrag = zipfile.ZipInfo(name, zeitpunkt(inhalt).timetuple()[:6])
    eintrag.create_system = 0  # sonst hinge der Eintrag davon ab, ob unter Linux oder Windows gebaut wird
    eintrag.external_attr = 0
    archiv.writestr(eintrag, inhalt, zipfile.ZIP_DEFLATED, stufe)


def packe_archiv(ordner: Path, archiv: Path) -> None:
    dateien = {p.relative_to(ordner.parent).as_posix(): p for p in ordner.rglob("*") if p.is_file()}
    with zipfile.ZipFile(archiv, "w") as z:
        for name in sorted(dateien):
            lege_ab(z, name, dateien[name].read_bytes(), 9)


def packe_python(quelle: Path, ziel: Path) -> None:
    ziel.mkdir(parents=True)
    with zipfile.ZipFile(quelle) as paket:
        for name in PYTHON_DATEIEN:
            (ziel / Path(name).name).write_bytes(paket.read(f"tools/{name}"))
        with zipfile.ZipFile(ziel / "python313.zip", "w") as bibliothek, tempfile.TemporaryDirectory() as t:
            for name in sorted(paket.namelist()):
                teile = name.split("/")
                if teile[:2] != ["tools", "Lib"] or not name.endswith(".py") or OHNE & set(teile):
                    continue
                innen = "/".join(teile[2:])
                roh, fertig = Path(t) / "quelle.py", Path(t) / "fertig.pyc"
                roh.write_bytes(paket.read(name))
                py_compile.compile(str(roh), str(fertig), dfile=innen, doraise=True, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
                lege_ab(bibliothek, innen + "c", fertig.read_bytes())
    # Mit dieser Datei beachtet Python nur den eigenen Ordner, keine andere Installation und keine Umgebungsvariablen.
    (ziel / "python313._pth").write_text("python313.zip\n.\n..\\programm\n", "utf-8")


def baue(bausteine: Path, ziel: Path) -> Path:
    if sys.version_info[:2] != (3, 13):
        sys.exit("Bitte mit Python 3.13 bauen: Die Standardbibliothek wird für genau diese Fassung vorübersetzt.")
    pruefe(bausteine)
    ordner = ziel / NAME
    if ordner.exists():
        if not (ordner / "LIES-MICH.txt").is_file():
            sys.exit(f"{ordner} sieht nicht wie ein früherer Bau aus und wird nicht ersetzt.")
        shutil.rmtree(ordner)
    ordner.mkdir(parents=True)
    packe_python(bausteine / "python.nupkg", ordner / "python")
    programm, lizenzen = ordner / "programm", ordner / "lizenzen"
    linux = {"anzeige.py", "bereich.py", "bildschirm.py", "clipfenster.py", "hauptfenster.py", "papierkorb.py", "programm.py", "strom.py",
             "tasten.py", "zwischenablage.py"}

    def weglassen(wo: str, namen: list[str]) -> set[str]:
        return {n for n in namen if n == "__pycache__" or n.endswith(".dll") or (Path(wo).name == "clipping" and n in linux)}
    shutil.copytree(WURZEL / "clipping", programm / "clipping", ignore=weglassen)
    (programm / "tools").mkdir()
    for datei in ("windows_selbsttest.py", "windows_proben.py", "windows_bildfolge.py",
                  "windows_paket.py", "fremde_teile.py", "clipsel.nsi"):  # die letzten drei gehören zum Quelltext des Pakets
        shutil.copyfile(WURZEL / "tools" / datei, programm / "tools" / datei)
    (programm / "ffmpeg").mkdir()
    lizenzen.mkdir()
    with zipfile.ZipFile(bausteine / "ffmpeg.zip") as paket:
        wurzel = paket.namelist()[0].split("/")[0]
        exe, readme = paket.read(f"{wurzel}/bin/ffmpeg.exe"), paket.read(f"{wurzel}/README.txt")
    bau = fremde_teile.lies_bau(readme.decode("utf-8"), exe)
    (programm / "ffmpeg" / "ffmpeg.exe").write_bytes(exe)
    (lizenzen / "FFmpeg-README.txt").write_bytes(readme)
    with zipfile.ZipFile(bausteine / "wv.nupkg") as paket:
        (programm / "clipping" / "windows" / "WebView2Loader.dll").write_bytes(paket.read("runtimes/win-x64/native/WebView2Loader.dll"))
        (lizenzen / "WebView2Loader.txt").write_bytes(paket.read("LICENSE.txt"))
        (lizenzen / "WebView2-NOTICE.txt").write_bytes(paket.read("NOTICE.txt"))
    with zipfile.ZipFile(bausteine / "python.nupkg") as paket:
        (lizenzen / "Python.txt").write_bytes(paket.read("tools/LICENSE.txt"))
    shutil.copyfile(WURZEL / "LICENSE", lizenzen / "GPL-3.0.txt")
    fremde_teile.lege_texte_ab(lizenzen)
    for datei, text in (("lizenzen/LIZENZEN.txt", fremde_teile.uebersicht(VERSION)), ("lizenzen/FFmpeg-Quellen.txt", fremde_teile.ffmpeg_text(bau)),
                        ("LIES-MICH.txt", LIES_MICH)):
        (ordner / datei).write_text(text, "utf-8-sig", newline="\r\n")
    for datei, text in ((f"{NAME} starten.cmd", START), ("Selbsttest.cmd", SELBSTTEST)):
        (ordner / datei).write_text(text, "ascii", newline="\r\n")
    archiv = ziel / f"{NAME}-Windows.zip"
    packe_archiv(ordner, archiv)
    return archiv


def baue_setup(ziel: Path) -> Path | None:
    if not shutil.which("makensis"):
        return None
    setup, ordner = ziel / f"{NAME}-Setup.exe", (ziel / NAME).resolve()
    version = subprocess.run(["makensis", "-VERSION"], check=True, capture_output=True, text=True).stdout.strip()
    with tempfile.TemporaryDirectory() as t:
        nsis = Path(t) / "NSIS.txt"  # nur im Installationsprogramm: Die ZIP-Datei enthält nichts von NSIS
        nsis.write_text(fremde_teile.nsis_text(version), "utf-8-sig", newline="\r\n")
        for datei in (*(p for p in ordner.rglob("*") if p.is_file()), nsis):
            os.utime(datei, (zeitpunkt(datei.read_bytes()).timestamp(),) * 2)  # NSIS übernimmt die Zeiten der Dateien
        subprocess.run(["makensis", "-V2", f"-DVERSION={VERSION}", f"-DKENNUNG={KENNUNG}", f"-DORDNER={ordner}", f"-DZIEL={setup.resolve()}",
                        f"-DNSISTEXT={nsis}", f"-DSYMBOL={WURZEL / 'clipping' / 'ui' / 'clipsel.ico'}", str(WURZEL / "tools" / "clipsel.nsi")], check=True)
    return setup


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for fertig in (baue(Path(sys.argv[1]), Path(sys.argv[2])), baue_setup(Path(sys.argv[2]))):
        if fertig is None:
            print("Kein Installationsprogramm gebaut: makensis (NSIS) fehlt.")
        else:
            print(f"{fertig}: {fertig.stat().st_size / 1e6:.0f} MB, SHA256 {hashlib.sha256(fertig.read_bytes()).hexdigest()}")

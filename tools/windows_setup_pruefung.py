#!/usr/bin/env python3
"""Spielt Clipsel-Setup.exe echt durch: installieren, starten, aktualisieren, deinstallieren. NUR auf einem Wegwerfrechner von GitHub.

Aufruf im Workflow: python tools/windows_setup_pruefung.py ABLAGE [ÄLTERER_QUELLTEXT]
Es installiert, schreibt in die Registrierung und entfernt Clipsel samt allem, was das Setup angelegt hat. Darum läuft es nur auf einem von
GitHub gestellten Rechner und auch dort nur, wenn noch keine Spur von Clipsel da ist (`hindernisse`). Jede Funktion, die etwas ändert, fragt
das mit `_nur_frei` noch einmal ab. Zum Ausprobieren auf einem echten PC gibt es nichts: `tests/test_windows_setup.py` prüft, dass es sich weigert.

Gebaut werden zwei Setups: dieses und das aus ÄLTERER_QUELLTEXT. Fehlt der, entsteht das ältere aus dem jetzigen Quelltext mit kleinerer
Versionsnummer und einer Datei mehr; der Bericht nennt es dann „nachgestellt“.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import re
import runpy
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

WURZEL = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(WURZEL), str(WURZEL / "tools")]

INSTALLIERT = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Clipsel"
START = r"Software\Microsoft\Windows\CurrentVersion\Run"
FREIGABE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
ABGESCHALTET = b"\x03" + bytes(11)  # so merkt sich der Task-Manager einen abgeschalteten Autostart
SCHLEIFE, HAUPTFENSTER, DIALOG, EXPLORER = "ClipselSchleife", "ClipselHauptfenster", "#32770", "CabinetWClass"
SPERRE = "Local\\lokal.clipsel.Programm"
DEINSTALLIERER = re.compile(r".*(\\deinstallieren|\\~nsu[0-9a-f]*\.tmp\\[^\\]+)\.exe")  # NSIS startet ihn aus einer Kopie unter %TEMP%
WM_CLOSE, WM_GETTEXT, WM_COMMAND = 0x10, 0x0D, 0x111
WEITER, ABBRECHEN, FUSSZEILE = 1, 2, 1028  # Nummern in jedem Fenster von NSIS; eine Meldung hat Knöpfe, aber keine Fußzeile
RICHTLINIE = r"Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
LADER = urllib.request.build_opener()


# ---- Die Sperre ----

def spuren() -> list[str]:
    """Woran zu sehen ist, dass es hier schon ein Clipsel gibt. Liest nur."""
    import winreg

    gefunden = []
    for wurzel, name in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
        try:
            winreg.CloseKey(winreg.OpenKey(wurzel, INSTALLIERT))
            gefunden.append(f"installiert ({name})")
        except FileNotFoundError:
            pass
    if lies(START, "Clipsel") is not None:
        gefunden.append("startet mit Windows")
    lokal, fest = Path(os.environ["LOCALAPPDATA"]), Path(os.environ["APPDATA"])
    for ort in (lokal / "Programs" / "Clipsel", lokal / "clipsel", fest / "clipsel", fest / "clippingtool",
                fest / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Clipsel.lnk", Path.home() / "Desktop" / "Clipsel.lnk"):
        if os.path.lexists(ort):
            gefunden.append(f"vorhanden: {ort.name} in {ort.parent.name}")
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.FindWindowW.restype = kernel32.OpenMutexW.restype = w.HANDLE
    sperre = kernel32.OpenMutexW(0x100000, False, SPERRE)  # SYNCHRONIZE
    if sperre:
        kernel32.CloseHandle(w.HANDLE(sperre))
    if sperre or user32.FindWindowW(SCHLEIFE, None):
        gefunden.append("läuft gerade")
    return gefunden


def hindernisse(umgebung: Mapping[str, str] = os.environ) -> list[str]:
    """Warum hier nichts installiert werden darf. Leer nur auf einem frischen Windows-Rechner von GitHub."""
    gruende = []
    if umgebung.get("GITHUB_ACTIONS") != "true":
        gruende.append("Das ist kein Lauf von GitHub Actions.")
    if umgebung.get("RUNNER_ENVIRONMENT") != "github-hosted":  # ein eigener Runner kann der PC von jemandem sein
        gruende.append("Diesen Rechner hat nicht GitHub gestellt.")
    if sys.platform != "win32":
        return [*gruende, "Das ist kein Windows."]
    return gruende + [f"Hier gibt es schon ein Clipsel: {spur}." for spur in spuren()]


_frei = False


def gib_frei() -> None:
    """Genau einmal, ganz am Anfang: Danach ist Clipsel ja installiert."""
    global _frei
    gruende = hindernisse()
    if gruende:
        sys.exit("Abgebrochen, nichts wurde geändert. Diese Prüfung installiert und entfernt Clipsel wirklich.\n- " + "\n- ".join(gruende))
    _frei = True


def _nur_frei() -> None:
    if not _frei:
        raise RuntimeError("Nicht freigegeben: Hier darf nichts installiert oder entfernt werden.")


# ---- Bericht ----

fehler: list[str] = []


class Abbruch(Exception):
    """Der Rest dieses Abschnitts hat keinen Sinn mehr."""


def pruefe(gut: Any, was: str, sonst: object = "") -> bool:
    if gut:
        print(f"  ok      {was}", flush=True)
    else:
        fehler.append(was)
        print(f"::error::{was}{': ' if sonst else ''}{str(sonst)[:1500]}".replace("\n", "%0A"), flush=True)
    return bool(gut)


def verlange(gut: Any, was: str, sonst: object = "") -> None:
    if not pruefe(gut, was, sonst):
        raise Abbruch(was)


def warte(bedingung: Callable[[], Any], sekunden: float) -> Any:
    ende = time.monotonic() + sekunden
    while True:
        wert = bedingung()
        if wert or time.monotonic() > ende:
            return wert
        time.sleep(0.2)


# ---- Registrierung und Verknüpfungen ----

def lies(schluessel: str, name: str) -> Any:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, schluessel) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


def setze(schluessel: str, wert: Any) -> None:
    """Der Wert „Clipsel“ unter Run oder StartupApproved; None löscht ihn."""
    _nur_frei()
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, schluessel, 0, winreg.KEY_SET_VALUE) as k:
        if wert is not None:
            winreg.SetValueEx(k, "Clipsel", 0, winreg.REG_SZ if isinstance(wert, str) else winreg.REG_BINARY, wert)
            return
        try:
            winreg.DeleteValue(k, "Clipsel")
        except FileNotFoundError:
            pass


def startzeile(ort: Path) -> str:
    return f'"{ort}\\python\\pythonw.exe" -m clipping --leise'


def verknuepfung(datei: Path) -> dict[str, str]:
    from clipping.windows.win32 import com_objekt, com_start, pruefe as hr
    from windows_proben import _kennung_der_verknuepfung

    com_start()
    link = com_objekt("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046")  # IShellLinkW
    ablage = link.frage("0000010b-0000-0000-C000-000000000046")  # IPersistFile
    text, nummer = ctypes.create_unicode_buffer(1024), ctypes.c_int()
    try:
        hr(ablage.rufe(5, [w.LPCWSTR, w.DWORD], str(datei), 0), "Verknüpfung laden")
        werte = {}
        for name, stelle, typen, mehr in (("ziel", 3, [ctypes.c_void_p, w.DWORD], (None, 4)), ("ordner", 8, [], ()), ("argumente", 10, [], ()),
                                          ("symbol", 16, [ctypes.c_void_p], (ctypes.byref(nummer),))):
            text.value = ""
            hr(link.rufe(stelle, [w.LPWSTR, ctypes.c_int, *typen], text, 1024, *mehr), name)
            werte[name] = text.value
    finally:
        ablage.frei()
        link.frei()
    return {**werte, "kennung": _kennung_der_verknuepfung(datei)}


# ---- Fenster und Prozesse ----

if sys.platform == "win32":
    _user32, _kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")

    def _f(quelle: Any, name: str, ergebnis: Any, *typen: Any) -> Any:
        f = getattr(quelle, name)
        f.restype, f.argtypes = ergebnis, list(typen)
        return f

    _JEDES = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    _EnumWindows = _f(_user32, "EnumWindows", w.BOOL, _JEDES, w.LPARAM)
    _EnumChildWindows = _f(_user32, "EnumChildWindows", w.BOOL, w.HWND, _JEDES, w.LPARAM)
    _GetClassNameW = _f(_user32, "GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
    _GetWindowThreadProcessId = _f(_user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
    _IsWindowVisible = _f(_user32, "IsWindowVisible", w.BOOL, w.HWND)
    _IsWindowEnabled = _f(_user32, "IsWindowEnabled", w.BOOL, w.HWND)
    _GetDlgItem = _f(_user32, "GetDlgItem", w.HWND, w.HWND, ctypes.c_int)
    _PostMessageW = _f(_user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _SendMessageTimeoutW = _f(_user32, "SendMessageTimeoutW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, ctypes.c_void_p, w.UINT, w.UINT, ctypes.c_void_p)
    _OpenProcess = _f(_kernel32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    _TerminateProcess = _f(_kernel32, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
    _CloseHandle = _f(_kernel32, "CloseHandle", w.BOOL, w.HANDLE)
    _QueryFullProcessImageNameW = _f(_kernel32, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))


def klasse(hwnd: int) -> str:
    text = ctypes.create_unicode_buffer(256)
    _GetClassNameW(hwnd, text, 256)
    return text.value


def prozess_von(hwnd: int) -> int:
    nummer = w.DWORD()
    _GetWindowThreadProcessId(hwnd, ctypes.byref(nummer))
    return nummer.value


def programm_von(prozess: int) -> str:
    """Der volle Pfad, leer bei fremden und beendeten Prozessen."""
    griff = _OpenProcess(0x1000, False, prozess)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not griff:
        return ""
    text, laenge = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
    try:
        return text.value if _QueryFullProcessImageNameW(griff, 0, text, ctypes.byref(laenge)) else ""
    finally:
        _CloseHandle(griff)


def fenster(art: str = "", auch_versteckt: bool = False) -> list[int]:
    gefunden: list[int] = []

    def eines(hwnd: int, _: int) -> bool:
        if (auch_versteckt or _IsWindowVisible(hwnd)) and art in ("", klasse(hwnd)):
            gefunden.append(hwnd)
        return True
    _EnumWindows(_JEDES(eines), 0)
    return gefunden


def texte(hwnd: int) -> list[str]:
    """Was im Fenster steht, samt Knöpfen. Ein hängendes Fenster hält das nicht auf."""
    alle = [hwnd]
    _EnumChildWindows(hwnd, _JEDES(lambda h, _: bool(alle.append(h)) or True), 0)
    ergebnis = []
    for h in alle:
        text = ctypes.create_unicode_buffer(1024)
        if _SendMessageTimeoutW(h, WM_GETTEXT, 1024, text, 2, 1000, None) and text.value.strip():
            ergebnis.append(text.value.strip())
    return ergebnis


def antwortet(hwnd: int) -> bool:
    return bool(_SendMessageTimeoutW(hwnd, 0, 0, None, 2, 5000, None))  # WM_NULL, SMTO_ABORTIFHUNG


def laufende(ort: Path) -> dict[int, str]:
    """Nummer -> Datei aller Prozesse, deren Programm unter `ort` liegt."""
    from windows_proben import prozesse

    wo = str(ort).lower() + "\\"
    return {nummer: pfad for nummer, _, _ in prozesse() if (pfad := programm_von(nummer)).lower().startswith(wo)}


def klicke_durch(seins: Callable[[str], bool], knopf: int = WEITER, frist: float = 120) -> None:
    """Klickt in den Fenstern eines Setups, bis sie zu sind. `seins` bekommt den Pfad des Programms in Kleinbuchstaben."""
    _nur_frei()

    def offen() -> list[int]:
        return [h for h in fenster(DIALOG) if seins(programm_von(prozess_von(h)).lower())]
    verlange(warte(offen, 30), "das Fenster des Installationsprogramms erscheint")
    ende, zu_seit = time.monotonic() + frist, 0.0
    while time.monotonic() < ende:
        da = offen()
        if not da:
            zu_seit = zu_seit or time.monotonic()
            if time.monotonic() - zu_seit > 1:
                return
        for h in da:
            zu_seit = 0.0
            if not _GetDlgItem(h, FUSSZEILE):
                if any(_GetDlgItem(h, nummer) for nummer in range(1, 8)):  # IDOK bis IDNO; beim Entpacken am Anfang steht dort noch keiner
                    inhalt = " | ".join(texte(h))
                    _PostMessageW(h, WM_COMMAND, ABBRECHEN, 0)
                    verlange(False, "das Installationsprogramm meldet nichts Unerwartetes", inhalt)
                continue
            ziel = _GetDlgItem(h, knopf)
            if ziel and _IsWindowEnabled(ziel):
                _PostMessageW(h, WM_COMMAND, knopf, ziel)
        time.sleep(0.5)
    verlange(False, "das Installationsprogramm wird fertig", [texte(h) for h in offen()])


# ---- Die Seite in WebView2 ----

class Seite:
    """Spricht über das Protokoll der Entwicklerwerkzeuge mit der Seite im Hauptfenster, so wie ein Klick des Nutzers ankäme."""

    def __init__(self, tor: int) -> None:
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{tor}/json", timeout=10) as antwort:
                liste = json.load(antwort)
        except OSError as e:
            raise OSError(f"An Tor {tor} meldet sich niemand ({e})") from e
        adresse = next((z["webSocketDebuggerUrl"] for z in liste if z.get("type") == "page" and "webSocketDebuggerUrl" in z), None)
        if adresse is None:
            raise OSError(f"An Tor {tor} gibt es keine Seite. /json nennt: {json.dumps(liste)[:800]}")
        self._s = socket.create_connection(("127.0.0.1", tor), 20)
        self._s.sendall(f"GET /{adresse.split('/', 3)[3]} HTTP/1.1\r\nHost: 127.0.0.1:{tor}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self._strom, self._nummer = self._s.makefile("rb"), 0
        erste = self._strom.readline()
        while self._strom.readline().strip():
            pass
        if b" 101 " not in erste:
            raise OSError(f"keine Verbindung zur Seite: {erste!r}")

    def _lies(self) -> bytes:
        """Eine ganze Nachricht, auch aus mehreren Stücken."""
        ganz = b""
        while True:
            kopf, laenge = self._genau(2)
            laenge &= 0x7F
            if laenge > 125:
                laenge = int.from_bytes(self._genau(2 if laenge == 126 else 8))
            inhalt = self._genau(laenge)
            if kopf & 0x0F == 8:
                raise OSError("Die Seite ist zu.")
            if kopf & 0x0F < 3:  # sonst Ping oder Pong
                ganz += inhalt
                if kopf & 0x80:
                    return ganz

    def _genau(self, anzahl: int) -> bytes:
        daten = self._strom.read(anzahl)
        if len(daten) < anzahl:
            raise OSError("Die Verbindung zur Seite ist abgerissen.")
        return daten

    def js(self, ausdruck: str) -> Any:
        self._nummer += 1
        daten = json.dumps({"id": self._nummer, "method": "Runtime.evaluate", "params": {"expression": ausdruck, "returnByValue": True}}).encode()
        kurz = len(daten) < 126
        laenge = bytes([0x80 | len(daten)]) if kurz else b"\xfe" + len(daten).to_bytes(2)
        self._s.sendall(b"\x81" + laenge + bytes(4) + daten)  # mit Maske, wie verlangt; aus lauter Nullen ändert sie nichts
        while True:
            antwort = json.loads(self._lies())
            if antwort.get("id") == self._nummer:
                if "exceptionDetails" in antwort.get("result", {"exceptionDetails": 1}):
                    raise RuntimeError(f"{ausdruck}: {antwort}")
                return antwort["result"]["result"].get("value")

    def warte(self, ausdruck: str, sekunden: float = 15) -> Any:
        return warte(lambda: self.js(ausdruck), sekunden)

    def schliesse(self) -> None:
        self._strom.close()
        self._s.close()


def schalte_werkzeuge_ein(tor: int) -> None:
    """Die Entwicklerwerkzeuge in Clipsel auf diesem Rechner, über die Richtlinie von Microsoft.

    Die Umgebungsvariable WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS genügt hier nicht: GitHub startet alles mit vollen Administratorrechten, und
    dort übergeht WebView2 sie seit Fassung 150, ebenso alles unter HKCU. Nur HKLM gilt (learn.microsoft.com, „Develop secure WebView2 apps“).
    Am Programm ändert sich dafür nichts."""
    _nur_frei()
    import winreg
    from clipping import KENNUNG

    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, RICHTLINIE, 0, winreg.KEY_SET_VALUE) as k:
        for name in (KENNUNG, "pythonw.exe"):  # WebView2 sucht erst die Kennung des Prozesses, dann den Dateinamen
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, f"--remote-debugging-port={tor}")


def webview_prozesse() -> str:
    """Kam das Tor bei WebView2 an? Nennt Ort (darin steht die Fassung) und Angaben dazu, nur für die Fehlersuche."""
    frage = ("Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | Where-Object { $_.CommandLine -notmatch '--type=' } | "
             "ForEach-Object { $_.ExecutablePath + ' ' + (([regex]'--(remote-debugging-\\S+|embedded-browser-webview=\\S+)').Matches($_.CommandLine) -join ' ') }")
    try:
        lauf = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", frage], capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL, timeout=60, creationflags=0x08000000)
        return lauf.stdout.strip() or "es läuft kein msedgewebview2.exe"
    except (OSError, subprocess.SubprocessError) as e:
        return f"nicht zu erfahren: {e}"


KNOPF = "document.querySelector('#e-weg')"
FRAGE = "document.querySelector('dialog.weg[open] .knopfreihe button:last-child')"


def klicke_deinstallieren(seite: Seite) -> None:
    """Der Weg des Nutzers: Einstellungen, „Clipsel deinstallieren“, in der Rückfrage „Deinstallieren“."""
    _nur_frei()
    seite.js("document.querySelector('[data-seite=einstellungen]').click()")
    verlange(seite.warte(f"Boolean({KNOPF} && {KNOPF}.getClientRects().length)"), "in den Einstellungen steht „Clipsel deinstallieren“")
    seite.js(f"{KNOPF}.click()")
    verlange(seite.warte(f"Boolean({FRAGE})"), "danach kommt die Rückfrage")
    seite.js(f"{FRAGE}.click()")


# ---- Setups bauen ----

@dataclass
class Fassung:
    name: str
    version: str
    ordner: Path  # der fertige Ordner, aus dem das Setup entstand
    setup: Path


def summe(datei: Path) -> str:
    return hashlib.sha256(datei.read_bytes()).hexdigest()


def hole(bausteine: Mapping[str, Any], lager: Path, ziel: Path) -> None:
    """Lädt, was noch fehlt, und legt es unter dem Namen hin, den der Bau erwartet. Der prüft die Summen noch einmal."""
    lager.mkdir(parents=True, exist_ok=True)
    ziel.mkdir(parents=True, exist_ok=True)
    for name, baustein in bausteine.items():
        datei = lager / baustein.sha256
        for versuch in range(3):
            if datei.is_file():
                break
            try:
                with LADER.open(baustein.adresse, timeout=60) as antwort, open(lager / "teil", "wb") as f:
                    shutil.copyfileobj(antwort, f, 1 << 20)
                if summe(lager / "teil") != baustein.sha256:
                    raise OSError(f"{name} hat eine falsche Prüfsumme")
                os.replace(lager / "teil", datei)
            except OSError:
                if versuch == 2:
                    raise
                time.sleep(5)
        (ziel / name).unlink(missing_ok=True)
        os.link(datei, ziel / name)


def stelle_aelteren_nach(ziel: Path) -> Path:
    """Der jetzige Quelltext als 0.0.1, mit einer Datei, die es heute nicht mehr gibt."""
    for name in ("clipping", "tools"):
        shutil.copytree(WURZEL / name, ziel / name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(WURZEL / "LICENSE", ziel / "LICENSE")
    init = ziel / "clipping" / "__init__.py"
    init.write_text(re.sub(r'(?m)^VERSION = .*$', 'VERSION = "0.0.1"', init.read_text("utf-8")), "utf-8", newline="\n")
    (ziel / "CHANGELOG.md").write_text("## 0.0.1 (2026-01-01)\n", "utf-8")
    (ziel / "clipping" / "nur_frueher.py").write_text("ALT = True\n", "utf-8")
    return ziel


class Bau:
    def __init__(self, name: str, quelle: Path, ablage: Path) -> None:
        self.name, self.quelle, self.ziel = name, quelle, ablage / f"bau-{name}"
        self.ziel.mkdir(parents=True)
        bausteine = ablage / f"bausteine-{name}"
        hole(runpy.run_path(str(quelle / "tools" / "fremde_teile.py"))["BAUSTEINE"], ablage / "lager", bausteine)
        self._protokoll = self.ziel / "bau.txt"
        with open(self._protokoll, "wb") as f:
            self._prozess = subprocess.Popen([sys.executable, str(quelle / "tools" / "windows_paket.py"), str(bausteine), str(self.ziel)],
                                             stdout=f, stderr=subprocess.STDOUT)

    def fertig(self) -> Fassung:
        code, setup = self._prozess.wait(600), self.ziel / "Clipsel-Setup.exe"
        print(self._protokoll.read_text("utf-8", "replace"), flush=True)
        if code or not setup.is_file():
            raise Abbruch(f"Der Bau „{self.name}“ ist gescheitert, Code {code}")
        version = re.search(r'(?m)^VERSION = "(.+)"', (self.quelle / "clipping" / "__init__.py").read_text("utf-8"))
        assert version
        return Fassung(self.name, version[1], self.ziel / "Clipsel", setup)


def baue_beide(ablage: Path, alt: Optional[Path]) -> tuple[Fassung, Fassung]:
    """Nebeneinander, jeder rechnet fast nur mit einem Kern."""
    neu, frueher = Bau("neu", WURZEL, ablage), None
    try:
        if alt and (alt / "tools" / "windows_paket.py").is_file():
            frueher = Bau("aelter", alt, ablage).fertig()
    except (Abbruch, OSError) as e:
        pruefe(False, "der ältere Stand lässt sich bauen", e)
    fertig = neu.fertig()
    return fertig, frueher or Bau("nachgestellt", stelle_aelteren_nach(ablage / "quelle-nachgestellt"), ablage).fertig()


# ---- Nachsehen ----

def dateien(ort: Path) -> dict[str, str]:
    """Pfad -> Prüfsumme. Was Python zu einer vorhandenen Datei übersetzt hat, zählt nicht, ohne sie ist es ein Rest."""
    alle = {p.relative_to(ort).as_posix(): p for p in ort.rglob("*") if p.is_file()}
    return {name: summe(p) for name, p in alle.items()
            if not (p.parent.name == "__pycache__" and (p.parent.parent / f"{p.name.split('.')[0]}.py").is_file())}


def unterschiede(soll: Mapping[str, str], ist: Mapping[str, str]) -> list[str]:
    return ([f"fehlt: {n}" for n in sorted(soll.keys() - ist.keys())] + [f"zu viel: {n}" for n in sorted(ist.keys() - soll.keys())]
            + [f"anders: {n}" for n in sorted(soll.keys() & ist.keys()) if soll[n] != ist[n]])


def orte() -> tuple[Path, Path]:
    """(Startmenü, Desktop) dieses Kontos."""
    from windows_proben import _bekannter_ordner

    return _bekannter_ordner("A77F5D77-2E2B-44C3-A6A2-ABA601054A51"), _bekannter_ordner("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")


def pruefe_installation(ort: Path, f: Fassung, fremd: Mapping[str, str], desktop: bool) -> None:
    ist, soll = dateien(ort), dateien(f.ordner)
    for name in ("Deinstallieren.exe", "lizenzen/NSIS.txt"):  # entstehen erst im Setup
        pruefe(ist.pop(name, None), f"{name} ist da")
    anders = unterschiede({**soll, **fremd}, ist)
    pruefe(not anders, f"im Ordner liegt genau die Fassung {f.version}, ohne Reste" + (", Fremdes unverändert" if fremd else ""), "\n".join(anders[:30]))
    symbol = f"{ort}\\programm\\clipping\\ui\\clipsel.ico"
    werte = {"DisplayName": "Clipsel", "DisplayVersion": f.version, "DisplayIcon": symbol, "InstallLocation": str(ort),
             "UninstallString": f'"{ort}\\Deinstallieren.exe"', "QuietUninstallString": f'"{ort}\\Deinstallieren.exe" /S', "NoModify": 1, "NoRepair": 1}
    gelesen = {name: lies(INSTALLIERT, name) for name in werte}
    pruefe(gelesen == werte, "der Eintrag unter „Apps“ stimmt", gelesen)
    groesse = lies(INSTALLIERT, "EstimatedSize") or 0
    pruefe(50_000 < groesse < 1_000_000, "die genannte Größe ist glaubhaft", f"{groesse} KB")
    menue, schreibtisch = orte()
    clipsel = {"ziel": f"{ort}\\python\\pythonw.exe", "argumente": "-m clipping", "ordner": str(ort), "symbol": symbol, "kennung": "Clipsel.Programm"}
    for datei, was in ((menue / "Clipsel.lnk", clipsel), (schreibtisch / "Clipsel.lnk", clipsel if desktop else None),
                       (menue / "Clipsel Selbsttest.lnk", {**clipsel, "ziel": f"{ort}\\Selbsttest.cmd", "argumente": "", "kennung": ""})):
        da = verknuepfung(datei) if datei.is_file() else None
        pruefe(da == was, f"{datei.name} ({datei.parent.name}) " + ("stimmt" if was else "kommt nicht wieder"), da)


def pruefe_weg(ort: Path, fremd: Mapping[str, str]) -> None:
    """Nach dem Entfernen. Das Deinstallationsprogramm läuft aus einer Kopie weiter, wenn der erste Prozess schon zu Ende ist."""
    import winreg

    def eingetragen() -> bool:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALLIERT))
            return True
        except FileNotFoundError:
            return False
    pruefe(warte(lambda: not eingetragen(), 60), "der Eintrag unter „Apps“ ist weg")
    pruefe(warte(lambda: not laufende(ort), 10), "kein Programm läuft mehr von dort", laufende(ort))
    if fremd:
        da = {p.relative_to(ort).as_posix() for p in ort.rglob("*")}
        erwartet = {str(eltern) for n in fremd for eltern in (n, *Path(n).parent.parts)}
        pruefe(da == erwartet and dateien(ort) == dict(fremd), "im Programmordner liegt nur noch Fremdes, unverändert", sorted(da ^ erwartet)[:30])
    else:
        pruefe(warte(lambda: not ort.exists(), 10), "der Programmordner ist weg", [str(p) for p in ort.rglob("*")][:30] if ort.exists() else "")
    menue, schreibtisch = orte()
    reste = [p.name for p in (*menue.glob("Clipsel*"), *schreibtisch.glob("Clipsel*"))]
    pruefe(not reste, "Startmenü und Desktop sind leer", reste)


# ---- Clipsel bedienen ----

def protokoll() -> str:
    from clipping import pfade

    try:
        return pfade.protokoll().read_text("utf-8", "replace")
    except FileNotFoundError:
        return ""


def laeufe() -> list[tuple[str, bool]]:
    """(Fassung, hat sich selbst beendet) von jedem Start im Protokoll."""
    teile = re.split(r"INFO \S+: Clipsel (\S+), Windows", protokoll())[1:]
    return [(version, bool(re.search(r"(?m): Beendet$", rest))) for version, rest in zip(teile[::2], teile[1::2])]


def warte_auf_clipsel(ort: Path, version: str, sichtbar: bool = True) -> int:
    """Läuft es, antwortet es, und ist es diese Fassung aus diesem Ordner? Die Nummer des Prozesses."""
    schleife = warte(lambda: next(iter(fenster(SCHLEIFE, True)), 0), 60)
    verlange(schleife, f"Clipsel {version} startet")
    nummer = prozess_von(schleife)
    pruefe(programm_von(nummer).lower() == f"{ort}\\python\\pythonw.exe".lower(), "es läuft aus dem Programmordner", programm_von(nummer))
    if sichtbar:
        verlange(warte(lambda: fenster(HAUPTFENSTER), 30), "das Hauptfenster erscheint")
    else:
        time.sleep(3)
        pruefe(not fenster(HAUPTFENSTER), "kein Hauptfenster beim Start mit Windows")
    pruefe(all(antwortet(h) for h in [schleife, *fenster(HAUPTFENSTER)]), "seine Fenster antworten")
    pruefe(laeufe()[-1:] == [(version, False)], f"laut Protokoll ist es {version}", laeufe()[-3:])
    return nummer


STAND = """JSON.stringify({adresse: location.href, geladen: document.readyState, app: Boolean(window.App),
    laenge: window.App ? App.stand.einstellungen.laenge ?? null : null})"""


def oeffne_seite(tor: int, geduld: float = 40) -> Optional[Seite]:
    """Die Seite, sobald Python ihr die Einstellungen geschickt hat. None, wenn das ausbleibt; der Bericht nennt dann den letzten Grund."""
    grund = ""

    def versuche() -> Optional[Seite]:
        nonlocal grund
        seite = None
        try:
            seite = Seite(tor)
            stand = seite.js(STAND)
            if json.loads(stand)["laenge"]:
                return seite
            grund = f"Die Seite ist da, aber ohne Einstellungen vom Programm: {stand}"
        except (OSError, RuntimeError, ValueError, TypeError) as e:
            grund = f"{type(e).__name__}: {e}"
        if seite:
            seite.schliesse()
        return None
    seite = warte(versuche, geduld)
    pruefe(seite, "die Seite ist geladen und spricht mit dem Programm", grund if seite else f"{grund}\nWebView2: {webview_prozesse()}")
    return seite


def oeffne_deinstallation(seite: Optional[Seite], ort: Path) -> bool:
    """Über den Knopf. Geht das nicht, ruft das installierte Python dieselbe Funktion wie er, damit der Rest trotzdem geprüft wird."""
    _nur_frei()
    if seite:
        try:
            klicke_deinstallieren(seite)
            return True
        except Abbruch:
            pass  # steht schon im Bericht
        except (OSError, RuntimeError) as e:
            pruefe(False, "der Knopf in den Einstellungen geht", e)
    print("  ERSATZ  Der Knopf ist NICHT geprüft. Das Deinstallationsprogramm öffnet stattdessen `deinstallieren.oeffne()` aus der installierten Fassung.",
          flush=True)
    aufruf = "import sys; from clipping.windows import deinstallieren; sys.exit(0 if deinstallieren.oeffne() else 3)"
    lauf = subprocess.run([str(ort / "python" / "python.exe"), "-c", aufruf], capture_output=True, text=True, errors="replace", timeout=60,
                          creationflags=0x08000000)
    verlange(lauf.returncode == 0, "die installierte Fassung öffnet ihr Deinstallationsprogramm", f"Code {lauf.returncode} {lauf.stderr[-800:]}")
    return False


def oeffne_clipordner(seite: Seite) -> None:
    """Der Explorer bleibt offen, auch beim Entfernen: Er darf den Programmordner nicht festhalten. Ob sein Fenster auf diesem Rechner
    überhaupt erscheint, liegt nicht an Clipsel, deshalb ist es kein Fehler, wenn nicht."""
    _nur_frei()
    vorher = set(fenster(EXPLORER))
    seite.js("App.senden('ordner_oeffnen')")
    neue = warte(lambda: set(fenster(EXPLORER)) - vorher, 20)
    print("  ok      der Clip-Ordner ist im Explorer offen" if neue else "  OFFEN   Der Explorer zeigt kein Fenster. Ob er beim Entfernen stört, ist NICHT geprüft.",
          flush=True)


def pruefe_ende(nummer: int, wie: str) -> None:
    pruefe(warte(lambda: not programm_von(nummer), 30), f"{wie}: der Prozess ist zu Ende")
    pruefe(any(fertig for _, fertig in laeufe()[-1:]), f"{wie}: Clipsel hat sich selbst beendet, kein Abbruch", laeufe()[-3:])


def starte_aus_menue() -> None:
    _nur_frei()
    os.startfile(orte()[0] / "Clipsel.lnk")  # wie ein Klick im Startmenü


def rufe(befehl: str) -> int:
    """Setup oder Deinstallation ohne Fenster. NSIS liest /D= ohne Anführungszeichen, deshalb eine ganze Zeile."""
    _nur_frei()
    print(f"  > {befehl}", flush=True)
    return subprocess.run(befehl, timeout=240).returncode


# ---- Was dem Nutzer gehört ----

class Eigenes:
    """Clips, Einstellungen und Sterne, die keine Installation und kein Entfernen anfassen darf."""
    WERTE = {"laenge": 60, "qualitaet": "hoch", "kopieren": False}

    def __init__(self, ablage: Path) -> None:
        from clipping import pfade, sterne

        _nur_frei()
        self._einstellungen, self._sterne = pfade.einstellungsdatei(), pfade.sterne()
        self.werte = {**self.WERTE, "ordner": str(ablage / "Meine Clips äöü ß")}
        clip = Path(self.werte["ordner"]) / "Spiel äöü ß 1.mp4"
        self._inhalt = {clip: os.urandom(200_000), pfade.videos() / "Clips" / "Früherer Clip.mp4": os.urandom(100_000),
                        pfade.puffer().parent / "Merkzettel.txt": b"bleibt"}
        for datei, inhalt in self._inhalt.items():
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(inhalt)
        self._marken = [sterne.marke(clip.name, 200_000)]
        self._sterne.parent.mkdir(parents=True, exist_ok=True)
        self._sterne.write_text(json.dumps(self._marken), "utf-8")
        bisher = json.loads(self._einstellungen.read_text("utf-8")) if self._einstellungen.is_file() else {}
        self._einstellungen.write_text(json.dumps({**bisher, **self.werte}), "utf-8")

    def pruefe(self, wann: str) -> None:
        anders = [str(p) for p, inhalt in self._inhalt.items() if not p.is_file() or p.read_bytes() != inhalt]
        pruefe(not anders, f"{wann}: die Clips sind unverändert da", anders)
        da = json.loads(self._einstellungen.read_text("utf-8")) if self._einstellungen.is_file() else {}
        pruefe({n: da.get(n) for n in self.werte} == self.werte, f"{wann}: die Einstellungen gelten noch", da)
        pruefe(self._sterne.is_file() and json.loads(self._sterne.read_text("utf-8")) == self._marken, f"{wann}: die Sterne sind noch da")


# ---- Die Abschnitte ----

def neu_und_mit_dem_knopf_weg(neu: Fassung, ablage: Path, tor: int) -> Eigenes:
    ort = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Clipsel"
    verlange(rufe(f'"{neu.setup}" /S') == 0, "das Setup läuft ohne Fenster durch")
    pruefe_installation(ort, neu, {}, desktop=True)
    pruefe(lies(START, "Clipsel") is None, "ungefragt startet nichts mit Windows")
    pruefe(not fenster(SCHLEIFE, True), "ohne Fenster installiert, startet Clipsel nicht von selbst")
    starte_aus_menue()
    nummer = warte_auf_clipsel(ort, neu.version)
    seite = oeffne_seite(tor)
    if seite:
        seite.schliesse()
    _PostMessageW(fenster(SCHLEIFE, True)[0], WM_CLOSE, 0, 0)
    pruefe_ende(nummer, "nach dem ersten Start")

    eigenes = Eigenes(ablage)
    daneben = startzeile(neu.ordner)  # eine ZIP-Fassung, die mit Windows startet: Ihr Eintrag gehört nicht zu dieser Installation
    setze(START, daneben)
    starte_aus_menue()
    nummer = warte_auf_clipsel(ort, neu.version)
    seite = oeffne_seite(tor)
    if seite:
        pruefe(seite.js("App.stand.einstellungen.laenge") == 60, "die Seite zeigt die Einstellungen des Nutzers")
        oeffne_clipordner(seite)
    knopf = oeffne_deinstallation(seite, ort)
    klicke_durch(lambda programm: bool(DEINSTALLIERER.fullmatch(programm)), ABBRECHEN)
    pruefe(programm_von(nummer) and lies(INSTALLIERT, "InstallLocation") == str(ort), "dort abgebrochen, läuft Clipsel weiter")
    oeffne_deinstallation(seite if knopf else None, ort)
    if seite:
        seite.schliesse()
    klicke_durch(lambda programm: bool(DEINSTALLIERER.fullmatch(programm)))
    pruefe_ende(nummer, "beim Entfernen")
    pruefe_weg(ort, {})
    pruefe(lies(START, "Clipsel") == daneben, "der Autostart einer anderen Fassung bleibt")
    setze(START, None)
    eigenes.pruefe("nach dem Entfernen")
    return eigenes


def lege(ort: Path, inhalt: Mapping[str, str]) -> dict[str, str]:
    for name, text in inhalt.items():
        (ort / name).parent.mkdir(parents=True, exist_ok=True)
        (ort / name).write_text(text, "utf-8")
    return {name: summe(ort / name) for name in inhalt}


def ueber_die_aeltere(neu: Fassung, alt: Fassung, ablage: Path, tor: int, eigenes: Eigenes) -> None:
    daneben = ablage / "Prüf Ordner äöü ß & Co"
    fremdes = lege(daneben, {"python/wichtig.txt": "gehört nicht zu Clipsel", "LIES-MICH.txt": "auch nicht"})
    verlange(rufe(f'"{alt.setup}" /S /D={daneben}') == 0, f"die Fassung {alt.version} lässt sich in einen Ordner mit Umlauten installieren")
    ort = daneben / "Clipsel"  # in einem Ordner mit anderem Inhalt nimmt das Setup einen eigenen
    pruefe_installation(ort, alt, {}, desktop=True)
    (orte()[1] / "Clipsel.lnk").unlink()  # der Nutzer will das Symbol nicht
    fremd = lege(ort, {"eigenes.txt": "vom Nutzer", "Meine Sachen/notiz.txt": "auch"})
    lege(ort, {"programm/clipping/rest.py": "x", "programm/clipping/__pycache__/rest.cpython-313.pyc": "x", "python/rest.dll": "x", "lizenzen/rest.txt": "x"})
    setze(START, startzeile(alt.ordner))  # eingetragen ist noch eine andere Fassung, und der Task-Manager hat sie abgeschaltet
    setze(FREIGABE, ABGESCHALTET)
    wenn_eine_datei_besetzt_ist(neu, alt, ort)
    starte_aus_menue()  # die ältere läuft also auch danach noch
    nummer = warte_auf_clipsel(ort, alt.version)

    setup = subprocess.Popen([str(neu.setup)])  # mit Fenster, wie ein Nutzer, und während die ältere läuft
    klicke_durch(lambda programm: programm.endswith("\\" + neu.setup.name.lower()))
    pruefe(setup.wait(30) == 0, "das Setup mit Fenster endet ohne Fehler", setup.returncode)
    pruefe(warte(lambda: not programm_von(nummer), 5), "die ältere Fassung läuft nicht mehr")
    nummer = warte_auf_clipsel(ort, neu.version)
    pruefe(laeufe()[-2:-1] == [(alt.version, True)], "die ältere hat sich vorher selbst beendet", laeufe()[-3:])
    seite = oeffne_seite(tor)
    if seite:
        pruefe(seite.js("App.stand.einstellungen.laenge") == 60, "die neue Fassung hat die Einstellungen der älteren")
        seite.schliesse()
    pruefe_installation(ort, neu, fremd, desktop=False)
    pruefe(lies(START, "Clipsel") == startzeile(ort), "der Autostart meint jetzt die neue Fassung", lies(START, "Clipsel"))
    pruefe(lies(FREIGABE, "Clipsel") == ABGESCHALTET, "im Task-Manager abgeschaltet bleibt abgeschaltet")
    eigenes.pruefe("nach dem Update")

    verlange(rufe(f'"{neu.setup}" /S') == 0, "dieselbe Fassung lässt sich ohne Fenster über die laufende installieren")
    pruefe_ende(nummer, "beim Update ohne Fenster")
    pruefe_installation(ort, neu, fremd, desktop=False)
    wenn_es_nicht_endet(neu, ort)

    setze(FREIGABE, None)
    print(f"  > {lies(START, 'Clipsel')}", flush=True)
    subprocess.Popen(lies(START, "Clipsel"))  # so startet es Windows beim Anmelden
    nummer = warte_auf_clipsel(ort, neu.version, sichtbar=False)
    setze(FREIGABE, b"\x02" + bytes(11))
    verlange(rufe(lies(INSTALLIERT, "QuietUninstallString")) == 0, "das Entfernen ohne Fenster beginnt")
    pruefe_weg(ort, fremd)
    pruefe_ende(nummer, "beim Entfernen ohne Fenster")
    pruefe(lies(START, "Clipsel") is None and lies(FREIGABE, "Clipsel") is None, "der Autostart ist ausgetragen")
    pruefe({n: summe(daneben / n) for n in fremdes if (daneben / n).is_file()} == fremdes, "was neben dem Programmordner lag, ist unverändert")
    eigenes.pruefe("ganz am Ende")


def wenn_es_nicht_endet(neu: Fassung, ort: Path) -> None:
    """Ein Clipsel, das nicht aufhört, etwa weil es noch speichert: Das Setup gibt auf, bevor es etwas anfasst."""
    from clipping.windows.schleife import Schleife

    vorher = {p: p.stat().st_mtime_ns for p in ort.rglob("*")}
    stur = Schleife()  # seine Nachrichten holt niemand ab
    try:
        pruefe(rufe(f'"{neu.setup}" /S') == 2, "endet das laufende Clipsel nicht, bricht das Setup ab")
    finally:
        stur.zerstoere()
    pruefe(vorher == {p: p.stat().st_mtime_ns for p in ort.rglob("*")}, "und hat dann nichts geändert")


def wenn_eine_datei_besetzt_ist(neu: Fassung, alt: Fassung, ort: Path) -> None:
    """Ohne Fenster über eine Fassung, von der jemand eine Datei offen hat oder ein Programm läuft: kein Erfolg und nichts halb ersetzt."""
    _nur_frei()
    vorher = {p: p.stat().st_mtime_ns for p in ort.rglob("*")}
    befehl = f'"{neu.setup}" /S'
    with open(ort / "programm" / "ffmpeg" / "ffmpeg.exe", "rb"):
        pruefe(rufe(befehl) == 2, "hält jemand eine Datei fest, meldet das Setup einen Fehler")
    prozess = subprocess.Popen([str(ort / "python" / "python.exe"), "-B", "-c", "import time; time.sleep(120)"], cwd=ort.parent, creationflags=0x08000000)
    try:
        pruefe(rufe(befehl) == 2, "läuft ein Programm aus dem Ordner, auch")
    finally:
        prozess.kill()
        prozess.wait(30)
    nachher = {p: p.stat().st_mtime_ns for p in ort.rglob("*")}
    pruefe(vorher == nachher, "und die alte Fassung ist noch ganz", [str(p) for p in sorted(vorher.keys() ^ nachher.keys())][:30])
    pruefe(lies(INSTALLIERT, "DisplayVersion") == alt.version, "unter „Apps“ steht noch die alte", lies(INSTALLIERT, "DisplayVersion"))


def zeige_lage() -> None:
    """Für die Fehlersuche im Protokoll von GitHub. Auf diesem Rechner gibt es nichts Privates."""
    for h in fenster():
        print(f"  Fenster {klasse(h)}, {os.path.basename(programm_von(prozess_von(h)))}: {' | '.join(texte(h))[:400]}")
    print("  Protokoll von Clipsel:\n" + "\n".join(f"    {z}" for z in protokoll().splitlines()[-40:]), flush=True)


def raeume_auf(orte_: Iterable[Path]) -> None:
    """Nach einem Abbruch, damit der nächste Abschnitt sauber beginnt. Ist alles gut gegangen, findet es nichts."""
    _nur_frei()
    for h in fenster(DIALOG):
        nummer = prozess_von(h)
        programm = programm_von(nummer).lower()
        if programm.endswith("\\clipsel-setup.exe") or DEINSTALLIERER.fullmatch(programm):
            beende_hart(nummer)
    for ort in orte_:
        for nummer in laufende(ort):
            beende_hart(nummer)
    still = lies(INSTALLIERT, "QuietUninstallString")
    if still:
        rufe(still)
        warte(lambda: lies(INSTALLIERT, "QuietUninstallString") is None, 60)
    for schluessel in (START, FREIGABE):
        setze(schluessel, None)


def beende_hart(nummer: int) -> None:
    _nur_frei()
    griff = _OpenProcess(1, False, nummer)  # PROCESS_TERMINATE
    if griff:
        _TerminateProcess(griff, 1)
        _CloseHandle(griff)


def main(ablage: Path, alt: Optional[Path]) -> int:
    for name in [n for n in os.environ if n.startswith("CLIPSEL_")]:
        del os.environ[name]  # damit gälten andere Ordner und Bausteine als beim Nutzer
    print("::group::Setups bauen", flush=True)
    neu, frueher = baue_beide(ablage.resolve(), alt)
    print("::endgroup::", flush=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        tor = s.getsockname()[1]
    schalte_werkzeuge_ein(tor)
    eigenes: list[Eigenes] = []
    art = "aus einem älteren Stand gebaut" if frueher.name == "aelter" else "NACHGESTELLT aus dem jetzigen Quelltext"
    for titel, abschnitt in (
            (f"{neu.version} neu installieren, starten, mit dem Knopf entfernen",
             lambda: eigenes.append(neu_und_mit_dem_knopf_weg(neu, ablage.resolve(), tor))),
            (f"{neu.version} über {frueher.version} ({art}), während sie läuft",
             lambda: ueber_die_aeltere(neu, frueher, ablage.resolve(), tor, eigenes[0] if eigenes else Eigenes(ablage.resolve())))):
        print(f"\n{titel}", flush=True)
        vorher, beginn = len(fehler), time.monotonic()
        try:
            abschnitt()
        except Abbruch:
            pass
        except Exception:
            pruefe(False, f"Abschnitt „{titel}“ läuft durch", traceback.format_exc())
        if len(fehler) > vorher:
            zeige_lage()
        raeume_auf((Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Clipsel", ablage.resolve()))
        print(f"  {time.monotonic() - beginn:.0f} s", flush=True)
    print(f"\n{len(fehler)} Fehler" + "".join(f"\n- {f}" for f in fehler) if fehler else "\nAlles gut.", flush=True)
    return 1 if fehler else 0


if __name__ == "__main__":
    gib_frei()  # zuerst, noch vor den Angaben
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) == 3 else None))

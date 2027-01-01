"""Die einzelnen Abschnitte des Selbsttests. `windows_selbsttest.py` startet jeden in einem eigenen Prozess und liest mit, was er meldet.

Jede Zeile auf der Standardausgabe ist JSON: ein `punkt` für die Zusammenfassung, eine `zeile` für die Einzelheiten oder ein `schritt`, damit
nach einem Hänger dasteht, was gerade lief. Nichts hier ändert Einstellungen, Clips, Zwischenablage oder Autostart des Nutzers.
Was gemessen wird, beurteilen die Funktionen `urteil_…`: Die Tests geben ihnen Werte, die unter Wine nicht vorkommen.
Aufruf: windows_proben.py ABSCHNITT ORDNER SEKUNDEN [--mikrofon]
"""
from __future__ import annotations

import array
import ctypes
import functools
import io
import json
import logging
import math
import os
import platform
import re
import statistics
import struct
import subprocess
import sys
import threading
import time
import traceback
import uuid
import wave
import winreg
import winsound
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

WURZEL = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(WURZEL), str(WURZEL / "tools")]  # im Paket sucht Python nicht von selbst neben diesem Skript

from clipping import KENNUNG, aufnahme, pfade, sprache, umwandler  # noqa: E402
from clipping.bibliothek import Bibliothek  # noqa: E402
from clipping.einstellungen import VORGABEN, Einstellungen, gueltig  # noqa: E402
from clipping.flaeche import Monitor  # noqa: E402
from clipping.motor import Motor  # noqa: E402
from clipping.prozess import OHNE_FENSTER  # noqa: E402
from clipping.windows import autostart, bildschirm, lage, malen, papierkorb, programm, strom, taskleiste, ton, vordergrund  # noqa: E402
from clipping.windows.anzeige import Anzeige  # noqa: E402
from clipping.windows.bildschirm import Bildschirm, Windowsflaeche  # noqa: E402
from clipping.windows.clipfenster import Clipfenster  # noqa: E402
from clipping.windows.leiste import Leiste  # noqa: E402
from clipping.windows.schleife import WM_CLOSE, Fenster, Schleife  # noqa: E402
from clipping.windows.tasten import Tasten  # noqa: E402
from clipping.windows.win32 import GUID, HRESULT, Com, co_task_mem_free, dll, funktion, pruefe  # noqa: E402
from clipping.windows.zwischenablage import Zwischenablage  # noqa: E402
import windows_bildfolge as bildfolge  # noqa: E402

GUT, AUFFAELLIG, FEHLER, ENTFAELLT = "gut", "auffällig", "fehlgeschlagen", "entfällt"
KARTEN = {"h264_nvenc": "NVENC (NVIDIA)", "h264_amf": "AMF (AMD)", "h264_qsv": "Quick Sync (Intel)"}
BREITE, HOEHE = 640, 360  # das Prüffeld: oben ein Sechstel für das Muster, darunter die Fläche für die Blitze
DAUER, BLITZE, BLITZLAENGE = 11.0, (3.0, 5.5, 8.0), 0.15
QUALITAETSDAUER = 2
QUALITAETSBILD = f"testsrc2=s=1920x1080:r=60:d={QUALITAETSDAUER}"
VERGLEICH, ANLAUF = 4.0, 30  # Sekunden je Lauf beim Vergleich; so viele Bilder zählen am Anfang nicht, da läuft FFmpeg erst an
RUNDEN, LECK_AB = 40, 15  # Windows selbst legt nebenher ein paar Objekte an
LEISE = 8  # von 32767: Damit spielt für Windows etwas, zu hören ist es nicht
BLICKE = 0.05  # Sekunden zwischen zwei Blicken in die Ordnerliste
MESSZEIT = 4.0  # Sekunden je Stufe beim Messen der Rechenlast
# Was der Bericht aus den Einstellungen des Nutzers nennen darf: nichts davon ist persönlich
NENNBAR = ("aufloesung", "fps", "qualitaet", "laenge", "mitschneiden", "ton", "mikrofon", "taste_clip", "taste_aufnahme")
# Nur diese Namen kommen in den Bericht, was sonst läuft, bleibt ungenannt
OVERLAYS = {"NVIDIA": ("nvidia overlay.exe", "nvidia share.exe", "nvidia app.exe", "nvsphelper64.exe"),
            "AMD": ("radeonsoftware.exe", "amdrsserv.exe", "amdow.exe"),
            "Discord": ("discord.exe", "discordptb.exe", "discordcanary.exe"),
            "Steam": ("steam.exe", "gameoverlayui.exe", "gameoverlayui64.exe")}

_user32, _gdi32, _kernel32, _shell32 = dll("user32"), dll("gdi32"), dll("kernel32"), dll("shell32")
_GetDC = funktion(_user32, "GetDC", w.HDC, w.HWND)
_ReleaseDC = funktion(_user32, "ReleaseDC", ctypes.c_int, w.HWND, w.HDC)
_ShowWindow = funktion(_user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
_SetWindowPos = funktion(_user32, "SetWindowPos", w.BOOL, w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT)
_GetWindowRect = funktion(_user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_IsWindowVisible = funktion(_user32, "IsWindowVisible", w.BOOL, w.HWND)
_GetDpiForWindow = funktion(_user32, "GetDpiForWindow", w.UINT, w.HWND)
_SendMessageW = funktion(_user32, "SendMessageW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_PeekMessageW = funktion(_user32, "PeekMessageW", w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
_TranslateMessage = funktion(_user32, "TranslateMessage", w.BOOL, ctypes.POINTER(w.MSG))
_DispatchMessageW = funktion(_user32, "DispatchMessageW", ctypes.c_ssize_t, ctypes.POINTER(w.MSG))
_GetForegroundWindow = funktion(_user32, "GetForegroundWindow", w.HWND)
_GetWindowDisplayAffinity = funktion(_user32, "GetWindowDisplayAffinity", w.BOOL, w.HWND, ctypes.POINTER(w.DWORD))
_GetLastInputInfo = funktion(_user32, "GetLastInputInfo", w.BOOL, ctypes.c_void_p)
_FindWindowW = funktion(_user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
_EnumDisplaySettingsW = funktion(_user32, "EnumDisplaySettingsW", w.BOOL, w.LPCWSTR, w.DWORD, ctypes.c_void_p)
_StretchDIBits = funktion(_gdi32, "StretchDIBits", ctypes.c_int, w.HDC, *[ctypes.c_int] * 8, ctypes.c_char_p, ctypes.c_void_p, w.UINT, w.DWORD)
_GetProcessTimes = funktion(_kernel32, "GetProcessTimes", w.BOOL, w.HANDLE, *[ctypes.POINTER(ctypes.c_ulonglong)] * 4)
_GlobalMemoryStatusEx = funktion(_kernel32, "GlobalMemoryStatusEx", w.BOOL, ctypes.c_void_p)
_GetFinalPathNameByHandleW = funktion(_kernel32, "GetFinalPathNameByHandleW", w.DWORD, w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)
_CloseHandle = funktion(_kernel32, "CloseHandle", w.BOOL, w.HANDLE)
_GetCurrentProcess = funktion(_kernel32, "GetCurrentProcess", w.HANDLE)
_GetGuiResources = funktion(_user32, "GetGuiResources", w.DWORD, w.HANDLE, w.DWORD)
_GetProcessHandleCount = funktion(_kernel32, "GetProcessHandleCount", w.BOOL, w.HANDLE, ctypes.POINTER(w.DWORD))
_OpenProcess = funktion(_kernel32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_CreateToolhelp32Snapshot = funktion(_kernel32, "CreateToolhelp32Snapshot", w.HANDLE, w.DWORD, w.DWORD)
_Process32FirstW = funktion(_kernel32, "Process32FirstW", w.BOOL, w.HANDLE, ctypes.c_void_p)
_Process32NextW = funktion(_kernel32, "Process32NextW", w.BOOL, w.HANDLE, ctypes.c_void_p)
_K32GetProcessMemoryInfo = funktion(_kernel32, "K32GetProcessMemoryInfo", w.BOOL, w.HANDLE, ctypes.c_void_p, w.DWORD)
_GetVolumeInformationW = funktion(_kernel32, "GetVolumeInformationW", w.BOOL, w.LPCWSTR, w.LPWSTR, w.DWORD, *[ctypes.c_void_p] * 3, w.LPWSTR, w.DWORD)
_keybd_event = funktion(_user32, "keybd_event", None, w.BYTE, w.BYTE, w.DWORD, ctypes.c_size_t)
_ZEIGER = ctypes.POINTER(ctypes.c_void_p)
_GetAppId = funktion(_shell32, "GetCurrentProcessExplicitAppUserModelID", HRESULT, _ZEIGER)
_SHGetPropertyStoreForWindow = funktion(_shell32, "SHGetPropertyStoreForWindow", HRESULT, w.HWND, ctypes.POINTER(GUID), _ZEIGER)
_SHGetPropertyStoreFromParsingName = funktion(_shell32, "SHGetPropertyStoreFromParsingName", HRESULT, w.LPCWSTR, ctypes.c_void_p, ctypes.c_int,
                                              ctypes.POINTER(GUID), _ZEIGER)
_SHGetKnownFolderPath = funktion(_shell32, "SHGetKnownFolderPath", HRESULT, ctypes.POINTER(GUID), w.DWORD, w.HANDLE, _ZEIGER)
_PropVariantClear = funktion(dll("ole32"), "PropVariantClear", HRESULT, ctypes.c_void_p)

ORDNER = Path()  # der eigene Ordner dieses Tests
ENDE = 0.0  # monotonic, danach bricht der Aufrufer ab
MIKROFON = False


# Melden

def _sende(art: str, text: str, **mehr: Any) -> None:
    print(json.dumps({"art": art, "text": text, **mehr}), flush=True)


def zeile(text: str) -> None:
    _sende("zeile", text)


def schritt(text: str) -> None:
    _sende("schritt", text)


def punkt(stand: str, name: str, text: str) -> None:
    _sende("punkt", text, stand=stand, name=name)


def versuche(name: str, f: Callable[[], Any]) -> Any:
    """Ein Fehler hier darf die übrigen Punkte des Abschnitts nicht verhindern."""
    try:
        return f()
    except Exception as fehler:
        ort = traceback.extract_tb(fehler.__traceback__)[-1]
        punkt(FEHLER, name, f"{type(fehler).__name__}: {fehler} ({Path(ort.filename).name}, Zeile {ort.lineno})")
        return None


class Protokoll(logging.Handler):
    """Was das Programm selbst protokolliert, etwa warum ein Bildweg nicht geht; Wiederholungen nur einmal."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self._schon: set[str] = set()

    def emit(self, eintrag: logging.LogRecord) -> None:
        text = eintrag.getMessage()
        if eintrag.exc_info and eintrag.exc_info[1]:
            text += f" ({type(eintrag.exc_info[1]).__name__}: {eintrag.exc_info[1]})"
        if text not in self._schon:
            self._schon.add(text)
            _sende("protokoll", text)


def zahl(wert: float, stellen: int = 1) -> str:
    return f"{wert:.{stellen}f}".replace(".", ",")


def rest() -> float:
    return ENDE - time.monotonic()


# Fenster und Zeit

def pumpe() -> None:
    n = w.MSG()
    while _PeekMessageW(ctypes.byref(n), None, 0, 0, 1):
        _TranslateMessage(ctypes.byref(n))
        _DispatchMessageW(ctypes.byref(n))


def warte(sekunden: float, bis: Callable[[], Any] = lambda: False, nebenbei: Callable[[], None] = lambda: None) -> bool:
    """Hält die eigenen Fenster am Leben, bis `bis` zutrifft; False nach `sekunden`."""
    ende = min(time.monotonic() + sekunden, ENDE - 1)
    while True:
        pumpe()
        nebenbei()
        if bis():
            return True
        if time.monotonic() >= ende:
            return False
        time.sleep(0.002)


class Testschleife(Schleife):
    KLASSE = "ClipselSelbsttest"  # ein zweiter Start von Clipsel soll das echte finden, nicht diese


class Fokus:
    """Blieb das Fenster vorn, das vorher vorn war? Wer gerade tippt oder klickt, ändert es selbst."""

    def __init__(self) -> None:
        self._vorn, self._eingabe = _GetForegroundWindow(), self._letzte_eingabe()

    @staticmethod
    def _letzte_eingabe() -> int:
        info = (w.DWORD * 2)(8, 0)  # LASTINPUTINFO
        _GetLastInputInfo(ctypes.byref(info))
        return info[1]

    def melde(self, name: str) -> None:
        if _GetForegroundWindow() == self._vorn:
            punkt(GUT, name, "unverändert")
        elif self._letzte_eingabe() != self._eingabe:
            punkt(ENTFAELLT, name, "nicht zu beurteilen, währenddessen wurde geklickt oder getippt")
        else:
            punkt(FEHLER, name, "ein anderes Fenster ist nach vorn gekommen, ohne dass jemand geklickt oder getippt hat")


def laeuft_nebenher() -> bool:
    return bool(_FindWindowW(Schleife.KLASSE, None))


def nebenher(f: Callable[[], Any], sekunden: float, male: Callable[[], None]) -> Any:
    """`f` in einem eigenen Thread, damit die Prüffelder solange weitermalen. Wirft, was `f` wirft."""
    with ThreadPoolExecutor(1) as arbeiter:
        antwort = arbeiter.submit(f)
        warte(sekunden, antwort.done, male)
        return antwort.result(timeout=max(0.1, rest() - 1))


# Prozesse

class _PROZESS(ctypes.Structure):  # PROCESSENTRY32W
    _fields_ = [("groesse", w.DWORD), ("benutzt", w.DWORD), ("nummer", w.DWORD), ("haufen", ctypes.c_size_t), ("modul", w.DWORD), ("threads", w.DWORD),
                ("eltern", w.DWORD), ("vorrang", w.LONG), ("schalter", w.DWORD), ("datei", w.WCHAR * 260)]


class _VERBRAUCH(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS_EX
    _fields_ = [("groesse", w.DWORD), ("fehler", w.DWORD), ("werte", ctypes.c_size_t * 8), ("eigener", ctypes.c_size_t)]


def prozesse() -> list[tuple[int, int, str]]:
    """(Nummer, Nummer des Erzeugers, Datei in Kleinbuchstaben) von allem, was läuft."""
    blick = _CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    liste, p = [], _PROZESS(groesse=ctypes.sizeof(_PROZESS))
    try:
        da = _Process32FirstW(blick, ctypes.byref(p))
        while da:
            liste.append((p.nummer, p.eltern, p.datei.lower()))
            da = _Process32NextW(blick, ctypes.byref(p))
    finally:
        _CloseHandle(blick)
    return liste


def eigene_prozesse(liste: Iterable[tuple[int, int, str]], wurzel: int) -> dict[int, str]:
    """Nummer -> „Clipsel“, „WebView2“ oder „FFmpeg“ für diesen Prozess und alles, was er gestartet hat."""
    liste, familie = list(liste), {wurzel: "Clipsel"}
    neu = {wurzel}
    while neu:
        neu = {nummer for nummer, eltern, _ in liste if eltern in neu and nummer not in familie}
        familie.update((nummer, "") for nummer in neu)
    arten = {"msedgewebview2.exe": "WebView2", "ffmpeg.exe": "FFmpeg"}
    return {nummer: familie.get(nummer) or arten[datei] for nummer, _, datei in liste if familie.get(nummer) or nummer in familie and datei in arten}


def verbrauch(familie: Mapping[int, str]) -> dict[int, tuple[float, int]]:
    """Nummer -> (Rechenzeit in Sekunden, zugesagter eigener Speicher in Bytes: Was sich mehrere Prozesse teilen, zählt nicht mit)."""
    ergebnis = {}
    for nummer in familie:
        griff = _OpenProcess(0x1000, False, nummer)  # PROCESS_QUERY_LIMITED_INFORMATION
        if griff:
            v = _VERBRAUCH(groesse=ctypes.sizeof(_VERBRAUCH))
            _K32GetProcessMemoryInfo(griff, ctypes.byref(v), ctypes.sizeof(v))
            ergebnis[nummer] = _zeit(griff), v.eigener or v.werte[6]  # Wine füllt nur PagefileUsage, das heißt heute dasselbe
            _CloseHandle(griff)
    return ergebnis


def last(vorher: Mapping[int, tuple[float, int]], nachher: Mapping[int, tuple[float, int]], familie: Mapping[int, str], sekunden: float) -> dict[str, float]:
    """Je Art Prozent eines Kerns. Was dazwischen erst begann oder endete, zählt nicht mit."""
    summe = {"Clipsel": 0.0, "WebView2": 0.0, "FFmpeg": 0.0}
    for nummer in vorher.keys() & nachher.keys():
        summe[familie[nummer]] += (nachher[nummer][0] - vorher[nummer][0]) / sekunden * 100
    return summe


class Prueffeld(Fenster):
    """Zeigt 60-mal je Sekunde eine neue Nummer als Muster aus hellen und dunklen Feldern, darunter eine Fläche für Blitze."""

    KLASSE = "ClipselPrueffeld"

    def __init__(self, breite: int = BREITE, hoehe: int = HOEHE, ort: Optional[tuple[int, int]] = None) -> None:
        f = Bildschirm().monitore()[0].flaeche
        self.breite, self.hoehe = breite, hoehe
        # sonst mitten auf dem Hauptbildschirm, der immer bei 0,0 beginnt; gerade wie jeder Bereich
        self.x, self.y = ort or ((f.breite - breite) // 4 * 2, (f.hoehe - hoehe) // 4 * 2)
        # rahmenlos, immer vorn, nimmt nie den Fokus
        super().__init__("Prüffeld", 0x80000000, 0x08000000 | 0x00000080 | 0x00000008, self.x, self.y, breite, hoehe)
        # BITMAPINFOHEADER: 16 x 6 Bildpunkte zu 32 Bit, die oberste Zeile zuerst
        self._kopf = struct.pack("<IiiHHIIiiII", 40, bildfolge.ZELLEN, -6, 1, 32, 0, 0, 0, 0, 0, 0)
        self._beginn, self._bild, self.blitz_bis = time.monotonic(), -1, 0.0
        self.malen = bildfolge.Malen([])
        _ShowWindow(self.hwnd, 4)

    def seit(self) -> float:
        return time.monotonic() - self._beginn

    def male(self) -> None:
        jetzt = self.seit()
        bild = int(jetzt * bildfolge.RATE)  # egal, wie schnell der Bildschirm ist
        if bild == self._bild:
            return
        self._bild = bild
        self.malen.zeiten.append(jetzt)
        hell, dunkel = b"\xff\xff\xff\0", b"\x20\x20\x20\0"
        punkte = b"".join(hell if an else dunkel for an in bildfolge.zellen(bild))
        punkte += (hell if jetzt < self.blitz_bis else dunkel) * (bildfolge.ZELLEN * 5)
        dc = _GetDC(self.hwnd)
        # alles mit einem Aufruf, damit kein halb gemaltes Bild aufgenommen wird
        _StretchDIBits(dc, 0, 0, self.breite, self.hoehe, 0, 0, bildfolge.ZELLEN, 6, punkte, self._kopf, 0, 0x00CC0020)  # SRCCOPY
        _ReleaseDC(self.hwnd, dc)


def musterfilter(x: int, y: int, breite: int, hoehe: int) -> str:
    """Macht aus einem Bild mit dem Prüffeld an dieser Stelle die 16 Helligkeiten für `bildfolge.lies`."""
    return f"crop={breite}:{hoehe // 9}:{x}:{y + hoehe // 36},scale={bildfolge.ZELLEN}:1:flags=area,format=gray"


def lies_muster(datei: Path, stellen: Sequence[tuple[int, int, int, int]]) -> list[list[Optional[int]]]:
    """Je Stelle (x, y, breite, hoehe) mit einem Prüffeld seine Nummern, Bild für Bild."""
    n = len(stellen)
    kette = f"[0:v]split={n}" + "".join(f"[a{i}]" for i in range(n)) + "".join(f";[a{i}]{musterfilter(*s)}[m{i}]" for i, s in enumerate(stellen))
    ziele = [datei.with_name(f"{datei.stem}-muster{i}.raw") for i in range(n)]
    befehl = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(datei), "-filter_complex", kette]
    for i, ziel in enumerate(ziele):
        befehl += ["-map", f"[m{i}]", "-fps_mode", "passthrough", "-f", "rawvideo", str(ziel)]
    subprocess.run(befehl, check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=max(1.0, rest() - 2), **OHNE_FENSTER)
    return [bildfolge.lies(ziel.read_bytes()) for ziel in ziele]


# Rechner

class _ADAPTER(ctypes.Structure):  # DXGI_ADAPTER_DESC1
    _fields_ = [("name", w.WCHAR * 128), ("hersteller", w.UINT), ("geraet", w.UINT), ("untergeraet", w.UINT), ("fassung", w.UINT),
                ("speicher", ctypes.c_size_t), ("eigener", ctypes.c_size_t), ("geteilter", ctypes.c_size_t), ("luid", ctypes.c_longlong),
                ("schalter", w.UINT)]


class _AUSGANG1(ctypes.Structure):  # DXGI_OUTPUT_DESC1
    _fields_ = [("name", w.WCHAR * 32), ("lage", w.RECT), ("dabei", w.BOOL), ("drehung", ctypes.c_int), ("monitor", w.HMONITOR),
                ("bits", w.UINT), ("farbraum", ctypes.c_int), ("farben", ctypes.c_float * 8), ("leuchtdichte", ctypes.c_float * 3)]


class _SPEICHER(ctypes.Structure):  # MEMORYSTATUSEX
    _fields_ = [("laenge", w.DWORD), ("last", w.DWORD), ("werte", ctypes.c_ulonglong * 7)]


def _registrierung(schluessel: str, name: str) -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, schluessel) as k:
            return str(winreg.QueryValueEx(k, name)[0]).strip()
    except OSError:
        return "unbekannt"


def _treiber(adapter: Com) -> str:
    fassung = ctypes.c_longlong()
    if adapter.rufe(9, [ctypes.POINTER(GUID), ctypes.c_void_p], ctypes.byref(GUID("54ec77fa-1377-44e6-8c32-88fd5f44c84c")), ctypes.byref(fassung)) < 0:
        return "unbekannt"
    return ".".join(str(fassung.value >> s & 0xFFFF) for s in (48, 32, 16, 0))


def _hdr(ausgang: Com) -> Optional[bool]:
    try:
        neu = ausgang.frage("068346e8-aaec-4b84-add7-137f513f77a1")  # IDXGIOutput6
    except OSError:
        return None
    try:
        d = _AUSGANG1()
        return d.farbraum == 12 if neu.rufe(27, [ctypes.c_void_p], ctypes.byref(d)) >= 0 else None  # BT.2020 mit PQ
    finally:
        neu.frei()


def _karten() -> tuple[list[str], dict[int, Optional[bool]]]:
    """(Grafikkarten mit Treiber, HDR je Bildschirm)"""
    zeiger = ctypes.c_void_p()
    pruefe(bildschirm._CreateDXGIFactory1(ctypes.byref(GUID("770aae78-f26f-4dba-a829-253c83d1b387")), ctypes.byref(zeiger)), "CreateDXGIFactory1")
    fabrik, namen, hdr = Com(zeiger), [], {}
    try:
        for nummer, adapter in bildschirm._kinder(fabrik, 12):
            d = _ADAPTER()
            pruefe(adapter.rufe(10, [ctypes.c_void_p], ctypes.byref(d)), "GetDesc1")
            schirme = 0
            for _, ausgang in bildschirm._kinder(adapter, 7):
                a = bildschirm._AUSGANG()
                schirme += 1
                if ausgang.rufe(7, [ctypes.c_void_p], ctypes.byref(a)) >= 0:
                    hdr[a.Monitor] = _hdr(ausgang)
            if not d.schalter & 2:  # DXGI_ADAPTER_FLAG_SOFTWARE
                namen.append(f"Nr. {nummer} {d.name}, {d.speicher / 2 ** 30:.0f} GB, Treiber {_treiber(adapter)}, {schirme} Bildschirm(e)")
        return namen, hdr
    finally:
        fabrik.frei()


def _bildrate(name: str) -> int:
    daten = ctypes.create_string_buffer(220)  # DEVMODEW
    ctypes.memmove(ctypes.addressof(daten) + 68, (220).to_bytes(2, "little"), 2)
    ok = _EnumDisplaySettingsW("\\\\.\\" + name, 0xFFFFFFFF, daten)
    return int.from_bytes(daten.raw[184:188], "little") if ok else 0


def rechner() -> None:
    def windows() -> None:
        speicher = _SPEICHER(laenge=ctypes.sizeof(_SPEICHER))
        _GlobalMemoryStatusEx(ctypes.byref(speicher))
        cpu = _registrierung(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
        ausgabe = _registrierung(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "DisplayVersion")
        bau = _registrierung(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "UBR")
        punkt(GUT, "Windows", f"{platform.version()}.{bau} ({ausgabe}), {cpu}, {os.cpu_count()} Kerne, {speicher.werte[0] / 2 ** 30:.0f} GB RAM")
        zeile(f"Läuft Clipsel nebenher: {'ja, Zeiten und Last können deshalb schlechter ausfallen' if laeuft_nebenher() else 'nein'}")
    versuche("Windows", windows)

    def karten() -> dict[int, Optional[bool]]:
        namen, hdr = _karten()
        punkt(GUT if namen else AUFFAELLIG, "Grafikkarte", "; ".join(namen) or "nur Softwaredarstellung")
        return hdr
    hdr = versuche("Grafikkarte", karten) or {}

    def schirme() -> None:
        faktoren = {s.ganz[:2]: s.faktor for s in malen.schirme()}
        nummern = bildschirm.lies_dxgi()
        texte = []
        for griff, m in bildschirm._monitore():
            f = m.flaeche
            adapter, ausgang = nummern.get(griff, (-1, -1))
            texte.append(f"{'Hauptbildschirm' if m.haupt else 'weiterer'} {f.breite}x{f.hoehe} ab {f.x},{f.y}, {_bildrate(m.name)} Hz, "
                         f"{faktoren.get((f.x, f.y), 0) * 100:.0f} %, Karte {adapter} Ausgang {ausgang}")
        fehlt = any("Karte -1" in t for t in texte)
        punkt(AUFFAELLIG if fehlt or not texte else GUT, "Bildschirme", "; ".join(texte) or "keiner gefunden")
        werte = [hdr.get(griff) for griff, _ in bildschirm._monitore()]
        if None in werte or not werte:
            punkt(ENTFAELLT, "HDR", "Windows sagt nicht, ob es an ist")
        elif True in werte:
            punkt(AUFFAELLIG, "HDR", f"an bei {werte.count(True)} von {len(werte)} Bildschirmen, die Farben in Aufnahmen können abweichen")
        else:
            punkt(GUT, "HDR", "aus")
    versuche("Bildschirme", schirme)

    def sperre() -> None:
        gesperrt = lage.gesperrt()
        punkt(FEHLER if gesperrt else GUT, "Sperrbildschirm", "wird erkannt, obwohl keiner da ist: So würde nie aufgenommen" if gesperrt
              else "richtig als nicht gesperrt erkannt")
    versuche("Sperrbildschirm", sperre)


# Taskleiste, Symbol, Tasten

class _Schluessel(ctypes.Structure):  # PROPERTYKEY
    _fields_ = [("gruppe", GUID), ("nummer", w.DWORD)]


class _Wert(ctypes.Structure):  # PROPVARIANT
    _fields_ = [("art", w.WORD), ("frei", w.WORD * 3), ("zeiger", ctypes.c_void_p), ("rest", ctypes.c_void_p)]


def _kennung(zeiger: ctypes.c_void_p) -> str:
    """AppUserModel.ID aus einem IPropertyStore; gibt ihn frei."""
    speicher, wert = Com(zeiger), _Wert()
    try:
        schluessel = _Schluessel(GUID("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5)
        pruefe(speicher.rufe(5, [ctypes.c_void_p, ctypes.c_void_p], ctypes.byref(schluessel), ctypes.byref(wert)), "GetValue")
        return ctypes.wstring_at(wert.zeiger) if wert.art == 31 and wert.zeiger else ""  # VT_LPWSTR
    finally:
        _PropVariantClear(ctypes.byref(wert))
        speicher.frei()


_IID_SPEICHER = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"


def _kennung_der_verknuepfung(datei: Path) -> str:
    zeiger = ctypes.c_void_p()
    pruefe(_SHGetPropertyStoreFromParsingName(str(datei), None, 0, ctypes.byref(GUID(_IID_SPEICHER)), ctypes.byref(zeiger)), "Verknüpfung lesen")
    return _kennung(zeiger)


def _bekannter_ordner(nummer: str) -> Path:
    text = ctypes.c_void_p()
    try:
        pruefe(_SHGetKnownFolderPath(ctypes.byref(GUID(nummer)), 0, None, ctypes.byref(text)), "SHGetKnownFolderPath")
        return Path(ctypes.wstring_at(text))
    finally:
        co_task_mem_free(text)


def laufende_overlays(dateien: Iterable[str]) -> dict[str, list[str]]:
    da = set(dateien)
    return {name: treffer for name, bekannt in OVERLAYS.items() if (treffer := [d for d in bekannt if d in da])}


def nvidia_tasten(werte: Mapping[str, Any]) -> dict[str, str]:
    """Aus „DVRHKey0“, „DVRHKey1“ und so weiter (je eine virtuelle Taste) wird „DVR“ -> „Alt+F9“."""
    gruppen: dict[str, dict[int, int]] = {}
    for name, wert in werte.items():
        treffer = re.fullmatch(r"([A-Za-z]{1,30})HKey(\d)", name)
        zahl_ = int.from_bytes(wert[:4], "little") if isinstance(wert, bytes) else wert
        if treffer and isinstance(zahl_, int) and 0 < zahl_ < 256:
            gruppen.setdefault(treffer[1], {})[int(treffer[2])] = zahl_
    zusatz = {0x12: "Alt", 0xA4: "Alt", 0xA5: "Alt", 0x11: "Strg", 0xA2: "Strg", 0xA3: "Strg", 0x10: "Umschalt", 0xA0: "Umschalt", 0xA1: "Umschalt"}
    ergebnis = {}
    for name, codes in gruppen.items():
        davor = {zusatz[c] for c in codes.values() if c in zusatz}
        taste = [f"F{c - 0x6F}" if 0x70 <= c <= 0x87 else chr(c) if chr(c).isalnum() and c < 0x5B else f"0x{c:02X}" for c in codes.values() if c not in zusatz]
        ergebnis[name] = "+".join([z for z in ("Strg", "Alt", "Umschalt") if z in davor] + taste)
    return ergebnis


def _tasten_von_nvidia() -> Optional[dict[str, str]]:
    """Nur gelesen und nur Werte, die nach einer Taste heißen: Daneben stehen Ordner. None, wenn es keine gibt."""
    werte = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\NVIDIA Corporation\Global\ShadowPlay\NVSPCAPS") as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                name, wert, _ = winreg.EnumValue(k, i)
                werte[name] = wert
    except OSError:
        return None
    return nvidia_tasten(werte) or None


def urteil_taste(taste: str, satz: str, overlays: Sequence[str], nvidia: Optional[Mapping[str, str]]) -> tuple[str, str, str]:
    """`satz` sagt, was beim Anmelden herauskam: „frei“ oder der Satz zum Konflikt; leer, wenn schon das echte Clipsel sie hält."""
    name = f"Taste {taste}"
    doppelt = "NVIDIA" in overlays and [n for n, wert in (nvidia or {}).items() if wert == taste]
    if doppelt:
        return AUFFAELLIG, name, f"NVIDIA benutzt sie auch ({', '.join(doppelt)}), Windows meldet: {satz or 'nicht gefragt, Clipsel läuft schon'}"
    if not satz:
        return ENTFAELLT, name, "belegt schon das laufende Clipsel; ob ein Overlay sie sperrt, zeigt nur ein Test bei beendetem Clipsel"
    if satz != "frei":
        return AUFFAELLIG, name, satz + (f" Es laufen: {', '.join(overlays)}" if overlays else "")
    mit = f", auch neben {', '.join(overlays)}. Hört ein Overlay trotzdem mit, merkt Clipsel davon nichts" if overlays else ""
    return GUT, name, "frei" + mit


def system() -> None:
    schleife = Testschleife()

    def prozess() -> None:
        text = ctypes.c_void_p()
        pruefe(_GetAppId(ctypes.byref(text)), "GetCurrentProcessExplicitAppUserModelID")
        kennung = ctypes.wstring_at(text)
        co_task_mem_free(text)
        punkt(GUT if kennung == KENNUNG else FEHLER, "Taskleisten-Kennung am Prozess", kennung)
    versuche("Taskleisten-Kennung am Prozess", prozess)

    def verknuepfungen() -> None:
        installiert = (WURZEL.parent / "Deinstallieren.exe").is_file()
        angeheftet = Path(os.environ.get("APPDATA", "")) / "Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar"
        for name, ordner in (("Startmenü", _bekannter_ordner("A77F5D77-2E2B-44C3-A6A2-ABA601054A51")),
                             ("Desktop", _bekannter_ordner("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")), ("angeheftet an die Taskleiste", angeheftet)):
            datei = ordner / "Clipsel.lnk"
            if datei.is_file():
                kennung = _kennung_der_verknuepfung(datei)
                punkt(GUT if kennung == KENNUNG else FEHLER, f"Verknüpfung {name}", f"Kennung {kennung or 'fehlt'}")
            elif name == "Startmenü":
                punkt(AUFFAELLIG if installiert else ENTFAELLT, f"Verknüpfung {name}", "fehlt" if installiert
                      else "keine, das ist bei der ZIP-Fassung normal: Nur das Installationsprogramm legt eine an")
            else:
                zeile(f"Verknüpfung {name}: keine")
    versuche("Verknüpfungen", verknuepfungen)

    def symbol() -> None:
        leiste = Leiste(schleife, programm.SYMBOL, lambda: 30, lambda: None, lambda *_: None)
        try:
            beginn = time.monotonic()
            leiste.zeige()
            warte(1.5, lambda: leiste.da)
            if leiste.da:
                punkt(GUT, "Symbol neben der Uhr", f"angelegt nach {(time.monotonic() - beginn) * 1000:.0f} ms, wieder entfernt")
            else:
                punkt(FEHLER, "Symbol neben der Uhr", "Windows hat es nicht angenommen")
        finally:
            leiste.schliesse()
    versuche("Symbol neben der Uhr", symbol)

    def vorn() -> None:
        hwnd = _GetForegroundWindow()
        if not hwnd:
            punkt(ENTFAELLT, "Vordergrundprogramm", "gerade ist kein Fenster vorn")
            return
        # Der Name selbst bleibt draußen, er kann verraten, was jemand gerade tut
        datei = vordergrund._datei(vordergrund._prozess(hwnd)).rpartition("\\")[2].lower()
        if vordergrund.merke_vorn()():
            punkt(GUT, "Vordergrundprogramm", "erkannt")
        elif datei in vordergrund._NIE:
            punkt(GUT, "Vordergrundprogramm", f"{datei}, zählt absichtlich nicht als Programmname")
        else:
            punkt(AUFFAELLIG, "Vordergrundprogramm", "Windows nennt es nicht")
        zeile(f"Eigene Beschreibung aus python.exe lesbar: {'ja' if vordergrund._beschreibung(sys.executable) else 'nein'}")
    versuche("Vordergrundprogramm", vorn)

    da = versuche("Overlays", lambda: laufende_overlays(datei for _, _, datei in prozesse())) or {}
    zeile("Overlays: " + ("; ".join(f"{name} ({', '.join(dateien)})" for name, dateien in da.items()) or "von NVIDIA, AMD, Discord und Steam läuft nichts"))
    nvidia = versuche("Tasten von NVIDIA", _tasten_von_nvidia)
    zeile("Eigene Tasten von NVIDIA: " + ("nicht zu finden" if nvidia is None else ", ".join(f"{name} {taste}" for name, taste in nvidia.items()) or "keine"))

    def tasten() -> None:
        namen = ("taste_clip", "taste_aufnahme")
        if laeuft_nebenher():
            saetze = dict.fromkeys(namen, "")
        else:
            t = Tasten(lambda *_: None)
            try:
                saetze = {n: satz or "frei" for n, satz in t.belege({n: VORGABEN[n] for n in namen}).items()}
            finally:
                t.beende()
        for name, satz in saetze.items():
            punkt(*urteil_taste(VORGABEN[name], satz, list(da), nvidia))
    versuche("Globale Tasten", tasten)

    def start() -> None:
        eintrag = autostart._lies(autostart.START)
        zeile("Autostart (nur gelesen): " + ("kein Eintrag" if not eintrag else "abgeschaltet" if autostart._abgeschaltet()
              else "an, dieser Ordner" if str(autostart.PYTHON).lower() in str(eintrag).lower() else "an, ein anderer Ordner"))
    versuche("Autostart", start)
    schleife.zerstoere()


def fenster() -> None:
    """Die Marke und das Clip-Fenster: Sie dürfen weder den Fokus nehmen noch im Mitschnitt zu sehen sein."""
    schleife, fokus = Testschleife(), Fokus()
    marke, klein = Anzeige(schleife, lambda: None), Clipfenster(schleife, lambda *_: None)
    try:
        marke.setze({"puffer": "laeuft", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None})
        marke.zeige(True)
        klein.zeige({"pfad": "", "name": "Selbsttest", "dauer": 30, "bild": None, "bytes": 0}, False)
        warte(1.5)
        fokus.melde("Fokus bei Marke und Clip-Fenster")
        for name, f in (("Marke", marke), ("Clip-Fenster", klein)):
            schutz, r = w.DWORD(), w.RECT()
            gelesen = _GetWindowDisplayAffinity(f.hwnd, ctypes.byref(schutz))
            _GetWindowRect(f.hwnd, ctypes.byref(r))
            drin = any(x <= r.left and y <= r.top and r.right <= x + b and r.bottom <= y + h for x, y, b, h in (s.arbeit for s in malen.schirme()))
            if not _IsWindowVisible(f.hwnd) or not drin:
                punkt(FEHLER, name, "nicht zu sehen" if drin else "ragt aus dem Bildschirm")
            elif gelesen and schutz.value == 0x11:
                punkt(GUT, name, f"sichtbar, {r.right - r.left}x{r.bottom - r.top}, vom Mitschnitt ausgenommen")
            else:
                punkt(AUFFAELLIG, name, "sichtbar, aber nicht vom Mitschnitt ausgenommen")
    finally:
        marke.schliesse()
        klein.schliesse()
        klein.zerstoere()
        schleife.zerstoere()


def griffe() -> dict[str, int]:
    """Was dieser Prozess gerade offen hält. Wine nennt immer 0."""
    offen = w.DWORD()
    _GetProcessHandleCount(_GetCurrentProcess(), ctypes.byref(offen))
    return {"GDI": _GetGuiResources(_GetCurrentProcess(), 0), "USER": _GetGuiResources(_GetCurrentProcess(), 1), "Griffe": offen.value}


def miss_lecks(schritte: dict[str, Callable[[int], Any]], runden: int = RUNDEN) -> dict[str, dict[str, int]]:
    """Was jeder Schritt nach `runden` Wiederholungen mehr offen hat als davor. Ein Leck wächst mit jeder Runde, Zwischenspeicher nicht."""
    ergebnis = {}
    for name, f in schritte.items():
        for i in range(5):  # legt Schriften, Klassen und Zwischenspeicher an
            f(i)
        pumpe()
        vorher = griffe()
        for i in range(runden):
            f(i)
            pumpe()
        ergebnis[name] = {art: wert - vorher[art] for art, wert in griffe().items()}
    return ergebnis


def lecks() -> None:
    """Clipsel läuft tagelang. Windows gibt einem Prozess höchstens 10 000 GDI- und ebenso viele USER-Objekte, danach malt er nichts mehr."""
    schleife = Testschleife()
    marke, klein = Anzeige(schleife, lambda: None), Clipfenster(schleife, lambda *_: None)
    flaeche = Windowsflaeche(0, 0, BREITE, HOEHE)
    clip = {"pfad": "", "name": "Selbsttest", "dauer": 30, "bild": programm.SYMBOL.as_uri(), "bytes": 0}
    marke.zeige(True)

    def fenster_(_: int) -> None:
        f = Fenster("Clipsel-Selbsttest")
        taskleiste.beschreibe(f.hwnd, programm.SYMBOL)
        taskleiste.vergiss(f.hwnd)
        f.zerstoere()

    def symbol(_: int) -> None:  # ohne es neben der Uhr zu zeigen
        leiste = Leiste(schleife, programm.SYMBOL, lambda: 30, lambda: None, lambda *_: None)
        leiste._lade_bild()
        leiste.schliesse()

    def bildschirm_(_: int) -> None:
        lage.abdruck(flaeche)
        lage.gesperrt()
    try:
        # Marke und Clip-Fenster bleiben dabei stehen, sonst flackerten sie
        mehr = miss_lecks({"Fenster": fenster_, "Marke": lambda i: marke.setze({"puffer": "laeuft", "gefuellt": i, "aufnahme_seit": None, "flaeche": None}),
                           "Clip-Fenster": lambda _: klein.zeige(clip, False), "Symbol": symbol, "Bildschirm": bildschirm_})
    finally:
        marke.schliesse()
        klein.schliesse()
        klein.zerstoere()
        schleife.zerstoere()
    for name, werte in mehr.items():
        zeile(f"{name}: " + ", ".join(f"{art} {wert:+d}" for art, wert in werte.items()))
    schlimm = [name for name, werte in mehr.items() if max(werte.values()) > LECK_AB]
    if not griffe()["USER"]:
        punkt(ENTFAELLT, "Lecks bei Fenstern", "Windows nennt die Zahlen nicht")
    else:
        punkt(FEHLER if schlimm else GUT, "Lecks bei Fenstern", f"in {RUNDEN} Runden wächst: {', '.join(schlimm)}" if schlimm else f"keine in {RUNDEN} Runden")


def mikrofon() -> None:
    with ThreadPoolExecutor(1) as arbeiter:  # COM verlangt hier einen eigenen Thread
        liste = arbeiter.submit(ton.mikrofone).result()
    if liste is None:
        punkt(FEHLER, "Mikrofonliste", "Windows nennt die Mikrofone nicht")
        return
    # Nur die Anzahl: Gerätenamen können persönlich sein
    namenlos = sum(m["name"] == f"Mikrofon {i}" for i, m in enumerate(liste, 1))
    punkt(AUFFAELLIG if namenlos else GUT, "Mikrofonliste", f"{len(liste)} gefunden, davon {namenlos} ohne lesbaren Namen")
    if not liste:
        punkt(ENTFAELLT, "Mikrofonpegel", "kein Mikrofon angeschlossen")
        return
    schritt("Pegel messen")
    # Nur das Standardgerät: Andere zu öffnen, kann etwa Kopfhörer mit Bluetooth in den Sprachmodus umschalten
    werte: list[float] = []
    offen = False
    messer = ton.Pegelmesser("", werte.append)
    ende = time.monotonic() + 3
    while time.monotonic() < ende:
        time.sleep(0.1)
        offen = offen or messer._geraete._geraet is not None
    messer.beende()
    messer._thread.join(3)
    if not offen:
        punkt(FEHLER, "Mikrofonpegel", "Das Mikrofon lässt sich nicht öffnen, vielleicht sperren es die Datenschutz-Einstellungen von Windows")
    elif max(werte, default=0) == 0:
        punkt(AUFFAELLIG, "Mikrofonpegel", "offen, liefert aber nur Stille: stumm geschaltet oder von Windows gesperrt")
    else:
        punkt(GUT, "Mikrofonpegel", f"{len(werte)} Werte, der lauteste {zahl(max(werte) * 100)} %")


def papierkorb_() -> None:
    datei = ORDNER / f"Clipsel-Selbsttest {uuid.uuid4().hex[:8]}.txt"
    inhalt = uuid.uuid4().hex
    datei.write_text(inhalt, "ascii")
    schritt("fragt Windows, ob etwas endgültig gelöscht werden soll, ist nur eine Testdatei gemeint")
    griff = papierkorb._oeffne(str(datei), papierkorb._NUR_ANGABEN)  # folgt der Datei an ihren neuen Ort
    try:
        beginn = time.monotonic()
        drin = papierkorb.wirf_weg(datei)
        dauer = time.monotonic() - beginn
        text = ctypes.create_unicode_buffer(32768)
        _GetFinalPathNameByHandleW(griff, text, 32768, 0)
    finally:
        _CloseHandle(griff)
    if not drin:
        punkt(AUFFAELLIG, "Papierkorb", "Windows hat die Testdatei endgültig gelöscht, hier gibt es wohl keinen Papierkorb")
        return
    punkt(GUT, "Papierkorb", f"Testdatei nach {zahl(dauer)} s darin")
    ort = Path(text.value.removeprefix("\\\\?\\"))
    # Nur genau die eigene Datei, an ihrem Inhalt erkannt; $I… daneben ist der Eintrag, den Windows dazu anlegt
    if "$recycle.bin" in str(ort).lower() and ort.name.startswith("$R") and ort.read_text("ascii") == inhalt:
        ort.unlink()
        ort.with_name("$I" + ort.name[2:]).unlink(missing_ok=True)
        zeile("Die Testdatei ist wieder aus dem Papierkorb entfernt.")
    else:
        zeile(f"Die Testdatei „{datei.name}“ liegt noch im Papierkorb.")


# Aufnahme

def _quelle() -> Windowsflaeche:
    q = Bildschirm().quelle("bildschirm", None)
    if q is None:
        raise RuntimeError("kein Hauptbildschirm gefunden")
    return q


def ruhe() -> None:
    """Kommt bei `ddagrab` ein erstes Bild, wenn sich nichts bewegt, und hilft sonst der Anstoß?"""
    q, name = _quelle(), "Erstes Bild bei ruhigem Bildschirm"
    if q.ausgang < 0:
        punkt(ENTFAELLT, name, "ddagrab ist hier nicht möglich")
        return
    schritt("bitte kurz nichts bewegen")
    time.sleep(1.5)
    fokus = Fokus()
    eingabe, filter_ = strom.bild_teile(strom.Weg("ddagrab", "libx264", False), q, VORGABEN, time.time())
    befehl = strom.FFMPEG + ["-nostdin"] + eingabe + ["-filter_complex", filter_, "-map", "[bild]", "-frames:v", "1", "-f", "null", "-"]
    fehler = ORDNER / "ruhe.txt"
    with open(fehler, "wb") as f:
        p = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=f, **OHNE_FENSTER)
    beginn, alt, bewegt, angestossen, erster = time.monotonic(), lage.abdruck(q), False, 0, 0.0
    naechster = beginn + 3.0
    while p.poll() is None and time.monotonic() - beginn < 9:
        time.sleep(0.02)
        if time.monotonic() >= naechster:
            neu = lage.abdruck(q)
            bewegt, alt = bewegt or neu != alt, neu
            erster = erster or time.monotonic()
            lage.stosse_an(q)
            angestossen, naechster = angestossen + 1, time.monotonic() + 1
    fertig = time.monotonic()
    bewegt = bewegt or (not angestossen and lage.abdruck(q) != alt)
    if p.poll() is None:
        p.kill()
        p.wait(3)
        punkt(FEHLER, name, f"keines nach 9 s, auch nicht nach {angestossen} Anstößen")
    elif p.returncode != 0:
        zeilen = fehler.read_text("utf-8", "replace").strip().splitlines()
        punkt(FEHLER, name, "ddagrab scheitert: " + (" / ".join(zeilen[:3]) or f"Code {p.returncode}"))
    elif angestossen:
        punkt(GUT, name, f"kam nur mit Anstoß, {zahl(fertig - erster, 2)} s danach ({angestossen}-mal angestoßen)")
    else:
        punkt(GUT, name, f"kam ohne Anstoß nach {zahl(fertig - beginn, 2)} s")
    zeile(f"Sichtbare Bewegung währenddessen: {'ja' if bewegt else 'nein'}")
    fokus.melde("Fokus beim Anstoß")


def _probe(weg: strom.Weg, q: Windowsflaeche, e: dict[str, Any]) -> str:
    beginn = time.monotonic()
    fehler = strom.pruefe_weg(weg, q, e)
    ok = "ok" if fehler is None else "offen" if fehler == strom.STEHT else "FEHLER"
    zeile(f"{ok:6} {e['aufloesung']:8} {weg} ({zahl(time.monotonic() - beginn)} s)" + (f": {fehler[:300]}" if fehler else ""))
    return ok


def bildwege() -> None:
    e, q = dict(VORGABEN), _quelle()
    schritt("Encoder suchen")
    da = []
    for k, name in KARTEN.items():
        fehler = strom._probiere(strom.FFMPEG + ["-nostdin", "-f", "lavfi", "-i", "color=s=640x360:r=60:d=0.2"] + aufnahme.kodieren(k, 60)
                                 + ["-f", "null", "-"])
        zeile(f"{name}: {'geht' if fehler is None else fehler[:200]}")
        da += [k] if fehler is None else []
    kodierer = da[0] if da else "libx264"
    punkt(GUT if da else AUFFAELLIG, "Encoder für die Aufnahme", ", ".join(KARTEN[k] for k in da) or "nur der Prozessor (libx264)")
    for aufloesung, name in (("original", "Bildweg"), ("720", "Bildweg verkleinert auf 720p")):
        alle, gut = strom.wege(q, kodierer), []
        for weg in alle:
            if rest() < strom.PROBE_HOECHSTENS + 2:
                zeile(f"nicht geprüft {aufloesung} {weg}, die Zeit reicht nicht")
                continue
            schritt(f"{aufloesung}: {weg}")
            if _probe(weg, q, {**e, "aufloesung": aufloesung}) == "ok":
                gut.append(weg)
        if gut:
            # Beim Verkleinern ist auch der zweite Weg in Ordnung, solange das Bild auf der Grafikkarte bleibt
            in_ordnung = gut[0] == alle[0] or (aufloesung != "original" and gut[0].direkt)
            punkt(GUT if in_ordnung else AUFFAELLIG, name, f"{gut[0]}; {len(gut)} von {len(alle)} Wegen gehen")
        else:
            punkt(FEHLER, name, "keiner geht")

    def anderes_fenster() -> None:
        schritt("ein Fenster aufnehmen")
        feld = Prueffeld()
        ergebnis: list[str] = []
        f = Windowsflaeche(0, 0, BREITE, HOEHE, "fenster", q.hmonitor, feld.hwnd, q.adapter, q.ausgang)
        thread = threading.Thread(target=lambda: ergebnis.append(_probe(strom.wege(f, kodierer)[0], f, e)), daemon=True)
        thread.start()
        warte(strom.PROBE_HOECHSTENS + 1, lambda: bool(ergebnis), feld.male)
        feld.zerstoere()
        punkt(GUT if ergebnis == ["ok"] else FEHLER, "Aufnahme eines Fensters", "geht" if ergebnis == ["ok"] else "der beste Weg geht nicht")
    if rest() > 5:
        versuche("Aufnahme eines Fensters", anderes_fenster)
    if kodierer == "libx264":
        punkt(ENTFAELLT, "Ausschnitt beim Verkleinern", "ohne Encoder der Grafikkarte wird dort nicht verkleinert")
    elif rest() > 12:
        versuche("Ausschnitt beim Verkleinern", _ausschnitt)


def eingestellt(roh: Any, monitore: Sequence[Monitor]) -> str:
    """Was der Nutzer in Clipsel eingestellt hat, soweit es zur Aufnahme gehört. Anschluss, Ordner und Mikrofon bleiben draußen."""
    werte = {n: v for n, v in roh.items() if gueltig(n, v)} if isinstance(roh, dict) else {}
    quelle, _, anschluss = str(werte.get("quelle", "")).partition(":")
    if anschluss:
        haupt = next((m.haupt for m in monitore if m.name == anschluss), None)
        quelle += " (gerade nicht da)" if haupt is None else " (Hauptbildschirm)" if haupt else " (weiterer)"
    teile = [f"quelle {quelle}"] if quelle else []
    return ", ".join(teile + [f"{n} {({True: 'an', False: 'aus'}[v] if isinstance(v, bool) else v)}" for n in NENNBAR if (v := werte.get(n)) is not None])


def schirme() -> None:
    """Kommt von jedem Bildschirm das ganze Bild im richtigen Maß? In zwei Ecken steht ein Prüffeld, und beide müssen dort zu lesen sein,
    wo sie nach dem Verkleinern liegen müssten. Ein Versatz ab etwa zwölf Bildpunkten macht sie unlesbar."""
    monitore = Bildschirm().monitore()
    datei = Path(os.environ.get("APPDATA", "")) / pfade.ORDNERNAME / "einstellungen.json"
    try:
        text = eingestellt(json.loads(datei.read_text("utf-8-sig")), monitore)
    except (OSError, ValueError):
        text = ""
    zeile("Im echten Clipsel eingestellt (nur gelesen): " + (text or "nichts, die Vorgaben gelten"))
    s = strom.Strom()
    for i, m in enumerate(monitore[:4]):
        name = "Aufnahme vom Hauptbildschirm" if m.haupt else f"Aufnahme vom weiteren Bildschirm {i}"
        if rest() < 8:
            punkt(ENTFAELLT, name, "die Zeit reicht nicht")
        else:
            versuche(name, lambda: _schirm(s, m, name))


def _schirm(s: strom.Strom, m: Monitor, name: str) -> None:
    q = Bildschirm().quelle(f"bildschirm:{m.name}", None)
    if q is None:
        punkt(FEHLER, name, "Clipsel findet ihn nicht")
        return
    x, y, b, h = next((t.arbeit for t in malen.schirme() if t.ganz[:2] == (q.x, q.y)), (q.x, q.y, q.breite, q.hoehe))
    if b < BREITE or h < HOEHE:
        punkt(ENTFAELLT, name, "zu klein für das Prüffeld")
        return
    rechts, unten = x + b - BREITE, y + h - HOEHE  # innerhalb des Arbeitsbereichs, über der Taskleiste läge es vielleicht nicht
    felder = [Prueffeld(ort=(x, y)), Prueffeld(ort=(rechts, unten))]

    def male() -> None:
        for feld in felder:
            feld.male()
    gelesen: list[tuple[str, tuple[int, int], tuple[int, int], list[bool]]] = []
    try:
        for aufloesung in ("original", "1080", "720"):
            soll = aufnahme.zielmass(q, aufloesung) or (q.breite, q.hoehe)
            if aufloesung != "original" and soll == (q.breite, q.hoehe):
                continue
            if rest() < 4:
                zeile(f"{name}, {aufloesung}: nicht geprüft, die Zeit reicht nicht")
                break
            schritt(f"{name}, {aufloesung}")
            e = {**VORGABEN, "aufloesung": aufloesung}
            weg = nebenher(lambda: s._waehle(e, q), rest() - 3, male)
            eingabe, kette = strom.bild_teile(weg, q, e, time.time())
            ziel = ORDNER / f"schirm-{uuid.uuid4().hex[:8]}.ts"
            befehl = strom.FFMPEG + ["-nostdin", "-y"] + eingabe + ["-filter_complex", kette, "-map", "[bild]"] + aufnahme.kodieren(weg.kodierer, 60)
            fehler = nebenher(lambda: strom._probiere(befehl + ["-frames:v", "20", "-f", "mpegts", str(ziel)]), rest() - 3, male)
            if fehler:
                zeile(f"{name}, {aufloesung} über {weg}: {fehler[:300]}")
            info = None if fehler else umwandler.lies(ziel)
            info = info or {"breite": 0, "hoehe": 0}
            ist = info["breite"], info["hoehe"]
            ecken = [False, False]
            if ist == soll:
                stellen = [tuple(round(v * f) for v, f in zip((feld.x - q.x, feld.y - q.y, BREITE, HOEHE), (soll[0] / q.breite, soll[1] / q.hoehe) * 2))
                           for feld in felder]
                ecken = [any(n in feld.malen.nummern() for n in nummern if n is not None)
                         for feld, nummern in zip(felder, lies_muster(ziel, stellen))]  # type: ignore[arg-type]
            gelesen.append((str(weg), soll, ist, ecken))
    finally:
        for feld in felder:
            feld.zerstoere()
    for weg_, soll, ist, ecken in gelesen:
        zeile(f"{name}: {q.breite}x{q.hoehe} -> {ist[0]}x{ist[1]} über {weg_}, " + ("beide Ecken richtig" if all(ecken) else "Ecken links oben, rechts unten: "
              + ", ".join("richtig" if e else "nicht lesbar" for e in ecken)))
    punkt(*urteil_schirm(name, (q.breite, q.hoehe), gelesen))


def urteil_schirm(name: str, voll: tuple[int, int], gelesen: Sequence[tuple[str, tuple[int, int], tuple[int, int], Sequence[bool]]]) -> tuple[str, str, str]:
    """`gelesen`: je Auflösung Weg, erwartetes Maß, wirkliches Maß und ob die beiden Ecken stimmen."""
    maengel = [f"{f'{ist[0]}x{ist[1]}' if ist[0] else 'nichts'} statt {soll[0]}x{soll[1]}" for _, soll, ist, _ in gelesen if soll != ist]
    maengel += [f"bei {soll[0]}x{soll[1]} stimmt der Ausschnitt nicht" for _, soll, ist, ecken in gelesen if soll == ist and not all(ecken)]
    if maengel or not gelesen:
        return FEHLER, name, "; ".join(maengel) or "keine Aufnahme gelungen"
    return GUT, name, f"{voll[0]}x{voll[1]}, geliefert als {', '.join(f'{ist[0]}x{ist[1]}' for _, _, ist, _ in gelesen)}; Maße und Ausschnitt stimmen"


def _ausschnitt() -> None:
    """Verkleinert `gfxcapture` genau das Fenster und genau den Bereich? Dann füllt das Muster des Prüffelds das ganze Bild."""
    schirm = Bildschirm()
    m = schirm.monitore()[0].flaeche
    feld = Prueffeld(m.breite // 4 * 2, m.hoehe * 3 // 8 * 2)
    e = {**VORGABEN, "aufloesung": "720"}
    bereich = schirm.quelle("bereich", [m.x + feld.x, m.y + feld.y, feld.breite, feld.hoehe])
    if bereich is None or aufnahme.zielmass(bereich, "720") is None:
        feld.zerstoere()
        punkt(ENTFAELLT, "Ausschnitt beim Verkleinern", "der Bildschirm ist dafür zu klein")
        return
    fenster_ = Windowsflaeche(bereich.x, bereich.y, bereich.breite, bereich.hoehe, "fenster", bereich.hmonitor, feld.hwnd, bereich.adapter,
                              bereich.ausgang)
    b, h = aufnahme.zielmass(bereich, "720") or (0, 0)
    stimmt = {}
    try:
        for name, f in (("Fenster", fenster_), ("Bereich", bereich)):
            schritt(f"{name} verkleinert aufnehmen")
            # Der Encoder ist hier gleichgültig, das Bild wird nur angesehen
            eingabe, kette = strom.bild_teile(strom.Weg("gfxcapture", "h264_nvenc", True), f, e, time.time())
            ziel = ORDNER / f"ausschnitt-{name}.raw"
            befehl = strom.FFMPEG + ["-nostdin", "-y"] + eingabe + ["-filter_complex", f"{kette};[bild]hwdownload,format=bgra,"
                                     f"{musterfilter(0, 0, b, h)}[muster]", "-map", "[muster]", "-frames:v", "1", "-f", "rawvideo", str(ziel)]
            antwort: list[Optional[str]] = []
            threading.Thread(target=lambda: antwort.append(strom._probiere(befehl)), daemon=True).start()
            warte(min(strom.PROBE_HOECHSTENS + 1, rest() - 2), lambda: bool(antwort), feld.male)
            gelesen = bildfolge.lies(ziel.read_bytes()) if antwort == [None] and ziel.is_file() else []
            stimmt[name] = bool(gelesen) and gelesen[0] in feld.malen.nummern()
            zeile(f"{name} auf {b}x{h}: " + ("genau getroffen" if stimmt[name] else (antwort[0] or "")[:300] if antwort and antwort[0]
                                           else "das Muster ist nicht zu lesen" if antwort else strom.KEINE_ANTWORT))
    finally:
        feld.zerstoere()
    falsch = [name for name, gut in stimmt.items() if not gut]
    punkt(AUFFAELLIG if falsch else GUT, "Ausschnitt beim Verkleinern", f"stimmt nicht: {', '.join(falsch)}" if falsch else "Fenster und Bereich stimmen")


def _zeit(griff: int) -> float:
    werte = [ctypes.c_ulonglong() for _ in range(4)]
    _GetProcessTimes(griff, *map(ctypes.byref, werte))
    return (werte[2].value + werte[3].value) / 1e7


def _rechenzeit(prozess: Any) -> float:
    return _zeit(int(prozess._handle))


class Mitschrift:
    """Ein Motor mit eigenen Einstellungen, eigenem Puffer und eigenem Clip-Ordner; dazu alles, was er meldet."""

    def __init__(self, name: str) -> None:
        e = Einstellungen(ORDNER / name / "e.json")
        for feld, wert in (("laenge", 15), ("ton", not MIKROFON), ("mikrofon", MIKROFON), ("ordner", str(ORDNER / name / "clips"))):
            if not e.setze(feld, wert):
                raise RuntimeError(f"Einstellung {feld} abgelehnt")
        self.meldungen: list[tuple[float, str, dict[str, Any]]] = []
        self.anstoesse = 0
        echt = lage.stosse_an

        def gezaehlt(f: Windowsflaeche) -> None:
            self.anstoesse += 1
            echt(f)
        lage.stosse_an = gezaehlt
        self.motor = Motor(e, lambda n, d: self.meldungen.append((time.monotonic(), n, d)), ORDNER / name / "puffer")

    def zustand(self) -> dict[str, Any]:
        return next((d for _, n, d in reversed(self.meldungen) if n == "zustand"), {})

    def nach(self, zeit: float, *arten: str) -> list[tuple[float, str, dict[str, Any]]]:
        return [m for m in list(self.meldungen) if m[0] >= zeit and m[1] in arten]

    def starte(self, name: str = "Pufferstart") -> bool:
        schritt("Puffer starten")
        beginn = time.monotonic()
        self.motor.starte()
        if not warte(30, lambda: self.zustand().get("puffer") == "laeuft"):
            punkt(FEHLER, "Puffer", f"startet nicht: {self.zustand().get('text') or self.zustand().get('puffer', 'keine Meldung')}")
            return False
        dauer, weg = time.monotonic() - beginn, self.motor._strom.weg
        karte = weg is not None and weg.direkt and weg.quelle != "gdigrab"
        punkt(GUT if dauer < 8 and karte else AUFFAELLIG, name,
              f"nach {zahl(dauer)} s, Weg {weg}, {self.anstoesse or 'kein'} Anstoß{'' if self.anstoesse < 2 else 'e'} nötig")
        return True

    def melde_fehler(self) -> None:
        for _, n, d in self.meldungen:
            if n in ("gescheitert", "hinweis"):
                zeile(f"Meldung: {d['text']}")


def _piepton(laut: int = 6000, dauer: float = BLITZLAENGE) -> bytes:
    werte = array.array("h", (int(laut * math.sin(2 * math.pi * 880 * i / 48000)) for i in range(int(48000 * dauer))))
    ziel = io.BytesIO()
    with wave.open(ziel, "wb") as datei:
        datei.setnchannels(1)
        datei.setsampwidth(2)
        datei.setframerate(48000)
        datei.writeframes(werte.tobytes())
    return ziel.getvalue()


class Leiser:
    """Spielt nebenher etwas Unhörbares: Ohne spielendes Programm liefert Windows gar keinen Computerton."""

    def __enter__(self) -> None:
        datei = ORDNER / "leise.wav"
        datei.write_bytes(_piepton(LEISE, 1.0))
        winsound.PlaySound(str(datei), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP | winsound.SND_NODEFAULT)

    def __exit__(self, *_: object) -> None:
        winsound.PlaySound(None, 0)


def aufnahme_() -> None:
    fokus, m = Fokus(), Mitschrift("aufnahme")
    try:
        if not m.starte():
            return
        prozess = m.motor._prozess
        schritt("Last bei ruhigem Bild messen")
        cpu, eigen, beginn = _rechenzeit(prozess), time.process_time(), time.monotonic()
        time.sleep(2)
        ruhig = [(_rechenzeit(prozess) - cpu) * 50, (time.process_time() - eigen) * 50, time.monotonic() - beginn]
        schritt(f"Prüffeld mit drei Pieptönen, {DAUER:.0f} s")
        datei, offen = ORDNER / "ton.wav", list(BLITZE)
        datei.write_bytes(_piepton())
        feld, cpu, beginn = Prueffeld(), _rechenzeit(prozess), time.monotonic()

        def takt() -> None:
            if offen and feld.seit() >= offen[0]:
                offen.pop(0)
                feld.blitz_bis = feld.seit() + BLITZLAENGE
                winsound.PlaySound(str(datei), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            feld.male()
        warte(DAUER, nebenbei=takt)
        last = (_rechenzeit(prozess) - cpu) / (time.monotonic() - beginn) * 100
        if prozess is not m.motor._prozess:
            punkt(FEHLER, "Prozessorlast des Puffers", "FFmpeg wurde unterwegs neu gestartet")
        else:
            punkt(GUT if last < 40 else AUFFAELLIG, "Prozessorlast des Puffers",
                  f"FFmpeg {last:.0f} % eines Kerns, bei ruhigem Bild {ruhig[0]:.0f} %, Clipsel selbst {ruhig[1]:.0f} %")
        gehoert = [t.gehoert for t in m.motor._strom._ton]
        schritt("Clip speichern")
        gedrueckt = time.monotonic()
        m.motor.clip(gedrueckt)
        warte(15, lambda: m.nach(gedrueckt, "gespeichert", "gescheitert"), feld.male)
        x, y = feld.x, feld.y
        feld.zerstoere()
        fokus.melde("Fokus während der Aufnahme")
        punkt(GUT if gehoert and all(gehoert) else FEHLER, "Ton vom Gerät", "kommt an" if gehoert and all(gehoert) else "kein einziges Paket")
        fertig = m.nach(gedrueckt, "gespeichert")
        if not fertig:
            punkt(FEHLER, "Clip speichern", "kein Clip nach 15 s")
            return
        dauer = fertig[0][0] - gedrueckt
        punkt(GUT if dauer < 2 else AUFFAELLIG, "Clip speichern", f"fertige Datei {zahl(dauer, 2)} s nach dem Tastendruck")
        (ORDNER / "clip.json").write_text(json.dumps({"pfad": fertig[0][2]["pfad"], "x": x, "y": y, "gemalt": feld.malen.zeiten}), "utf-8")
        schritt("Bild speichern")
        gedrueckt = time.monotonic()
        m.motor.foto()
        warte(15, lambda: m.nach(gedrueckt, "gespeichert", "gescheitert"))
        fertig = m.nach(gedrueckt, "gespeichert")
        if not fertig:
            punkt(FEHLER, "Bild speichern", "kein Bild nach 15 s")
            return
        punkte = Zwischenablage.lies_bild(Path(fertig[0][2]["pfad"]))
        breite, hoehe = (int.from_bytes(punkte[i:i + 4], "little") for i in (4, 8)) if punkte else (0, 0)
        hell = punkte is not None and max(punkte[40:]) > 40
        punkt(GUT if hell and fertig[0][0] - gedrueckt < 2 else AUFFAELLIG, "Bild speichern",
              f"{breite}x{hoehe}{'' if hell else ', aber schwarz'}, {zahl(fertig[0][0] - gedrueckt, 2)} s nach dem Tastendruck")
    finally:
        schritt("Puffer beenden")
        m.motor.beende()
        m.melde_fehler()


def _probeclip() -> Optional[dict[str, Any]]:
    try:
        clip = json.loads((ORDNER / "clip.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return clip if Path(clip["pfad"]).is_file() else None


def _melde_folge(name: str, folge: bildfolge.Folge, malen_: bildfolge.Malen, zusatz: str = "") -> None:
    """Fällt etwas auf, stehen die Gründe in den Einzelheiten."""
    hindernis = folge.hindernis(malen_)
    if hindernis:
        punkt(AUFFAELLIG, name, f"nicht zu beurteilen, {hindernis}: {folge.text()}{zusatz}")
    elif folge.fluessig():
        punkt(GUT, name, folge.text() + zusatz)
        return
    else:
        punkt(AUFFAELLIG, name, folge.text() + zusatz)
    for grund in folge.gruende(malen_):
        zeile(grund)


def auswertung() -> None:
    clip = _probeclip()
    if clip is None:
        punkt(ENTFAELLT, "Bildfolge und Ton im Clip", "es gibt keine Aufnahme")
        return
    pfad, x, y, malen_ = Path(clip["pfad"]), clip["x"], clip["y"], bildfolge.Malen(clip["gemalt"])
    zeile(f"Clip: {(Bibliothek._lies_angaben(pfad) or (None,))[0]} s, {zahl(pfad.stat().st_size / 1e6)} MB")
    schritt("Clip lesen")
    ziele = [ORDNER / n for n in ("muster.raw", "blitz.raw", "ton.raw")]
    oben = HOEHE // 6  # so hoch ist das Muster
    filter_ = (f"[0:v]split[a][b];[a]{musterfilter(x, y, BREITE, HOEHE)}[muster];"
               f"[b]crop={BREITE - 40}:{HOEHE - oben - 40}:{x + 20}:{y + oben + 20},scale=1:1:flags=area,format=gray[blitz]")
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(pfad), "-filter_complex", filter_,
                    "-map", "[muster]", "-f", "rawvideo", str(ziele[0]), "-map", "[blitz]", "-f", "rawvideo", str(ziele[1]),
                    "-map", "0:a?", "-ac", "1", "-ar", "48000", "-f", "s16le", str(ziele[2])], check=True, stdin=subprocess.DEVNULL,
                   capture_output=True, timeout=max(1.0, rest() - 2), **OHNE_FENSTER)
    nummern, flaeche = bildfolge.lies(ziele[0].read_bytes()), ziele[1].read_bytes()
    folge = bildfolge.werte_aus(nummern, malen_)
    if folge.bilder < 300:
        punkt(FEHLER, "Bildfolge", f"zu wenige Bilder für ein Urteil: {folge.text()}")
    else:
        _melde_folge("Bildfolge", folge, malen_)

    laut = array.array("h", ziele[2].read_bytes() if ziele[2].is_file() else b"")
    if not laut or max(laut) < 50:
        punkt(FEHLER if not laut else AUFFAELLIG, "Ton im Clip", "der Clip hat keine Tonspur" if not laut else "nur Stille (Lautstärke auf null?)")
        return
    # davor kann auch ein heller Hintergrund wie ein Blitz aussehen
    blitze = [i / 60 for i in range(bildfolge.sichtbar(nummern)[0] + 1, len(flaeche)) if flaeche[i] > 128 >= flaeche[i - 1]]
    schwelle, toene, stille = max(200, max(laut) // 4), [], 48000
    for i, v in enumerate(laut):
        if abs(v) > schwelle:
            if stille > 24000:
                toene.append(i / 48000)
            stille = 0
        else:
            stille += 1
    zeile(f"Blitze im Bild bei {[round(b, 3) for b in blitze]}, Töne bei {[round(t, 3) for t in toene]}, lautester Wert {max(laut)}")
    abstand = [a for a in (t - min(blitze, key=lambda b: abs(b - t)) for t in toene if blitze) if abs(a) < 1]
    if abstand:
        mittel = statistics.mean(abstand) * 1000
        punkt(GUT if abs(mittel) < 100 else AUFFAELLIG, "Ton gegen Bild",
              f"im Mittel {mittel:+.0f} ms aus {len(abstand)} Tönen (plus: Ton zu spät; das Abspielen selbst braucht einige ms)")
    else:
        punkt(AUFFAELLIG, "Ton gegen Bild", "Die Pieptöne sind nicht zu finden")


def fortsetzen() -> None:
    m, name = Mitschrift("fortsetzen"), "Aufnahme geht nach einem Absturz von FFmpeg weiter"
    feld: Optional[Prueffeld] = None
    try:
        if not m.starte("Zweiter Pufferstart"):
            return
        feld = Prueffeld()  # auch `gfxcapture` braucht Bewegung
        schritt("lange Aufnahme beginnen")
        m.motor.aufnahme_umschalten()
        if not warte(5, lambda: m.zustand().get("aufnahme_seit"), feld.male):
            punkt(FEHLER, name, "Die Aufnahme beginnt nicht")
            return
        # erst nach zehn Sekunden: Endet FFmpeg früher, gibt der Motor dem Bildweg die Schuld und nimmt einen anderen
        warte(strom.KURZ + 0.5 - (time.monotonic() - m.motor._gestartet), nebenbei=feld.male)
        schritt("FFmpeg hart beenden")
        prozess, gekillt = m.motor._prozess, time.monotonic()
        if prozess is None:
            punkt(FEHLER, name, "FFmpeg lief schon nicht mehr")
            return
        prozess.kill()

        def weiter() -> bool:
            z = m.zustand()
            return m.motor._prozess not in (None, prozess) and z.get("puffer") == "laeuft" and not z.get("stockt")
        if not warte(20, weiter, feld.male):
            punkt(FEHLER, name, f"nach {time.monotonic() - gekillt:.0f} s läuft sie noch nicht wieder")
            return
        pause = time.monotonic() - gekillt
        warte(3, nebenbei=feld.male)
        schritt("Aufnahme speichern")
        gestoppt = time.monotonic()
        m.motor.aufnahme_umschalten()
        warte(12, lambda: m.nach(gestoppt, "gespeichert", "gescheitert"), feld.male)
        warte(0.5)  # mehrere Teile kommen kurz hintereinander
        dateien = [Path(d["pfad"]) for _, _, d in m.nach(gestoppt, "gespeichert")]
        if not dateien:
            punkt(FEHLER, name, "nichts gespeichert")
            return
        dauer = sum((Bibliothek._lies_angaben(p) or (0.0,))[0] for p in dateien)
        schritt("Aufnahme prüfen")
        maengel = 0
        for p in dateien:
            lauf = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(p), "-f", "null", "-"], capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=max(1.0, rest() - 2), **OHNE_FENSTER)
            maengel += len(lauf.stderr.splitlines()) + (lauf.returncode != 0)
        gut = len(dateien) == 1 and dauer > 9 and not maengel
        punkt(GUT if gut else AUFFAELLIG, name, f"nach {zahl(pause)} s mit {m.motor._strom.weg}, {len(dateien)} Datei(en), "
              f"zusammen {zahl(dauer)} s, {maengel} Fehler beim Lesen")
    finally:
        if feld:
            feld.zerstoere()
        m.motor.beende()
        m.melde_fehler()


class _Stummes:
    """Ein Tongerät, auf dem nichts spielt. Dann füllt `Tonquelle` die Pipe wie im Alltag selbst mit Stille."""

    def ist_noch_richtig(self, *_: object) -> bool:
        return True

    def pakete(self) -> list[Any]:
        return []

    def schliesse(self) -> None:
        pass


class Groessen:
    """Nennt die Ordnerliste ein eben geschlossenes Stück gleich mit der richtigen Größe? `aufnahme.groessen` verlässt sich darauf.

    NTFS führt die Größe an zwei Stellen und schreibt sie in die Liste erst beim Schließen. Wer eine Datei öffnet, bringt sie dort in Ordnung,
    deshalb fragt hier bis zum Ende niemand die Stücke selbst.
    """

    def __init__(self) -> None:
        self.gesehen: dict[Path, list[tuple[float, int]]] = {}  # je Stück: ab wann welche Größe in der Liste stand, ab dem Augenblick, in dem es fertig war
        self.laufend: list[tuple[int, int]] = []  # (Größe in der Liste, wirkliche) von Stücken, an denen FFmpeg noch schrieb
        self._naechster = 0.0

    @staticmethod
    def _liste(ordner: Path) -> dict[Path, int]:
        with os.scandir(ordner) as inhalt:
            alle = {ordner / e.name: e.stat().st_size for e in inhalt}  # unter Windows aus der Liste, ohne die Datei zu öffnen
        return {p: alle[p] for p in aufnahme.stuecke(ordner) if p in alle}

    def schau(self, ordner: Path) -> None:
        jetzt = time.monotonic()
        if jetzt < self._naechster:
            return
        self._naechster = jetzt + BLICKE
        for stueck, groesse in list(self._liste(ordner).items())[:-1]:
            bisher = self.gesehen.setdefault(stueck, [])
            if not bisher or bisher[-1][1] != groesse:
                bisher.append((jetzt, groesse))

    def miss_laufendes(self, ordner: Path) -> None:
        liste = list(self._liste(ordner).items())
        if liste:
            self.laufend.append((liste[-1][1], _wirklich(liste[-1][0])))

    def werte_aus(self) -> list[tuple[int, Optional[float]]]:
        """Je fertigem Stück: um so viele Bytes lag die Liste zuerst daneben, und nach so vielen Sekunden stimmte sie (None: nie)."""
        return [beurteile_groesse(verlauf, _wirklich(stueck)) for stueck, verlauf in self.gesehen.items() if stueck.is_file()]


def _wirklich(datei: Path) -> int:
    with open(datei, "rb") as f:
        return f.seek(0, os.SEEK_END)


def beurteile_groesse(verlauf: Sequence[tuple[float, int]], wahr: int) -> tuple[int, Optional[float]]:
    ab = verlauf[0][0]
    return verlauf[0][1] - wahr, verlauf[-1][0] - ab if verlauf[-1][1] == wahr else None


def urteil_groessen(stuecke: Sequence[tuple[int, Optional[float]]], system: str) -> tuple[str, str, str]:
    name = "Größe fertiger Stücke in der Ordnerliste"
    if not stuecke:
        return ENTFAELLT, name, "kein Stück gesehen"
    falsch = [s for s in stuecke if s[0]]
    if not falsch:
        return GUT, name, f"bei allen {len(stuecke)} sofort richtig ({system})"
    nie, spaet = sum(d is None for _, d in falsch), [d for _, d in falsch if d is not None]
    return AUFFAELLIG, name, (f"bei {len(falsch)} von {len(stuecke)} zuerst falsch, bis zu {max(abs(b) for b, _ in falsch) / 1000:.0f} kB daneben ({system})"
                              + (f"; richtig nach höchstens {zahl(max(spaet), 2)} s" if spaet else "") + (f"; bei {nie} bis zum Ende falsch" if nie else ""))


def _dateisystem(ordner: Path) -> str:
    name = ctypes.create_unicode_buffer(64)
    return name.value if _GetVolumeInformationW(ordner.anchor, None, 0, None, None, None, name, 64) else "unbekanntes Dateisystem"


@dataclass
class Fall:
    folge: bildfolge.Folge
    malen: bildfolge.Malen
    weg: str
    zusatz: str = ""  # was sonst noch dazu zu sagen ist


# Name, Einstellungen, und ob die Tongeräte stumm bleiben: Stille liefert `Tonquelle` am spätesten. Der erste ist der Maßstab.
FAELLE: tuple[tuple[str, dict[str, Any], bool], ...] = (
    ("ohne Ton", {}, True),
    ("mit Computerton", {"ton": True}, False),
    ("mit Computerton und eigener Mikrofonspur", {"ton": True, "mikrofon": True}, False),
    ("mit Stille als Computerton", {"ton": True}, True),
    ("mit Stille und eigener Mikrofonspur", {"ton": True, "mikrofon": True}, True),
    ("bei 720p mit Stille als Computerton", {"ton": True, "aufloesung": "720"}, True))


def spurlage(erstes: bytes, letztes: bytes) -> str:
    """Wie die Tonspuren zum Bild liegen. Bliebe beim Schreiben etwas vom Vorsprung des Tons übrig, stünde es hier."""
    def abstand(zeiten: Mapping[int, int]) -> dict[int, float]:
        bild, halb = zeiten.get(aufnahme._TS_BILD), aufnahme._UMLAUF // 2
        return {s: ((z - bild + halb) % aufnahme._UMLAUF - halb) / 90 for s, z in zeiten.items() if s != aufnahme._TS_BILD} if bild is not None else {}
    vorn, hinten = abstand(aufnahme.anfaenge(erstes)), abstand(aufnahme.enden(letztes))
    if not hinten:
        return "keine Tonspur"
    return (f"{len(hinten)} Tonspur{'en' if len(hinten) > 1 else ''}, Beginn gegen Bild " + "/".join(f"{ms:+.0f}" for ms in vorn.values())
            + " ms, Ende gegen Bild " + "/".join(f"{ms:+.0f}" for ms in hinten.values()) + " ms")


def _lauf(s: strom.Strom, q: Windowsflaeche, e: dict[str, Any], name: str, stumm: bool, wache: Groessen) -> Fall:
    """Nimmt einige Sekunden mit genau dem Befehl des Puffers auf und liest nur das Muster des Prüffelds heraus."""
    schritt(f"Bildfolge {name}")
    strom.Tonquelle = functools.partial(ton.Tonquelle, oeffne=lambda *_: _Stummes()) if stumm else ton.Tonquelle  # type: ignore[misc,assignment,arg-type]
    s._waehle(e, q)  # die Probe vorher, damit sie das Malen nicht aufhält
    ordner = ORDNER / f"vergleich-{uuid.uuid4().hex[:8]}"
    ordner.mkdir()
    feld = Prueffeld()

    def takt() -> None:
        feld.male()
        wache.schau(ordner)
    try:
        prozess = s.starte(e, q, ordner)
        try:
            warte(8, lambda: aufnahme.stuecke(ordner) or prozess.poll() is not None, feld.male)
            warte(VERGLEICH, lambda: prozess.poll() is not None, takt)
            zu_frueh = prozess.poll() is not None or not aufnahme.stuecke(ordner)
            taub = [("Computerton", "Mikrofon")[t.art] for t in s._ton if not t.gehoert and not stumm]
            wache.miss_laufendes(ordner)
        finally:
            s.stoppe(prozess, 3.0)
    finally:
        feld.zerstoere()
    if zu_frueh:
        meldung = (ordner / "ffmpeg.log").read_text("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"keine Aufnahme mit {s.weg}: {' / '.join(meldung[:3])[:300]}")
    alles, teile = ordner / "alles.ts", aufnahme.stuecke(ordner)
    with open(alles, "wb") as datei:
        for stueck in teile:
            datei.write(stueck.read_bytes())
    mass = aufnahme.zielmass(q, e["aufloesung"]) or (q.breite, q.hoehe)
    x, breite = (round(wert * mass[0] / q.breite) for wert in (feld.x, BREITE))
    y, hoehe = (round(wert * mass[1] / q.hoehe) for wert in (feld.y, HOEHE))
    folge = bildfolge.werte_aus(lies_muster(alles, [(x, y, breite, hoehe)])[0], feld.malen, ANLAUF)
    zeile(f"{name}, {s.weg}: {folge.text()}" + (f"; {spurlage(teile[0].read_bytes(), teile[-1].read_bytes())}" if e["ton"] or e["mikrofon"] else ""))
    alles.unlink()
    if folge.bilder < VERGLEICH * 60 / 2:
        raise RuntimeError(f"zu wenige Bilder für ein Urteil: {folge.text()}")
    return Fall(folge, feld.malen, str(s.weg), f"; vom Gerät kam nichts: {', '.join(taub)}" if taub else "")


def urteil_vergleich(faelle: Mapping[str, Fall]) -> tuple[str, str, str]:
    """Hält der Ton das Bild an? Der erste Fall ist der ohne Ton."""
    name = "Bild ohne und mit Ton"
    massstab = faelle.get(FAELLE[0][0])
    # 720p läuft über einen anderen Weg und hat seinen eigenen Punkt
    mit = {n: f for n, f in faelle.items() if f is not massstab and "720p" not in n}
    if massstab is None or not mit:
        return ENTFAELLT, name, "nicht zu vergleichen, ein Lauf fehlt"
    text = "; ".join(f"{n} {zahl(f.folge.anteil() * 100)} % doppelt, {f.folge.spruenge} Sprünge, längster Stillstand {f.folge.laengster}"
                     for n, f in {FAELLE[0][0]: massstab, **mit}.items())
    if any(f.weg != massstab.weg for f in mit.values()):
        return AUFFAELLIG, name, f"nicht zu vergleichen, die Wege wechselten: {text}"
    if any(f.folge.hindernis(f.malen) for f in (massstab, *mit.values())):
        return AUFFAELLIG, name, f"nicht zu beurteilen, das Prüffeld war gestört: {text}"
    schlecht = [n for n, f in mit.items() if not f.folge.fluessig()]
    if not massstab.folge.fluessig():
        return AUFFAELLIG, name, f"auch ohne Ton nicht flüssig: {text}"
    return (AUFFAELLIG, name, f"der Ton hält das Bild an ({', '.join(schlecht)}): {text}") if schlecht else (GUT, name, text)


def vergleich() -> None:
    """Derselbe Weg ohne Ton, mit echtem Ton, mit eigener Mikrofonspur und mit Stille. Nebenbei die Größen in der Ordnerliste."""
    q, s, wache, faelle = _quelle(), strom.Strom(), Groessen(), dict[str, Fall]()

    def einer(name: str, werte: dict[str, Any], stumm: bool) -> None:
        faelle[name] = f = _lauf(s, q, {**VORGABEN, "ton": False, "mikrofon": False, **werte}, name, stumm, wache)
        _melde_folge(f"Bildfolge {name}", f.folge, f.malen, f"; {f.weg}{f.zusatz}")
    with Leiser():
        for name, werte, stumm in FAELLE:
            if werte.get("aufloesung") and aufnahme.zielmass(q, werte["aufloesung"]) is None:
                punkt(ENTFAELLT, f"Bildfolge {name}", "der Bildschirm ist nicht größer")
            elif rest() < 11:
                punkt(ENTFAELLT, f"Bildfolge {name}", "die Zeit reicht nicht")
            else:
                versuche(f"Bildfolge {name}", lambda: einer(name, werte, stumm))
    punkt(*urteil_vergleich(faelle))

    def groessen() -> None:
        punkt(*urteil_groessen(wache.werte_aus(), _dateisystem(ORDNER)))
        zeile("Zum Vergleich Stücke, an denen FFmpeg noch schrieb, Liste und wirklich in kB: "
              + ", ".join(f"{liste / 1000:.0f}/{wahr / 1000:.0f}" for liste, wahr in wache.laufend))
    versuche("Größe fertiger Stücke in der Ordnerliste", groessen)


# Umwandeln

class Festgelegt(umwandler.Umwandler):
    """Nimmt genau den genannten Encoder und zählt, wie oft er ansetzen musste."""

    def __init__(self, karte: Optional[str], melde: Callable[[str, dict], None]) -> None:
        self.karte, self.laeufe, self.gescheitert = karte, [], []  # type: ignore[var-annotated]
        super().__init__(melde)

    def _karte(self, a: umwandler.Auftrag) -> str:
        return super()._karte(a) if self.karte is None else self.karte

    def _karte_scheitert(self, karte: str) -> None:
        self.gescheitert.append(karte)

    def _ffmpeg(self, a: umwandler.Auftrag, argumente: list[str], *mehr: Any) -> None:
        self.laeufe += [k for k in (*KARTEN, "libx264") if k in argumente and argumente[-1:] != ["-"]]  # der erste von zwei Durchgängen endet auf „-“
        super()._ffmpeg(a, argumente, *mehr)


def _wandle(karte: Optional[str], quelle: Path, name: str, standbild: bool = False, **werte: Any) -> tuple[Optional[Path], float, Festgelegt]:
    """(Ergebnis, Sekunden, Umwandler)"""
    antwort: list[tuple[str, dict[str, Any]]] = []
    u = Festgelegt(karte, lambda art, d: antwort.append((art, d)) if art != "laeuft" else None)
    auftrag = umwandler.Auftrag("1", quelle, ORDNER / "umgewandelt", name, "mp4", **werte)
    beginn = time.monotonic()
    (u.halte_fest if standbild else u.starte)(auftrag)
    fertig = warte(rest() - 3, lambda: bool(antwort))
    dauer = time.monotonic() - beginn
    if not fertig:
        zeile(f"{name}: nach {zahl(dauer)} s abgebrochen, die Zeit reicht nicht")
        u.brich_ab("1")
        return None, dauer, u
    u.beende()
    art, daten = antwort[0]
    if art != "fertig":
        zeile(f"{name}: {art} {daten.get('text', '')}")
        return None, dauer, u
    return Path(daten["pfad"]), dauer, u


def umwandeln() -> None:
    schritt("Testvideo erzeugen")
    quelle = ORDNER / "quelle.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=60:d=6,noise=alls=25:allf=t",
                    "-f", "lavfi", "-i", "sine=f=440:r=48000:d=6", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(quelle)], check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=max(1.0, rest() - 2), **OHNE_FENSTER)
    zeile(f"Testvideo: 6 s, 1280x720, 60 Bilder je Sekunde, {zahl(quelle.stat().st_size / 1e6)} MB")

    def mit(karte: str, encoder: str, name: str) -> None:
        for groesse in (0, 10):
            was = f"Umwandeln mit {name}" + (f", höchstens {groesse} MB" if groesse else "")
            if rest() < 5:
                punkt(ENTFAELLT, was, "die Zeit reicht nicht")
                continue
            schritt(was)
            # „klein“ verhindert ohne Grenze das bloße Kopieren
            pfad, dauer, u = _wandle(karte, quelle, f"{encoder}-{groesse}", qualitaet="mittel" if groesse else "klein", groesse=groesse)
            if pfad is None:
                punkt(FEHLER if rest() > 4 else AUFFAELLIG, was, "nicht gelungen" if rest() > 4 else f"nach {zahl(dauer)} s noch nicht fertig")
                continue
            mb, anlaeufe = pfad.stat().st_size / 1e6, len(u.laeufe)
            text = f"{zahl(dauer)} s, {zahl(mb, 2)} MB" + (f", {anlaeufe}. Anlauf" if groesse else "")
            if groesse and mb > groesse:
                punkt(FEHLER, was, f"zu groß: {text}")
            elif u.gescheitert or set(u.laeufe) != {encoder}:
                punkt(FEHLER, was, f"der Encoder versagte, fertig wurde es mit {u.laeufe[-1] if u.laeufe else '?'}: {text}")
            else:
                punkt(GUT if anlaeufe == 1 and (not groesse or mb > groesse * 0.75) else AUFFAELLIG, was, text)

    def bearbeiten() -> None:
        schritt("Stücke, Tempo und Standbild")
        pfad, dauer, _ = _wandle(None, quelle, "stuecke", stuecke=((0.5, 1.5), (3.0, 4.5)), tempo=1.5)
        info = umwandler.lies(pfad) if pfad else None
        if info is None:
            punkt(FEHLER, "Stücke und Tempo", "nicht gelungen")
        else:
            passt = abs(info["dauer"] - 2.5 / 1.5) < 0.06 and info["ton"]
            punkt(GUT if passt else FEHLER, "Stücke und Tempo", f"{zahl(dauer)} s, Ergebnis {zahl(info['dauer'], 2)} s statt {zahl(2.5 / 1.5, 2)} s lang, "
                  f"{'mit' if info['ton'] else 'ohne'} Ton")
        bild, dauer, _ = _wandle(None, quelle, "bild", True, anfang=2.0)
        kopf = bild.read_bytes()[:24] if bild else b""
        mass = f"{int.from_bytes(kopf[16:20], 'big')}x{int.from_bytes(kopf[20:24], 'big')}"
        punkt(GUT if kopf[:4] == b"\x89PNG" and mass == "1280x720" else FEHLER, "Standbild", f"{zahl(dauer)} s, {mass}" if bild else "nicht gelungen")

    for encoder, name in KARTEN.items():
        karte = encoder.removeprefix("h264_")
        if aufnahme.nvenc_da() if karte == "nvenc" else umwandler._karte_taugt(karte):
            versuche(f"Umwandeln mit {name}", lambda: mit(karte, encoder, name))
        else:
            punkt(ENTFAELLT, f"Umwandeln mit {name}", "auf diesem Rechner nicht vorhanden")
    versuche("Stücke, Tempo und Standbild", bearbeiten)
    versuche("Umwandeln mit dem Prozessor", lambda: mit("", "libx264", "dem Prozessor"))


def qualitaet() -> None:
    """Wie groß und wie gut ist jede Stufe? Am künstlichen Bild nur untereinander zu vergleichen."""
    kodierer = strom.finde_kodierer()
    quelle = ["-f", "lavfi", "-i", QUALITAETSBILD]

    def stufe(encoder: str, wahl: str) -> Optional[tuple[float, float, float]]:
        """(Mbit/s, Abstand zum Original in dB, Sekunden zum Kodieren)"""
        schritt(f"Qualität {wahl} mit {encoder}")
        ziel = ORDNER / f"qualitaet-{encoder}-{wahl}.mp4"
        beginn = time.monotonic()
        fehler = strom._probiere(strom.FFMPEG + ["-nostdin", "-y"] + quelle + ["-vf", "format=bgr0"] + aufnahme.kodieren(encoder, 60, wahl) + [str(ziel)])
        dauer = time.monotonic() - beginn
        if fehler:
            zeile(f"{encoder} {wahl}: {fehler[:300]}")
            return None
        # nur die Helligkeit: Was die Farben beim Umrechnen verlieren, ist bei jeder Stufe gleich
        lauf = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(ziel), *quelle, "-lavfi",
                               "[0:v]format=yuv420p[a];[1:v]format=yuv420p[b];[a][b]psnr", "-f", "null", "-"],
                              capture_output=True, stdin=subprocess.DEVNULL, timeout=max(1.0, rest() - 1), **OHNE_FENSTER)
        treffer = re.search(rb"PSNR y:([\d.]+)", lauf.stderr)
        return (ziel.stat().st_size * 8 / 1e6 / QUALITAETSDAUER, float(treffer[1]), dauer) if treffer else None

    werte = {}
    for encoder, wahl in [(kodierer, q) for q in ("klein", "mittel", "hoch")] + ([("libx264", "mittel")] if kodierer != "libx264" else []):
        if rest() < 6:
            zeile(f"{encoder} {wahl}: nicht geprüft, die Zeit reicht nicht")
            break
        ergebnis = versuche(f"Qualität {wahl}", lambda: stufe(encoder, wahl))
        if ergebnis:
            werte[encoder, wahl] = ergebnis
            zeile(f"{KARTEN.get(encoder, 'Prozessor')}, {wahl}: {zahl(ergebnis[0])} Mbit/s, PSNR {zahl(ergebnis[1])} dB, {QUALITAETSDAUER} s Bild in "
                  f"{zahl(ergebnis[2], 2)} s kodiert")
    punkt(*urteil_qualitaet(KARTEN.get(kodierer, "Prozessor"), {wahl: w_ for (encoder, wahl), w_ in werte.items() if encoder == kodierer}))


def urteil_qualitaet(encoder: str, stufen: Mapping[str, tuple[float, float, float]]) -> tuple[str, str, str]:
    name = "Qualitätsstufen"
    if len(stufen) < 3:
        return AUFFAELLIG, name, f"nur {len(stufen)} von 3 gemessen"
    reihe = [stufen[n] for n in ("klein", "mittel", "hoch")]
    steigt = all(a[0] < b[0] and a[1] < b[1] for a, b in zip(reihe, reihe[1:]))
    return GUT if steigt else AUFFAELLIG, name, (f"{encoder}, 1920x1080 mit künstlichem Bild: " + ", ".join(
        f"{n} {zahl(s[0])} Mbit/s ({zahl(s[1])} dB)" for n, s in stufen.items()) + ("" if steigt else "; eine höhere Stufe ist nicht größer und besser"))


# Das ganze Programm

# Zuerst nur das Programm laden, wie beim echten Start; erst danach kommt dieses Modul dazu
BEGLEITER = ("import sys, time; a = time.monotonic(); sys.path[:0] = [{wurzel!r}, {tools!r}]; from clipping.windows import programm; "
             "b = time.monotonic(); import windows_proben; windows_proben.begleite(a, b)")
MARKEN = {"tasten": "Tasten", "symbol": "Symbol", "puffer": "Puffer", "seite": "Seite"}
STUFEN = ("mit Puffer ohne Ton", "mit Computerton und Mikrofon", "im Leerlauf, Puffer pausiert")
PROBETASTE, PROBETASTE_VK = "F24", 0x87  # hat kaum eine Tastatur


def begleite(beginn: float, geladen: float) -> None:
    """Läuft im Prozess des Programms: startet es wie beim Anmelden, merkt sich, wann was bereit war, misst die Last und beendet es wieder."""
    marken = {"python": beginn, "module": geladen, "begleiter": time.monotonic() - geladen}

    def merke(name: str) -> None:
        marken.setdefault(name, time.monotonic())

    class Hauptfenster(programm.Hauptfenster):  # type: ignore[name-defined,misc]
        def __init__(self, schleife: Schleife, bei_nachricht: Callable[[str, dict], None], symbol: Any) -> None:
            def nachricht(typ: str, daten: dict) -> None:
                if typ == "bereit":
                    merke("seite")
                bei_nachricht(typ, daten)
            merke("fenster_beginn")
            super().__init__(schleife, nachricht, symbol)
            merke("fenster")

    class Tasten_(programm.Tasten):  # type: ignore[name-defined,misc]
        def belege(self, tasten: dict[str, str]) -> dict[str, Optional[str]]:
            ergebnis = super().belege(tasten)
            merke("tasten")
            return ergebnis

    class Leiste_(programm.Leiste):  # type: ignore[name-defined,misc]
        def zeige(self) -> None:
            super().zeige()
            if self.da:
                merke("symbol")

    class Programm(programm.Programm):  # type: ignore[name-defined,misc]
        def starte(self, leise: bool = False) -> None:
            super().starte(leise)
            threading.Thread(target=_miss_programm, args=(self, marken), daemon=True).start()

        def ereignis(self, art: str, daten: dict[str, Any]) -> None:
            if art == "zustand" and daten["puffer"] == "laeuft":
                merke("puffer")
            elif art == "gespeichert":
                merke("clip")
            super().ereignis(art, daten)

        def taste_gedrueckt(self, name: str, zeit: float) -> None:
            merke("angekommen")
            super().taste_gedrueckt(name, zeit)
    programm.Hauptfenster, programm.Tasten, programm.Leiste, programm.Programm = Hauptfenster, Tasten_, Leiste_, Programm  # type: ignore[misc]
    programm.dialoge.meldung = lambda text, *_: _sende("dialog", text)  # type: ignore[assignment]  # ein Dialog wartete ewig auf einen Klick
    programm.starte()
    _sende("ende", "")
    sys.stdout.flush()
    os._exit(0)


def _bis(bedingung: Callable[[], Any], sekunden: float) -> bool:
    """Wie `warte`, aber für einen Thread ohne eigene Fenster."""
    ende = time.monotonic() + sekunden
    while not bedingung() and time.monotonic() < ende:
        time.sleep(0.02)
    return bool(bedingung())


def _miss_programm(p: Any, marken: dict[str, float]) -> None:
    def stufe(name: str) -> None:
        _sende("schritt", f"Rechenlast {name}")
        time.sleep(1)  # was der Wechsel selbst kostet, zählt nicht
        familie = eigene_prozesse(prozesse(), os.getpid())
        vorher, beginn = verbrauch(familie), time.monotonic()
        time.sleep(MESSZEIT)
        nachher = verbrauch(familie)
        werte = last(vorher, nachher, familie, time.monotonic() - beginn)
        speicher = {art: sum(b for n, (_, b) in nachher.items() if familie[n] == art) for art in werte}
        _sende("stufe", name, last=werte, speicher=speicher, anzahl={art: list(familie.values()).count(art) for art in werte})

    def zustand(name: str) -> bool:
        return (p._zustand or {}).get("puffer") == name

    def alle(namen: Mapping[str, Any]) -> None:
        for name, wert in namen.items():
            p.setze(name, wert)
    try:
        _bis(lambda: all(m in marken for m in MARKEN), 15)
        f = p.motor._flaeche
        _sende("start", "", marken=dict(marken), weg=str(p.motor._strom.weg), konflikt=p.konflikte.get("taste_clip") or "",
               flaeche=[f.x, f.y, f.breite, f.hoehe] if f else [])
        stufe(STUFEN[0])
        alt = p.motor._prozess
        p.im_hauptthread(alle, {"ton": True, "mikrofon": True})
        _bis(lambda: p.motor._prozess not in (None, alt) and len(p.motor._strom._ton) == 2 and p.motor._ordner and len(aufnahme.stuecke(p.motor._ordner)) > 1, 8)
        stufe(STUFEN[1])
        if not p.konflikte.get("taste_clip"):  # sonst bekäme ein anderes Programm den Druck
            _sende("schritt", "Taste drücken")
            messung = Path(p.messung)
            gedrueckt = time.monotonic()
            _keybd_event(PROBETASTE_VK, 0, 0, 0)
            _keybd_event(PROBETASTE_VK, 0, 2, 0)  # KEYEVENTF_KEYUP
            gezeigt = _bis(lambda: messung.is_file() and messung.stat().st_size, 6)
            _sende("taste", "", werte={n: marken[n] - gedrueckt for n in ("angekommen", "clip") if n in marken}
                   | ({"fenster": float(messung.read_text("utf-8").split()[0])} if gezeigt else {}))
        p.motor.pause(True)
        _bis(lambda: zustand("pausiert") and p.motor._prozess is None, 4)
        stufe(STUFEN[2])
    except Exception as fehler:
        _sende("dialog", f"{type(fehler).__name__}: {fehler}")
    finally:
        _sende("schritt", "Programm beenden")
        p.im_hauptthread(p.beende)


def programm_() -> None:
    """Das echte Programm in einem eigenen Prozess, mit eigenen Einstellungen und ohne Hauptfenster, wie beim Anmelden."""
    e = Einstellungen(pfade.einstellungsdatei())
    for name, wert in (("ton", False), ("mikrofon", False), ("kopieren", False), ("laenge", 15), ("taste_clip", PROBETASTE), ("taste_aufnahme", "F23"),
                       ("ordner", str(ORDNER / "programm" / "clips"))):
        if not e.setze(name, wert):
            raise RuntimeError(f"Einstellung {name} abgelehnt")
    frisch = not pfade.webdaten().is_dir()  # dann legt WebView2 erst sein Profil an, wie beim allerersten Start
    befehl = [sys.executable, "-c", BEGLEITER.format(wurzel=str(WURZEL), tools=str(Path(__file__).resolve().parent)), "--leise"]
    umgebung = {**os.environ, "CLIPSEL_MESSUNG": str(ORDNER / "messung.txt")}
    schritt("Programm starten")
    nachrichten: list[dict[str, Any]] = []
    with Leiser(), open(ORDNER / "begleiter.log", "wb") as fehlerausgabe:
        beginn = time.monotonic()
        prozess = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=fehlerausgabe, env=umgebung, **OHNE_FENSTER)

        def lies() -> None:
            assert prozess.stdout is not None
            for roh in prozess.stdout:
                try:
                    n = json.loads(roh)
                except ValueError:
                    continue
                if n["art"] == "schritt":
                    schritt(n["text"])
                else:
                    nachrichten.append(n)
        leser = threading.Thread(target=lies, daemon=True)
        leser.start()
        ordentlich = warte(rest() - 3, lambda: prozess.poll() is not None)
        if not ordentlich:
            prozess.kill()  # was es selbst gestartet hat, endet mit dem Auftragsobjekt dieses Abschnitts
        leser.join(1)
    for stand, name, text in urteil_programm(nachrichten, beginn, frisch):
        punkt(stand, name, text)
    if not ordentlich:
        punkt(FEHLER, "Programm beenden", "es lief noch, als die Zeit um war")
    elif not any(n["art"] == "ende" for n in nachrichten):
        punkt(FEHLER, "Programm beenden", f"abgestürzt mit Code 0x{(prozess.returncode or 0) & 0xFFFFFFFF:X}")
        for z in (ORDNER / "begleiter.log").read_text("utf-8", "replace").strip().splitlines()[-6:]:
            zeile(z)
    if pfade.protokoll().is_file():
        for z in [z for z in pfade.protokoll().read_text("utf-8", "replace").splitlines() if re.search(" (WARNING|ERROR|CRITICAL) ", z)][:8]:
            zeile(f"Protokoll: {z[24:300]}")  # ohne Datum


def urteil_programm(nachrichten: Sequence[Mapping[str, Any]], beginn: float, frisch: bool) -> list[tuple[str, str, str]]:
    """Aus dem, was `begleite` gemeldet hat, die Punkte des Berichts. Einzelheiten gehen gleich hinaus."""
    punkte = [(FEHLER, "Programm", n["text"]) for n in nachrichten if n["art"] == "dialog"]
    start = next((n for n in nachrichten if n["art"] == "start"), None)
    if start is None:
        return punkte or [(FEHLER, "Programmstart", "das Programm hat sich nicht gemeldet")]
    m = start["marken"]
    # Das Laden der Messung selbst gehört nicht zum Start
    nach = {n: m[n] - beginn - m["begleiter"] for n in MARKEN if n in m}
    fehlt = [text for n, text in MARKEN.items() if n not in nach]
    text = ", ".join(f"{MARKEN[n]} nach {zahl(z, 2)} s" for n, z in sorted(nach.items(), key=lambda p: p[1]))
    punkte.append((FEHLER if fehlt else GUT if max(nach.values()) < 5 else AUFFAELLIG, "Programmstart", text + (f"; nie: {', '.join(fehlt)}" if fehlt else "")))
    zeile(f"Vom Start bis Python {zahl(m['python'] - beginn, 2)} s, Module laden {zahl(m['module'] - m['python'], 2)} s"
          + (", das Profil von WebView2 war neu" if frisch else ""))
    if start["flaeche"]:
        x, y, b, h = start["flaeche"]
        zeile(f"Aufgenommen wird mit den Vorgaben {b}x{h} ab {x},{y} über {start['weg']}")
    stufen = {n["text"]: n for n in nachrichten if n["art"] == "stufe"}
    erste = stufen.get(STUFEN[0])
    if erste and "fenster" in m and "fenster_beginn" in m:
        web, eigen = (erste["speicher"][art] / 2 ** 20 for art in ("WebView2", "Clipsel"))
        bis = f", seine Seite ist {zahl(m['seite'] - m['fenster_beginn'], 2)} s nach dessen Beginn da" if "seite" in m else ""
        punkte.append((GUT if erste["anzahl"]["WebView2"] else AUFFAELLIG, "Anteil von WebView2", f"{web:.0f} MB in {erste['anzahl']['WebView2']} Prozessen, dazu Clipsel {eigen:.0f} MB "
                       f"({web / max(1.0, web + eigen) * 100:.0f} % des zugesagten Speichers ohne FFmpeg); das Anlegen des Fensters hält den Start "
                       f"{zahl(m['fenster'] - m['fenster_beginn'], 2)} s auf{bis}"))
    if stufen:
        hoechste = max(n["last"]["Clipsel"] + n["last"]["WebView2"] for n in stufen.values())
        punkte.append((GUT if hoechste < 10 and len(stufen) == len(STUFEN) else AUFFAELLIG, "Rechenlast in Prozent eines Kerns", "; ".join(
            f"{name}: Clipsel {zahl(n['last']['Clipsel'])}, WebView2 {zahl(n['last']['WebView2'])}, FFmpeg {zahl(n['last']['FFmpeg'])}" for name, n in stufen.items())))
        for name, n in stufen.items():
            zeile(f"Zugesagter Speicher {name}: " + ", ".join(f"{art} {b / 2 ** 20:.0f} MB" for art, b in n["speicher"].items()))
    taste = next((n["werte"] for n in nachrichten if n["art"] == "taste"), None)
    name = "Von der Taste bis zum Clip"
    if start["konflikt"]:
        punkte.append((ENTFAELLT, name, f"die Probetaste ist nicht frei: {start['konflikt']}"))
    elif taste is None or "angekommen" not in taste:
        punkte.append((AUFFAELLIG, name, "der Druck kam nicht an, vielleicht ist ein Programm mit Administratorrechten vorn"))
    else:
        teile = [f"Clipsel merkt sie nach {taste['angekommen'] * 1000:.0f} ms"]
        teile += [f"{was} nach {zahl(taste[n], 2)} s" for n, was in (("clip", "fertige Datei"), ("fenster", "Clip-Fenster")) if n in taste]
        punkte.append((GUT if taste.get("fenster", 9) < 2 else AUFFAELLIG, name, ", ".join(teile)))
    return punkte


# Die Seite

def seite() -> None:
    from clipping.windows.hauptfenster import Hauptfenster, WebView2Fehlt

    sprache.stelle("de")
    schleife, spur, beginn = Testschleife(), dict[str, float](), time.monotonic()
    schritt("Fenster öffnen")
    try:
        f = Hauptfenster(schleife, lambda typ, _: spur.setdefault(typ, time.monotonic()), programm.SYMBOL)
    except WebView2Fehlt as fehler:
        punkt(FEHLER, "WebView2", f"{fehler}")
        schleife.zerstoere()
        return

    def frage(skript: str) -> Any:
        """Ein Wert aus der Seite; None, wenn sie nicht antwortet."""
        antwort: list[str] = []
        if f._webview:
            f._webview.fuehre(skript, lambda _, text: antwort.append(text))
        return json.loads(antwort[0]) if warte(3, lambda: bool(antwort)) and antwort[0] else None

    def bis(skript: str, sekunden: float) -> bool:
        """Fragt, bis der Ausdruck wahr ist."""
        ende = time.monotonic() + sekunden
        while time.monotonic() < ende and rest() > 2:
            if frage(skript):
                return True
            warte(0.1)
        return False

    try:
        f.zeige()
        if not warte(15, lambda: "bereit" in spur):
            punkt(FEHLER, "WebView2", f"Fassung {f._webview.version if f._webview else '?'}, die Seite meldet sich nicht")
            return
        dauer = spur["bereit"] - beginn
        punkt(GUT if dauer < 5 else AUFFAELLIG, "WebView2", f"Fassung {f._webview.version if f._webview else '?'}, Seite bereit nach {zahl(dauer)} s")
        versuche("Fensterlage", lambda: _fensterlage(f, frage))
        versuche("Taskleisten-Kennung am Fenster", lambda: _fensterkennung(f.hwnd))
        clip = _probeclip()
        if clip is None:
            punkt(ENTFAELLT, "Video und Bildstreifen", "es gibt keine Aufnahme")
        else:
            versuche("Video und Bildstreifen", lambda: _video(f, Path(clip["pfad"]), frage, bis))
        schritt("Sprache wechseln")
        spur.clear()
        sprache.stelle("en")
        f.neue_sprache()
        da = warte(8, lambda: "bereit" in spur)
        werte = frage("[document.documentElement.lang, document.getElementById('e-titel').textContent]") if da else None
        punkt(GUT if werte == ["en", "Settings"] else FEHLER, "Sprachwechsel", "Englisch nach dem Neuladen" if werte == ["en", "Settings"]
              else "die Seite meldet sich danach nicht" if not da else f"Seite sagt {werte}")
    finally:
        schritt("Fenster schließen")
        f.schliesse()
        schleife.zerstoere()


def _lage(hwnd: int) -> tuple[int, int, int, int]:
    r = w.RECT()
    _GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _fensterlage(f: Any, frage: Callable[[str], Any]) -> None:
    schritt("Fensterlage")
    dpi, dichte = _GetDpiForWindow(f.hwnd), frage("window.devicePixelRatio")
    x, y, b, h = _lage(f.hwnd)
    rand = 16 * dpi // 96  # der unsichtbare Rahmen zählt mit
    drin = any(x >= ax - rand and y >= ay - rand and x + b <= ax + ab + rand and y + h <= ay + ah + rand
               for ax, ay, ab, ah in (s.arbeit for s in malen.schirme()))
    passt = dichte is not None and abs(dichte - dpi / 96) < 0.02
    punkt(GUT if drin and passt else FEHLER, "Fenster und Vergrößerung", f"{b}x{h} bei {dpi * 100 // 96} %, {'ganz im' if drin else 'ragt aus dem'} "
          f"Bildschirm, die Seite rechnet mit {round((dichte or 0) * 100)} %")
    ax, ay, ab, ah = next(s.arbeit for s in malen.schirme() if s.haupt)
    ziel = (ax + ab // 8, ay + ah // 8, ab * 5 // 8, ah * 5 // 8)
    _SetWindowPos(f.hwnd, None, *ziel, 0x0004 | 0x0010)
    warte(1.2)  # eine Sekunde nach dem letzten Verschieben ist sie gemerkt
    gestellt = _lage(f.hwnd)
    _SendMessageW(f.hwnd, WM_CLOSE, 0, 0)  # versteckt nur
    warte(0.3)
    weg = not _IsWindowVisible(f.hwnd)
    f.zeige()
    warte(0.3)
    gleich = _lage(f.hwnd) == gestellt and pfade.fensterlage().is_file()
    punkt(GUT if weg and gleich else FEHLER, "Fenster öffnet, wo es war", "ja" if weg and gleich else "Schließen versteckt es nicht" if not weg
          else f"gestellt auf {gestellt}, danach {_lage(f.hwnd)}")


def _fensterkennung(hwnd: int) -> None:
    zeiger = ctypes.c_void_p()
    pruefe(_SHGetPropertyStoreForWindow(hwnd, ctypes.byref(GUID(_IID_SPEICHER)), ctypes.byref(zeiger)), "SHGetPropertyStoreForWindow")
    kennung = _kennung(zeiger)
    punkt(GUT if kennung == KENNUNG else FEHLER, "Taskleisten-Kennung am Fenster", kennung or "fehlt")


def _video(f: Any, pfad: Path, frage: Callable[[str], Any], bis: Callable[[str, float], bool]) -> None:
    schritt("Clip abspielen")
    frage("window._probe = Object.assign(document.createElement('video'), {muted: true, src: " + json.dumps(pfad.as_uri()) + "}); "
          "document.body.append(_probe); _probe.play().catch(() => {}); 1")
    laeuft = bis("_probe.currentTime > 1", 6)
    werte = frage("[_probe.currentTime, _probe.error ? _probe.error.message : '', _probe.getVideoPlaybackQuality().droppedVideoFrames, "
                  "_probe.getVideoPlaybackQuality().totalVideoFrames, document.visibilityState]")
    frage("_probe.removeAttribute('src'); _probe.load(); _probe.remove(); 1")
    punkt(GUT if laeuft else FEHLER, "Clip in der Seite abspielen", f"Sekunde, Fehler, verworfene und alle Bilder, Fenster: {werte}")
    schritt("Bildstreifen")
    eintrag = Bibliothek(ORDNER / "vorschau").eintrag(pfad)
    if eintrag is None or not eintrag["bild"]:
        punkt(FEHLER, "Bildstreifen", "Vorschau oder Länge des Clips ist nicht lesbar")
        return
    f.sende({"typ": "stand", "clips": [eintrag], "einstellungen": dict(VORGABEN)})
    beginn = time.monotonic()
    f.sende({"typ": "bearbeite", "pfad": str(pfad)})
    da = bis("!!document.querySelector('.spur.mit-bildern')", 8)
    erstes = time.monotonic() - beginn
    warte(1.5)
    anzahl = frage("document.querySelectorAll('.streifen canvas').length")
    punkt(GUT if da and anzahl else FEHLER, "Bildstreifen", f"erstes Bild nach {zahl(erstes)} s, {anzahl} Felder" if da else "bleibt leer")
    f.sende({"typ": "gehe", "seite": "umwandeln"})  # wer den Bereich verlässt, gibt die Datei frei

    def frei() -> bool:
        neu = pfad.with_name("umbenannt" + pfad.suffix)
        try:
            os.rename(pfad, neu)
            os.rename(neu, pfad)
            return True
        except OSError:
            return False
    los = time.monotonic()
    frei_ = warte(4, frei)
    punkt(GUT if frei_ else FEHLER, "Datei nach dem Bearbeiten frei", f"nach {zahl(time.monotonic() - los)} s" if frei_ else "bleibt gesperrt, "
          "Umbenennen und Löschen gingen nicht")


# Nur für die eigenen Tests

def _haengt() -> None:
    schritt("absichtlich hängen")
    subprocess.Popen(["ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "color=s=64x64", "-f", "null", "-"], stdin=subprocess.DEVNULL, **OHNE_FENSTER)
    time.sleep(600)


def _stuerzt_ab() -> None:
    punkt(GUT, "davor", "bleibt stehen")
    os.abort()


PROBEN: dict[str, Callable[[], None]] = {
    "rechner": rechner, "system": system, "fenster": fenster, "lecks": lecks, "mikrofon": mikrofon, "papierkorb": papierkorb_, "ruhe": ruhe, "bildwege": bildwege,
    "schirme": schirme, "aufnahme": aufnahme_, "auswertung": auswertung, "vergleich": vergleich, "seite": seite, "programm": programm_,
    "qualitaet": qualitaet, "fortsetzen": fortsetzen, "umwandeln": umwandeln,
    "_haengt": _haengt, "_stuerzt_ab": _stuerzt_ab}


def main(name: str, ordner: str, grenze: str) -> None:
    global ORDNER, ENDE, MIKROFON
    ORDNER, ENDE, MIKROFON = Path(ordner), time.monotonic() + float(grenze), "--mikrofon" in sys.argv
    logging.basicConfig(level=logging.INFO, handlers=[Protokoll()])
    programm.bereite_vor()
    versuche(name, PROBEN[name])
    _sende("ende", "")
    sys.stdout.flush()
    os._exit(0)  # ein hängender Thread soll nichts mehr aufhalten


if __name__ == "__main__":
    main(*sys.argv[1:4])

"""Gemeinsames der kleinen Fenster: Malen mit GDI+ in eine 32-Bit-Bitmap, Ebenenfenster und Bildschirme."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes as w
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence

from .schleife import Fenster
from .win32 import MONITORINFOEXW, dll, funktion

_user32, _gdi32, _gdip, _shcore = dll("user32"), dll("gdi32"), dll("gdiplus"), dll("shcore")

WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x8, 0x80, 0x80000, 0x08000000
WM_MOUSEACTIVATE, MA_NOACTIVATE = 0x0021, 3
_ZUERST_AUSNEHMBAR = 19041  # davor wirkt WDA_EXCLUDEFROMCAPTURE wie WDA_MONITOR: ein schwarzer Kasten im Mitschnitt
_PARGB = 0x000E200B


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD), ("biBitCount", w.WORD),
                ("biCompression", w.DWORD), ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG),
                ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_ubyte)]


class _EBENE(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("hdcDst", w.HDC), ("pptDst", ctypes.POINTER(w.POINT)), ("psize", ctypes.POINTER(w.SIZE)),
                ("hdcSrc", w.HDC), ("pptSrc", ctypes.POINTER(w.POINT)), ("crKey", w.COLORREF),
                ("pblend", ctypes.POINTER(_BLENDFUNCTION)), ("dwFlags", w.DWORD), ("prcDirty", ctypes.POINTER(w.RECT))]


class _RECTF(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float), ("b", ctypes.c_float), ("h", ctypes.c_float)]


class _START(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("rueckruf", ctypes.c_void_p), ("ohne_thread", w.BOOL), ("ohne_codecs", w.BOOL)]


_CreateDIBSection = funktion(_gdi32, "CreateDIBSection", w.HBITMAP, w.HDC, ctypes.POINTER(_BITMAPINFOHEADER), w.UINT,
                             ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD)
_CreateCompatibleDC = funktion(_gdi32, "CreateCompatibleDC", w.HDC, w.HDC)
_SelectObject = funktion(_gdi32, "SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ)
_DeleteObject = funktion(_gdi32, "DeleteObject", w.BOOL, w.HGDIOBJ)
_DeleteDC = funktion(_gdi32, "DeleteDC", w.BOOL, w.HDC)
_UpdateLayeredWindow = funktion(_user32, "UpdateLayeredWindow", w.BOOL, w.HWND, w.HDC, ctypes.POINTER(w.POINT),
                                ctypes.POINTER(w.SIZE), w.HDC, ctypes.POINTER(w.POINT), w.COLORREF,
                                ctypes.POINTER(_BLENDFUNCTION), w.DWORD)
_UpdateLayeredWindowIndirect = funktion(_user32, "UpdateLayeredWindowIndirect", w.BOOL, w.HWND, ctypes.POINTER(_EBENE))
_ShowWindow = funktion(_user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
_SetWindowPos = funktion(_user32, "SetWindowPos", w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, w.UINT)
_SetWindowDisplayAffinity = funktion(_user32, "SetWindowDisplayAffinity", w.BOOL, w.HWND, w.DWORD)
_MONITORENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
_EnumDisplayMonitors = funktion(_user32, "EnumDisplayMonitors", w.BOOL, w.HDC, ctypes.POINTER(w.RECT), _MONITORENUMPROC, w.LPARAM)
_GetMonitorInfoW = funktion(_user32, "GetMonitorInfoW", w.BOOL, w.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
_MonitorFromPoint = funktion(_user32, "MonitorFromPoint", w.HMONITOR, w.POINT, w.DWORD)
_GetCursorPos = funktion(_user32, "GetCursorPos", w.BOOL, ctypes.POINTER(w.POINT))
_GetDpiForMonitor = funktion(_shcore, "GetDpiForMonitor", ctypes.c_long, w.HMONITOR, ctypes.c_int,
                             ctypes.POINTER(w.UINT), ctypes.POINTER(w.UINT))

_P, _PP, _F, _I, _U = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_float, ctypes.c_int, ctypes.c_uint32
_SIGNATUREN: dict[str, tuple[Any, ...]] = {
    "CreateBitmapFromScan0": (_I, _I, _I, _I, _P, _PP), "CreateBitmapFromFile": (w.LPCWSTR, _PP),
    "GetImageGraphicsContext": (_P, _PP), "GetImageWidth": (_P, ctypes.POINTER(w.UINT)),
    "GetImageHeight": (_P, ctypes.POINTER(w.UINT)), "DisposeImage": (_P,), "DeleteGraphics": (_P,),
    "SetSmoothingMode": (_P, _I), "SetPixelOffsetMode": (_P, _I), "SetTextRenderingHint": (_P, _I),
    "SetInterpolationMode": (_P, _I), "GraphicsClear": (_P, _U),
    "SetClipRectI": (_P, _I, _I, _I, _I, _I), "ResetClip": (_P,),
    "CreatePath": (_I, _PP), "AddPathArc": (_P, _F, _F, _F, _F, _F, _F), "ClosePathFigure": (_P,), "DeletePath": (_P,),
    "CreateSolidFill": (_U, _PP), "CreateTexture": (_P, _I, _PP), "TranslateTextureTransform": (_P, _F, _F, _I),
    "DeleteBrush": (_P,), "CreatePen1": (_U, _F, _I, _PP), "DeletePen": (_P,),
    "FillPath": (_P, _P, _P), "DrawPath": (_P, _P, _P),
    "DrawRectangle": (_P, _P, _F, _F, _F, _F), "FillEllipse": (_P, _P, _F, _F, _F, _F),
    "DrawImageRect": (_P, _P, _F, _F, _F, _F),
    "CreateFontFamilyFromName": (w.LPCWSTR, _P, _PP), "GetGenericFontFamilySansSerif": (_PP,),
    "CreateFont": (_P, _F, _I, _I, _PP), "GetFontHeight": (_P, _P, ctypes.POINTER(_F)),
    "StringFormatGetGenericTypographic": (_PP,), "CloneStringFormat": (_P, _PP), "SetStringFormatFlags": (_P, _I),
    "DrawString": (_P, w.LPCWSTR, _I, _P, ctypes.POINTER(_RECTF), _P, _P),
    "MeasureString": (_P, w.LPCWSTR, _I, _P, ctypes.POINTER(_RECTF), _P, ctypes.POINTER(_RECTF), _P, _P),
}
_funktionen = {name: funktion(_gdip, "Gdip" + name, _I, *typen) for name, typen in _SIGNATUREN.items()}
_GdiplusStartup = funktion(_gdip, "GdiplusStartup", _I, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(_START), _P)

_gestartet = False


def _starte() -> None:
    global _gestartet
    if not _gestartet:  # einmal je Prozess; beendet wird GDI+ mit dem Prozess
        marke = ctypes.c_size_t()
        stand = _GdiplusStartup(ctypes.byref(marke), ctypes.byref(_START(version=1)), None)
        if stand:
            raise OSError(f"GdiplusStartup: {stand}")
        _gestartet = True


def _g(name: str, *werte: Any) -> None:
    stand = _funktionen[name](*werte)
    if stand:
        raise OSError(f"Gdip{name}: {stand}")


def _neu(name: str, *werte: Any) -> ctypes.c_void_p:
    """Für die Erzeuger, deren letztes Argument das neue Objekt aufnimmt."""
    zeiger = ctypes.c_void_p()
    _g(name, *werte, ctypes.byref(zeiger))
    return zeiger


class Schrift:
    """Segoe UI in Pixelgröße; fehlt sie, Arial, sonst die serifenlose Ersatzschrift. Wird zwischengespeichert."""

    _alle: dict[tuple[float, str], "Schrift"] = {}

    def __new__(cls, groesse: float, gewicht: str = "normal") -> "Schrift":
        schluessel = (round(groesse, 2), gewicht)
        if schluessel not in cls._alle:
            _starte()
            selbst = super().__new__(cls)
            selbst._lade(*schluessel)
            cls._alle[schluessel] = selbst
        return cls._alle[schluessel]

    def _lade(self, groesse: float, gewicht: str) -> None:
        namen = [("Segoe UI", gewicht != "normal"), ("Arial", gewicht != "normal")]
        if gewicht == "halbfett":
            namen.insert(0, ("Segoe UI Semibold", False))
        familie, fett = None, gewicht != "normal"
        for name, als_fett in namen:
            try:
                familie, fett = _neu("CreateFontFamilyFromName", name, None), als_fett
                break
            except OSError:
                pass
        if familie is None:
            familie = _neu("GetGenericFontFamilySansSerif")
        self.zeiger = _neu("CreateFont", familie, groesse, int(fett), 2)  # 2 = Pixel
        hoehe = ctypes.c_float()
        _g("GetFontHeight", self.zeiger, None, ctypes.byref(hoehe))
        self.hoehe = int(hoehe.value + 0.999) if hoehe.value > 0 else int(groesse * 1.34)


_format: Optional[ctypes.c_void_p] = None


def _textformat() -> ctypes.c_void_p:
    global _format
    if _format is None:
        _format = _neu("CloneStringFormat", _neu("StringFormatGetGenericTypographic"))
        _g("SetStringFormatFlags", _format, 0x0800 | 0x1000 | 0x4000)  # Leerzeichen mitmessen, kein Umbruch, kein Abschneiden
    return _format


class Leinwand:
    """Eine 32-Bit-Bitmap mit vormultipliziertem Alpha, die GDI (Fenster) und GDI+ (Malen) gemeinsam benutzen."""

    lebend = 0  # für den Test auf Lecks

    def __init__(self, breite: int, hoehe: int) -> None:
        _starte()
        self.breite, self.hoehe = max(1, breite), max(1, hoehe)
        kopf = _BITMAPINFOHEADER(biSize=ctypes.sizeof(_BITMAPINFOHEADER), biWidth=self.breite, biHeight=-self.hoehe,
                                 biPlanes=1, biBitCount=32)
        punkte = ctypes.c_void_p()
        self.dc = _CreateCompatibleDC(None)
        self._dib = _CreateDIBSection(None, ctypes.byref(kopf), 0, ctypes.byref(punkte), None, 0)
        if not self.dc or not self._dib:
            fehler = ctypes.get_last_error()
            _DeleteDC(self.dc)
            raise ctypes.WinError(fehler)
        self._alt = _SelectObject(self.dc, self._dib)
        self.punkte = punkte.value
        self.bitmap = _neu("CreateBitmapFromScan0", self.breite, self.hoehe, self.breite * 4, _PARGB, punkte)
        self.g = _neu("GetImageGraphicsContext", self.bitmap)
        _g("SetSmoothingMode", self.g, 4)
        _g("SetPixelOffsetMode", self.g, 4)
        _g("SetTextRenderingHint", self.g, 3)  # geglättet ohne Farbsäume: ClearType braucht deckenden Grund
        _g("SetInterpolationMode", self.g, 7)
        self._schnitt: Optional[tuple[int, ...]] = None
        Leinwand.lebend += 1

    def frei(self) -> None:
        if not self.dc:
            return
        _g("DeleteGraphics", self.g)
        _g("DisposeImage", self.bitmap)
        _SelectObject(self.dc, self._alt)
        _DeleteObject(self._dib)
        _DeleteDC(self.dc)
        self.dc = None
        Leinwand.lebend -= 1

    def leere(self, farbe: int = 0) -> None:
        _g("GraphicsClear", self.g, farbe)

    def schneide(self, r: Optional[Sequence[int]]) -> None:
        """Nur noch in [x, y, breite, hoehe] malen; None hebt das auf."""
        self._schnitt = None if r is None else tuple(r)
        if r is None:
            _g("ResetClip", self.g)
        else:
            _g("SetClipRectI", self.g, *r, 0)

    def punkt(self, x: int, y: int) -> int:
        """Der Bildpunkt als 0xAARRGGBB (vormultipliziert)."""
        return ctypes.c_uint32.from_address(self.punkte + (y * self.breite + x) * 4).value

    def ersetze(self, x: int, y: int, b: int, h: int, farbe: int) -> None:
        """Rechteck setzen statt darüberlegen (für Löcher im Abgedunkelten); `farbe` ist vormultipliziert.

        Schreibt selbst in den Speicher: GDI+ braucht dafür bei großen Flächen um ein Vielfaches länger.
        """
        sx, sy, sb, sh = self._schnitt or (0, 0, self.breite, self.hoehe)
        links, oben = max(x, sx, 0), max(y, sy, 0)
        breite, unten = min(x + b, sx + sb, self.breite) - links, min(y + h, sy + sh, self.hoehe)
        if breite <= 0:
            return
        zeile = farbe.to_bytes(4, "little") * breite
        for reihe in range(oben, unten):
            ctypes.memmove(self.punkte + (reihe * self.breite + links) * 4, zeile, len(zeile))

    def rahmen(self, x: float, y: float, b: float, h: float, farbe: int, dicke: float) -> None:
        stift = _neu("CreatePen1", farbe, dicke, 2)
        _g("DrawRectangle", self.g, stift, x, y, b, h)
        _g("DeletePen", stift)

    def _pfad(self, x: float, y: float, b: float, h: float, r: float) -> ctypes.c_void_p:
        d = max(0.1, min(2 * r, b, h))
        pfad = _neu("CreatePath", 0)
        for ex, ey, winkel in ((x + b - d, y, 270), (x + b - d, y + h - d, 0), (x, y + h - d, 90), (x, y, 180)):
            _g("AddPathArc", pfad, ex, ey, d, d, winkel, 90)
        _g("ClosePathFigure", pfad)
        return pfad

    def rund(self, x: float, y: float, b: float, h: float, r: float, fuellung: int,
             rand: Optional[int] = None, dicke: float = 1) -> None:
        """Rundes Rechteck; der Rand liegt ganz innerhalb der Maße."""
        pfad = self._pfad(x, y, b, h, r)
        pinsel = _neu("CreateSolidFill", fuellung)
        _g("FillPath", self.g, pinsel, pfad)
        _g("DeleteBrush", pinsel)
        _g("DeletePath", pfad)
        if rand is not None:
            pfad = self._pfad(x + dicke / 2, y + dicke / 2, b - dicke, h - dicke, r - dicke / 2)
            stift = _neu("CreatePen1", rand, dicke, 2)
            _g("DrawPath", self.g, stift, pfad)
            _g("DeletePen", stift)
            _g("DeletePath", pfad)

    def kreis(self, x: float, y: float, r: float, farbe: int) -> None:
        pinsel = _neu("CreateSolidFill", farbe)
        _g("FillEllipse", self.g, pinsel, x - r, y - r, 2 * r, 2 * r)
        _g("DeleteBrush", pinsel)

    def text(self, x: float, y: float, text: str, schrift: Schrift, farbe: int) -> None:
        """Eine Zeile; (x, y) ist die linke obere Ecke."""
        pinsel = _neu("CreateSolidFill", farbe)
        ort = _RECTF(x, y, 0, 0)
        _g("DrawString", self.g, text, -1, schrift.zeiger, ctypes.byref(ort), _textformat(), pinsel)
        _g("DeleteBrush", pinsel)

    def decke(self, pfad: str) -> bool:
        """Ein Bild wie „object-fit: cover“ über die ganze Leinwand; False, wenn es sich nicht laden lässt."""
        try:
            bild = _neu("CreateBitmapFromFile", pfad)
        except OSError:
            return False
        try:
            b, h = w.UINT(), w.UINT()
            _g("GetImageWidth", bild, ctypes.byref(b))
            _g("GetImageHeight", bild, ctypes.byref(h))
            faktor = max(self.breite / b.value, self.hoehe / h.value)
            _g("DrawImageRect", self.g, bild, (self.breite - b.value * faktor) / 2, (self.hoehe - h.value * faktor) / 2,
               b.value * faktor, h.value * faktor)
            return True
        except (OSError, ZeroDivisionError):
            return False
        finally:
            _g("DisposeImage", bild)  # sonst bleibt die Datei gesperrt

    def lege(self, quelle: "Leinwand", x: float, y: float, r: float) -> None:
        """Eine andere Leinwand mit runden, geglätteten Ecken einsetzen."""
        pinsel = _neu("CreateTexture", quelle.bitmap, 4)
        _g("TranslateTextureTransform", pinsel, x, y, 0)
        pfad = self._pfad(x, y, quelle.breite, quelle.hoehe, r)
        _g("FillPath", self.g, pinsel, pfad)
        _g("DeletePath", pfad)
        _g("DeleteBrush", pinsel)


_mass: Optional[Leinwand] = None


def textbreite(text: str, schrift: Schrift) -> float:
    global _mass
    if _mass is None:
        _mass = Leinwand(1, 1)
    ort, ergebnis = _RECTF(0, 0, 0, 0), _RECTF()
    _g("MeasureString", _mass.g, text, -1, schrift.zeiger, ctypes.byref(ort), _textformat(), ctypes.byref(ergebnis), None, None)
    return ergebnis.b


def kuerze(text: str, breite: float, messe: Callable[[str], float]) -> str:
    """Den Text mit „…“ so weit kürzen, dass er in die Breite passt."""
    if messe(text) <= breite:
        return text
    while text and messe(text.rstrip() + "…") > breite:
        text = text[:-1]
    return text.rstrip() + "…"


def umbrich(text: str, breite: float, messe: Callable[[str], float], zeilen: int) -> list[str]:
    """An Leerzeichen umbrechen, überlange Wörter (Pfade) mittendrin; was nach `zeilen` Zeilen übrig ist, wird gekürzt."""
    fertig: list[str] = []
    zeile = ""
    woerter = text.split()
    while woerter:
        wort = woerter.pop(0)
        versuch = f"{zeile} {wort}" if zeile else wort
        if messe(versuch) <= breite:
            zeile = versuch
            continue
        if zeile:
            woerter.insert(0, wort)
        else:
            n = len(wort)
            while n > 1 and messe(wort[:n]) > breite:
                n -= 1
            zeile = wort[:n]
            if wort[n:]:
                woerter.insert(0, wort[n:])
        fertig.append(zeile)
        zeile = ""
    if zeile:
        fertig.append(zeile)
    if len(fertig) > zeilen:
        fertig[zeilen - 1:] = [kuerze(" ".join(fertig[zeilen - 1:]), breite, messe)]
    return fertig


@dataclass(frozen=True)
class Schirm:
    ganz: tuple[int, int, int, int]  # x, y, breite, hoehe
    arbeit: tuple[int, int, int, int]  # ohne Taskleiste
    haupt: bool
    faktor: float


def _schirm(griff: Any) -> Schirm:
    info = MONITORINFOEXW(cbSize=ctypes.sizeof(MONITORINFOEXW))
    if not _GetMonitorInfoW(griff, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    dpi_x, dpi_y = w.UINT(), w.UINT()
    faktor = 1.0
    if _GetDpiForMonitor(griff, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0 and dpi_x.value:
        faktor = dpi_x.value / 96
    ganz, arbeit = ((r.left, r.top, r.right - r.left, r.bottom - r.top) for r in (info.rcMonitor, info.rcWork))
    return Schirm(ganz, arbeit, bool(info.dwFlags & 1), faktor)


def schirme() -> list[Schirm]:
    griffe: list[Any] = []

    def sammle(griff: Any, _dc: Any, _r: Any, _daten: Any) -> int:
        griffe.append(griff)
        return 1

    _EnumDisplayMonitors(None, None, _MONITORENUMPROC(sammle), 0)
    liste = []
    for g in griffe:
        try:
            liste.append(_schirm(g))
        except OSError:
            pass  # wurde gerade abgezogen
    return liste


def mauszeiger() -> tuple[int, int]:
    p = w.POINT()
    _GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def schirm_bei(x: int, y: int) -> Schirm:
    return _schirm(_MonitorFromPoint(w.POINT(x, y), 2))  # 2 = der nächstgelegene


def schirm_am_zeiger() -> Schirm:
    return schirm_bei(*mauszeiger())


class Ebenenfenster(Fenster):
    """Rahmenloses, durchscheinendes Fenster im Vordergrund, dessen Inhalt eine Leinwand ist."""

    ZUSATZSTIL = WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_LAYERED

    def __init__(self, titel: str, zusatzstil: int = 0, x: int = 0, y: int = 0, breite: int = 0, hoehe: int = 0) -> None:
        super().__init__(titel, WS_POPUP, self.ZUSATZSTIL | zusatzstil, x, y, breite, hoehe)

    def nimm_vom_mitschnitt_aus(self) -> bool:
        if sys.getwindowsversion().build < _ZUERST_AUSNEHMBAR:
            return False
        return bool(_SetWindowDisplayAffinity(self.hwnd, 0x11))

    def uebertrage(self, leinwand: Leinwand, x: int, y: int, geaendert: Optional[Sequence[int]] = None) -> None:
        """Inhalt und Lage übernehmen; mit `geaendert` [x, y, b, h] kopiert Windows nur diesen Teil."""
        ort, groesse, null = w.POINT(x, y), w.SIZE(leinwand.breite, leinwand.hoehe), w.POINT(0, 0)
        misch = _BLENDFUNCTION(0, 0, 255, 1)
        if geaendert is None:
            _UpdateLayeredWindow(self.hwnd, None, ctypes.byref(ort), ctypes.byref(groesse), leinwand.dc,
                                 ctypes.byref(null), 0, ctypes.byref(misch), 2)
            return
        gx, gy, gb, gh = geaendert
        teil = w.RECT(gx, gy, gx + gb, gy + gh)
        ebene = _EBENE(ctypes.sizeof(_EBENE), None, ctypes.pointer(ort), ctypes.pointer(groesse), leinwand.dc,
                       ctypes.pointer(null), 0, ctypes.pointer(misch), 2, ctypes.pointer(teil))
        _UpdateLayeredWindowIndirect(self.hwnd, ctypes.byref(ebene))

    def zeige_ohne_fokus(self) -> None:
        _ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        _SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)  # nach oben, ohne Aktivieren

    def verstecke(self) -> None:
        if self.hwnd:
            _ShowWindow(self.hwnd, 0)

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        return None

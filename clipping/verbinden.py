"""Clips zusammenfügen, der rechnende Teil: gemeinsames Bildmaß, Bildrate, Filter und ob die Bilder unverändert bleiben dürfen.

FFmpeg startet nur `umwandler.py`. Jeder Clip wird für sich gelesen, deshalb hängen Arbeitsspeicher und Länge des Befehls nicht
davon ab, wie viele es sind.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

MEISTE = 100  # so viele Clips auf einmal; dieselbe Zahl steht in verbinden.js
TONRATE = 48000
TONBYTES = 4  # je Zeitpunkt: 16 Bit, zwei Kanäle
_GLEICH = 0.02  # so ähnliche Seitenverhältnisse gelten als gleich, sonst gäbe es Balken von ein paar Bildpunkten
_RAND = 0.05  # Sekunden; so viel Ton ohne Bild fällt an Anfang und Ende eines Clips weg, statt dass an der Naht das Bild steht
_HOECHSTE_RATE = 120.0
_MATRIX = {"bt709": "bt709", "bt470bg": "bt601", "smpte170m": "bt601", "fcc": "fcc", "smpte240m": "smpte240m", "bt2020nc": "bt2020",
           "bt2020c": "bt2020"}
_VERWERFEN = 0x2 | 0x4  # AV_PKT_FLAG_CORRUPT, AV_PKT_FLAG_DISCARD


def noch_ein_bild(rate: float) -> str:
    """Filter vor `fps`, damit es das letzte Bild nicht weglässt: Dahinter kommt dasselbe noch einmal, ein Bild der Rate `rate` später. Hinter
    `setpts` kennt `tpad` in FFmpeg 7.1 keine Bildrate mehr und gibt dem Doppel und dem Ende dieselbe Zeit. Nur dann rückt `setpts` sie weiter."""
    return f"tpad=stop=1:stop_mode=clone,setpts='if(eq(PTS,PREV_INPTS),PTS+1/{rate:g}/TB,PTS)'"


@dataclass(frozen=True)
class Pakete:
    """Was `-c copy -f framecrc` über die Bilder einer Datei sagt; Zeiten in Sekunden seit dem Anfang der Datei."""
    kopf: tuple[str, ...]  # Zeitbasis, Maß und die Prüfsumme der Encoder-Angaben: gleich heißt, ein Decoder spielt einfach weiter
    beginn: float
    ende: float
    erste: float  # Dekodierzeiten
    letzte: float
    anzahl: int
    sauber: bool  # beginnt mit einem Schlüsselbild, läuft geordnet durch und blendet nichts aus


@dataclass(frozen=True)
class Teil:
    """Ein Clip im Ergebnis: von `von` bis `bis` in seiner eigenen Zeit."""
    pfad: Path
    info: dict[str, Any]
    pakete: Pakete
    idr: bool
    von: float
    bis: float

    @property
    def laenge(self) -> float:
        return self.bis - self.von


def lies_pakete(zeilen: Iterable[str], takt: float) -> Optional[Pakete]:
    """`takt`: Sekunden je Bild, falls die Datei die Länge des letzten nicht nennt. None: keine Bilder."""
    kopf: list[str] = []
    basis, sauber, erste, letzte, beginn, ende, anzahl = 0.0, True, None, 0.0, 0.0, 0.0, 0
    for zeile in zeilen:
        if zeile.startswith("#"):
            if not zeile.startswith("#software"):
                kopf.append(" ".join(zeile.split()))
            tb = re.match(r"#tb 0: (\d+)/(\d+)", zeile)
            if tb:
                basis = int(tb[1]) / int(tb[2])
            continue
        werte = [w.strip() for w in zeile.split(",")]
        try:
            dts, pts, dauer = (int(w) * basis for w in werte[1:4])
        except (ValueError, IndexError):  # ohne Zeitangabe („NOPTS“)
            sauber = False
            continue
        merkmale = next((int(w[2:], 16) for w in werte[6:] if w.startswith("F=")), 1)
        if merkmale & _VERWERFEN or min(dts, pts) < -1e6:
            sauber = False
            continue
        if erste is None:
            erste, beginn = dts, pts
            sauber = sauber and bool(merkmale & 1)
        elif dts <= letzte:
            sauber = False
        letzte, anzahl = dts, anzahl + 1
        beginn, ende = min(beginn, pts), max(ende, pts + (dauer or takt))
    if erste is None or ende <= 0:
        return None
    return Pakete(tuple(kopf), beginn, ende, erste, letzte, anzahl, sauber and beginn >= 0)


def beginnt_neu(strom: bytes) -> bool:
    """Ist das erste Bild (H.264 mit Startcodes) ein IDR-Bild? Nur daran vergisst ein Decoder alles, was vorher war."""
    arten = [strom[t.end()] & 0x1F for t in re.finditer(b"\0\0\1", strom) if t.end() < len(strom)]
    return next((a for a in arten if 1 <= a <= 5), 0) == 5


def grenzen(p: Pakete, dauer: float) -> tuple[float, float]:
    """Der Clip vom ersten bis zum Ende des letzten Bildes. Ist der Ton deutlich länger, bleibt er ganz, und das Bild steht."""
    return p.beginn if 0 <= p.beginn <= _RAND else 0.0, p.ende if dauer - p.ende < _RAND else dauer


def versatz(teile: Sequence[Teil]) -> list[float]:
    """Um so viel rückt jeder Clip nach hinten, wenn seine Pakete unverändert bleiben. Das erste Bild folgt direkt auf das letzte davor."""
    stellen, ziel = [], teile[0].von
    for t in teile:
        stellen.append(ziel - t.von)
        ziel += t.laenge
    return stellen


def kopierbar(teile: Sequence[Teil]) -> bool:
    """Spielen die Bilder hintereinander sauber ab, ohne sie neu zu kodieren? Im Zweifel nein."""
    for t in teile:
        i = t.info
        if (i["video_codec"] != "h264" or not i["yuv420p"] or i["hdr"] or i["drehung"] or i["breite"] % 2 or i["hoehe"] % 2
                or not t.idr or not t.pakete.sauber or any(z in str(t.pfad) for z in "\r\n")):
            return False
        if (t.pakete.kopf, i["farbe"], i["video_index"]) != (teile[0].pakete.kopf, teile[0].info["farbe"], teile[0].info["video_index"]):
            return False
    stellen = versatz(teile)
    return all(stellen[n] + teile[n].pakete.erste > stellen[n - 1] + teile[n - 1].pakete.letzte for n in range(1, len(teile)))


def liste(dateien: Sequence[tuple[Path, float]]) -> bytes:
    """Datei für den Leser `concat`: je Clip der Pfad und der Abstand zum Anfang des nächsten."""
    zeilen = ["ffconcat version 1.0"]
    for pfad, abstand in dateien:
        zeilen += ["file 'file:" + str(pfad).replace("'", "'\\''") + "'", f"duration {abstand:.6f}"]
    return ("\n".join(zeilen) + "\n").encode("utf-8", "surrogateescape")


def rahmen(masse: Sequence[tuple[int, int, float]]) -> tuple[int, int]:
    """Bildmaß des Ergebnisses aus (Breite, Höhe, Dauer): das Seitenverhältnis mit der meisten Spielzeit, davon das größte."""
    def aehnlich(a: tuple[int, int, float], b: tuple[int, int, float]) -> bool:
        return abs(a[0] * b[1] / (a[1] * b[0]) - 1) <= _GLEICH
    bestes = max(masse, key=lambda m: (round(sum(n[2] for n in masse if aehnlich(m, n)), 3), m[0] * m[1]))
    return bestes[0], bestes[1]


def bildrate(raten: Iterable[float]) -> float:
    return min(max(raten), _HOECHSTE_RATE)


def bilder(teile: Sequence[Teil], rate: float) -> list[int]:
    return [max(1, round(t.laenge * rate)) for t in teile]


def bildfilter(vorn: Sequence[str], mass: tuple[int, int], rahmen: tuple[int, int], info: dict[str, Any], von: float, rate: float,
               anzahl: int, zeichen: str = "") -> str:
    """Bringt einen Clip auf das gemeinsame Maß, mit Balken statt Verzerren, auf feste Bildrate und gleiche Farbangaben.

    `vorn` sind die Filter bis zu quadratischen Bildpunkten, `mass` das Maß danach. Nur wenn auch die Angaben im Bildstrom gleich sind,
    passen die einzeln kodierten Clips hinterher ohne neues Kodieren aneinander. `zeichen` ist der Filter aus wasserzeichen.py; er
    kommt nach den Balken, damit es in jedem Clip gleich groß ist und an derselben Stelle steht.
    """
    (breite, hoehe), (b, h) = mass, rahmen
    faktor = min(b / breite, h / hoehe)
    neu = [max(2, round(x * faktor / 2) * 2) for x in (breite, hoehe)]
    if abs(breite * h / (hoehe * b) - 1) <= _GLEICH:
        neu = [b, h]
    skala = f"scale={neu[0]}:{neu[1]}"
    if not info["hdr"]:  # sonst rechnet dessen Filter die Farben um
        bereich, matrix = info["farbe"]
        von_matrix = _MATRIX.get(matrix, "bt709" if hoehe >= 720 else "bt601")  # ohne Angabe raten Abspieler genauso
        skala += f":in_color_matrix={von_matrix}:out_color_matrix=bt709:out_range=tv" + (":in_range=pc" if bereich == "pc" else "")
    kette = [*vorn, skala] + ([info["hdr"]] if info["hdr"] else [])
    if neu != [b, h]:
        kette.append(f"pad={b}:{h}:{(b - neu[0]) // 4 * 2}:{(h - neu[1]) // 4 * 2}")
    # `fps` ließe ein letztes Bild weg, das kürzer dauert als eines im Ergebnis; mit einem dahinter bleibt es
    kette += [f"setpts=PTS-{von:.6f}/TB", noch_ein_bild(rate), f"fps={rate:g}:start_time=0:eof_action=pass", "tpad=stop=-1:stop_mode=clone", f"trim=end_frame={anzahl}",
              "format=yuv420p" + zeichen, "setsar=1", "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"]
    return ",".join(kette)

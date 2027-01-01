"""FFmpeg-Befehle und die 1-Sekunden-Stücke des Puffers (ohne eigenen Zustand)."""
from __future__ import annotations

import errno
import itertools
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Collection, Iterable, Iterator, Mapping, Optional, Sequence

from . import tonspuren
from .flaeche import Flaeche
from .gemeinsam import MIN_B, MIN_H
from .pfade import lege_clipordner
from .prozess import NEBENHER, OHNE_FENSTER, probiere
from .sprache import Satz

GRENZE_BYTES = 2 * 1024 ** 3  # Obergrenze des Puffers; reicht bei „klein“ und „mittel“ auch für 5 Minuten
HOECHSTRATE = {"klein": 25, "mittel": 50, "hoch": 80}  # Mbit/s je Aufnahme-Qualität; dieselben Zahlen stehen in einstellungen.js
RESERVE_STUECKE = 2
JE_RUNDE = 100  # so viele Stücke löscht oder verschiebt der Motor höchstens auf einmal; je Sekunde kommt nur eines dazu
FASTSTART_BIS = 1024 ** 3
SICHERE_JE = 64 * 1024 ** 2  # Bytes; erst am Ende gesichert, hielten 2 GB den Puffer daneben eine Sekunde lang an
FAT_GRENZE = 2 ** 32  # größer wird auf FAT32 keine Datei
NAHT_SUCHT = 30  # in so vielen Stücken vor und hinter einer Naht wird jede Spur gesucht; ohne Bild oder Ton geht FFmpeg höchstens halb so lang weiter
TON_HAEPPCHEN = 3840  # Bytes = 20 ms bei 48 kHz Stereo; größere lassen x11grab stocken
_TS, _TS_TABELLE, _TS_BILD, _TS_TON = 188, 0x1000, 0x100, 0x101  # Paketgröße und Spuren, wie FFmpeg sie in MPEG-TS vergibt
_OHNE_LESER = (errno.EPIPE, errno.EINVAL)  # Schreiben in eine Pipe, deren Prozess weg ist; Windows meldet oft das zweite
_FF = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error"]
_OHNE_FSYNC = (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP)  # so lehnt ein Dateisystem `fsync` ab, ohne dass etwas fehlt
_log = logging.getLogger(__name__)


def nvenc_da() -> bool:
    probe = _FF + ["-f", "lavfi", "-i", "color=s=320x240:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"]
    try:
        return probiere(probe, 15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _hilfe() -> bytes:
    try:
        return subprocess.run([*_FF, "-h", "long"], capture_output=True, timeout=15, stdin=subprocess.DEVNULL, **OHNE_FENSTER).stdout
    except (OSError, subprocess.TimeoutExpired):
        return b""


def isync_da() -> bool:
    """Kennt dieses FFmpeg „-isync“? 4.4 kannte es noch nicht."""
    return b"\n-isync " in _hilfe()


def warteschlange_da() -> bool:
    """Nimmt dieses FFmpeg „-thread_queue_size“ vor einer Eingabe an? Seit 7.0 wirkt es dort nicht mehr, und 9.1 bricht daran ab: Dort gilt
    es nur noch für Ausgaben („on the muxer“ statt „from the demuxer“)."""
    zeile = re.search(rb"(?m)^-thread_queue_size .*", _hilfe())
    return zeile is None or b"demuxer" in zeile[0]


def zielmass(flaeche: Flaeche, aufloesung: str) -> Optional[tuple[int, int]]:
    """Kleineres Maß im gleichen Seitenverhältnis; None, wenn nichts zu verkleinern ist."""
    grenze = {"1080": (1920, 1080), "720": (1280, 720)}.get(aufloesung)
    if grenze is None:
        return None
    # Ein schmaler Streifen darf nicht kleiner werden als der kleinste Bereich, sonst lehnen ihn die Encoder der Grafikkarte ab
    faktor = max(min(grenze[0] / flaeche.breite, grenze[1] / flaeche.hoehe), MIN_B / flaeche.breite, MIN_H / flaeche.hoehe)
    if faktor >= 1:
        return None
    return round(flaeche.breite * faktor / 2) * 2, round(flaeche.hoehe * faktor / 2) * 2


def bild_eingabe(flaeche: Flaeche, fps: int, anzeige: str) -> list[str]:
    return ["-f", "x11grab", "-framerate", str(fps), "-video_size",
            f"{flaeche.breite}x{flaeche.hoehe}", "-i", f"{anzeige}+{flaeche.x},{flaeche.y}"]


_GRENZE = "alimiter=level=0:limit=1"  # regelt Übersteuern kurz herunter, statt es abzuschneiden


# RNNoise als FFmpeg-Filter, das Modell erzeugt tools/rauschmodell.py
MODELL = Path(__file__).resolve().with_name("rauschfilter.rnnn")


def maskiere(pfad: Path) -> str:
    """Ein Pfad als Wert in einem Filter. Der wird zweimal gelesen, erst als Ganzes, dann die Optionen für sich, und jedes Mal gelten eigene
    Sonderzeichen."""
    innen = re.sub(r"([\\':])", r"\\\1", str(pfad))
    return re.sub(r"([\\'\[\],;])", r"\\\1", innen)


def rauschfilter() -> str:
    """Der Filter gegen Störgeräusche, für das Mikrofon allein.

    Er gibt jeden Ton genau ein Häppchen von 480 Abtastwerten (10 ms) später aus, ohne es in die Zeiten zu schreiben. Deshalb fällt das erste
    Häppchen weg, und alle Zeiten gehen um so viel zurück: Danach liegt die Stimme wieder, wo sie lag.

    Er liest immer 480 Abtastwerte, auch wenn am Ende des Tons weniger übrig sind (`frame_analysis` in af_arnndn.c). Dahinter liegt fremder
    Speicher: FFmpeg stürzte ab, oder es kamen unmögliche Werte heraus, die über den Mischer auch den Computerton verdarben. Deshalb füllt
    `asetnsamples` das letzte Häppchen mit Stille auf. Das Umrechnen muss davor stehen, sonst fügt FFmpeg es dahinter ein, und die Häppchen
    passen wieder nicht."""
    return ("aformat=sample_fmts=fltp:sample_rates=48000,asetnsamples=n=480:p=1,"
            f"arnndn=m={maskiere(MODELL)},atrim=start_sample=480,asetpts=PTS-480/SR/TB")


def rauschfilter_da() -> bool:
    """Kennt dieses FFmpeg den Filter, und lässt sich das Modell lesen? Sonst käme mit ihm gar keine Aufnahme zustande."""
    probe = _FF + ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=0.05", "-af", rauschfilter(), "-f", "null", "-"]
    try:
        p = subprocess.run(probe, capture_output=True, timeout=5, stdin=subprocess.DEVNULL, **OHNE_FENSTER)
    except (OSError, subprocess.TimeoutExpired) as fehler:
        _log.warning("Der Rauschfilter antwortet nicht: %s", fehler)
        return False
    if p.returncode:
        _log.warning("Der Rauschfilter geht hier nicht: %s", p.stderr.decode("utf-8", "replace").strip())
    return p.returncode == 0


def mikrofonfilter(e: Mapping[str, Any]) -> str:
    """Was `tonteil` in `rein` bekommt. Geht der Rauschfilter nicht, dann lieber mit Rauschen als gar nicht."""
    return rauschfilter() if e["mikrofon"] and e.get("rauschfilter") and rauschfilter_da() else ""


def toneingaenge(e: Mapping[str, Any]) -> list[tuple[str, int]]:
    """(PulseAudio-Quelle, Lautstärke in Prozent) für jeden eingeschalteten Ton."""
    alle = ((e["ton"], "@DEFAULT_MONITOR@", e["ton_laut"]),
            (e["mikrofon"], e["mikrofon_geraet"] or "@DEFAULT_SOURCE@", e["mikrofon_laut"]))
    return [(quelle, laut) for an, quelle, laut in alle if an]


def einzelspuren(e: Mapping[str, Any]) -> bool:
    """Sollen hinter der fertigen Mischung noch Computerton und Mikrofon für sich in der Datei liegen?"""
    return bool(e["ton"] and e["mikrofon"])


# FFmpeg (ab 7) hält das Bild an, sobald der Ton mehr als 0,1 s zurückliegt (SCHEDULE_TOLERANCE in ffmpeg_sched.c), und das tut er durch
# Häppchen und Encoder fast immer: Es fehlten 14 bis 60 % der Bilder. Deshalb gehen die Zeiten des Tons im Ablaufplan vor, und
# `stueckausgabe` nimmt das vor dem Schreiben zurück. Das muss im Filter geschehen: „-itsoffset“ vergisst FFmpeg ab 8.1 bei rohem Ton
# aus einer Pipe (AVFMT_NOTIMESTAMPS in pcmdec.c), und übrig bliebe nur das Zurücknehmen.
TONVORSPRUNG = 0.3
_VORAUS = f"asetpts=PTS+{TONVORSPRUNG}/TB"
# Jedes Tongerät hat seine eigene Uhr, und 100 ppm Abweichung sind 0,36 s in der Stunde. Der Mischer zählt aber nur Abtastwerte: Das Mikrofon
# käme jede Stunde später oder früher, und ist es langsamer, wartet am Ende auch das Bild. Deshalb folgt jedes vorher seinen Zeiten.
# Er legt auch beide Anfänge einfach aufeinander, und FFmpeg öffnet das zweite Gerät später: Das Mikrofon käme um diesen Abstand zu früh. Deshalb
# beginnt jedes beim Bild, davor mit Stille gefüllt oder gekürzt. `first_pts` zählt Abtastwerte des Eingangs, und `pulse` liefert immer 48 000 je Sekunde.
GLEICHLAUF = f"aresample=async=1000:first_pts={round(TONVORSPRUNG * 48000)}"


def tonteil(erste: int, laut: Sequence[int], einzeln: bool = False, grenze: str = "", gleichlauf: str = GLEICHLAUF,
            rein: str = "") -> list[str]:
    """Filter und Spuren für ein oder zwei Toneingänge ab Nummer `erste`; `laut` in Prozent, `grenze` regelt Übersteuern herunter.
    `gleichlauf` ist leer, wenn beide Eingänge schon nach derselben Uhr zählen. `rein` (`rauschfilter`) gilt nur dem letzten Eingang, dem
    Mikrofon: vor der Lautstärke, damit das Modell den Pegel sieht, für den es gemacht ist, und vor dem Aufteilen, damit es einmal rechnet und
    Mischung und einzelne Spur dasselbe bekommen. Hinter `gleichlauf` bekommt es einen Strom ohne Lücken.

    Der Ton hat immer sein eigenes „-filter_complex“. Im selben Graphen wie `ddagrab` hielte er das Bild an, sobald einer von zwei Eingängen
    0,2 s zurückliegt: Der ganze Graph wartet dann auf den Ton, statt das nächste Bild zu holen (`read_frames` in ffmpeg_filter.c).

    Mit `einzeln` folgen auf die Mischung Computerton und Mikrofon. Alle drei gehen durch denselben Mischer, nur mit anderen Gewichten. So
    bekommt jede Spur auf den Abtastwert dieselben Zeiten und Längen, auch wenn ein Gerät springt oder ganz verstummt, und keine kann im
    Ablaufplan hinter den anderen zurückbleiben.
    """
    grenze = grenze or ("" if all(p == 100 for p in laut) else _GRENZE)
    grenze = grenze and f",{grenze}"
    if len(laut) == 1:
        lauter = f",volume={laut[0] / 100}{grenze}" if laut[0] != 100 else ""
        return ["-filter_complex", f"[{erste}:a]{_VORAUS}{rein and ','}{rein}{lauter}[ton]", "-map", "[ton]"]
    pc, mikrofon = (p / 100 for p in laut)
    spuren = {"ton": (pc, mikrofon), **({"computer": (pc, 0), "mikrofon": (0, mikrofon)} if einzeln else {})}
    teile = [",".join(filter(None, (f"[{erste + i}:a]{_VORAUS}", gleichlauf, i and rein, f"asplit={len(spuren)}"))) + "".join(f"[{name}{i}]" for name in spuren)
             for i in range(2)]
    teile += [f"[{name}0][{name}1]amix=inputs=2:normalize=0:weights={a:g} {b:g}{grenze}[{name}]" for name, (a, b) in spuren.items()]
    return ["-filter_complex", ";".join(teile)] + [teil for name in spuren for teil in ("-map", f"[{name}]")]


def puffer_befehl(e: Mapping[str, Any], flaeche: Flaeche, ordner: Path, nvenc: bool,
                  bild: Optional[Sequence[str]] = None, isync: bool = False, warteschlange: bool = True) -> list[str]:
    """Der Dauerbefehl: Bild unverändert an NVENC, Ton dazu, Ausgabe in 1-Sekunden-Stücken.

    Jeder Eingang beginnt für FFmpeg bei null, auch wenn der Tonserver erst später Ton liefert als x11grab das erste Bild. Um so viel
    käme der Ton zu früh: gemessen 0,07 s, solange etwas spielt, und über 1 s, wenn alles still ist. `isync` behält den Abstand."""
    fps = e["fps"]
    warte = ["-thread_queue_size", "512"] if warteschlange else []  # siehe `warteschlange_da`
    befehl = _FF + list(bild or warte + bild_eingabe(flaeche, fps, os.environ.get("DISPLAY", ":0")))
    ton = toneingaenge(e)
    for quelle, _ in ton:
        befehl += ["-isync", "0"] if isync and not bild else []  # ein künstliches Bild zählt nicht nach derselben Uhr
        befehl += [*warte, "-f", "pulse", "-fragment_size", str(TON_HAEPPCHEN), "-i", quelle]
    befehl += ["-map", "0:v"]
    if ton:
        befehl += tonteil(1, [laut for _, laut in ton], einzelspuren(e), rein=mikrofonfilter(e))
    mass = zielmass(flaeche, e["aufloesung"])
    kodierer = "h264_nvenc" if nvenc else "libx264"
    kette = [FARBANGABEN[kodierer]]
    if mass:
        kette = [*kette, f"hwupload_cuda,scale_cuda={mass[0]}:{mass[1]}"] if nvenc else [f"scale={mass[0]}:{mass[1]}", *kette]
    befehl += ["-vf", ",".join(kette)]
    return befehl + kodieren(kodierer, fps, e.get("qualitaet", "mittel")) + stueckausgabe(ordner, bool(ton))


# Ein Abspieler muss wissen, wie aus dem Bild des Bildschirms YUV wurde. Steht das nicht oder nur halb im Strom, raten WebView2 und andere
# Browser nach dem Maß: ab 720 Zeilen BT.709. Gerechnet ist aber immer nach BT.601, und Orange (255, 90, 77) erschien als (255, 105, 74).
_SRGB = "color_primaries=bt709:color_trc=iec61966-2-1"  # so kennzeichnen auch `ddagrab` und `gfxcapture` ihre Bilder
FARBANGABEN = {
    "h264_nvenc": f"setparams={_SRGB}",  # bekommt RGB, rechnet selbst und schreibt nur die Matrix dazu (nvenc.c)
    "libx264": f"format=yuv420p,setparams=colorspace=bt470bg:{_SRGB}"}  # hier rechnet vorher `scale`, ohne Angabe nach BT.601


def kodieren(kodierer: str, fps: int, qualitaet: str = "mittel") -> list[str]:
    """Jede Sekunde ein Schlüsselbild, damit sich der Puffer dort teilen lässt."""
    guete, rate = {"klein": "28", "mittel": "23", "hoch": "18"}[qualitaet], HOECHSTRATE[qualitaet]
    arten = {"h264_nvenc": ["-preset", "p4", "-rc", "vbr", "-cq", guete, "-b:v", "0"],
             "h264_amf": ["-quality", "balanced", "-rc", "vbr_peak", "-b:v", f"{rate // 2}M"],
             # Bitrate statt Güte: Mit „global_quality“ und „maxrate“ fiele FFmpeg auf eine feste, schlechtere Güte zurück
             "h264_qsv": ["-preset", "veryfast", "-b:v", f"{rate // 2}M"],
             "libx264": ["-preset", "ultrafast", "-crf", guete, "-pix_fmt", "yuv420p", "-sc_threshold", "0"]}
    return ["-c:v", kodierer, *arten[kodierer], "-maxrate", f"{rate}M", "-bufsize", f"{2 * rate}M", "-g", str(fps), "-bf", "0",
            "-fps_mode", "cfr", "-r", str(fps)]


def puffergrenze(laenge: int, qualitaet: str) -> int:
    """So viele Bytes darf der Puffer belegen, damit die eingestellte Länge auch beim unruhigsten Bild hineinpasst."""
    sekunden = laenge + 1 + RESERVE_STUECKE + 2  # „bufsize“ erlaubt einmal zwei Sekunden Vorschuss
    return max(GRENZE_BYTES, int(HOECHSTRATE[qualitaet] * 1e6 / 8 * 1.05 * sekunden))  # 5 % für Ton und Verpackung


def stueckausgabe(ordner: Path, ton: bool) -> list[str]:
    return (["-c:a", "aac", "-b:a", "192k", "-ac", "2", "-bsf:a", f"setts=ts=TS-{TONVORSPRUNG}/TB"] if ton else []) + [
        "-f", "segment", "-segment_time", "1", "-segment_format", "mpegts", "-segment_format_options",
        "flush_packets=1:mpegts_flags=+initial_discontinuity", os.path.join(str(ordner).replace("%", "%%"), "%08d.ts")]


def _ordne(namen: Iterable[str]) -> list[str]:
    """Nur Stücke. Erst die Länge: Nach 99999999.ts zählt FFmpeg mit neun Stellen weiter, und die sollen nicht als die ältesten gelten."""
    return sorted((n for n in namen if n.endswith(".ts") and n[:-3].isdecimal()), key=lambda n: (len(n), n))


def lies_stuecke(ordner: Path, hoechstens: int = 0) -> list[Path]:
    """Wie `stuecke`, wirft aber OSError: Wer danach löscht, darf einen unlesbaren Ordner nicht für leer halten."""
    return [ordner / n for n in _ordne(os.listdir(ordner))[-hoechstens:]]


def stuecke(ordner: Path, hoechstens: int = 0) -> list[Path]:
    """Der Reihe nach, mit `hoechstens` nur die neuesten."""
    try:
        return lies_stuecke(ordner, hoechstens)
    except OSError:
        return []


def groessen(ordner: Path) -> list[tuple[Path, int]]:
    """Alle Stücke der Reihe nach mit ihren Bytes. Unter Windows stehen sie schon in der Ordnerliste, nach jedem einzeln zu fragen dauert dort."""
    try:
        with os.scandir(ordner) as inhalt:
            eintraege = {e.name: e for e in inhalt}
    except OSError:
        return []
    namen = _ordne(eintraege)
    liste = []
    for name in namen:
        try:  # nur nach dem letzten einzeln: Solange FFmpeg daran schreibt, nennt die Liste eine alte Größe
            liste.append((ordner / name, (eintraege[name] if name != namen[-1] else ordner / name).stat().st_size))
        except OSError:
            continue  # eben verschwunden
    return liste


def belegt(ordner: Optional[Path]) -> int:
    return sum(g for _, g in groessen(ordner)) if ordner else 0


def nummer(stueck: Path) -> int:
    return int(stueck.stem)


def stueckname(nummer_: int) -> str:
    """So nennt FFmpeg das Stück mit dieser Nummer."""
    return f"{nummer_:08d}.ts"


def aufraeumen(ordner: Path, laenge: int, behalte_ab: Optional[int], grenze: int = GRENZE_BYTES) -> int:
    """Löscht alte Stücke, höchstens `JE_RUNDE`; Stücke einer laufenden Aufnahme (ab `behalte_ab`) bleiben. Gibt die Zahl der gelöschten zurück."""
    alle = groessen(ordner)
    frei = list(itertools.takewhile(lambda s: behalte_ab is None or nummer(s[0]) < behalte_ab, alle))
    zu_viel = max(0, len(alle) - (laenge + 1 + RESERVE_STUECKE))
    groesse = sum(g for _, g in frei)
    weg = 0
    for i, (stueck, eigene) in enumerate(frei[:JE_RUNDE]):
        if i >= zu_viel and groesse <= grenze:
            break
        groesse -= eigene
        try:
            stueck.unlink()
        except PermissionError:  # Windows: gerade liest jemand mit, etwa der Virenschutz; nächste Sekunde wieder, die anderen gehen schon
            continue
        weg += 1
    return weg


def lueckenlos(teile: Sequence[Path]) -> list[Path]:
    """Nur die neuesten, die direkt aufeinander folgen: Davor kann noch ein altes liegen, das sich nicht löschen ließ."""
    ab = next((i for i in range(len(teile) - 1, 0, -1) if nummer(teile[i]) - nummer(teile[i - 1]) != 1), 0)
    return list(teile[ab:])


def festhalten(teile: Sequence[Path], ziel: Path) -> list[Path]:
    """Hält Stücke für das Speichern fest, während der Puffer weiterläuft: fertige als harter Link, das letzte als Kopie."""
    ziel.mkdir(parents=True, exist_ok=True)
    fest = []
    for i, teil in enumerate(teile):
        neu = ziel / teil.name
        if i < len(teile) - 1:
            os.link(teil, neu)
        else:
            shutil.copyfile(teil, neu)
        fest.append(neu)
    return fest


def freier_name(ordner: Path, stamm: str, endung: str = ".mp4") -> Path:
    ziel, n = ordner / f"{stamm}{endung}", 2
    while ziel.exists():
        ziel, n = ordner / f"{stamm} ({n}){endung}", n + 1
    return ziel


def _neue_teildatei(ordner: Path, stamm: str) -> Path:
    """Legt eine eigene, versteckte Zwischendatei an, auch wenn mehrere Threads denselben Namen wollen."""
    while True:
        teil = freier_name(ordner, f".{stamm}", ".teil")
        try:
            os.close(os.open(teil, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return teil
        except FileExistsError:
            continue


def ohne_angefangenes(stueck: bytes) -> bytes:
    """Das letzte Stück eines Abschnitts ohne sein letztes Bild und ohne halbes Tonpaket.

    Hart beendet hört FFmpeg mitten darin auf. Der Rest des Bildes gäbe an der Naht einen sichtbaren Fehler, und mit einem halben
    Transportpaket verlöre der Leser den Takt. Ob das letzte Bild vollständig ist, steht nirgends; an der Naht fehlt eines nicht.
    """
    pakete = [stueck[i:i + _TS] for i in range(0, len(stueck) - _TS + 1, _TS)]
    spuren = [(p[1] & 0x1F) << 8 | p[2] for p in pakete]
    ab = {spur: i for i, (p, spur) in enumerate(zip(pakete, spuren)) if spur >= _TS_BILD and p[1] & 0x40}  # wo das Letzte jeder Spur beginnt
    for spur, i in list(ab.items()):
        if spur != _TS_BILD:
            p = pakete[i][5 + pakete[i][4] if pakete[i][3] & 0x20 else 4:]
            da = len(p) + sum(_TS - 4 - (q[4] + 1 if q[3] & 0x20 else 0) for q, s in zip(pakete[i + 1:], spuren[i + 1:]) if s == spur)
            if len(p) >= 6 and da >= 6 + (p[4] << 8 | p[5]):  # Ton nennt seine Länge
                del ab[spur]
    return b"".join(p for i, (p, spur) in enumerate(zip(pakete, spuren)) if i < ab.get(spur, len(pakete)))


_UMLAUF = 1 << 33  # die Zeiten in MPEG-TS zählen 90000 je Sekunde und beginnen nach 26,5 Stunden wieder bei null
_TONRAHMEN = 1920  # so lange klingt ein AAC-Rahmen (1024 Abtastwerte bei 48 kHz)


def _zeitstellen(stueck: bytes) -> Iterator[tuple[int, int]]:
    """(Spur, Stelle) jeder Zeit in einem Stück: PTS oder DTS, je fünf Bytes. Nur etwa hundert der vielen tausend Pakete haben eine."""
    # Hier beginnt ein Bild, ein Ton oder eine Tabelle. Ein abgerissener Anfang von weniger als fünf Bytes zählt nicht
    for treffer in re.finditer(rb"[\x40-\x5f]", stueck[1:max(0, len(stueck) - 3):_TS]):
        i = treffer.start() * _TS
        kopf = i + (5 + stueck[i + 4] if stueck[i + 3] & 0x20 else 4)
        if stueck[kopf:kopf + 3] == b"\0\0\1" and kopf + 19 <= min(i + _TS, len(stueck)):
            for stelle in range(kopf + 9, kopf + 9 + 5 * (0, 0, 1, 2)[stueck[kopf + 7] >> 6], 5):
                yield (stueck[i + 1] & 0x1F) << 8 | stueck[i + 2], stelle


def _lies_zeit(stueck: bytes, i: int) -> int:
    return (stueck[i] >> 1 & 7) << 30 | stueck[i + 1] << 22 | stueck[i + 2] >> 1 << 15 | stueck[i + 3] << 7 | stueck[i + 4] >> 1


def verschiebe(stueck: bytes, um: int) -> bytes:
    """Dasselbe Stück, nur gehen alle Zeiten um `um` vor."""
    neu = bytearray(stueck)
    for _, i in _zeitstellen(stueck):
        z = (_lies_zeit(stueck, i) + um) % _UMLAUF
        neu[i:i + 5] = bytes((stueck[i] & 0xF1 | z >> 30 << 1, z >> 22 & 0xFF, z >> 14 & 0xFE | 1, z >> 7 & 0xFF, z << 1 & 0xFE | 1))
    return bytes(neu)


def anfaenge(stueck: bytes) -> dict[int, int]:
    """Je Spur ihre erste Zeit."""
    zeiten: dict[int, int] = {}
    for spur, i in _zeitstellen(stueck):
        zeiten.setdefault(spur, _lies_zeit(stueck, i))
    return zeiten


def _tonrahmen(stueck: bytes, i: int, spur: int) -> int:
    """Wie viele AAC-Rahmen das Tonpaket hat, dessen Zeit bei `i` steht."""
    ab = i // _TS * _TS
    inhalt = stueck[i + 5:ab + _TS]
    for p in (stueck[k:k + _TS] for k in range(ab + _TS, len(stueck) - _TS + 1, _TS)):
        if (p[1] & 0x1F) << 8 | p[2] == spur:
            inhalt += p[5 + p[4] if p[3] & 0x20 else 4:]
    anzahl = stelle = 0
    while stelle + 7 <= len(inhalt) and inhalt[stelle] == 0xFF:
        stelle += max(7, (inhalt[stelle + 3] & 3) << 11 | inhalt[stelle + 4] << 3 | inhalt[stelle + 5] >> 5)
        anzahl += 1
    return anzahl


def enden(stueck: bytes) -> dict[int, int]:
    """Je Spur, wann ihr letztes Bild oder ihr letzter Ton vorbei ist."""
    stellen: dict[int, list[int]] = {}
    for spur, i in _zeitstellen(stueck):
        stellen.setdefault(spur, []).append(i)
    zeiten = {}
    for spur, alle in stellen.items():
        letzte = _lies_zeit(stueck, alle[-1])
        if spur == _TS_BILD:
            dauer = (letzte - _lies_zeit(stueck, alle[-2])) % _UMLAUF if len(alle) > 1 else 1500  # ein einziges Bild: wenigstens so viel, dass es nicht verschwindet
        else:
            dauer = _tonrahmen(stueck, alle[-1], spur) * _TONRAHMEN
        zeiten[spur] = (letzte + dauer) % _UMLAUF
    return zeiten


def anschluss(vorher: Mapping[int, int], nachher: Mapping[int, int]) -> int:
    """Um so viel muss der nächste Abschnitt später beginnen, damit er in keiner Spur auf dem vorigen liegt und sonst nichts fehlt."""
    abstaende = [(vorher[spur] - nachher[spur]) % _UMLAUF for spur in sorted(vorher.keys() & nachher.keys())]
    if not abstaende:
        return 0
    return abstaende[0] + max((a - abstaende[0] + _UMLAUF // 2) % _UMLAUF - _UMLAUF // 2 for a in abstaende)


def _naht(vorher: Sequence[Path], nachher: Sequence[Path]) -> int:
    """`anschluss` zweier Abschnitte. Nach einem Hänger endet das Bild einige Stücke früher als der Ton."""
    spuren = 1 + zaehle_ton(vorher[-1])
    ende, anfang = enden(ohne_angefangenes(vorher[-1].read_bytes())), {}
    for t in vorher[-2:-NAHT_SUCHT:-1]:
        if len(ende) >= spuren:
            break
        ende = {**enden(t.read_bytes()), **ende}
    for t in nachher[:NAHT_SUCHT]:
        anfang = {**anfaenge(t.read_bytes()), **anfang}
        if len(anfang) >= spuren:
            break
    return anschluss(ende, anfang)


def zaehle_ton(stueck: Path) -> int:
    """Zahl der Tonspuren aus der Programmtabelle, mit der FFmpeg jedes Stück beginnt."""
    with open(stueck, "rb") as datei:
        kopf = datei.read(20 * _TS)
    for p in (kopf[i:i + _TS] for i in range(0, len(kopf) - _TS + 1, _TS)):
        if p[1] & 0x40 and (p[1] & 0x1F) << 8 | p[2] == _TS_TABELLE:
            tabelle = p[5 + p[4] if p[3] & 0x20 else 4:]
            tabelle = tabelle[1 + tabelle[0]:] if tabelle else b""
            if len(tabelle) < 12:
                break
            stelle, ende = 12 + ((tabelle[10] & 0x0F) << 8 | tabelle[11]), ((tabelle[1] & 0x0F) << 8 | tabelle[2]) - 1  # ohne Prüfsumme
            arten = []
            while stelle + 5 <= min(ende, len(tabelle)):
                arten.append(tabelle[stelle])
                stelle += 5 + ((tabelle[stelle + 3] & 0x0F) << 8 | tabelle[stelle + 4])
            return arten.count(0x0F)  # AAC
    return 0


def _schon_ton(stueck: Path) -> bool:
    """Liegt schon ein Tonpaket darin? Angekündigt sind die Tonspuren immer, leer bleiben sie in der ersten Drittelsekunde nach dem Start
    von FFmpeg, unter Linux auch länger, wenn der Tonserver schweigt, und nach dessen Ende."""
    daten = stueck.read_bytes()
    return any(daten[i + 1] & 0x40 and (daten[i + 1] & 0x1F) << 8 | daten[i + 2] == _TS_TON for i in range(0, len(daten) - _TS + 1, _TS))


def _benenne(teil: Path, ordner: Path, stamm: str, endung: str) -> Path:
    """Gibt der fertigen Zwischendatei einen freien Namen, ohne je etwas zu überschreiben."""
    while True:
        ziel = freier_name(ordner, stamm, endung)
        try:
            os.link(teil, ziel)  # scheitert, wenn es die Datei inzwischen gibt
            return ziel
        except FileExistsError:
            continue
        except OSError:  # Dateisystem ohne harte Links
            try:
                os.close(os.open(ziel, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))  # Namen sichern
            except FileExistsError:
                continue
            try:
                os.replace(teil, ziel)  # ersetzt nur die eben selbst angelegte leere Datei
            except OSError:
                ziel.unlink(missing_ok=True)
                raise
            return ziel


def _lege_sicher_ab(teil: Path, ordner: Path, stamm: str, endung: str) -> Path:
    """Danach darf der Aufrufer löschen, woraus die Datei entstanden ist."""
    sichere(teil)
    ziel = _benenne(teil, ordner, stamm, endung)
    sichere(ordner)  # auch der neue Name
    return ziel


def ist_voll(fehler: BaseException) -> bool:
    return isinstance(fehler, OSError) and (fehler.errno in (errno.ENOSPC, errno.EDQUOT) or getattr(fehler, "winerror", None) == 112)


def ist_zu_gross(fehler: BaseException) -> bool:
    """Nimmt das Dateisystem keine so große Datei, auch wenn noch Platz ist? Dann hilft nur ein anderes Laufwerk."""
    return isinstance(fehler, OSError) and fehler.errno == errno.EFBIG


def _stiess_an(meldung: str, teil: Path) -> bool:
    """Scheiterte FFmpeg an der Höchstgröße des Dateisystems? Linux sagt das. Windows meldet auf FAT32 einen vollen Datenträger
    (`STATUS_DISK_FULL` in write.c des Treibers fastfat), deshalb zählt auch, dass die Datei genau an der Grenze endet."""
    if "File too large" in meldung:
        return True
    return FAT_GRENZE - 1024 ** 2 <= teil.stat().st_size <= FAT_GRENZE and shutil.disk_usage(teil.parent).free >= 1024 ** 2


def sichere(pfad: Path) -> None:
    """Kehrt erst zurück, wenn die Datei oder der Ordner auf dem Datenträger steht, und wirft OSError, wenn das nicht ging.

    Linux schreibt Neues sonst erst nach etwa 30 Sekunden zurück, das Löschen der Stücke aber schon nach 5: Nach einem Stromausfall
    dazwischen wäre beides weg. Manche Netzlaufwerke und FUSE lehnen es ab, dann bleibt es beim bloßen Schreiben."""
    if sys.platform == "win32" and pfad.is_dir():
        return  # dort gibt es das nur für Dateien
    try:
        griff = os.open(pfad, os.O_RDWR | getattr(os, "O_BINARY", 0) if sys.platform == "win32" else os.O_RDONLY)
    except OSError as fehler:
        _log.warning("Nicht zu öffnen und deshalb nicht gleich gesichert: %s", fehler)
        return
    try:
        if sys.platform == "win32":
            from .windows.win32 import sichere_griff

            sichere_griff(griff)
        else:
            os.fsync(griff)
    except OSError as fehler:
        nummer_ = getattr(fehler, "winerror", None)
        if (nummer_ not in (1, 50)) if nummer_ else (fehler.errno not in _OHNE_FSYNC):  # ERROR_INVALID_FUNCTION, ERROR_NOT_SUPPORTED
            raise
        _log.info("Dieses Laufwerk kennt kein fsync: %s", fehler)
    finally:
        os.close(griff)


def entferne(teil: Path) -> None:
    """Löscht eine Teildatei. Unter Windows hält ein Virenscanner sie manchmal noch kurz offen."""
    for _ in range(20):
        try:
            teil.unlink(missing_ok=True)
            return
        except OSError:
            time.sleep(0.1)
    _log.error("Teildatei ließ sich nicht löschen: %s", teil)


def zusammenfuegen(teile: Sequence[Path], ordner: Path, stamm: str, naehte: Collection[int] = (),
                   melde: Callable[[int], None] = lambda getan: None) -> Path:
    """Fügt Stücke ohne Neukodierung zu einer MP4 zusammen. Vorhandene Dateien werden nie überschrieben.

    `naehte`: Mit diesen Stücken (gezählt ab 0) beginnt jeweils ein neuer Abschnitt, meist ein neuer Lauf von FFmpeg, dessen Zeit wieder
    bei null anfängt. Das glättet Clipsel selbst: Nach einem ersten Lauf von über einer Minute hielte FFmpeg den Sprung zurück für den
    Umlauf der Zeit nach 26,5 Stunden, und nach einer Lücke in demselben Lauf stünde so lange das Bild.
    `melde` erfährt nach jedem Stück, wie viele Bytes FFmpeg schon hat.
    """
    lege_clipordner(ordner)
    groesse, getan = sum(t.stat().st_size for t in teile), 0
    # Fehlt an einer Naht einer Spur viel, etwa nach einem Hänger das Bild, schöbe FFmpeg sie sonst nach zehn Sekunden Lücke gegen die andere.
    # Größer als elf Stunden darf die Schwelle nicht sein, sonst übersähe es den Umlauf der Zeit.
    naht = ["-dts_delta_threshold", "40000"] if naehte else []
    # Ein hart beendeter Abschnitt hört oft mitten in einem Paket auf; bliebe das drin, scheiterte daran die ganze Datei. Das gilt
    # auch ohne Naht, etwa für eine nach einem Absturz gerettete Aufnahme.
    befehl = _FF + naht + ["-fflags", "+discardcorrupt", "-f", "mpegts", "-i", "pipe:0", "-map", "0", "-c", "copy"]
    befehl.remove("-nostdin")
    spuren = zaehle_ton(teile[0])
    if spuren and not any(map(_schon_ton, teile)):  # mit leeren Tonspuren gäbe es gar keine Datei
        befehl += ["-an"]
    elif spuren == len(tonspuren.NAMEN):
        befehl += tonspuren.benenne()
    if groesse < FASTSTART_BIS:
        befehl += ["-movflags", "+faststart"]
    teil = _neue_teildatei(ordner, stamm)
    try:
        # stderr in eine Datei: eine volle Pipe würde FFmpeg anhalten, während noch in stdin geschrieben wird
        with tempfile.TemporaryFile() as fehler:
            with subprocess.Popen(befehl + ["-y", "-f", "mp4", str(teil)], stdin=subprocess.PIPE, stderr=fehler,
                                  **OHNE_FENSTER) as p:
                assert p.stdin is not None
                abbruch: Optional[OSError] = None
                um, gesichert, grenzen = 0, 0, sorted({0, *naehte, len(teile)})
                try:
                    try:
                        for i, t in enumerate(teile):
                            with open(t, "rb") as f:
                                if i in naehte:
                                    k = grenzen.index(i)
                                    um = (um + _naht(teile[grenzen[k - 1]:i], teile[i:grenzen[k + 1]])) % _UMLAUF
                                if um or i + 1 in naehte:
                                    daten = verschiebe(f.read(), um)
                                    p.stdin.write(ohne_angefangenes(daten) if i + 1 in naehte else daten)
                                else:
                                    shutil.copyfileobj(f, p.stdin, 1024 * 1024)
                                getan += f.tell()
                            if getan - gesichert >= SICHERE_JE:
                                gesichert = getan
                                sichere(teil)
                            melde(getan)
                    finally:
                        p.stdin.close()  # auch der Rest im Schreibpuffer hat dann vielleicht keinen Empfänger mehr
                except OSError as grund:
                    if grund.errno not in _OHNE_LESER:
                        raise
                    abbruch = grund  # FFmpeg hat abgebrochen; warum, steht in stderr
                code = p.wait()
            fehler.seek(0)
            meldung = fehler.read().decode("utf-8", "replace").strip()
        if code != 0 and _stiess_an(meldung, teil):
            raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
        # Unter Windows nennt FFmpeg den Grund nicht immer; noch steht die halbe Datei da, dann ist es am freien Platz zu sehen
        if code != 0 and ("No space left on device" in meldung or "Disk quota exceeded" in meldung or shutil.disk_usage(ordner).free < 1024 ** 2):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        if code != 0 or teil.stat().st_size == 0:
            raise RuntimeError(meldung.splitlines()[-1] if meldung else Satz("FFmpeg endete mit Code {code}", code=code))
        if abbruch is not None:
            raise abbruch  # FFmpeg meldet keinen Fehler, hat aber nicht alles bekommen
        return _lege_sicher_ab(teil, ordner, stamm, ".mp4")
    finally:
        entferne(teil)  # wirft nie: Der Clip ist an dieser Stelle vielleicht schon fertig


def bis_zum_neuesten_bild(teile: Sequence[Path]) -> Optional[tuple[bytes, int]]:
    """(MPEG-TS bis zum neuesten ganzen Bild, Zahl der Bilder darin) aus den neuesten Stücken; None, wenn noch keines fertig ist.

    Am letzten Bild des letzten Stücks schreibt FFmpeg vielleicht gerade noch, deshalb zählt erst das davor.
    """
    for stueck in reversed(teile[-2:]):
        daten = stueck.read_bytes()
        anfaenge = [i for i in range(0, len(daten) - _TS + 1, _TS)
                    if daten[i + 1] & 0x40 and (daten[i + 1] & 0x1F) << 8 | daten[i + 2] == _TS_BILD]
        if stueck == teile[-1] and anfaenge:
            daten = daten[:anfaenge.pop()]
        if anfaenge:
            return daten, len(anfaenge)
    return None


def als_png(daten: bytes, bilder: int) -> bytes:
    """Das letzte der `bilder` in einem Stück. Rechnet höchstens eine Sekunde Video durch, mit wenigen Threads neben dem Spiel."""
    befehl = [*_FF, "-threads", "2", "-f", "mpegts", "-i", "pipe:0", "-map", "0:v:0", "-vf", f"select=gte(n\\,{bilder - 1}),format=rgb24",
              "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1"]
    befehl.remove("-nostdin")
    lauf = subprocess.run(befehl, input=daten, capture_output=True, timeout=30, **NEBENHER)
    if lauf.returncode != 0 or not lauf.stdout:
        zeilen = lauf.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(zeilen[-1] if zeilen else Satz("FFmpeg endete mit Code {code}", code=lauf.returncode))
    return lauf.stdout


def lege_png_ab(png: bytes, ordner: Path, stamm: str) -> Path:
    lege_clipordner(ordner)
    teil = _neue_teildatei(ordner, stamm)
    try:
        teil.write_bytes(png)
        return _lege_sicher_ab(teil, ordner, stamm, ".png")
    finally:
        entferne(teil)  # wirft nie: Das Bild ist an dieser Stelle vielleicht schon fertig

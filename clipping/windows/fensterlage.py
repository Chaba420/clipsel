"""Wo das Hauptfenster zuletzt war: merken, lesen und auf die Bildschirme einpassen, die es jetzt gibt."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, Optional, Sequence

from ..gemeinsam import mindestmass

if TYPE_CHECKING:
    from .malen import Schirm

_GRENZE = 100_000  # Windows selbst rechnet mit höchstens 32767
_RAND_HOECHSTENS = 100  # üblich sind 7 bei 96 dpi


class Lage(NamedTuple):
    x: int
    y: int
    breite: int
    hoehe: int
    dpi: int  # Vergrößerung, bei der diese Maße galten
    maximiert: bool = False  # die Maße sind dann die, zu denen es zurückkehrt
    # Unsichtbarer Rahmen links, oben, rechts, unten: Am Rand angedockt ragt das Fenster damit über den Arbeitsbereich hinaus
    rand: tuple[int, int, int, int] = (0, 0, 0, 0)


def lies(datei: Path) -> Optional[Lage]:
    """None, wenn nichts Brauchbares da ist; dann öffnet das Fenster wie beim ersten Mal."""
    try:
        roh = json.loads(datei.read_text("utf-8"))
        lage = Lage(**roh)
        lage = lage._replace(rand=tuple(lage.rand))
    except (OSError, ValueError, TypeError, RecursionError):
        return None
    if len(lage.rand) != 4 or any(type(r) is not int or not 0 <= r <= _RAND_HOECHSTENS for r in lage.rand):
        return None
    zahlen = lage[:5]
    if any(type(z) is not int or abs(z) > _GRENZE for z in zahlen) or type(lage.maximiert) is not bool:
        return None
    return lage if lage.breite > 0 and lage.hoehe > 0 and 48 <= lage.dpi <= 960 else None


def schreibe(datei: Path, lage: Lage) -> None:
    teil = datei.with_suffix(".teil")
    try:
        datei.parent.mkdir(parents=True, exist_ok=True)
        teil.write_text(json.dumps(lage._asdict()), "utf-8")
        os.replace(teil, datei)
    except OSError:
        pass  # nicht wichtig genug für eine Meldung


def unsichtbar(ganz: tuple[int, int, int, int], sichtbar: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Der Rahmen zwischen beiden Rechtecken (links, oben, rechts, unten). Ohne brauchbare Angabe keiner."""
    rand = (sichtbar[0] - ganz[0], sichtbar[1] - ganz[1], ganz[2] - sichtbar[2], ganz[3] - sichtbar[3])
    return rand if all(0 <= r <= _RAND_HOECHSTENS for r in rand) else (0, 0, 0, 0)


def _gemeinsam(lage: Lage, schirm: Schirm) -> int:
    x, y, breite, hoehe = schirm.arbeit
    b = min(lage.x + lage.breite, x + breite) - max(lage.x, x)
    h = min(lage.y + lage.hoehe, y + hoehe) - max(lage.y, y)
    return b * h if b > 0 and h > 0 else 0


def schirm_zu(lage: Lage, schirme: Sequence[Schirm]) -> Optional[Schirm]:
    """Der Bildschirm mit dem größten Teil des Fensters; None, wenn es auf keinem zu sehen wäre."""
    bester = max(schirme, key=lambda s: _gemeinsam(lage, s), default=None)
    return bester if bester and _gemeinsam(lage, bester) else None


def passe_ein(lage: Lage, schirme: Sequence[Schirm]) -> Lage:
    """Alles Sichtbare in den Arbeitsbereich, bei anderer Vergrößerung gleich groß fürs Auge. Fehlt sein Bildschirm: mittig auf den Hauptbildschirm."""
    schirm = schirm_zu(lage, schirme)
    ziel = schirm or next((s for s in schirme if s.haupt), schirme[0])
    links, oben, breite, hoehe = ziel.arbeit
    dpi = round(ziel.faktor * 96)
    rand = tuple(r * dpi // lage.dpi for r in lage.rand)
    min_b, min_h = mindestmass([(breite, hoehe)], dpi / 96)
    links, oben, breite, hoehe = links - rand[0], oben - rand[1], breite + rand[0] + rand[2], hoehe + rand[1] + rand[3]
    b, h = (min(max(mass * dpi // lage.dpi, kleinstes), platz)
            for mass, kleinstes, platz in ((lage.breite, min_b + rand[0] + rand[2], breite), (lage.hoehe, min_h + rand[1] + rand[3], hoehe)))
    if schirm is None:
        x, y = links + (breite - b) // 2, oben + (hoehe - h) // 2
    else:
        x, y = min(max(lage.x, links), links + breite - b), min(max(lage.y, oben), oben + hoehe - h)
    return Lage(x, y, b, h, dpi, lage.maximiert, rand)

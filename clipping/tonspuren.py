"""Clips mit Computerton und Mikrofon auch einzeln: die Namen ihrer drei Tonspuren und woran Clipsel sie wiedererkennt."""
from __future__ import annotations

from typing import Collection, Sequence

from .englisch import TEXTE
from .sprache import Satz, t

# Die fertige Mischung steht vorn: Browser, Discord und die meisten Abspieler nehmen nur die erste Spur
NAMEN = (Satz("Alles zusammen"), Satz("Computerton"), Satz("Mikrofon"))
_BEKANNT = [{str(n), TEXTE.get(n, n)} for n in NAMEN]  # der Clip kann in der anderen Sprache entstanden sein


def benenne() -> list[str]:
    """Optionen für FFmpeg. In MP4 steht der Name doppelt: „title“ zeigen manche Programme, aber FFmpeg liest nur „handler_name“ zurück."""
    return [teil for i, name in enumerate(NAMEN) for feld in ("title", "handler_name") for teil in (f"-metadata:s:a:{i}", f"{feld}={t(name)}")]


def sind_einzeln(namen: Sequence[Collection[str]]) -> bool:
    """`namen` sind die Namen jeder Tonspur einer Datei. True nur bei eigenen Clips: Mischung, Computerton, Mikrofon."""
    return len(namen) == len(NAMEN) and all(not bekannt.isdisjoint(n) for bekannt, n in zip(_BEKANNT, namen))

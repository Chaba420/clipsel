"""Woraus der Motor Dateien macht: die Abschnitte eines Clips oder einer Aufnahme, was davon in eine Datei passt und wie sie heißt."""
from __future__ import annotations

import filecmp
import itertools
import logging
import os
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Collection, Optional, Sequence

from . import aufnahme
from .sprache import t

TONTEIL = " | "  # in der Sorte: davor das Bild, dahinter die Tonspuren
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Abschnitt:
    """Was eine Aufnahme ohne Unterbrechung aufgenommen hat."""
    ordner: Path
    teile: list[Path]
    sorte: str  # nur gleiche Sorten passen in eine Datei
    teil: int = 0  # eines Clips aus `von` Dateien; 0: noch nicht festgelegt
    von: int = 0
    ablage: Optional[Path] = None  # Was hier liegt, gehört auch dazu, meist das meiste (`Motor._lagere_aus`); gelesen wird es erst beim Speichern


def zeitstempel(zeit: float) -> str:
    return time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(zeit))


def aufnahmename(zeit: str, teil: int, gerettet: bool) -> str:
    """`teil` 0: Die Aufnahme ist nicht geteilt."""
    if teil:
        return t("Aufnahme {zeit} Teil {teil} (wiederhergestellt)", zeit=zeit, teil=teil) if gerettet else t("Aufnahme {zeit} Teil {teil}", zeit=zeit, teil=teil)
    return t("Aufnahme {zeit} (wiederhergestellt)", zeit=zeit) if gerettet else t("Aufnahme {zeit}", zeit=zeit)


def clipname(zeit: str, teil: int) -> str:
    return t("Clip {zeit} Teil {teil}", zeit=zeit, teil=teil) if teil else t("Clip {zeit}", zeit=zeit)


def gruppiere(abschnitte: list[Abschnitt]) -> list[list[Abschnitt]]:
    """Was in eine Datei passt; zwei gerettete Teile nie, dazwischen fehlt der schon gespeicherte."""
    return [list(g) for _, g in itertools.groupby(abschnitte, key=lambda a: (a.sorte, a.teil))]


def vollstaendig(teile: Sequence[Path], naehte: Sequence[int], ablagen: Sequence[Optional[Path]]) -> tuple[Sequence[Path], Sequence[int]]:
    """Alle Stücke und Nähte, auch mit dem, was in den Ablagen liegt (eine je Abschnitt oder None). Das dauert bei Zehntausenden.

    Brach das Festhalten am Ende der Aufnahme ab, liegt dasselbe Stück an beiden Orten. Dann zählt das aus `teile`, die Kopie ist vielleicht halb."""
    if not any(ablagen):
        return teile, naehte
    alle: list[Path] = []
    neu = []
    grenzen = [0, *naehte, len(teile)]
    for ablage, von, bis in zip(ablagen, grenzen, grenzen[1:]):
        neu.append(len(alle))
        eigene = {s.name: s for s in [*(aufnahme.lies_stuecke(ablage) if ablage else []), *teile[von:bis]]}
        alle += [s for s in sorted(eigene.values(), key=aufnahme.nummer) if s.stat().st_size > 0]
    return alle, neu[1:]


def warum_geteilt(gruppen: list[list[Abschnitt]], teil: int, teile: int) -> str:
    bilder = {bild if trenner else a.sorte for g in gruppen for a in g for bild, trenner, _ in [a.sorte.partition(TONTEIL)]}
    if len(bilder) == 1 and TONTEIL in gruppen[0][0].sorte:
        return t("Teil {teil} von {teile}, weil sich zwischendurch die Tonspuren geändert haben.", teil=teil, teile=teile)
    return t("Teil {teil} von {teile}, weil sich zwischendurch das Bildformat geändert hat.", teil=teil, teile=teile)


def nummeriere(abschnitte: list[Abschnitt]) -> list[Abschnitt]:
    """Legt fest, der wievielte Teil eines Clips aus mehreren Dateien jeder Abschnitt ist."""
    gruppen = gruppiere(abschnitte)
    return [replace(a, teil=teil, von=len(gruppen)) for teil, g in enumerate(gruppen, 1) for a in g] if len(gruppen) > 1 else abschnitte


def ohne_doppel(neu: Path, stempel: str, gemeldet: Collection[Path]) -> Path:
    """Brach ein früherer Versuch erst nach dem letzten Schritt ab, liegt derselbe Clip schon da. Dann bleibt nur der ältere.

    `stempel` steht in jedem Namen, den dieser Clip haben kann: Zwei Clips kurz nach einem Wechsel der Auflösung haben oft denselben
    „Teil 1“, und jeder behält seinen. `gemeldet`: Clips, die nicht von so einem Versuch stammen können."""
    try:
        groesse = neu.stat().st_size
        with os.scandir(neu.parent) as inhalt:
            gleich_gross = [Path(e.path) for e in inhalt if stempel in e.name and e.name.endswith(neu.suffix) and e.stat().st_size == groesse]
        for alt in gleich_gross:
            if alt != neu and alt not in gemeldet and filecmp.cmp(alt, neu, shallow=False):
                neu.unlink()
                return alt
    except OSError:
        _log.warning("Nicht nachzusehen, ob es den Clip schon gibt", exc_info=True)
    return neu

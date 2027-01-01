"""Flächen und Bildschirme als reine Daten, für jedes Betriebssystem gleich."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

_KNAPP = 1


@dataclass(frozen=True)
class Flaeche:
    x: int
    y: int
    breite: int
    hoehe: int

    def zugeschnitten(self, breite: int, hoehe: int) -> Optional["Flaeche"]:
        """Auf den Gesamtbildschirm begrenzt und auf gerade Maße gerundet; None, wenn zu klein für den Encoder."""
        links, oben = max(0, self.x), max(0, self.y)
        b = (min(breite, self.x + self.breite) - links) // 2 * 2
        h = (min(hoehe, self.y + self.hoehe) - oben) // 2 * 2
        return Flaeche(links, oben, b, h) if b >= 160 and h >= 90 else None

    def deckt(self, andere: "Flaeche") -> bool:
        """Liegt `andere` ganz darin? Manche Spiele machen ihr Fenster einen Bildpunkt kleiner, damit Windows es nicht umschaltet."""
        return (self.x <= andere.x + _KNAPP and self.y <= andere.y + _KNAPP
                and self.x + self.breite >= andere.x + andere.breite - _KNAPP and self.y + self.hoehe >= andere.y + andere.hoehe - _KNAPP)

    def schnitt(self, x: int, y: int, breite: int, hoehe: int) -> Optional["Flaeche"]:
        """Der Teil dieses Bereichs, der hier liegt."""
        links, oben = max(self.x, x), max(self.y, y)
        b, h = min(self.x + self.breite, x + breite) - links, min(self.y + self.hoehe, y + hoehe) - oben
        return Flaeche(links, oben, b, h) if b > 0 and h > 0 else None


@dataclass(frozen=True)
class Monitor:
    name: str
    haupt: bool
    flaeche: Flaeche

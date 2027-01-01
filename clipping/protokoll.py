"""Was nicht ins Protokoll gehört: Es wird mit Fehlermeldungen verschickt, Kontoname und Namen von Clips und Videos bleiben draußen."""
from __future__ import annotations

import logging
import re
from pathlib import Path

# Auch, was nur über „Alle Dateien“ oder vom Hineinziehen kommt, etwa von Kameras
_ENDUNGEN = ("mp4|mkv|webm|mov|avi|gif|m4v|ts|flv|wmv|mpe?g|mp3|m4a|opus|ogg|flac|wav|aac|wma|png|teil|"
             "m2ts?|mts|m2v|3gp|3g2|vob|ogv|oga|f4v|asf|mxf|dv|divx|qt|mka|m4b|mp2|ac3|aiff?|amr|caf|jpe?g|webp")
# Ein ganzer Pfad bis zur Endung, auch mit Leerzeichen; `repr` und JSON verdoppeln die Schrägstriche
_MEDIEN = re.compile(rf"(?:\b[A-Za-z]:|\\\\|(?<![\w.])/)[\\/]*(?:[^:*?\"<>|\r\n\\/]+[\\/]+)*[^:*?\"<>|\r\n\\/]+\.({_ENDUNGEN})\b", re.IGNORECASE)
_KONTO = re.compile(r"(\b[A-Za-z]:[\\/]+Users[\\/]+)[^\\/:*?\"<>|\r\n]+", re.IGNORECASE)


def saeubere(text: str) -> str:
    text = _MEDIEN.sub(lambda t: f"<Datei>.{t[1]}", text)
    heim = str(Path.home())
    if len(heim) > 3:
        for so in (heim, heim.replace("\\", "\\\\"), heim.replace("\\", "/")):
            text = re.sub(re.escape(so) + r"(?!\w)", "<Benutzer>", text, flags=re.IGNORECASE)
    return _KONTO.sub(r"\1<Benutzer>", text)


class Schreiber(logging.Formatter):
    def format(self, eintrag: logging.LogRecord) -> str:
        return saeubere(super().format(eintrag))

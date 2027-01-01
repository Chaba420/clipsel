"""Die Angaben für „Info zu Clipsel“, die sich für eine Fehlermeldung kopieren lassen: keine Pfade, keine Namen, nichts über Clips."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import Any

from . import NAME, VERSION
from .prozess import NEBENHER
from .sprache import t
from .umwandler import grafikkarte_da


def _system() -> str:
    if sys.platform == "win32":
        gross, klein, bau = sys.getwindowsversion()[:3]
        # Windows 11 nennt sich selbst noch 10.0, erst die Baunummer unterscheidet
        return f"Windows {11 if bau >= 22000 else gross} ({gross}.{klein}.{bau})"
    import platform  # erst hier: Den Start soll es nicht verzögern

    try:
        name = platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, KeyError):
        name = "Linux"
    art = {"x11": "X11", "wayland": "Wayland"}.get(os.environ.get("XDG_SESSION_TYPE", ""))
    return f"{name}, {art}" if art else name


def _ffmpeg() -> str:
    """Nur die Fassung; die übrige Ausgabe nennt Ordner des Rechners, auf dem FFmpeg gebaut wurde."""
    try:
        lauf = subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=15, stdin=subprocess.DEVNULL, **NEBENHER)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    treffer = re.match(rb"ffmpeg version (\S+)", lauf.stdout)
    return treffer[1].decode("ascii", "replace") if treffer else ""


def angaben() -> dict[str, Any]:
    """Fragt FFmpeg und die Grafikkarte, dauert also: nie im Hauptthread."""
    return {"system": _system(), "ffmpeg": _ffmpeg(), "karte": grafikkarte_da()}


def text(werte: dict[str, Any]) -> str:
    """Was in die Zwischenablage kommt, in der gewählten Sprache."""
    return "\n".join((f"{NAME} {VERSION}", t("System: {system}", system=werte["system"]),
                      t("FFmpeg: {fassung}", fassung=werte["ffmpeg"] or t("nicht gefunden")),
                      t("Grafikkarten-Encoder: {da}", da=t("ja") if werte["karte"] else t("nein"))))

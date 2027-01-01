"""Legt einen Clip unter Linux in den Papierkorb. Löscht nie endgültig."""
from __future__ import annotations

import logging
from pathlib import Path

from gi.repository import Gio, GLib

from .sprache import t
from .verwalten import WEG, Hindernis

_log = logging.getLogger(__name__)


def wirf_weg(pfad: Path) -> bool:
    """True: liegt im Papierkorb. Wirft Hindernis, dann ist der Clip unverändert da."""
    try:
        if Gio.File.new_for_path(str(pfad)).trash(None):
            return True
        raise Hindernis(t("Der Clip ließ sich nicht in den Papierkorb legen."))
    except GLib.Error as fehler:
        _log.warning("Papierkorb: %s", fehler.message)
        if fehler.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
            raise Hindernis(t(WEG)) from None
        if fehler.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
            raise Hindernis(t("Für diesen Ordner gibt es keinen Papierkorb. Der Clip bleibt, wo er ist.")) from None
        if (fehler.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FILENAME_TOO_LONG)
                or fehler.matches(GLib.file_error_quark(), GLib.FileError.NAMETOOLONG)):  # der Papierkorb hängt noch etwas an den Namen an
            raise Hindernis(t("Der Name ist zu lang für den Papierkorb. Gib dem Clip vorher einen kürzeren Namen.")) from None
        raise Hindernis(t("Der Clip ließ sich nicht in den Papierkorb legen. Er bleibt, wo er ist.")) from None

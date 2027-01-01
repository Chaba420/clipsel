"""Wählt die zum Betriebssystem passenden Teile, die auch ohne Oberfläche gebraucht werden."""
import sys

if sys.platform == "win32":
    from .windows.bildschirm import Bildschirm
    from .windows.strom import Strom
    from .windows.ton import Pegelmesser, mikrofone
    from .windows.vordergrund import merke_vorn, vollbild_vorn
else:
    from .bildschirm import Bildschirm
    from .strom import Strom
    from .ton import Pegelmesser, mikrofone
    from .vordergrund import merke_vorn, vollbild_vorn

__all__ = ["Bildschirm", "Pegelmesser", "Strom", "merke_vorn", "mikrofone", "vollbild_vorn"]

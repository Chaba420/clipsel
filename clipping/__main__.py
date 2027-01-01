"""Start: python3 -m clipping"""
import os
import sys

from .prozess import verlasse

if sys.platform == "win32":
    from .windows.programm import starte
else:
    # Mit dem NVIDIA-Treiber bleibt das WebKit-Fenster sonst schwarz; muss vor dem ersten GTK-Import stehen.
    if os.path.exists("/proc/driver/nvidia"):
        os.environ.setdefault("WEBKIT_DMABUF_RENDERER_FORCE_SHM", "1")
    from .programm import starte

if __name__ == "__main__":
    verlasse(starte())

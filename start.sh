#!/bin/sh
# Startet das Programm aus diesem Ordner.
cd "$(dirname "$0")" && exec python3 -m clipping "$@"

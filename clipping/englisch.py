"""Englische Texte zu allem, was aus Python kommt: deutscher Satz, wie er im Code steht, und seine Übersetzung.

Die Platzhalter sind dieselben wie im Schlüssel. Texte der Seite stehen in `ui/englisch.js`. `tests/test_sprache.py` findet, was
hier fehlt oder übrig ist.
"""
from __future__ import annotations

import sys

_WINDOWS = sys.platform == "win32"
_KORB = "Recycle Bin" if _WINDOWS else "trash"  # so heißt der Papierkorb auf dem jeweiligen System

TEXTE: dict[str, str] = {
    # Speichern, Kopieren, Öffnen
    "Clip gespeichert": "Clip saved",
    "Clip gespeichert und kopiert": "Clip saved and copied",
    "1 Clip nachträglich gespeichert": "1 waiting clip saved",
    "{n} Clips nachträglich gespeichert": "{n} waiting clips saved",
    "Bild gespeichert": "Picture saved",
    "Bild gespeichert und kopiert": "Picture saved and copied",
    "„{name}“ gespeichert": "“{name}” saved",
    "„{name}“ gespeichert und kopiert": "“{name}” saved and copied",
    "Der Clip liegt in {pfad}, lässt sich aber nicht lesen.": "The clip is in {pfad}, but it can’t be read.",
    "In die Zwischenablage kopiert": "Copied to the clipboard",
    "Kopiert, {groesse} groß. Zum Verschicken nimm „Klein kopieren“.": "Copied, {groesse}. To send it, use “Copy small”.",
    "{n} Clips in die Zwischenablage kopiert": "{n} clips copied to the clipboard",
    "{n} von {alle} Clips kopiert. Die anderen sind nicht mehr im Clip-Ordner.":
        "{n} of {alle} clips copied. The others are no longer in the clip folder.",
    "Kopieren ging nicht": "Couldn’t copy",
    "Schon klein genug. In die Zwischenablage kopiert": "Already small enough. Copied to the clipboard",
    "Kleine Fassung in die Zwischenablage kopiert": "Small version copied to the clipboard",
    "Dieser Clip wird schon verkleinert.": "This clip is already being made smaller.",
    "Es wird noch ein anderer Clip verkleinert.": "Another clip is still being made smaller.",
    "„{name}“ ist jetzt klein genug. Du hast inzwischen etwas anderes kopiert.":
        "“{name}” is small enough now. You copied something else in the meantime.",
    "„{name}“ ist jetzt klein genug, aber das Kopieren ging nicht.": "“{name}” is small enough now, but it couldn’t be copied.",
    "Die kleine Fassung ist fertig. Kopieren kannst du sie in Clipsel.": "The small version is ready. You can copy it in Clipsel.",
    "{text} („{name}“)": "{text} (“{name}”)",
    "Klein kopieren": "Copy small",
    "Wartet …": "Waiting…",
    "{n} %": "{n}%",
    "Der Ordner ließ sich nicht öffnen.": "The folder couldn’t be opened.",
    "In diesen Ordner lässt sich nicht schreiben.": "You can’t save to this folder.",
    "Nur Dateien von diesem Computer lassen sich hineinziehen.": "You can only drag in files from this computer.",
    "„Mit Windows starten“ ließ sich nicht ändern.": "“Start with Windows” couldn’t be changed.",
    "„Beim Anmelden starten“ ließ sich nicht ändern.": "“Start at login” couldn’t be changed.",
    "„Im Anwendungsmenü anzeigen“ ließ sich nicht ändern.": "“Show in application menu” couldn’t be changed.",
    "Die Einstellungen konnten nicht gespeichert werden. Sie gelten nur bis zum Beenden.":
        "The settings couldn’t be saved. They only last until you quit.",
    "Die Einstellungen waren nicht lesbar. Es gelten die Vorgaben.": "The settings couldn’t be read. The defaults are used instead.",

    # Namen der Tonspuren in der Datei
    "Alles zusammen": "Everything together",
    "Computerton": "Computer sound",
    "Mikrofon": "Microphone",

    # Clips verwalten
    "Du ziehst {n} von {alle} Clips. Die anderen sind nicht mehr im Clip-Ordner.":
        "You’re dragging {n} of {alle} clips. The others are no longer in the clip folder.",
    "Diese Clips sind nicht mehr im Clip-Ordner.": "These clips are no longer in the clip folder.",
    "Diesen Clip gibt es nicht mehr.": "This clip no longer exists.",
    "Dieser Clip ist nicht mehr im Clip-Ordner.": "This clip is no longer in the clip folder.",
    "Dieser Clip wird gerade umgewandelt, geschnitten oder zusammengefügt. Warte, bis das fertig ist.":
        "This clip is being converted, edited, or joined right now. Wait until that’s done.",
    "Der Clip heißt jetzt „{name}“": "The clip is now called “{name}”",
    "Der Clip ist gerade in einem Programm geöffnet. Schließe ihn dort und versuche es noch einmal.":
        "The clip is open in another program. Close it there and try again.",
    "Der Clip ist nicht mehr da.": "The clip is gone.",
    "Es gibt schon einen Clip „{name}“.": "There’s already a clip called “{name}”.",
    "Das Umbenennen ist nicht gelungen.": "The clip couldn’t be renamed.",
    "Der Clip darf hier nicht umbenannt werden.": "You don’t have permission to rename the clip here.",
    "Der Name ist zu lang.": "The name is too long.",
    "Der Name darf nicht leer sein.": "The name can’t be empty.",
    'Diese Zeichen gehen in Dateinamen nicht: \\ / : * ? " < > |': 'File names can’t contain these characters: \\ / : * ? " < > |',
    "Der Name enthält unsichtbare Zeichen, die in Dateinamen nicht gehen.": "The name has invisible characters that file names can’t contain.",
    "Der Name darf nicht mit einem Punkt beginnen oder enden.": "The name can’t start or end with a period.",
    "Der Name darf nicht mit einem Leerzeichen beginnen oder enden.": "The name can’t start or end with a space.",
    "„{name}“ ist unter Windows für Geräte reserviert. Bitte einen anderen Namen wählen.":
        "Windows reserves “{name}” for devices. Please choose another name.",
    "Der Stern ließ sich nicht speichern.": "The star couldn’t be saved.",
    "Nicht alle Sterne deiner Clips waren lesbar. Setze fehlende bitte neu.": "Some of your clips’ stars couldn’t be read. Please add any missing ones again.",
    "{n} Clips kommen in den Papierkorb …": f"Moving {{n}} clips to the {_KORB}…",
    "„{name}“ liegt im Papierkorb": f"“{{name}}” is in the {_KORB}",
    "„{name}“ ist endgültig gelöscht": "“{name}” is permanently deleted",
    "{n} Clips liegen im Papierkorb": f"{{n}} clips are in the {_KORB}",
    "{n} Clips sind endgültig gelöscht": "{n} clips are permanently deleted",
    "{n} Clips sind gelöscht, {endgueltig} davon endgültig": "{n} clips are deleted, {endgueltig} of them permanently",
    "1 von {alle} Clips liegt im Papierkorb.": f"1 of {{alle}} clips is in the {_KORB}.",
    "{n} von {alle} Clips liegen im Papierkorb.": f"{{n}} of {{alle}} clips are in the {_KORB}.",
    "1 von {alle} Clips ist endgültig gelöscht.": "1 of {alle} clips is permanently deleted.",
    "{n} von {alle} Clips sind endgültig gelöscht.": "{n} of {alle} clips are permanently deleted.",
    "{n} von {alle} Clips sind gelöscht, {endgueltig} davon endgültig.": "{n} of {alle} clips are deleted, {endgueltig} of them permanently.",
    "Kein Clip wurde gelöscht. „{name}“: {grund}": "No clips were deleted. “{name}”: {grund}",
    "„{name}“ ist noch da: {grund}": "“{name}” is still there: {grund}",
    "{n} sind noch da, etwa „{name}“: {grund}": "{n} are still there, such as “{name}”: {grund}",
    "Der Clip ließ sich nicht in den Papierkorb legen.": f"The clip couldn’t be moved to the {_KORB}.",
    "Der Clip ließ sich nicht in den Papierkorb legen. Er bleibt, wo er ist.": f"The clip couldn’t be moved to the {_KORB}. It stays where it is.",
    "Der Name ist zu lang für den Papierkorb. Gib dem Clip vorher einen kürzeren Namen.": "The name is too long for the trash. Give the clip a shorter name first.",
    "Für diesen Ordner gibt es keinen Papierkorb. Der Clip bleibt, wo er ist.": "This folder has no trash. The clip stays where it is.",
    "Der Weg zu diesem Clip ist für den Papierkorb zu lang.": "The path to this clip is too long for the Recycle Bin.",
    "Der Clip darf hier nicht gelöscht werden.": "You don’t have permission to delete the clip here.",
    "Der Clip wurde nicht gelöscht.": "The clip wasn’t deleted.",

    # Dateinamen, die Clipsel vergibt. „Clip“ bleibt gleich, daran erkennt `programmname.mit_programm` den Anfang.
    "Clip {zeit}": "Clip {zeit}",
    "Clip {zeit} Teil {teil}": "Clip {zeit} part {teil}",
    "Aufnahme {zeit}": "Recording {zeit}",
    "Aufnahme {zeit} Teil {teil}": "Recording {zeit} part {teil}",
    "Aufnahme {zeit} (wiederhergestellt)": "Recording {zeit} (recovered)",
    "Aufnahme {zeit} Teil {teil} (wiederhergestellt)": "Recording {zeit} part {teil} (recovered)",
    " (bearbeitet)": " (edited)",
    " (Bild)": " (picture)",
    "Bild {zeit}": "Picture {zeit}",
    " (zusammengefügt)": " (joined)",

    # Wann ein Clip entstand
    "Heute, {uhr}": "Today, {uhr}",
    "Gestern, {uhr}": "Yesterday, {uhr}",
    "Datum unbekannt": "Date unknown",
    "{tag}. {monat}, {uhr}": "{monat} {tag}, {uhr}",
    "{tag}. {monat} {jahr}, {uhr}": "{monat} {tag}, {jahr}, {uhr}",
    "Januar": "January", "Februar": "February", "März": "March", "April": "April", "Mai": "May", "Juni": "June", "Juli": "July",
    "August": "August", "September": "September", "Oktober": "October", "November": "November", "Dezember": "December",

    # Puffer und Aufnahme
    "Der Puffer ist pausiert, deshalb gibt es keinen Clip. Klicke in Clipsel auf „Puffer fortsetzen“.":
        "The buffer is paused, so there’s no clip. Click “Resume buffer” in Clipsel.",
    "Der Puffer ist leer, gerade wird nichts aufgenommen.": "The buffer is empty, nothing is being recorded right now.",
    "Der Puffer ist noch leer.": "The buffer is still empty.",
    "Der Puffer ist pausiert. Es gibt kein Bild zum Speichern.": "The buffer is paused. There’s no picture to save.",
    "Gerade wird nichts aufgenommen. Es gibt kein Bild zum Speichern.": "Nothing is being recorded right now. There’s no picture to save.",
    "Gerade kommt kein neues Bild an. Versuche es gleich noch einmal.": "No new picture is coming in right now. Try again in a moment.",
    "Der Clip konnte nicht gesichert werden: {fehler}": "The clip couldn’t be saved: {fehler}",
    "Der Clip konnte nicht gespeichert werden ({fehler}). Der nächste Programmstart versucht es noch einmal.":
        "The clip couldn’t be saved ({fehler}). Clipsel will try again the next time it starts.",
    "Gerade gibt es nichts aufzunehmen.": "There’s nothing to record right now.",
    "Die Aufnahme konnte nicht beginnen: {fehler}": "The recording couldn’t start: {fehler}",
    "Die Aufnahme ist leer und wurde nicht gespeichert.": "The recording is empty and wasn’t saved.",
    "Die Aufnahme konnte nicht gespeichert werden ({fehler}). Die Stücke liegen in {ordner}":
        "The recording couldn’t be saved ({fehler}). Its parts are in {ordner}",
    "Die Aufnahme wurde unterbrochen. Sie geht von selbst weiter, und alles bis hierhin ist sicher.":
        "The recording was interrupted. It continues by itself, and everything up to now is safe.",
    "Die Aufnahme kam ins Stocken. Sie geht von selbst weiter, und alles bis hierhin ist sicher.":
        "The recording got stuck. It continues by itself, and everything up to now is safe.",
    "Das Bild stand sehr lange still. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher.":
        "The picture didn’t change for a very long time. The recording continues by itself, and everything up to now is safe.",
    "Die Uhr des Computers wurde umgestellt. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher.":
        "The computer’s clock was changed. The recording continues by itself, and everything up to now is safe.",
    "Der Ton war kurz weg. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher.":
        "The sound was gone for a moment. The recording continues by itself, and everything up to now is safe.",
    "Der Ton des Computers ist gerade nicht erreichbar. Clipsel nimmt so lange ohne ihn auf und versucht es von selbst wieder.":
        "The computer sound is not available right now. Clipsel records without it for now and keeps trying by itself.",
    "Das Mikrofon ist gerade nicht erreichbar. Clipsel nimmt so lange ohne es auf und versucht es von selbst wieder.":
        "The microphone is not available right now. Clipsel records without it for now and keeps trying by itself.",
    "Gerade ist kein Ton erreichbar. Clipsel nimmt so lange ohne Ton auf und versucht es von selbst wieder.":
        "No sound is available right now. Clipsel records without sound for now and keeps trying by itself.",
    "Der Computer war im Ruhezustand. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher.":
        "The computer was asleep. The recording continues by itself, and everything up to now is safe.",
    "Die Aufnahme geht gerade nicht weiter. Das bisher Aufgenommene ist sicher, und alle 30 Sekunden folgt ein neuer Versuch.":
        "The recording can’t continue right now. Everything recorded so far is safe, and Clipsel tries again every 30 seconds.",
    "Die Aufnahme läuft wieder.": "Recording again.",
    "Das aufgenommene Fenster ist geschlossen. Die Aufnahme endet und wird gespeichert.":
        "The recorded window was closed. The recording ends and is being saved.",
    "Windows zeigt gerade den gesperrten Bildschirm oder eine Sicherheitsabfrage.": "Windows is showing the lock screen or a security prompt.",
    "Die Aufnahme lässt sich nicht starten. Neuer Versuch alle 30 Sekunden.": "Recording can’t start. Trying again every 30 seconds.",
    "Warte auf etwas zum Aufnehmen.": "Waiting for something to record.",
    "Wartet auf Vollbild": "Waiting for full screen",
    "Clipsel wartet auf ein Programm im Vollbild. Es gibt gerade keinen Clip zum Speichern.":
        "Clipsel is waiting for a full-screen program. There’s no clip to save right now.",
    "Clipsel wartet auf ein Programm im Vollbild. Es gibt gerade kein Bild zum Speichern.":
        "Clipsel is waiting for a full-screen program. There’s no picture to save right now.",
    "FFmpeg endete mit Code {code}": "FFmpeg ended with code {code}",

    # Clip-Ordner nicht da
    "Dein Clip-Ordner ist gerade nicht erreichbar. Der Clip wartet sicher im Puffer auf diesem Computer und wird von selbst gespeichert, sobald der Ordner wieder da ist.":
        "Your clip folder isn’t available right now. The clip is waiting safely in the buffer on this computer and will be saved by itself once the folder is back.",
    "Dein Clip-Ordner ist gerade nicht erreichbar. Die Aufnahme wartet sicher im Puffer auf diesem Computer und wird von selbst gespeichert, sobald der Ordner wieder da ist.":
        "Your clip folder isn’t available right now. The recording is waiting safely in the buffer on this computer and will be saved by itself once the folder is back.",
    "Dein Clip-Ordner ist gerade nicht erreichbar. Was noch nicht gespeichert ist, wartet sicher im Puffer auf diesem Computer und folgt von selbst, sobald der Ordner wieder da ist.":
        "Your clip folder isn’t available right now. Anything not saved yet is waiting safely in the buffer on this computer and will follow by itself once the folder is back.",
    "In deinem Clip-Ordner ist zu wenig Platz. Was noch nicht gespeichert ist, wartet sicher im Puffer auf diesem Computer und folgt von selbst, sobald dort mehr frei ist. Du kannst auch einen anderen Clip-Ordner wählen.":
        "There isn’t enough space in your clip folder. Anything not saved yet is waiting safely in the buffer on this computer and will follow by itself once there is more. You can also choose another clip folder.",
    "Dieser Clip wurde nicht gespeichert: Es warten schon zu viele auf deinen Clip-Ordner. Schließe das Laufwerk wieder an oder wähle einen anderen Clip-Ordner.":
        "This clip wasn’t saved: too many are already waiting for your clip folder. Reconnect the drive or choose another clip folder.",
    "Dein Clip-Ordner ist gerade nicht erreichbar.": "Your clip folder isn’t available right now.",
    "Deine bisherigen Clips bleiben im Ordner „{name}“.": "Your previous clips stay in the folder “{name}”.",
    "{taste} brauchen andere Programme selbst, etwa zum Kopieren, Speichern oder Schließen. Nimm eine andere Taste.":
        "Other programs need {taste} themselves, for things like copying, saving or closing. Pick another key.",
    "Dein Clip-Ordner antwortet gerade nicht. Versuche es gleich noch einmal.": "Your clip folder isn’t responding right now. Try again in a moment.",
    "Teil {teil} von {teile}, weil sich zwischendurch die Tonspuren geändert haben.": "Part {teil} of {teile}, because the audio tracks changed in between.",
    "Teil {teil} von {teile}, weil sich zwischendurch das Bildformat geändert hat.": "Part {teil} of {teile}, because the picture format changed in between.",
    # Speicherplatz
    "Der Clip passt nicht mehr in deinen Clip-Ordner. Er ist sicher und wird von selbst gespeichert, sobald dort etwa {platz} frei sind. Du kannst auch einen anderen Clip-Ordner wählen.":
        "Your clip folder doesn’t have enough space for the clip. The clip is safe and will be saved by itself once about {platz} are free there. You can also choose another clip folder.",
    "Die Aufnahme passt nicht mehr in deinen Clip-Ordner. Sie ist sicher und wird von selbst gespeichert, sobald dort etwa {platz} frei sind. Du kannst auch einen anderen Clip-Ordner wählen.":
        "Your clip folder doesn’t have enough space for the recording. The recording is safe and will be saved by itself once about {platz} are free there. You can also choose another clip folder.",
    "Die Aufnahme ist zu groß für das Laufwerk deines Clip-Ordners. Manche USB-Sticks nehmen höchstens 4 GB je Datei. Sie ist sicher und wird gespeichert, sobald du einen Clip-Ordner auf einem anderen Laufwerk wählst.":
        "The recording is too large for the drive your clip folder is on. Some USB sticks only take files up to 4 GB. The recording is safe and will be saved once you choose a clip folder on another drive.",
    "Weniger als 2 GB frei. Die Aufnahme wurde beendet.": "Less than 2 GB free. The recording was stopped.",
    "Für eine Aufnahme müssen auf dem Datenträger des Puffers mindestens 2 GB frei sein. Mach dort Platz und versuche es noch einmal.":
        "Recording needs at least 2 GB free on the buffer’s drive. Free up some space there and try again.",
    "Wenig Speicherplatz: Der Puffer reicht gerade nur für etwa {sekunden} Sekunden.":
        "Low disk space: the buffer only holds about {sekunden} seconds right now.",
    "Wenig Speicherplatz: Bei deinen Clips sind noch {frei} frei, die laufende Aufnahme braucht davon schon {aufnahme}. Beende sie bald.":
        "Low disk space: there’s {frei} left for your clips, and the current recording already needs {aufnahme} of it. Stop it soon.",
    "Wenig Speicherplatz: Bei deinen Clips sind nur noch {frei} frei. Unter 2 GB gibt es keine langen Aufnahmen mehr.":
        "Low disk space: there’s only {frei} left for your clips. Below 2 GB, long recordings no longer work.",
    "Wenig Speicherplatz: Bei deinen Clips sind nur noch {frei} frei. Ist der Datenträger voll, lässt sich nichts mehr speichern.":
        "Low disk space: there’s only {frei} left for your clips. Once the drive is full, nothing more can be saved.",
    "Wenig Speicherplatz: Auf dem Datenträger des Puffers sind nur noch {frei} frei. Unter 2 GB gibt es keine langen Aufnahmen mehr.":
        "Low disk space: the buffer’s drive has only {frei} left. Below 2 GB, long recordings no longer work.",

    # Umwandeln und Bearbeiten
    "„{name}“ ist keine lesbare Video- oder Tondatei.": "“{name}” isn’t a readable video or audio file.",
    "{n} Dateien sind keine lesbaren Video- oder Tondateien.": "{n} files aren’t readable video or audio files.",
    "Diese Dateien sind schon umgewandelt.": "These files are already converted.",
    "Es gibt nichts umzuwandeln.": "There’s nothing to convert.",
    "Es wird noch ein Clip gespeichert.": "Another clip is still being saved.",
    "Dieser Clip lässt sich so nicht speichern.": "This clip can’t be saved like this.",
    "Es werden noch Clips zusammengefügt.": "Clips are still being joined.",
    "Diese Clips lassen sich so nicht zusammenfügen.": "These clips can’t be joined like this.",
    "Dieses Bild lässt sich nicht speichern.": "This picture can’t be saved.",
    "Fertig: {name}": "Done: {name}",
    "Abgebrochen": "Canceled",
    "Die Datei ist nicht mehr da.": "The file is gone.",
    "„{name}“ ist nicht mehr da.": "“{name}” is gone.",
    "„{name}“ lässt sich nicht lesen.": "“{name}” can’t be read.",
    "Diese Datei lässt sich nicht lesen.": "This file can’t be read.",
    "Diese Datei enthält nur Ton. Bitte ein Tonformat wählen.": "This file only has audio. Please choose an audio format.",
    "Dieses Video hat keinen Ton.": "This video has no sound.",
    "Der gewählte Abschnitt liegt außerhalb der Datei.": "The selected section is outside the file.",
    "Im gewählten Abschnitt gibt es kein Bild.": "There is no picture in the selected section.",
    "Im gewählten Abschnitt gibt es keinen Ton.": "There is no sound in the selected section.",
    "Die Datei darf nicht gelesen werden.": "You don’t have permission to read the file.",
    "Der Datenträger ist voll.": "The drive is full.",
    "In diesem Ordner darf nicht geschrieben werden.": "You don’t have permission to save to this folder.",
    "Der Dateiname ist zu lang.": "The file name is too long.",
    "FFmpeg wurde nicht gefunden.": "FFmpeg wasn’t found.",
    "Das Umwandeln ist nicht gelungen.": "The conversion didn’t work.",
    "Das Bild ließ sich nicht speichern.": "The picture couldn’t be saved.",
    "Die Länge dieser Datei ist unbekannt. Eine Höchstgröße geht hier nicht.": "The length of this file is unknown. A size limit doesn’t work here.",
    # wortgleich in `ui/englisch.js`
    "Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide kürzer oder wähle eine größere Grenze.":
        "This is too long for {mb} MB: at most {minuten} minutes fit. Make it shorter or choose a larger limit.",
    "Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide kürzer oder wähle „Egal“.":
        "This is too long for {mb} MB: at most {minuten} minutes fit. Make it shorter or choose “Any”.",
    "Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide den Clip vorher kürzer.":
        "This is too long for {mb} MB: at most {minuten} minutes fit. Trim the clip first.",
    "Das Bild passt auch stark verkleinert nicht in {mb} MB. Schneide den Clip vorher kürzer.":
        "The picture doesn’t fit in {mb} MB, even when made much smaller. Trim the clip first.",
    "Das Bild passt auch stark verkleinert nicht in {mb} MB. Schneide kürzer oder wähle eine größere Grenze.":
        "Even much smaller, the picture doesn’t fit into {mb} MB. Make it shorter or choose a larger limit.",
    "Das Bild passt auch stark verkleinert nicht in {mb} MB. Schneide kürzer oder wähle „Egal“.":
        "Even much smaller, the picture doesn’t fit into {mb} MB. Make it shorter or choose “Any”.",

    # Clip-Fenster
    "{dauer} lang": "{dauer} long",
    "Schon in der Zwischenablage": "Already on the clipboard",
    "Clip ansehen": "Watch clip",
    "Ansehen": "Watch",
    "Kopieren": "Copy",
    "Kopiert": "Copied",
    "Bearbeiten": "Edit",
    "Umwandeln": "Convert",
    "Schließen": "Close",

    # Marke am Bildschirmrand
    "Clipping-Zustand": "Clipping status",
    "Puffer {n} s": "Buffer {n} s",
    "Aufnahme {dauer}": "Recording {dauer}",
    "Puffer stockt": "Buffer stuck",
    "Aufnahme stockt": "Recording stuck",
    "Pausiert": "Paused",
    "Wartet": "Waiting",
    "Startet": "Starting",
    "Fehler": "Error",

    # Symbol neben der Uhr
    "Clipsel öffnen": "Open Clipsel",
    "Letzte {n} s speichern": "Save last {n} s",
    "Letzte {n} min speichern": "Save last {n} min",
    "Bild speichern": "Save picture",
    "Aufnahme starten": "Start recording",
    "Aufnahme stoppen": "Stop recording",
    "Puffer-Anzeige ausblenden": "Hide buffer display",
    "Puffer-Anzeige einblenden": "Show buffer display",
    "Puffer fortsetzen": "Resume buffer",
    "Puffer pausieren": "Pause buffer",
    "Clip-Ordner öffnen": "Open clip folder",
    "Clipsel beenden": "Quit Clipsel",
    "Clipsel: Gerade kommt kein neues Bild an": "Clipsel: No new picture is coming in right now",
    "Clipsel: Aufnahme läuft": "Clipsel: Recording",
    "Clipsel: Aufnahme wird gespeichert": "Clipsel: Saving recording",
    "Bereit": "Ready",
    "Puffer pausiert": "Buffer paused",
    "Startet …": "Starting…",
    "Clipsel wird beendet …": "Quitting Clipsel…",
    "Clipsel läuft weiter. {taste} speichert deine Clips.": "Clipsel is still running. {taste} saves your clips.",
    "Clipsel läuft weiter. Über dieses Symbol speicherst du deine Clips.": "Clipsel is still running. Use this icon to save your clips.",

    # Bereichsauswahl und Dialoge
    "Aufnahmebereich wählen": "Choose recording area",
    "Bereich mit der Maus aufziehen. Esc oder Rechtsklick bricht ab.": "Drag with the mouse to choose an area. Esc or right-click cancels.",
    "{b} × {h}, mindestens {mind_b} × {mind_h}": "{b} × {h}, at least {mind_b} × {mind_h}",
    "Ordner für Clips": "Folder for clips",
    "Dateien umwandeln": "Convert files",
    "Video und Ton": "Video and audio",
    "Alle Dateien": "All files",
    "Auswählen": "Select",
    "Abbrechen": "Cancel",

    # Fehler beim Start und in der Anzeige
    "FFmpeg fehlt. Bitte den ganzen Programmordner neu entpacken, nicht nur einzelne Dateien.":
        "FFmpeg is missing. Please extract the whole program folder again, not just single files.",
    "Auf diesem Computer fehlt die „WebView2 Runtime“ von Microsoft. Sie gehört sonst zu Windows 10 und 11. "
    "Bitte installiere sie von der Microsoft-Seite und starte Clipsel neu.":
        "Microsoft’s “WebView2 Runtime” is missing on this computer. It normally comes with Windows 10 and 11. "
        "Please install it from Microsoft’s website and start Clipsel again.",
    "Clipsel konnte nicht starten. Einzelheiten stehen in {datei}": "Clipsel couldn’t start. You’ll find details in {datei}",
    "Bitte beende Clipsel und starte es neu.": "Please quit Clipsel and start it again.",
    "Die Anzeige lässt sich nicht anlegen ({code}).": "The window’s content can’t be created ({code}).",
    "Die Anzeige lässt sich nicht einrichten ({fehler}).": "The window’s content can’t be set up ({fehler}).",
    "Die Anzeige stürzt immer wieder ab.": "The window’s content keeps crashing.",
    "Die WebView2-Laufzeit fehlt ({code}).": "The WebView2 Runtime is missing ({code}).",
    "WebView2 startet nicht ({code}).": "WebView2 doesn’t start ({code}).",
    "WebView2Loader.dll lässt sich nicht laden: {pfad}": "WebView2Loader.dll can’t be loaded: {pfad}",

    # Tasten
    "Strg": "Ctrl", "Umschalt": "Shift", "Windows-Taste": "Windows key", "Druck": "Print Screen", "Rollen": "Scroll Lock",
    "Einfg": "Insert", "Entf": "Delete", "Pos1": "Home", "Ende": "End", "Bild auf": "Page Up", "Bild ab": "Page Down",
    "„{taste}“ ist keine gültige Taste.": "“{taste}” isn’t a valid key.",
    "{taste} ist schon für eine andere Funktion eingestellt.": "{taste} is already set for another function.",
    "{taste} ist schon von einem anderen Programm belegt. Bitte eine andere Taste wählen.":
        "{taste} is already used by another program. Please choose another key.",
    "{taste} ist schon von einem anderen Programm oder von Windows belegt. Bitte eine andere Taste wählen.":
        "{taste} is already used by another program or by Windows. Please choose another key.",
    "{taste} ließ sich nicht belegen (Windows-Fehler {fehler}).": "{taste} couldn’t be set (Windows error {fehler}).",
    "Windows hält F12 für Programmierwerkzeuge frei, {taste} geht deshalb nicht. Bitte eine andere Taste wählen.":
        "Windows keeps F12 for developer tools, so {taste} doesn’t work. Please choose another key.",
    "Die Taste {taste} gibt es auf dieser Tastatur nicht.": "This keyboard doesn’t have the key {taste}.",
    "Globale Tasten sind gerade nicht verfügbar.": "Global keys aren’t available right now.",
    "GNOME benutzt {taste} schon für {aktion}. Bitte eine andere Taste wählen.":
        "GNOME already uses {taste} for {aktion}. Please choose another key.",
    # stehen in diesem Satz an der Stelle von {aktion}
    "„{name}“": "“{name}”",
    "ein eigenes Kürzel": "a custom shortcut",
    "„Fenster maximieren“": "“Maximize window”",
    "„Fenster wiederherstellen“": "“Restore window”",
    "„Fenster minimieren“": "“Minimize window”",
    "„Fenster schließen“": "“Close window”",
    "„Fenster verschieben“": "“Move window”",
    "„Fenstergröße ändern“": "“Resize window”",
    "„Fenster links anordnen“": "“Tile window left”",
    "„Fenster rechts anordnen“": "“Tile window right”",
    "„Befehl ausführen“": "“Run command”",
    "das Fenstermenü": "the window menu",
    "die Aktivitäten-Übersicht": "the activities overview",
    "den Fensterwechsel": "switching windows",
    "den Anwendungswechsel": "switching apps",
    "Bildschirmfotos": "screenshots",
    "ein Bildschirmfoto": "a screenshot",
    "ein Fensterfoto": "a window screenshot",
    "die Bildschirmaufnahme": "screen recording",
    "den Sperrbildschirm": "the lock screen",
    "das Abmelden": "logging out",
    "die Mitteilungen": "notifications",
    "die Anwendungsübersicht": "the app overview",
    "den Bildschirmwechsel": "switching displays",
    "den Arbeitsflächenwechsel": "switching workspaces",
    "das Verschieben auf Arbeitsflächen": "moving windows to workspaces",
    "das Verschieben auf Bildschirme": "moving windows to other displays",
    "den Anwendungsstart": "launching apps",
    "den Leistenwechsel": "switching panels",
    "die Eingabequelle": "the input source",
    "die Lautstärke": "the volume",
    "die Bildschirmlupe": "the screen magnifier",

    "Mikrofon {n}": "Microphone {n}",
    "FFmpeg fehlt, deshalb nimmt Clipsel nichts auf. Installiere das Paket „ffmpeg“ über die Paketverwaltung deines Systems, dann beginnt die Aufnahme von selbst.":
        "FFmpeg is missing, so Clipsel isn’t recording. Install the “ffmpeg” package with your system’s package manager, then recording starts by itself.",
    "In deinem Clip-Ordner darf Clipsel nicht schreiben. Was noch nicht gespeichert ist, wartet sicher im Puffer auf diesem Computer. Erlaube dort das Schreiben oder wähle in den Einstellungen einen anderen Clip-Ordner.":
        "Clipsel isn’t allowed to write to your clip folder. What hasn’t been saved yet is waiting safely in the buffer on this computer. Allow writing there or choose another clip folder in the settings.",
    "In deinem Clip-Ordner darf Clipsel nicht schreiben. Der Clip ist sicher und wird von selbst gespeichert, sobald du dort das Schreiben erlaubst oder in den Einstellungen einen anderen Clip-Ordner wählst.":
        "Clipsel isn’t allowed to write to your clip folder. The clip is safe and will be saved by itself once you allow writing there or choose another clip folder in the settings.",
    "In deinem Clip-Ordner darf Clipsel nicht schreiben. Die Aufnahme ist sicher und wird von selbst gespeichert, sobald du dort das Schreiben erlaubst oder in den Einstellungen einen anderen Clip-Ordner wählst.":
        "Clipsel isn’t allowed to write to your clip folder. The recording is safe and will be saved by itself once you allow writing there or choose another clip folder in the settings.",
    "Der bearbeitete Clip „{name}“ wird gespeichert.":
        "The edited clip “{name}” is being saved.",
    "„{name}“ wird umgewandelt.":
        "“{name}” is being converted.",
    "{n} Dateien werden umgewandelt.":
        "{n} files are being converted.",
    "{n} Clips werden zusammengefügt.":
        "{n} clips are being joined.",
    "Die kleine Fassung von „{name}“ entsteht noch.":
        "The small version of “{name}” is still being made.",
    "Die Download-Seite ließ sich nicht öffnen.": "The download page couldn’t be opened.",
    # „Clipsel deinstallieren“
    "Deine laufende Aufnahme endet dabei und wird gespeichert.": "Your current recording will stop and be saved.",
    "Ein Clip ist noch nicht gespeichert. Klappt es nicht mehr, bleibt er in {ordner} liegen, und Clipsel speichert ihn, wenn du es wieder installierst.":
        "One clip hasn’t been saved yet. If saving fails, it stays in {ordner}, and Clipsel will save it when you install it again.",
    "{n} Clips sind noch nicht gespeichert. Klappt es nicht mehr, bleiben sie in {ordner} liegen, und Clipsel speichert sie, wenn du es wieder installierst.":
        "{n} clips haven’t been saved yet. If saving fails, they stay in {ordner}, and Clipsel will save them when you install it again.",
    "Clipsel kann hier nicht nach deinem Passwort fragen, weil das Programm „pkexec“ fehlt. Es ist nichts geändert.":
        "Clipsel can’t ask for your password here because the program “pkexec” is missing. Nothing has changed.",
    "Dein System hat das Entfernen nicht erlaubt, zum Beispiel weil das Passwort nicht stimmte. Es ist nichts geändert.":
        "Your system didn’t allow the removal, for example because the password was wrong. Nothing has changed.",
    "Das Entfernen ging nicht. Vielleicht wird gerade etwas anderes installiert oder aktualisiert. Warte, bis das fertig ist, und versuche es noch einmal.":
        "The removal didn’t work. Maybe something else is being installed or updated right now. Wait until that is done and try again.",
    "Abgebrochen. Clipsel bleibt installiert.": "Canceled. Clipsel stays installed.",
    "Clipsel ist deinstalliert, aber nicht alles ließ sich noch speichern. Der Rest liegt in {ordner}. Clipsel speichert ihn, wenn du es wieder installierst.":
        "Clipsel is uninstalled, but not everything could still be saved. The rest is in {ordner}. Clipsel will save it when you install it again.",
    "Die Einstellungen in {ordner} ließen sich nicht löschen.": "The settings in {ordner} couldn’t be deleted.",
    "Das Deinstallationsprogramm öffnet sich.": "The uninstaller is opening.",
    "Das Deinstallationsprogramm ließ sich nicht öffnen. Es ist nichts geändert. Du kannst Clipsel auch in den Windows-Einstellungen unter „Apps“ entfernen.":
        "The uninstaller couldn’t be opened. Nothing has changed. You can also remove Clipsel in the Windows settings under “Apps”.",
    "Schließen": "Close",
    # Angaben für „Info zu Clipsel“
    "System: {system}": "System: {system}",
    "FFmpeg: {fassung}": "FFmpeg: {fassung}",
    "nicht gefunden": "not found",
    "Grafikkarten-Encoder: {da}": "Graphics card encoder: {da}",
    "ja": "yes",
    "nein": "no",
}

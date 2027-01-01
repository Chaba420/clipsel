# Änderungen

Hier steht, was sich von Version zu Version ändert. Die neueste Version steht oben.

## 0.15.0 (2027-01-01)

### Neu

- **Windows:** Alles aus 0.14.0 gibt es jetzt auch dort, dazu „Störgeräusche unterdrücken“ beim Mikrofon.
- Windows: „Nach Updates suchen“ unten in den Einstellungen. Nur dieser Klick fragt GitHub nach der neuesten Version. Gibt es sie noch nicht für Windows, sagt Clipsel das.
- Windows: „Clipsel deinstallieren“ unten in den Einstellungen, wenn du Clipsel mit dem Setup installiert hast. Clips, Einstellungen und Sterne bleiben.

### Behoben

- Windows: Nach einer Windows-Abfrage („Möchten Sie zulassen …“), dem Sperrbildschirm oder wenn der Bildschirm wieder angeht, läuft der Puffer schneller weiter. Im Protokoll steht jetzt, warum er kurz unterbrochen war.
- „Störgeräusche unterdrücken“ kann FFmpeg nicht mehr abstürzen lassen und verdirbt am Ende einer Aufnahme keinen Ton mehr.
- Farben stimmen jetzt auch, wenn der Prozessor die Aufnahme kodiert, und mit NVIDIA auch unter Linux und wenn Windows nur den langsamen Ersatzweg erlaubt. Vorher zeigten Vorschau und Browser sie leicht verschoben. Ältere Aufnahmen bleiben, wie sie sind.
- Clipsel verliert seine Einstellungen nicht mehr, wenn ein anderes Programm die Datei beim Start kurz festhält.
- Fehlt das Laufwerk mit den Clips, bleiben nicht gespeicherte Schnitte erhalten, auch wenn du einen Stern oder den Papierkorb anklickst.
- Text im Bild fehlt nicht mehr, wenn du einen Clip sofort nach dem Öffnen speicherst.
- Stürzt die Seite im Fenster ab, ist der offene Schnitt danach noch da, bis auf die letzte Sekunde.
- Ein Doppelklick öffnet keinen falschen Clip mehr und hält das Video nicht gleich wieder an.
- Windows: In den Kontrastdesigns sind Schalter, Auswahl und Zeitleiste zu erkennen.
- Die Lautstärke wird auch gespeichert, wenn du den Regler gleich zweimal anfasst.
- „Bearbeiten“ im kleinen Fenster bleibt nicht mehr hängen, wenn der Clip schon gelöscht ist.
- Nach dem Bearbeiten steht die Übersicht wieder dort, wo du warst.
- Einzelne kaputte Dateien im Clip-Ordner verdecken die anderen Clips nicht mehr.
- Windows: Umwandeln aus einem schreibgeschützten Ordner legt das Ergebnis in den Clip-Ordner.
- Kann Clipsel im Clip-Ordner nicht speichern, nennt die Meldung den Grund genauer.
- Schneiden und Umwandeln: Filme mit 23,976 Bildern je Sekunde ruckeln nach mehreren Schnitten, mit anderem Tempo oder als AVI nicht mehr alle paar Minuten. Bei AVI-Dateien fehlt danach das erste Bild nicht mehr. Kurze Clips mit Höchstgröße behalten öfter ihre volle Bildrate.
- Bearbeiten: Im schmalen Fenster schaut die Zeitleiste nicht mehr neben den Knöpfen zum Speichern hervor.
- Linux: Die Aufnahme startet auch mit FFmpeg 9.1. Daran scheiterte sie bisher.
- Hängt der Treiber der Grafikkarte beim Prüfen, bleibt Clipsel nicht mehr stehen und lässt sich weiter beenden.
- Windows: Kommt beim Ziehen eines Clips ein Dialog dazwischen, landet der Clip nicht mehr dort, wo die Maus gerade steht.
- Windows: Stand das Bild minutenlang still (etwa bei „Aktives Fenster“), passt der Ton danach wieder zum Bild. Wird Clipsel hart beendet, bleibt auch von einer laufenden Probe kein FFmpeg zurück.
- Windows: Ist beim Aktualisieren eine Datei von Clipsel noch in Benutzung, sagt es das Installationsprogramm und lässt die alte Fassung ganz. Ohne Fenster (/S) meldet es dann einen Fehler statt Erfolg.
- Windows: Fehlt das eingeschaltete Mikrofon, sagt Clipsel es jetzt auch hier.
- Windows: Ein aus Clipsel geöffneter Dateimanager hält den Programmordner beim Deinstallieren nicht mehr fest.
- Windows: Das Installationsprogramm sagt Bescheid, wenn Windows zu alt ist. Die Lizenz des Modells gegen Störgeräusche liegt bei.
- Windows: Beim Wählen einer Taste heißt die Super-Taste jetzt überall „Windows-Taste“.
- Windows: LIES-MICH erklärt die Warnung von Windows, den Selbsttest und das Entfernen genauer, auch auf Englisch. Beim Entfernen steht jetzt dabei, was liegen bleibt.
- Englisch: Dieselbe Sache heißt jetzt überall gleich.
- Windows: FFmpeg 9.1 aus einem Bau mit offenen Bauskripten liegt bei. NVIDIA-Karten nehmen damit schon ab Treiber 570 auf.
- Windows: Ein Zusatz zur GPL erlaubt allen, das Paket auch mit den zwei Teilen von Microsoft weiterzugeben, die es nur ohne Quelltext gibt.

## 0.14.0 (2027-01-01)

### Neu

- **Neuer Aufbau beim Bearbeiten:** großes Bild, Einstellungen in Reitern, Werkzeuge und Zeitleiste über die ganze Breite.
- **Text im Video:** Du schreibst direkt ins Bild, verschiebst den Text mit der Maus und wählst Größe, Farbe, Hintergrund und wann er zu sehen ist. „Bild speichern“ nimmt ihn mit.
- **Jedes Stück für sich:** Nach dem Teilen hat jedes Stück sein eigenes Tempo, seine eigene Lautstärke und einen Zoom ins Bild, etwa Zeitlupe genau im Treffer. Ohne Teilung gilt es für den ganzen Clip.
- **Große Zeitleiste:** mit Maßstab, Bildern, Tonwelle und Zoom (Strg+Mausrad, + und −). Anfang und Ende lassen sich auf die Millisekunde setzen und rasten an der Abspielposition und an Teilungen ein, mit Umschalt nicht.
- **Mehr Tasten:** Wiederholen (Strg+Y), Bild für Bild (Komma und Punkt), Anfang und Ende setzen (I und O).
- **Störgeräusche unterdrücken:** Neuer Schalter in den Einstellungen unter dem Mikrofon. Lüfter, Rauschen und Tastatur werden leiser, deine Stimme bleibt. Ab Werk ist er aus.
- **Clipsel deinstallieren:** Der Knopf steht in den Einstellungen unten bei „Programm“, wenn du das `.deb` installiert hast. Deine Clips bleiben, Einstellungen und Sterne auch, außer du setzt den Haken. Autostart und Zwischendaten räumt Clipsel dabei weg.

### Behoben

- Die Leertaste macht nach einem Klick auf einen Knopf keinen Schnitt mehr rückgängig.
- Ein Klick auf ein entferntes Stück hält das Abspielen an, damit du es zurückholen kannst.
- „Anfang hier“ und „Ende hier“ treffen genau die gezeigte Stelle. Esc bricht ein Ziehen ab, statt die Seite zu verlassen.
- In schmalen Fenstern passen Reiter und Werkzeuge beim Bearbeiten auch mit einer breiten Schrift hinein.
- „Abbrechen“ wirkt auch beim Speichern vieler Stücke sofort.
- Ein Video mit unsinnig hoher Bildrate macht den neuen Clip nicht mehr riesig und langsam.
- Linux: Text und Bild verschwinden beim Bearbeiten nicht mehr aus der Vorschau, ein Sprung ans Ende bleibt dort, und Strg+Z wirkt auch beim Tippen.

## 0.13.1 (2027-01-01)

Die erste öffentliche Beta, nur für Linux mit X11. Am Programm ist gegenüber 0.13.0 nichts geändert.

## 0.13.0 (2027-01-01)

Nur zum Testen, nicht veröffentlicht.

### Neu

- Linux: Clipsel gibt es als `.deb` zum Installieren. Es steht dann von selbst im Anwendungsmenü.
- Linux: „Nach Updates suchen“ unten in den Einstellungen. Nur dieser Klick fragt GitHub nach der neuesten Version. Von selbst sucht Clipsel nie, und es lädt und installiert nichts.

### Behoben

- Linux: Sind Computerton und Mikrofon an, liegt die Stimme im Clip nicht mehr zu früh.
- Linux: Legt Clipsel den Clip-Ordner an, können andere Konten auf dem Rechner nicht hineinsehen. Vorhandene Ordner bleiben, wie sie sind.
- Mit breiten Schriften verdeckt „Speichern“ beim Bearbeiten nichts mehr, und „Fertig“ rutscht in der Auswahlleiste nicht mehr allein in eine zweite Zeile.

## 0.12.0 (2027-01-01)

### Neu

- Das Aussehen von 0.10.3 ist wieder da: die Karten, die gelben Knöpfe, die Seiten „Umwandeln“ und „Einstellungen“, das kleine Fenster nach dem Speichern und die Marke am Bildschirmrand. Unter Linux hat das Fenster wieder den Rahmen des Systems.
- Was 0.11.0 sonst verbessert hat, bleibt: Anfang und Ende ziehst du direkt an der Zeitleiste, angefangene Schnitte bleiben gemerkt, Computerton und Mikrofon liegen immer auch einzeln im Clip, gelöschte Clips verschwinden von selbst aus der Liste, und vor dem Beenden fragt Clipsel, wenn noch etwas gespeichert wird.
- Die Puffer-Anzeige am Bildschirmrand lässt sich auch mit einem Rechtsklick auf das Symbol neben der Uhr aus- und einblenden (Windows). In den Einstellungen steht ihr Schalter jetzt oben unter „Aufnahme“.
- Version und „Angaben kopieren“ für eine Fehlermeldung stehen unten in den Einstellungen. Strg+W schließt das Fenster, Strg+Q beendet.

### Entfernt

- Nur in der Oberfläche von 0.11.0 gab es: das Menü mit der rechten Maustaste, die Übersicht der Tastenkürzel, Pfeiltasten und Lostippen im Raster, die Gruppen nach Tagen und das helle Aussehen.

## 0.11.0 (2027-01-01)

### Neu

- Neue Oberfläche im Aussehen von GNOME, hell und dunkel nach dem System, unter Windows immer dunkel: Die Clips stehen als Raster nach Tagen. Ein Klick öffnet einen Clip als eigene Seite mit Video, Schnittspur und rechts Bild, Ton und Ausgabe.
- Windows: Strg+W schließt das Fenster.
- Sind Computerton und Mikrofon an, liegen beide immer auch einzeln im Clip. Den Schalter „Mikrofon als eigene Tonspur“ gibt es nicht mehr. Solche Clips werden bis etwa 3 MB je Minute größer.
- Ein Rechtsklick auf einen Clip im Raster öffnet ein Menü, auch mit der Menütaste oder Umschalt+F10. Bei mehreren ausgewählten gilt es für alle.
- Alle Auswahllisten sehen gleich aus und lassen sich auch mit dem Anfangsbuchstaben bedienen.
- Die Bilder im Raster wachsen mit dem Fenster und füllen die Reihe.
- Das Raster lässt sich bedienen wie ein Dateimanager: Pfeiltasten, Strg, Umschalt und Haken für mehrere, F2 zum Umbenennen, Entf für den Papierkorb, Strg+A und Strg+F. Lostippen sucht. Was mit mehreren zusammen geht, steht dann unten.
- Oben links in der Kopfleiste stehen „Clip speichern“ und „Aufnehmen“, rechts das Menü. Während einer Aufnahme steht dort eine rote Kapsel mit Uhr. Meldet Clipsel etwas, erscheint darunter eine Zeile mit dem Knopf, der hilft.
- Strg+Q beendet, Strg+W schließt das Fenster, Strg+Komma öffnet die Einstellungen, F10 das Menü.
- Die Einstellungen sind ein Dialog im Fenster wie in GNOME-Apps, mit den Reitern Aufnahme, Ton, Tasten und Allgemein. Was dahinter offen ist, bleibt stehen. Neue Tasten werden in einem kleinen Dialog gedrückt, mit der Rücktaste wird eine freiwillige entfernt.
- Strg+? zeigt die Tastenkürzel, auch über das Menü.
- „Info zu Clipsel“ ganz unten im Menü nennt die Version und kopiert auf Knopfdruck Version, System, FFmpeg-Fassung und ob die Grafikkarte kodieren kann, etwa für eine Fehlermeldung. Nichts davon wird verschickt.
- Das Symbol neben der Uhr sagt jetzt „Clip-Ordner öffnen“ wie das Menü.
- Das kleine Fenster nach dem Speichern ist neu aufgebaut: oben das Bild über die ganze Breite, darunter der Satz und die Knöpfe in einer Reihe. Es und die Marke haben dieselben Farben wie das Hauptfenster.
- Über der Schnittspur steht eine Zeitskala. Eine kleine Schere auf der Kachel zeigt, bei welchen Clips ein Schnitt angefangen ist.
- „Dateien“ zeigt oben das Ziel als Auswahlzeilen und darunter eine Zeile je Datei mit Fortschritt, Fehler, „Kopieren“, „Ordner öffnen“ und „Entfernen“. „Umwandeln“ steht oben rechts.
- Zusammenfügen ist eine eigene Seite: Die Clips stehen als Zeilen untereinander, mit Anfang und Länge. Du ziehst sie mit der Maus oder verschiebst sie mit Alt und den Pfeiltasten, und einzelne lassen sich wieder herausnehmen.
- Wasserzeichen „made with Clipsel“ unten links in Videos, die du bearbeitest, umwandelst, zusammenfügst oder klein kopierst. Es ist ab Werk aus, der Schalter steht in den Einstellungen unter „Nach dem Clip“.
- Linux: „Beim Anmelden starten“ und „Im Anwendungsmenü anzeigen“ in den Einstellungen. Clipsel braucht dann kein Terminal mehr.

### Verbessert

- Das Hauptfenster lässt sich nicht mehr kleiner als 640 × 480 ziehen. Auf kleinen Bildschirmen gilt höchstens die halbe Breite, damit Halbieren weiter geht; unter Linux kann es auf kleinen Bildschirmen etwas weniger sein.
- Linux: Das Hauptfenster hat keine fremde Titelleiste mehr, sondern Schatten und runde Ecken wie in GNOME. Verschieben, Größe ändern, Doppelklick und das Fenstermenü gehen wie gewohnt.
- Linux: Das kleine Fenster nach dem Speichern sieht aus wie eine Benachrichtigung von GNOME. Es, die Marke und die Bereichswahl folgen hell und dunkel nach dem System.
- Die Namen, die Clipsel selbst vergibt, stehen im Raster kurz, etwa „Clip, 09:12“. Beim offenen Clip steht der volle Name, und gesucht wird weiter darin.
- Unter Linux braucht Clipsel weniger Arbeitsspeicher, wenn das Fenster länger als 10 Minuten zu ist. Beim nächsten Öffnen beginnt es bei den Clips, deine Schnitte sind noch da.
- Nach dem Speichern erscheint das Vorschaubild schneller.
- Hast du einen Clip im Dateimanager gelöscht, sagt Clipsel „Diesen Clip gibt es nicht mehr.“ und liest die Liste neu. Das tut es auch, wenn du das Fenster wieder öffnest.
- Bei einem Clip ohne Tonspur sind beim Bearbeiten die Tonformate und die Lautstärke gesperrt.
- „Umwandeln“ heißt jetzt „Dateien“. Es nimmt fertige Dateien erst wieder mit, wenn alle passenden fertig sind; der Hinweis am Knopf nennt die Anzahl.
- Tasten, die fast jedes Programm braucht, etwa Strg+C, Strg+S oder Alt+F4, lassen sich nicht mehr neu wählen. Schon gespeicherte gelten weiter.
- Nach „Ordner ändern“ sagt Clipsel, in welchem Ordner die bisherigen Clips bleiben.
- Die Bilder in der README zeigen die neue Oberfläche.
- Die englische README sagt dasselbe wie die deutsche, mit Linux-Befehlen, Format- und Lizenztabelle und englischen Bildern. Die Paketliste für Linux nennt `pulseaudio-utils`.
- Herkunft und Lizenz der Maße und Farben aus libadwaita und der GNOME Shell stehen in der README, in `adwaita.css` und im Windows-Paket.
- Die Farben sind neutral grau, damit das Video richtig wirkt. Blau (oder die Akzentfarbe des Systems) heißt ausgewählt, Rot Aufnahme, Fehler und Löschen. Schrift und Bedienteile heben sich deutlicher ab.
- Solange der Puffer pausiert ist, steht unter der Kopfleiste der Knopf „Puffer fortsetzen“.
- Beim Bearbeiten geht nichts mehr verloren: Der Schnitt bleibt je Clip erhalten, bis Clipsel endet, auch wenn du zwischendurch andere Clips ansiehst.
- „Rückgängig“ gilt für jede Änderung, nicht nur für Teilungen. Neu ist „Alles zurücksetzen“.
- Die Leertaste spielt ab und hält an, Esc führt zurück zu den Clips und aus den Einstellungen dorthin, wo du warst.
- Bei den Ausschnitten stehen die Seitenverhältnisse: 1:1, 9:16 und 4:3.
- Anfang und Ende ziehst du beim Bearbeiten direkt an den Rändern der Schnittspur, mit der Maus oder den Pfeiltasten. Die zwei Regler darunter fallen weg.
- „Dateien“ kommt ohne die Sätze „Noch keine Datei ausgewählt.“, „Bild und Ton.“ und „Nur die Tonspur, ohne Bild.“ aus.

### Behoben

- Linux: Mit einer breiten Schrift und dem Standardaussehen von GTK ragte das kleine Fenster mit „Klein kopieren“ etwas über seine Breite hinaus.
- Beendest du Clipsel, während noch gespeichert, umgewandelt, zusammengefügt oder verkleinert wird, fragt es nach. Bisher brach das still ab. Abmelden und Herunterfahren fragen nicht.
- Lässt sich neben dem Original nicht speichern, steht bei der Datei, wo das Ergebnis liegt.
- Darf Clipsel in den Clip-Ordner nicht schreiben, sagt es das. Bisher hieß es, der Ordner sei nicht erreichbar.
- Linux: Fehlt FFmpeg, sagt Clipsel das und was zu tun ist, auch bei „Aufnehmen“. Nach dem Installieren nimmt es von selbst auf.
- Ein MKV- oder WebM-Video, dessen Zeit erst ab einer Sekunde oder vor null beginnt, wurde um diese Zeit zu lang oder zu kurz angezeigt. Beim Tempo und beim Zusammenfügen stand dann das letzte Bild.
- Nach einem Stromausfall oder Absturz des Computers kurz nach dem Speichern ist der Clip nicht mehr weg: Clipsel löscht den Puffer dazu erst, wenn die Datei wirklich auf dem Datenträger steht. Große Clips sind dadurch etwas später fertig.
- Ist eine Aufnahme zu groß für das Laufwerk des Clip-Ordners, etwa über 4 GB auf einem USB-Stick mit FAT32, sagt Clipsel das. Wählst du einen Ordner auf einem anderen Laufwerk, wird sie dort gleich gespeichert, ohne Neustart.
- Linux: In einem verschlüsselten Heimordner dürfen Dateinamen nur 143 Bytes lang sein. Beim Bearbeiten und Umwandeln kürzt Clipsel lange Namen jetzt passend, statt erst nach dem Rechnen zu scheitern.
- Windows: Der Selbsttest läuft auch im fertigen Paket. Bisher brach dort jeder Abschnitt gleich beim Start ab.
- Linux: Reagiert der Inhalt des Fensters nicht mehr, lädt er etwa 13 Sekunden nach dem nächsten Tastendruck neu. Bisher blieb das Fenster stehen, bis man Clipsel beendete.
- Linux: Ziehst du das Mikrofon ab oder ist keines da, liegt nicht mehr der Computerton in der Mikrofonspur und doppelt in der Mischung. Clipsel sagt Bescheid, nimmt ohne Mikrofon auf und nach dem Anstecken wieder mit, bei einer laufenden Aufnahme erst danach.
- Die Marke am Bildschirmrand liegt nicht mehr auf den Fensterknöpfen: Solange Clipsel vorn ist und ihren Platz überdeckt, ist sie weg, die Kopfleiste zeigt denselben Zustand.
- Läuft ein Speichern, sind Fortschritt und „Abbrechen“ auch im Raster, in „Dateien“ und bei einem anderen Clip zu sehen.
- Nach „Zusammenfügen“ geht es mit der Tastatur gleich im Raster weiter.
- Scheitert das Speichern eines Schnitts oder das Zusammenfügen, erscheint eine Meldung mit dem Grund, und die Zeile zum Zusammenfügen bleibt bis zum Ausblenden stehen.
- Linux: Wer das Terminal schließt, in dem Clipsel läuft, verliert nichts mehr. Clipsel speichert eine laufende Aufnahme fertig, räumt den Puffer weg und beendet sich.
- Linux: In der Leiste beim Bearbeiten sind die Bilder aus dem Clip jetzt auch zu sehen. Bisher blieb sie leer.
- Linux: T und Entf wirken beim Bearbeiten auch, nachdem du in der Leiste ein anderes Stück angeklickt hast.
- Linux: Stürzt Clipsel ab, bleibt kein FFmpeg mehr hängen und belegt die Grafikkarte.
- Auch „Speichern und kopieren“ warnt, wenn der Clip zum Verschicken zu groß ist.
- Linux mit FFmpeg 7.1 (Debian 13): Stimme und Computerton lassen sich beim Bearbeiten wieder getrennt einstellen.
- Linux mit FFmpeg 7.1 (Debian 13): Schnitte hinter dem letzten Bildwechsel gelingen, und das letzte Bild geht nicht mehr verloren.
- Linux mit FFmpeg 7.1 (Debian 13): Beim Umwandeln in GIF bewegt sich der Balken von Anfang an.
- Sehr kleine Videos lassen sich auch mit einer NVIDIA-Karte umwandeln.
- Auch im kleinen Fenster bleiben alle Knöpfe zu sehen. Ein langer Name wird gekürzt.
- Linux mit breiter Schrift (DejaVu Sans, etwa Debian ohne weitere Schriften): Die Knöpfe über der Schnittspur bleiben in einer Zeile, „In den Papierkorb“ passt in seinen Knopf, und das kleine Fenster nach dem Speichern wird nicht breiter.

## 0.10.3 (2026-12-31)

### Verbessert

- In den Einstellungen steht während einer Aufnahme, was sich erst danach ändert.
- Beim Bearbeiten langer Clips stehen Stunden und Minuten statt nur Sekunden.
- Kann Clipsel das Bild eines Videos hier nicht zeigen, etwa bei manchen Handyvideos, sagt es das.
- Videos ohne Längenangabe öffnen schnell, auch wenn sie viele Gigabyte groß sind.
- Windows: Das Setup legt ein gelöschtes Desktop-Symbol nicht wieder an.

### Behoben

- Der Fortschritt stimmt auch bei GIF, bei WebM mit Höchstgröße und beim Zusammenfügen langer Clips.
- AVI ruckelt nicht mehr, wenn das Bild zwischendurch lange steht.
- WAV-Dateien über 4 GB haben die richtige Länge.
- Eine Taste, die ein anderes Programm wieder freigibt, geht ohne Neustart.
- Tasten mit Buchstaben lassen sich auch auf kyrillischen und griechischen Tastaturen wählen.
- Windows: Das Setup ersetzt Clipsel auch in einem selbst gewählten Ordner, und der Autostart startet danach die neue Fassung.
- Windows: Ordner ohne Schreibrecht werden nicht mehr als Clip-Ordner angenommen.

## 0.10.2 (2026-12-31)

### Verbessert

- Der Selbsttest für Windows misst jetzt auch Start, Speicher und Rechenlast des ganzen Programms, die Bildfolge mit eigener Mikrofonspur, jeden Bildschirm und die Qualitätsstufen.

### Behoben

- Windows: Gedrehte Bildschirme werden nicht mehr auf der Seite liegend aufgenommen.
- Windows: Das Clip-Fenster und die Marke der Aufnahme rücken mit, wenn du Auflösung, Vergrößerung oder Taskleiste änderst.
- Windows: Das Hauptfenster kommt zurück, wenn sein Bildschirm inzwischen fehlt.
- Windows: Beim Wählen eines Bereichs bleibt das Schild mit den Maßen auch auf dem kleineren von zwei Bildschirmen sichtbar.

## 0.10.1 (2026-12-31)

### Verbessert

- Ist deine Clip-Taste belegt, wählst du mit einem Klick über den Clips eine andere. Startet Clipsel mit Windows, meldet es sich in diesem Fall von selbst.
- Ist ein kopierter Clip zu groß zum Verschicken, sagt Clipsel es gleich und nennt „Klein kopieren“.
- Meldungen nennen den nächsten Schritt, und lange bleiben lange genug stehen.
- Clipsel startet unter Windows etwas schneller.

### Behoben

- Wer einen Clip hinauszieht und doch über derselben Karte loslässt, öffnet ihn nicht mehr aus Versehen.

## 0.10.0 (2026-12-31)

### Neu

- Clips lassen sich am Vorschaubild direkt in andere Programme ziehen, etwa in Discord, den Explorer oder ein Schnittprogramm, auch mehrere auf einmal. Das Original bleibt, wo es ist.
- Beim Speichern langer Aufnahmen siehst du den Fortschritt.

### Verbessert

- Nach stundenlangen Aufnahmen reagieren die Tasten sofort.
- Schnitte beginnen etwas schneller, und ein Puffer von fünf Minuten braucht weniger Rechenzeit.

### Behoben

- „Nur im Vollbild“ verliert den Puffer nicht mehr, während eine lange Aufnahme gespeichert wird.
- Eine mehrfach unterbrochene Aufnahme verliert keinen Abschnitt mehr, wenn eine Datei gerade gesperrt war.
- Clips und Aufnahmen haben auch dann die richtige Länge, wenn die Aufnahme nach längerem Lauf unterbrochen wurde, etwa durch eine Windows-Sicherheitsabfrage, eine andere Auflösung oder den Ruhezustand.
- Clips neben einer stundenlangen Aufnahme entstehen ohne wachsende Verzögerung.
- Bild und Ton bleiben auch nach Stunden gleichauf: unter Linux mit Mikrofon, unter Windows bei der Ersatzaufnahme ohne Grafikkarte.

### Sicherheit

- Andere Konten am selben PC können den Ton der Aufnahme nicht mehr mitlesen, unter Linux auch keine Vorschaubilder.
- Windows: Installieren und Entfernen löschen nichts mehr, was hinter Ordner-Verknüpfungen liegt.
- Windows: Entfernen löscht keine fremden Dateien neben einer verschobenen „Deinstallieren.exe“.
- Windows: Das Protokoll nennt weder Kontonamen noch Dateinamen von Clips.

## 0.9.1 (2026-12-31)

### Verbessert

- Clips heißen mit „Programmname im Clip-Namen“ nach dem Spiel, auch wenn du gerade nebenan im Chat schreibst.
- Windows: Lizenzen und Quellen aller mitgelieferten Teile liegen im Ordner „lizenzen“.

### Behoben

- „Nur im Vollbild“: Bildschirmtastatur, Lupe, Untertitel und Einblendungen über dem ganzen Spiel halten den Puffer nicht mehr an.
- Clips mit einer Unterbrechung werden beim Umwandeln nicht mehr unnötig größer.
- „Mehr“ in den Einstellungen klappt beim Sprachwechsel nicht mehr zu.

## 0.9.0 (2026-12-31)

### Verbessert

- „Nur im Vollbild“ achtet auf den aufgenommenen Bildschirm: Schreibst du auf dem zweiten in einem Chat, läuft der Puffer weiter. Liegt ein anderes Fenster über dem Spiel, ruht er.
- Die Einstellungen sind kürzer und neu geordnet. Seltenes steht unter „Mehr“.
- In schmalen Fenstern bleibt die Kopfzeile bei Meldungen niedrig.
- Screenreader melden, wenn eine Umwandlung fertig ist oder scheitert.

### Behoben

- Schnitte stimmen auch dort aufs Bild, wo das Bild länger steht oder kurz danach ein Schlüsselbild folgt.
- Setzt du mehrere Stücke aus Videos mit wenigen Bildern pro Sekunde zusammen, bleiben Bild und Ton gleichauf.
- AVI: Ton mit 16 kHz zerfällt nicht mehr, und Abschnitte ohne Ton bleiben abspielbar.
- GIF: Die letzte Szene behält ihre Farben.
- Beim Zusammenfügen geht das letzte Bild eines Clips nicht mehr verloren.

## 0.8.0 (2026-12-31)

### Neu

- „Klein kopieren“ legt einen Clip mit höchstens 20 MB in die Zwischenablage, passend für Discord ohne Nitro, im Menü des Clips und im kleinen Fenster nach dem Speichern. Zu große Clips verkleinert Clipsel nebenher, das Original bleibt unverändert. Die Grenze (10, 20 oder 50 MB) steht in den Einstellungen.
- „Mitschneiden: Nur im Vollbild“ (Einstellungen, ab Werk „Immer“). Auf dem Desktop ruht der Puffer dann. Nach einem Alt+Tab von bis zu 30 Sekunden geht er weiter, ohne dass der Desktop im Clip landet.

### Behoben

- Windows: Bei „Aktives Fenster“ bleibt der Puffer erhalten, wenn Startmenü, Suche oder Alt+Tab offen sind.
- Windows: Clipsel endet sauber, wenn ein Installationsprogramm es schließt, und Windows startet es danach wieder.
- Windows: Lässt sich die Anzeige beim Start nicht anlegen, versucht es Clipsel erneut.
- Windows: Weniger Tonlücken bei Geräten mit fehlerhaften Zeitangaben.
- Kein Bildfehler mehr an der Stelle, an der eine Aufnahme nach einer Unterbrechung weitergeht.

## 0.7.1 (2026-12-31)

### Verbessert

- Tausende Clips: Suchen, Sortieren und Auswählen gehen ohne lange Hänger.
- Lange Aufnahmen belasten den Prozessor nicht mehr zunehmend.
- Der Hinweis zur Größe nennt die neue Discord-Grenze von 20 MB.
- Linux: Fehlt der Ton, nimmt Clipsel ohne ihn auf und holt ihn von selbst zurück.

### Behoben

- Eine umgestellte Computeruhr stört die Aufnahme nicht mehr.
- Linux: Der Ton passt genauer zum Bild. Bisher kam er 0,08 bis 1,5 Sekunden zu früh.

## 0.7.0 (2026-12-30)

### Neu

- Mikrofon als eigene Tonspur (Einstellungen, ab Werk aus). Beim Bearbeiten lässt sich dann deine Stimme leiser, lauter oder stumm stellen, ohne den Computerton zu ändern. Solche Clips werden etwa 3 MB je Minute größer.
- Jede Karte zeigt die Dateigröße, und bei „Größe“ steht, was für Discord passt.

### Verbessert

- Windows: 1080p und 720p verkleinert möglichst die Grafikkarte selbst, auch bei Fenstern und Bereichen.
- Fehlt das Laufwerk der Clips, warten sie sicher auf dem Computer. Clipsel speichert sie von selbst nach, sobald es wieder da ist.
- Ein Clip kurz nach einem Wechsel der Auflösung enthält auch die Sekunden davor, notfalls als zwei Clips.
- Nachträglich gespeicherte Clips melden sich gemeinsam und lassen die Zwischenablage in Ruhe.
- Der Selbsttest misst genauer, ob Aufnahmen flüssig sind, und vergleicht sie mit und ohne Ton. Er dauert jetzt zwei bis drei Minuten.

### Behoben

- **Aufnahmen mit Ton ruckeln nicht mehr.** FFmpeg hielt das Bild immer wieder kurz an, wenn der Ton ein wenig später kam, am stärksten, wenn gerade nichts zu hören war.
- Ein hängendes Netzlaufwerk hält das Beenden nicht mehr lange auf.
- Gehaltenes Enter legt keinen Clip mehr ohne Rückfrage in den Papierkorb.
- Sehr kurze Clips lassen sich als GIF speichern. Endet das Bild vor dem Ton, bleibt das letzte Bild stehen.
- Surround-Ton und Ton bei kleiner Höchstgröße verzerren nicht mehr.
- Ein Absturz direkt nach dem Tastendruck kostet den Clip in der Regel nicht mehr, auch bei mehreren kurz hintereinander.
- Clips gleich nach dem Start und über eine abgebrochene Aufnahme hinweg lassen sich speichern.
- Schnitte aus `.ts`-Dateien beginnen sofort mit Bild, und seltene Tonanordnungen lassen sich umwandeln.
- Ein halb getippter Name bleibt beim Seitenwechsel stehen.
- Mit der Tastatur geht der Fokus in Übersicht und Bearbeiten nicht mehr verloren.
- Die Auswahlleiste verschwindet, wenn kein gewählter Clip mehr zu sehen ist.

## 0.6.1 (2026-12-29)

### Behoben

- Das Aufräumen alter Zwischendateien verschont laufende Aufträge und fremde Dateien. In 0.5.1 und 0.6.0 konnte es versteckte Dateien anderer Programme mit der Endung `.teil` löschen, wenn sie neben einem Clip oder umgewandelten Video lagen.
- Schnitte in stehenden Bildern zeigen den richtigen Inhalt, und der Clip reicht bis zum wahren Ende.
- Abschnitte ohne Bild oder Ton ergeben keine leeren Dateien mehr, sondern eine verständliche Meldung.
- Sterne bleiben auch dann erhalten, wenn man während des Umbenennens klickt.
- Windows: Volle Datenträger werden beim Speichern sicher erkannt, und der Puffer wächst nicht mehr, wenn ein anderes Programm ein Stück davon festhält.
- Windows: Clipsel startet nicht mehr doppelt, wenn es schon als Administrator läuft.
- Lange Puffer brauchen weniger Rechenzeit.

## 0.6.0 (2026-12-29)

### Neu

- Bearbeiten: Der Ausschnitt bei Quadrat, Hochkant und Klassisch lässt sich verschieben, mit der Maus im Bild oder mit einem Regler.
- Bearbeiten: Clips können weich ein- und ausblenden, Bild und Ton.
- Gute Clips bekommen einen Stern: mit der Maus über den Clip fahren und auf den Stern klicken. „Nur Sterne“ zeigt ab neun Clips nur noch diese. Sterne bleiben beim Umbenennen in Clipsel und beim Wechsel des Clip-Ordners erhalten.
- Eine zweite Taste speichert Clips mit eigener Länge, etwa Alt + F9 für 30 Sekunden und eine andere Taste für 5 Minuten. Du belegst sie in den Einstellungen.

## 0.5.1 (2026-12-29)

### Verbessert

- Zwischendateien, die nach einem Absturz oder Stromausfall liegen bleiben, räumt Clipsel von selbst weg. Ebenso Vorschaubilder von Clips, die es nicht mehr gibt.
- Fand Clipsel beim Umwandeln keine Grafikkarte, etwa weil ein Spiel sie belegt, sucht es später noch einmal, statt bis zum Neustart beim Prozessor zu bleiben.

### Behoben

- Windows: Das Installationsprogramm löscht keine fremden Ordner, wenn man es mit `/D` in einen Ordner schickt, in dem schon etwas liegt. Clipsel bekommt dort einen eigenen Unterordner.

## 0.5.0 (2026-12-29)

### Neu

- Mehrere Clips lassen sich zu einem Video zusammenfügen: auswählen, Reihenfolge festlegen, fertig. Gleichartige Clips behalten ihre Bildqualität. „Auswählen“ gibt es jetzt schon ab zwei Clips.
- „Bild speichern“ legt das aktuelle Bild vom Bildschirm als PNG in den Clip-Ordner und auf Wunsch in die Zwischenablage. Es geht über das Symbol neben der Uhr oder über eine eigene Taste, die anfangs nicht belegt ist.

### Behoben

- Clips gehen nicht mehr verloren, wenn der Rechner beim Speichern herunterfährt.
- Abgerissene Aufnahmen lassen sich zuverlässiger retten.
- Linux: Mit FFmpeg 8.0 blieb das Speichern hängen, wenn man Stücke entfernt, das Tempo geändert oder Clips zusammengefügt hatte.
- Beim Auswählen verdeckt die Leiste am unteren Rand in schmalen Fenstern keine Clips mehr.
- Windows: Ein Mikrofon ohne Namen lässt nicht mehr die ganze Mikrofonliste ausfallen.
- Als Video getarnte Playlists werden nicht mehr geöffnet.
- Windows: Clipsel benutzt immer das beigelegte FFmpeg, auch wenn im aktuellen Ordner ein anderes liegt.

## 0.4.1 (2026-12-29)

### Verbessert

- Fällt der Encoder der Grafikkarte aus, nimmt Clipsel unter Windows mit dem nächsten weiter auf und kehrt später zurück.
- HDR-Videos werden beim Umwandeln und Bearbeiten an normale Bildschirme angepasst und wirken nicht mehr blass.
- Fehlt am Ende einer langen Aufnahme der Platz, bleibt sie sicher liegen und wird später von selbst gespeichert.
- Windows: Der Selbsttest prüft jetzt auch Umwandeln, Bearbeiten, Mikrofon, Taskleiste und das Weiterlaufen nach einem Absturz. Er beginnt mit einer Zusammenfassung und steht im Startmenü.

### Behoben

- Windows: Ein am Rand angedocktes Fenster öffnet wieder genau an seiner Stelle.

## 0.4.0 (2026-12-29)

### Neu

- Beim Bearbeiten lassen sich Stücke aus der Mitte entfernen: „Hier teilen“, Stück anklicken, „Stück entfernen“, mit Rückgängig.
- Tempo 0,5×, 1,5× und 2× bei gleicher Tonhöhe.
- „Bild speichern“ legt das gezeigte Bild als PNG in den Clip-Ordner.
- Clipsel spricht Deutsch und Englisch. Es richtet sich nach der Sprache des Systems, umstellen kannst du sie in den Einstellungen unter „Sprache“.
- Clipsel warnt einmal, wenn weniger als 5 GB frei sind, und zeigt in den Einstellungen, wie viel Platz die Clips belegen.
- Beim ersten Start erklärt ein kurzer Hinweis das Wichtigste.
- Noch nicht auf echten Karten getestet: Aufnahme mit Intel Quick Sync, Umwandeln mit AMD und Intel.

### Verbessert

- Eine lange Aufnahme geht nach Sperrbildschirm, Sicherheitsabfrage, Ruhezustand oder einem Wechsel der Auflösung von selbst weiter.
- Lange Aufnahmen belasten den Prozessor deutlich weniger.
- Die Kopfleiste bleibt beim Rollen sichtbar.
- Windows: Das Fenster öffnet, wo und wie es zuletzt war.
- Windows: Clipsel lässt sich richtig an die Taskleiste anheften. Ein früher angeheftetes Symbol bitte einmal lösen und neu anheften.

### Behoben

- Windows: Auf einem ruhigen Desktop konnte die Aufnahme beim Start auf einen langsameren Weg ausweichen.
- Unterbrochene Aufnahmen lassen sich auch dann speichern, wenn FFmpeg hart beendet wurde.

## 0.3.0 (2026-12-29)

### Neu

- Höchstgröße 10, 20 oder 50 MB beim Bearbeiten und Umwandeln (MP4, MKV, WebM, MOV), damit ein Clip in den Chat passt.
- Kleine Vorschaubilder in der Spur beim Bearbeiten.
- Clips suchen und sortieren, mehrere zugleich kopieren, umwandeln oder in den Papierkorb legen.
- Auf Wunsch steht der Programmname im Clip-Namen. Der Schalter ist zuerst aus, weil der Name beim Teilen mitgeht.
- Mikrofon auswählen, Lautstärke für Computerton und Mikrofon (0 bis 200 Prozent), Pegelanzeige für das Mikrofon.
- Aufnahme-Qualität klein, mittel oder hoch. „Mittel“ entspricht der bisherigen Aufnahme.
- Signalton nach dem Speichern, zuerst ausgeschaltet.

### Verbessert

- Clipsel erkennt, wenn die Aufnahme hängt, und startet sie neu. Der Puffer soll auch nach Sperre, Ruhezustand und einer Windows-Sicherheitsabfrage von selbst weitergehen.
- Windows: Wechselt das Tongerät, läuft die Aufnahme ohne Bildstocken weiter.
- Große Clip-Ordner erscheinen beim Start sofort, sobald sie einmal eingelesen sind.

## 0.2.0 (2026-12-29)

### Neu

- Clips lassen sich in der Übersicht und beim Abspielen umbenennen und in den Papierkorb legen (Menü „Mehr“, F2, Entf). Dabei wird nie eine andere Datei überschrieben.
- Beim Bearbeiten stehen alle zwölf Formate zur Wahl. Vorher führte „Anderes Format wählen“ zum Umwandeln und ließ dabei den Schnitt weg.
- Windows: Ein Symbol neben der Uhr öffnet das Fenster und hat ein Menü für Clip, Aufnahme, Puffer, Clips-Ordner und Beenden.
- Windows: Unter „Einstellungen“ gibt es den Schalter „Mit Windows starten“. Clipsel startet dann beim Anmelden ohne Fenster. Ein älterer Eintrag öffnet weiter das Fenster, bis du den Schalter aus- und wieder einschaltest.
- Windows: Beim ersten Schließen des Fensters sagt ein Hinweis, dass Clipsel weiterläuft.

### Behoben

- Beim Beenden wird eine laufende Aufnahme zuerst gesichert.

## 0.1.0 (2026-12-27)

Dies war die erste Version.

### Aufnehmen

- Alt + F9 speichert die letzten 15, 30, 60, 120 oder 300 Sekunden als MP4.
- Alt + Umschalt + F9 startet und stoppt eine lange Aufnahme.
- Aufnehmen lassen sich ein Bildschirm, das aktive Fenster oder ein eigener Bereich, mit 30, 60 oder 120 Bildern pro Sekunde.
- Der Ton vom Computer und das Mikrofon lassen sich getrennt einschalten.
- Ein kleines Fenster zeigt den neuen Clip, ohne den Fokus zu nehmen. Der Clip liegt gleich in der Zwischenablage.
- Eine kleine Marke zeigt, ob der Puffer oder eine Aufnahme läuft.
- Endet das Programm unerwartet während einer langen Aufnahme, speichert der nächste Start, was davon schon auf der Festplatte liegt.

### Ansehen, bearbeiten und umwandeln

- Die Übersicht zeigt alle Clips mit Vorschaubild, Länge und Zeitpunkt.
- Clips lassen sich zuschneiden, auf Quadrat, Hochkant oder 4:3 bringen und lauter oder leiser stellen. Das Original bleibt erhalten.
- Video- und Tondateien lassen sich in MP4, MKV, WebM, MOV, AVI, GIF, MP3, M4A, Opus, OGG, FLAC und WAV umwandeln.

### Systeme

- Für Windows 10 und 11 (64 Bit) gibt es ein Installationsprogramm und eine ZIP-Fassung ohne Installation.
- Unter Linux mit X11 läuft Clipsel aus dem Quelltext.

### Bekannte Grenzen

- Die Windows-Dateien sind nicht signiert, deshalb warnt Windows beim ersten Start.
- Wayland wird noch nicht unterstützt.
- Unter Windows wurde bisher nur mit einer NVIDIA-Karte getestet.
- Die Oberfläche gibt es nur auf Deutsch.

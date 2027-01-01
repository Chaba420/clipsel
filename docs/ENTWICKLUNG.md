# Entwicklung

Diese Seite erklärt, wie Clipsel aufgebaut ist, welche Regeln gelten und wie du es testest und baust. Der genaue Vertrag zwischen den Modulen steht in [SCHNITTSTELLEN.md](SCHNITTSTELLEN.md).

## Aufbau

Clipsel besteht aus einem gemeinsamen Ablauf und je einer dünnen Schicht für Linux und Windows. Das Hauptfenster ist auf beiden Systemen dieselbe lokale HTML-Seite. Die Aufnahme und das Umwandeln übernimmt FFmpeg als eigener Prozess.

| Ort | Aufgabe |
|---|---|
| `clipping/ablauf.py` | Der ganze Programmablauf. Er verbindet Motor, Tasten, Fenster und Einstellungen. |
| `clipping/motor.py`, `clipping/aufnahme.py` | Der Aufnahme-Motor, der Puffer und die FFmpeg-Befehle dafür |
| `clipping/abschnitte.py` | Was von einer Aufnahme oder einem Clip zusammen in eine Datei passt, und wie sie heißt |
| `clipping/ton.py`, `clipping/tonrechnen.py` | Mikrofone unter Linux, dazu Lautstärke und Pegel für beide Systeme |
| `clipping/tonspuren.py` | Clips, in denen Computerton und Mikrofon auch einzeln liegen: Namen der Spuren und woran sie zu erkennen sind |
| `clipping/umwandler.py`, `clipping/werkbank.py` | Umwandeln und Schneiden, dazu die Dateiliste und die Prüfung der Aufträge |
| `clipping/verbinden.py` | Zusammenfügen, der rechnende Teil: Maß, Bildrate, Filter und ob die Bilder unverändert bleiben dürfen |
| `clipping/kleinkopie.py` | „Klein kopieren“: kleine Fassungen anlegen, wiederfinden, kopieren und aufräumen |
| `clipping/ebenen.py` | Text im Bild: Prüfung der PNG aus der Seite, Zeiten und Filter |
| `clipping/wasserzeichen.py`, `clipping/ui/wasserzeichen.png` | Das Wasserzeichen: Maß, Lage und Filter; das Bild erzeugt `tools/wasserzeichen.py` |
| `clipping/update.py` | „Nach Updates suchen“: fragt auf Klick bei GitHub nach der neuesten Version. Die einzige Datei mit Internetadressen; unter Windows fragt für sie `clipping/windows/netz.py` |
| `clipping/info.py` | Die Angaben, die „Angaben kopieren“ unten in den Einstellungen kopiert |
| `clipping/hdr.py` | Erkennt HDR-Videos und nennt die Filter, die sie an SDR anpassen |
| `clipping/prozess.py`, `clipping/reste.py` | Umgang mit FFmpeg als Prozess, seinen Meldungen und den Zwischendateien, die nach einem Absturz liegen bleiben |
| `clipping/bibliothek.py` | Die Clip-Liste mit Dauer und Vorschaubildern |
| `clipping/welle.py` | Die Tonwelle für die Zeitleiste im Editor |
| `clipping/sterne.py` | Welche Clips einen Stern haben |
| `clipping/verwalten.py` | Clips umbenennen, ohne etwas zu überschreiben |
| `clipping/programmname.py`, `clipping/vordergrund.py` | Der Programmname im Clip-Namen, wenn er eingeschaltet ist, und ob ein Programm im Vollbild zu sehen ist |
| `clipping/einstellungen.py`, `clipping/tastennamen.py`, `clipping/pfade.py` | Vorgaben und ihre Prüfung, die Schreibweise der Tasten und die Speicherorte |
| `clipping/protokoll.py` | Hält Kontonamen und Dateinamen von Clips und Videos aus dem Protokoll heraus |
| `clipping/gemeinsam.py`, `clipping/flaeche.py`, `clipping/system.py` | Was beide Systeme gleich brauchen, darunter die Maße der kleinen Fenster und die Prüfung aller Nachrichten der Seite; `system.py` wählt die passende Schicht |
| `clipping/sprache.py`, `clipping/englisch.py` | Deutsch oder Englisch: die Wahl und die Übersetzungen zu allem, was aus Python kommt |
| `clipping/speicherplatz.py` | Warnt einmal, bevor auf dem Datenträger der Clips oder des Puffers der Platz ausgeht |
| `clipping/linuxstart.py` | Nur Linux: Autostart, Eintrag im Anwendungsmenü und das Ende, wenn das Terminal zugeht |
| `clipping/deinstallieren.py`, `clipping/windows/deinstallieren.py` | „Clipsel deinstallieren“, nur in der installierten Fassung: die Rückfrage für beide Systeme, das Entfernen und Aufräumen mit dem .deb und der Start von `Deinstallieren.exe` |
| `clipping/signalton.py`, `clipping/toene/` | Die beiden Signaltöne, erzeugt von `tools/signaltoene.py` |
| `clipping/ui/` | Die Seite im Hauptfenster: HTML, CSS und JavaScript ohne Framework |
| `clipping/programm.py`, `hauptfenster.py`, `clipfenster.py`, `anzeige.py`, `bereich.py`, `tasten.py`, `zwischenablage.py`, `papierkorb.py`, `bildschirm.py`, `strom.py` | Fenster, Tasten, Bildschirm und Aufnahme unter Linux mit GTK 3, WebKitGTK und Xlib |
| `clipping/windows/` | Dasselbe unter Windows mit `ctypes`: Win32, WebView2 und WASAPI |
| `tests/` | Alle Tests |
| `tools/` | Paketbau für Linux und Windows, fremde Teile und ihre Lizenzen, Installationsprogramm, Selbsttest für Windows, Bildschirmfotos und das Erzeugen der Signaltöne, des Wasserzeichens und des Modells gegen Störgeräusche |

### Wie ein Clip entsteht

1. FFmpeg läuft dauernd und schreibt Stücke von einer Sekunde in den Pufferordner. Jedes Stück beginnt mit einem Schlüsselbild.
2. Der Motor löscht alte Stücke. Behalten wird etwas mehr als die eingestellte Länge (mit belegter Taste „Zweiter Clip“ die längere der beiden, `pufferlaenge` in `einstellungen.py`), ohne laufende Aufnahme höchstens 2 GB. Nur bei hoher Qualität und langen Clips darf es mehr sein, soweit daneben 2 GB frei bleiben; reicht das nicht, sagt es ein Hinweis. Ein Stück, das unter Windows gerade jemand festhält, bleibt vorerst liegen und kommt in keinen späteren Clip.
3. Beim Tastendruck hält der Motor die passenden Stücke fest und fügt sie ohne neues Kodieren zu einer MP4 zusammen. Der Puffer läuft dabei weiter.
4. Eine lange Aufnahme benutzt dieselben Stücke. Eine kleine Marke im Pufferordner sorgt dafür, dass der nächste Start eine Aufnahme nach einem Absturz rettet. Auch ein Clip hat sie, bis er fertig gespeichert ist. Schon beim Tastendruck entsteht neben den Stücken, aus denen er bestehen wird, eine Vormerkung (`clip-….json`, `_merke_vor`), für jeden Druck eine eigene. Sie zieht dann in einem Zug zu den festgehaltenen Stücken um; stirbt das Programm vorher, holt der nächste Start das Festhalten nach. So gibt es nach einem Absturz genau einen Clip je Druck, auch neben einer Aufnahme und kurz nach einem Neustart von FFmpeg. Ohne Vormerkung bleibt nur ein Clip aus einem Puffer, der noch keine zwei Stücke hat. Jede Marke entsteht erst unter anderem Namen, damit nie eine halbe daliegt.

### Erst auf dem Datenträger, dann löschen

Linux schreibt Neues erst nach etwa 30 Sekunden zurück, ein Löschen steht aber schon nach wenigen Sekunden fest. Bei einem Stromausfall dazwischen wären der neue Clip und seine Stücke weg, deshalb sichert `aufnahme.sichere` (`fsync`, unter Windows `FlushFileBuffers`) die Zwischendatei und nach dem Umbenennen den Ordner, bevor der Motor löscht. Das gilt für Clips, Aufnahmen und Bilder. Lehnt ein Laufwerk es ab (manche Netzlaufwerke und FUSE), bleibt es beim bloßen Schreiben, jeder andere Fehler gilt als gescheitertes Speichern. Schnitte und Umgewandeltes haben noch ihr Original und werden nicht eigens gesichert.

Große Dateien sichert `zusammenfuegen` schon unterwegs alle 64 MB (`SICHERE_JE`). Gemessen unter Linux auf einer verschlüsselten SSD neben viel anderer Arbeit: Erst am Ende gesichert, kam bei 2 GB im laufenden Puffer 0,4 bis 1,1 Sekunden lang nichts an, unterwegs gesichert höchstens 0,14 Sekunden; ganz ohne waren es 0,02 bis 0,43. Ein Clip von 30 Sekunden (214 MB) ist dadurch bis gut eine Sekunde später fertig, eine Aufnahme von 2 GB je nach Last 1 bis 12 Sekunden.

### Warum der Puffer auf dem Datenträger liegt

Der Puffer schreibt höchstens 25, 50 oder 80 Mbit/s (`HOECHSTRATE`), also 11, 23 oder 36 GB je Stunde. Das meiste davon wird nach gut 30 Sekunden wieder gelöscht.

**Was wirklich ankommt.** Linux schreibt Geändertes erst nach etwa 30 Sekunden zurück (`vm.dirty_expire_centisecs`), und was vorher gelöscht ist, nie: In einer Messung auf ext4 kam bei 15 Sekunden Clip-Länge fast nichts auf die Platte, bei 60 Sekunden alles. Für Windows ist nichts gemessen; nach der Beschreibung von Microsoft ([File Caching](https://learn.microsoft.com/en-us/windows/win32/FileIO/file-caching)) ist dort mit allem zu rechnen.

**Was das für eine SSD heißt.** Ein übliches Modell mit 1 TB ist für 600 TB Schreibmenge oder 5 Jahre garantiert, je nachdem, was zuerst kommt ([Beispiel](https://download.semiconductor.samsung.com/resources/data-sheet/Samsung_NVMe_SSD_990_PRO_Datasheet_Rev.1.0_10129514072296.pdf)). Gerechnet mit der Höchstrate ohne Pause; ein ruhiges Bild braucht viel weniger:

| Qualität | 3 Stunden am Tag | 8 Stunden am Tag |
|---|---|---|
| klein | 12 TB im Jahr, 600 TB nach 49 Jahren | 33 TB, 18 Jahre |
| mittel (Vorgabe) | 25 TB, 24 Jahre | 66 TB, 9 Jahre |
| hoch | 39 TB, 15 Jahre | 105 TB, 6 Jahre |

Die Garantiezeit ist also in jedem dieser Fälle vorher um. Eng wird es nur bei kleinen Modellen mit 300 TB oder weniger und stundenlangem Betrieb jeden Tag: Dort halbieren sich die Jahre. Dagegen helfen „Nur im Vollbild“ und eine kleinere Qualität.

**Warum nicht im Arbeitsspeicher.** Das kostete bei „mittel“ 0,2 GB für 30 Sekunden und 1,9 GB für 5 Minuten, bei „hoch“ 3 GB, neben einem Spiel. Marken, Vormerkungen, Vorlauf, harte Links und die Rettung nach einem Absturz arbeiten alle mit Dateien, und ungespeicherte Clips wären nach einem Absturz verloren. `FILE_ATTRIBUTE_TEMPORARY` hilft auch nicht: FFmpeg kann es nicht setzen, und ob Windows es nachträglich noch beachtet, ist nirgends zugesagt.

Neu zu entscheiden wäre es, wenn eine Messung unter Windows deutlich mehr Schreibmenge zeigt als die Bitrate.

### Wie „Bild speichern“ an sein Bild kommt

Das Bild ist das neueste fertige im Puffer: Der Motor liest das jüngste Stück, FFmpeg rechnet es mit zwei Threads durch (höchstens eine Sekunde Video) und schreibt das letzte Bild als PNG. Das hat drei Gründe:

- **Es ist da.** Im exklusiven Vollbild liefert GDI nur Schwarz. Eine zweite Aufnahme mit `ddagrab` oder `gfxcapture` müsste erst anlaufen, käme zu spät und belastete die Grafikkarte neben dem Spiel. Der Puffer hat seinen Weg schon gefunden.
- **Es stört nicht.** Kein Eingriff ins Spiel, kein Fokuswechsel. Unter Windows läuft das Umrechnen mit niedriger Priorität.
- **Es passt zum Clip.** Fläche, Auflösung und Qualität sind die der Aufnahme.

Der Preis: Das Bild ist so komprimiert wie der Clip und kann je nach Encoder einige Bilder neben dem Tastendruck liegen. Das allerletzte Bild zählt nie, weil FFmpeg vielleicht noch daran schreibt. Bei stehendem Bild mit `gfxcapture` können die letzten Änderungen fehlen, weil der Encoder sie noch zurückhält.

Ist der Puffer pausiert, gibt es kein Bild, sondern dieselbe Antwort wie beim Clip. FFmpeg eigens zu starten dauerte Sekunden und zeigte dann einen anderen Augenblick. Läuft in der Pause eine Aufnahme, kommt das Bild aus ihr. Kommt seit vier Sekunden nichts Neues an, sagt Clipsel das, statt ein altes Bild zu speichern. Aus dem Menü am Symbol wartet es eine Sekunde, sonst wäre das Menü selbst zu sehen.

In die Zwischenablage kommen die Datei und das Bild (`image/png` unter Linux, `CF_DIB` unter Windows). Die Taste ist ab Werk nicht belegt.

### Wenn FFmpeg hängt

Jede Sekunde muss ein neues Stück entstehen. Bleibt es 15 Sekunden aus (nach einem Start bis zum ersten Stück 25), beendet der Motor FFmpeg und startet neu, bei wiederholtem Scheitern nach 0,5, 2, 8 und dann je 30 Sekunden. Schon nach 4 Sekunden zeigt die Oberfläche, dass es stockt. Gezählt werden Stücke und nicht Bytes, weil FFmpeg nach etwa 10 Sekunden auch ohne Bild den Ton weiterschreibt.

Nicht als Hänger zählen: ein gesperrter Bildschirm, ein langsames Laufwerk (eine kleine Probe misst es, der Neustart wird bis zu dreimal verschoben), Zeit, in der der Motor selbst aufgehalten war, und ein stehendes Bild, wenn der Weg dann nichts liefert: `gfxcapture` meldet immer nur Änderungen, `ddagrab` wartet auf die erste (`probe_output_format` in `vsrc_ddagrab.c`, FFmpeg 9.0.2) und wiederholt danach das letzte Bild. Ob sich etwas ändert, zeigt dann ein winziges Abbild über GDI, das nur im Speicher verglichen wird (`clipping/windows/lage.py`).

Nach dem Ruhezustand beginnt die Aufnahme immer neu. FFmpeg würde die Pause sonst mit einem Standbild füllen und nach mehr als 108 000 fehlenden Bildern (30 Minuten bei 60 Bildern pro Sekunde) gar nichts mehr liefern.

Auch eine umgestellte Uhr des Computers (ab 0,2 Sekunden, `_pruefe_uhr`) beginnt die Aufnahme neu, wenn FFmpeg mit ihr stempelt: unter Linux immer, unter Windows nur mit `gdigrab` oder vor dem ersten Bild. Nach dem Vorstellen füllte FFmpeg den Puffer sonst binnen Sekunden mit Standbild, nach dem Zurückstellen käme so lange kein Bild, bis die alte Zeit wieder erreicht ist.

`Motor._neueste` merkt sich die letzten und fragt nur nach dem nächsten, statt den Ordner mehrmals je Sekunde ganz zu lesen. Wie groß die Stücke sind, liest `aufnahme.groessen` in einem Zug aus der Ordnerliste: Einzeln gefragt dauert das bei 300 Stücken unter Wine etwa dreißigmal so lang.

Unter Windows kommt der nächste Bildweg dran, wenn einer binnen 10 Sekunden scheitert oder binnen 10 Minuten zweimal hängt, und nach 10 Minuten darf der bessere wieder an die Reihe. Schaltet Windows den Bildschirm um oder sperrt ihn, gilt das bis zu viermal hintereinander nicht als Fehler des Wegs. Solange der gesperrte Bildschirm oder eine UAC-Abfrage vorn liegt, startet der Motor nichts neu. Fünfmal je Sekunde sieht er nach, ob der Bildschirm wieder frei ist.

Geht ein Bildschirm nach längerer Zeit wieder an, endete FFmpeg auf dem geprüften PC jedes Mal zweimal im Abstand von 2 bis 3 Sekunden. Ob noch eine Umschaltung folgt, ist vorher nicht zu sehen, und auf Verdacht zu warten, kostete nach jeder anderen Unterbrechung Zeit. Deshalb startet der Motor gleich und wartet auch nach der zweiten nur 0,5 Sekunden statt 2 (`_verziehen`). Im Protokoll steht ein Ende durch Windows als Warnung, bei gesperrtem Bildschirm oder UAC-Abfrage nur als Info, mit der Zeile von FFmpeg, die den Grund nennt (`_ursache`).

Geht mit einem Encoder der Grafikkarte gar nichts mehr (dreimal hintereinander scheitert die Probe jedes Wegs, oder jeder Weg versagt im Betrieb), übernimmt der nächste Encoder, zuletzt der Prozessor. Das gilt nur, wenn es mit ihm wirklich geht, sonst liegt es nicht am Encoder. Nach einer Minute sieht ein eigener Thread nach, ob der bessere wieder da ist, danach in doppelt so langen Abständen bis zu einer Stunde. Es zählt die Probe mit dem echten Bild. Der Wechsel zurück leert einmal den Puffer und kommt nie während einer Aufnahme. Scheitert der bessere binnen 10 Minuten wieder, ist sofort der andere dran. Mit NVENC als erstem Encoder wird nie nachgesehen.

Damit `ddagrab` auf einem ruhigen Desktop nicht minutenlang wartet, zeigt Clipsel dort für 0,05 Sekunden ein fast durchsichtiges Fenster von 2 × 2 Bildpunkten (`lage.stosse_an`). Das geschieht nur vor dem ersten Bild und nur, wenn sich eine Sekunde lang nichts bewegt hat. Hat ein Spiel den Bildschirm im exklusiven Vollbild, unterbleibt es: GDI sieht dort immer nur Schwarz, und Stillstand lässt sich so nicht feststellen. Bleibt eine Probe trotzdem ohne Antwort und stand das Bild still, gilt der Weg als ungeprüft und wird benutzt. Stand das Bild länger still, als FFmpeg auffüllen kann (100 000 Bilder), beginnt es bei der nächsten Bewegung neu.

Was FFmpeg meldet, steht in `ffmpeg.log` neben den Stücken. Über 1 MB kürzt der Motor die Datei auf die neuesten 100 KB (`prozess.Meldungen`), und zwar über denselben Griff, mit dem FFmpeg schreibt.

### Wenn eine Aufnahme unterbrochen wird

Endet FFmpeg während einer Aufnahme, bleiben die Stücke als Abschnitt in ihrem Ordner liegen, und die Aufnahme geht mit dem nächsten FFmpeg weiter: nach einer UAC-Abfrage, dem Sperrbildschirm, einem Wechsel der Auflösung, dem Ruhezustand, einer umgestellten Uhr oder einem Hänger. Was dazwischen geschah, fehlt. Am Ende werden gleiche Abschnitte (Maß, Encoder, Bildrate, Qualität, Tonspuren) ohne neues Kodieren zu einem Clip verbunden, sonst entstehen „Aufnahme … Teil 1“, „Teil 2“ und so weiter. Eine Aufnahme von „Aktives Fenster“ geht nur mit demselben Fenster weiter und endet, wenn es geschlossen ist. Nach einem Absturz findet der nächste Start die Abschnitte über ihre Marken.

An einer Naht springt die Zeit in den Stücken zurück. `aufnahme.zusammenfuegen` verschiebt deshalb die Zeiten jedes weiteren Abschnitts so, dass er in jeder Spur frühestens dort beginnt, wo der vorige aufhört (`_naht`). FFmpeg selbst kann das nicht: Die Zeiten in MPEG-TS zählen nur bis 26,5 Stunden, und jeden Rücksprung von mehr als einer Minute hält es für diesen Umlauf. Endet ein Abschnitt mitten in einem Paket (hart beendetes FFmpeg, voller Datenträger), verwirft FFmpeg dieses eine Paket.

### Stundenlange Aufnahmen

Acht Stunden sind 28 800 Stücke. Sie am Ende auf einmal festzuhalten und zu löschen, hielte den Motor sekundenlang an: Tasten kämen verspätet, und bei „Nur im Vollbild“ verfiele der Puffer. Deshalb hängt nichts, was der Motor-Thread tut, von der Länge der Aufnahme ab.

- **Umziehen statt festhalten.** Was der Puffer nicht mehr braucht, benennt `_lagere_aus` schon während der Aufnahme in deren eigenen Ordner um (`aufnahme-…`, die Ablage), jede Sekunde ein Stück, höchstens `JE_RUNDE`. Am Ende sind nur noch die letzten festzuhalten, so viele wie bei einem Clip. Ein Stück, das sich nicht umbenennen lässt, bleibt im Puffer liegen und zählt trotzdem mit.
- **Absturz.** Die Marke im Puffer nennt die Ablage (`ablage`), beide zusammen sind ein Abschnitt. Liegt ein Stück an beiden Orten, weil das Festhalten abbrach, zählt das im Puffer. Die Ablage hat dieselbe Marke noch einmal, falls die andere fehlt.
- **Lesen erst im Speicher-Thread.** `abschnitte.vollstaendig` liest die Ablage, prüft die Größen und ordnet nach Nummern. Ist sie unlesbar, scheitert das Speichern, statt ohne sie weiterzumachen.
- **Beim Start** löscht ein eigener Thread, was von einer langen Aufnahme liegen blieb. Der Puffer wartet nicht darauf. Kleine Reste löscht der Motor sofort: Sie teilen sich oft Stücke mit einem geretteten Clip, und neben dem Lesen ginge es unter Windows nicht.
- **Fortschritt.** Dauert das Speichern einer Aufnahme länger als eine Sekunde, zeigt die Kopfzeile „Aufnahme wird gespeichert“ mit Prozent, auch noch beim Beenden.
- **Platz.** Bis die Datei fertig ist, braucht eine Aufnahme doppelt so viel, wie ihre Stücke belegen. `speicherplatz.warnung` rechnet das während der Aufnahme mit ein, beendet sie aber nicht.

`tests/test_lange_aufnahme.py` lässt das Programm nach jedem Umbenennen, Verlinken und Kopieren sterben und sieht nach, ob jedes Stück genau einmal gerettet wird.

### Ein Clip kurz nach einem Neustart von FFmpeg

Wechselt die Auflösung, endet FFmpeg, ebenso nach UAC-Abfrage, Sperrbildschirm, Ruhezustand oder Hänger. Die Stücke davor bleiben als `Vorlauf` liegen, solange sie zu den letzten Sekunden gehören, und kommen mit in den Clip. Gleiche Abschnitte werden ein Clip mit einer Naht. Passen sie nicht zusammen, entstehen „Clip … Teil 1“ und „Teil 2“, und Clip-Fenster und Seite nennen den Grund. Ein Teil aus nur einem angefangenen Stück entfällt. Der Vorlauf schrumpft so schnell, wie der neue Puffer wächst, die Höchstgröße gilt für beide zusammen. Eine Pause, andere Aufnahme-Einstellungen und bei „Aktives Fenster“ ein anderes Fenster verwerfen ihn, ebenso ein Puffer-Datenträger mit weniger als 100 MB frei: Sonst käme kein neues FFmpeg hoch. Gehören seine Stücke auch einer Aufnahme, ziehen sie an deren Ende in ihren eigenen Ordner (`_trenne`), denn das Speichern löscht ihn.

### Nur im Vollbild mitschneiden

Mit der Einstellung „Nur im Vollbild“ sieht der Motor fünfmal je Sekunde nach, was auf dem aufgenommenen Bildschirm zuoberst liegt (`_pruefe_vollbild`). Ist es kein Programm im Vollbild, beendet er FFmpeg, statt es nur zu überhören: So kommt vom Desktop höchstens die Zeit bis zum nächsten Blick auf die Platte, und die wird gleich gelöscht. Eine Aufnahme läuft weiter, nur der Puffer nimmt nichts mehr aus ihr.

- **Was zählt.** Unter Windows deckt der Rahmen, den DWM nennt, den ganzen Monitor, und dem Fenster fehlen Titelleiste und Rand. Mit Titelleiste zählt es auch, wenn die außerhalb liegt oder ein altes Spiel den Bildschirm exklusiv hat. Maximierte Fenster zählen sonst nie, auch nicht bei ausgeblendeter Taskleiste, ebenso wenig Explorer, Startmenü, Alt+Tab, Sperrbildschirm, Bildschirmschoner, Clipsel selbst und alles, was nur über dem Desktop liegt: Bildschirmausschnitt, Game Bar, NVIDIA-Overlay und Fenster ohne Knopf in der Taskleiste (`WS_EX_TOOLWINDOW`). Unter Linux zählen `_NET_WM_STATE_FULLSCREEN` oder ein Fenster ohne Rahmen über dem ganzen Monitor. Browser legen im Vollbild ihren Rahmen ab, deshalb zählen auch Videos im Vollbild.
- **Der Fokus darf woanders liegen.** Wer auf dem zweiten Bildschirm in einem Chat schreibt, behält den Puffer. Es entscheidet das oberste Fenster, von dem auf dem aufgenommenen Bildschirm mehr als 4 Bildpunkte zu sehen sind: unter Windows nach `EnumWindows` ohne versteckte, minimierte und getarnte (`DWMWA_CLOAKED`), unter Linux nach `_NET_CLIENT_LIST_STACKING`, wo es die Liste nicht gibt, nach dem aktiven Fenster. Alles andere über dem Spiel hält den Puffer an, unter Windows auch jedes Fenster mit Fokus auf diesem Bildschirm, denn Startmenü und Suche nennt `EnumWindows` nicht. Ein maximiertes Fenster gehört nur zu seinem eigenen Bildschirm.
- **Was über dem Spiel liegen darf.** Fenster ohne Fokus, die Klicks durchlassen, so gut wie durchsichtig sind, über `SetWindowRgn` nichts zeigen, im Mitschnitt fehlen (`WDA_EXCLUDEFROMCAPTURE`) oder dem Spiel gehören, dazu Marke und Clip-Fenster, die Overlays von NVIDIA, AMD und der Game Bar, Benachrichtigungen und der Lautstärkeregler von Windows (`_EINBLENDUNG`). Diese sind im Clip zu sehen. Das Hauptfenster von Clipsel hält den Puffer an. Nur solange das Spiel den Fokus hat, stören auch die Taskleiste, Eingabehilfen (`_HILFEN`, etwa die Bildschirmtastatur) und ein vielleicht durchsichtiges Fenster über dem ganzen Bildschirm nicht (`_ist_schleier`): Wäre es undurchsichtig, sähe der Spieler sein Spiel nicht. Unter Linux dürfen Fenster ohne Eingabefläche, Benachrichtigungen und Fenster des Spiels (`WM_TRANSIENT_FOR`) darüber liegen. Umgekehrt gilt ohne Fokus ein Fenster nicht als Vollbild, das durchsichtig sein könnte oder unter Linux keinen Knopf in der Taskleiste hat. Hält etwas den Puffer an, während das Spiel den Fokus hat, stehen Datei und Fensterklasse im Protokoll.
- **Es muss zu sehen sein.** Bei „Bereich“ zählt der Bildschirm, von dem wirklich aufgenommen wird, unter Linux jeder, auf den der Bereich reicht. Bei „Aktives Fenster“ zählt nur das Fenster, das FFmpeg gerade aufnimmt, und nur mit Fokus: Eine Aufnahme eines Editors gäbe sonst Clips vom Editor, sobald ein Spiel vorn ist.
- **Nichts vom Desktop.** Stücke, die beim letzten Blick mit Vollbild schon fertig waren, zeigen sicher nur das Programm. Eines davon bleibt zusätzlich weg, denn die Umschaltung mit Alt+Tab ist schon vorher zu sehen. Vor dem Wechsel fehlen dadurch ein bis gut zwei Sekunden. Zurück muss das Vollbild 0,3 Sekunden stehen, bis FFmpeg wieder startet, sonst wäre noch die Einblendung über dem Desktop zu sehen. Vor jedem Ende von FFmpeg, das den Puffer behält, sieht der Motor noch einmal nach (`_pruefe_ende`). War er länger als eine Sekunde aufgehalten (`BLICK_HOECHSTENS`), gilt das wie ein Wechsel zum Desktop, denn der kann dazwischen gekommen und wieder verschwunden sein.
- **Neben einer Aufnahme** läuft FFmpeg auf dem Desktop weiter. Zurück im Spiel zählt erst das übernächste Stück nach dem, das FFmpeg nach seiner Laufzeit gerade schreiben müsste. Nach dem neuesten vorhandenen allein ginge es nicht: `gfxcapture` füllt ein stehendes Bild erst mit der nächsten Änderung auf.
- **Kurzes Alt+Tab.** Die sicheren Stücke werden ein `Vorlauf` wie nach einem Neustart von FFmpeg. Er altert nach `_spielzeit`, die während der Ruhe steht. Nach 30 Sekunden (`KURZ_WEG`) verschwindet er.
- **Kosten.** Gemessen wurden unter Linux 0,15 Prozent eines Kerns und unter Wine 0,1 bis 0,45 ms je Blick, das Obere mit 170 Fenstern. Unter X11 liest `Bildschirm.vollbild` nur nach, wenn der Server zu den Fenstern bis hinunter zum Spiel eine Änderung meldet, spätestens nach zwei Sekunden. Nach der Rückkehr lag das erste Bild unter Linux nach 0,6 bis 0,9 Sekunden im Puffer, unter Wine mit `gdigrab` nach 0,8 bis 1 Sekunde.

**Eine Lücke bleibt unter X11.** Die Einblendung von Alt+Tab liegt schon über dem Spiel, während es noch vorn ist. Hat der Encoder keinen Rückstand und erscheint sie, bevor ein eben gedrückter Clip festgehalten ist (0,15 Sekunden, dazu höchstens eine Runde des Motors), sind ihre ersten Bilder am Ende des Clips zu sehen. Dagegen hülfe nur, das neueste Stück wegzulassen, also bis zu einer Sekunde vor dem Tastendruck, oder jeden Clip erst zwei bis drei Sekunden später zu speichern. Der Zufallstest rechnet deshalb immer mit einem Rückstand.

`tests/test_vollbild.py` spielt Wechsel, Tasten, Aufnahmen und Abstürze in zufälliger Folge mit gedachter Uhr durch und sucht in jedem Clip nach dem Desktop. Mehr Läufe: `CLIPSEL_ZUFALL=1000 CLIPSEL_LAEUFE=300`.

### Wenn der Clip-Ordner fehlt oder nicht antwortet

Dann warten Clip und Aufnahme mit ihrer Marke im Pufferordner, der Nutzer erfährt es einmal je Clip, und alle 10 Sekunden folgt ein Versuch, eins nach dem anderen. Ein Neustart ändert daran nichts, der Clip behält Namen und Zeit. Liegen im Puffer ungespeicherte Clips von zusammen 10 GB oder bleiben beim Puffer keine 2 GB frei, lehnt Clipsel weitere mit einem Satz ab, statt ältere zu löschen.

- **Eine Meldung für alle.** Nachgeholtes erscheint still in der Liste. Erst wenn nichts mehr dran ist, kommt ein Satz mit der Anzahl, ohne Clip-Fenster je Clip. In die Zwischenablage kommt davon nichts, dort kann längst etwas anderes liegen.
- **Nie an einem anderen Ort.** `ordner_gesehen` in den Einstellungen merkt sich das Laufwerk des Clip-Ordners: unter Windows die Seriennummer, unter Linux den Einhängepunkt. Fehlt der Ordner oder ist er leer und läge jetzt woanders, legt ihn niemand an, auch kein zweiter Anlauf mitten im Speichern. Unter Linux stört ein Laufwerk nicht, das an dieser Stelle dazukam. Wer den Ordner in den Einstellungen neu wählt, meint ihn so, wie er dann ist. Wechselt er, folgt ihm alles, was noch wartet.
- **Nie doppelt.** Kann ein früherer Versuch schon fertig geworden sein, vergleicht der Motor das Ergebnis Byte für Byte mit gleich großen Clips derselben Zeit im Ordner und behält nur den älteren. Bestand ein Clip aus mehreren Pufferordnern, steht vor dem Löschen auf einem Zettel (`gespeichert-….json`), dass sie zusammen erledigt sind.
- **Noch ein Versuch.** Scheitert das Speichern, obwohl der Ordner da ist, war das Laufwerk vielleicht nur kurz weg. Gelingt der zweite Versuch, kommt der Clip wie jeder andere mit Fenster und Zwischenablage. Erst nach dem zweiten Fehlschlag gibt es eine Meldung.
- **Schweigen.** `speicherplatz.antwortet` fragt das Laufwerk in einem eigenen Thread und wartet nur begrenzt: 5 Sekunden vor dem Speichern und beim Beenden, 2 Sekunden im Hauptthread vor allem, was den Clip-Ordner braucht. Solange die Frage hängt, kommt die nächste Antwort sofort. Beim Beenden muss es außerdem binnen 20 Sekunden eine leere Datei anlegen können, denn manche Platte nennt ihren Platz noch, während jedes Schreiben hängt. Ein hängender Clip bleibt dann für den nächsten Start liegen, und `prozess.verlasse` beendet das Programm auch mit hängenden Threads.

### Wenn der Platz bei den Clips nicht reicht

Vor dem Zusammenfügen vergleicht der Motor die Größe der Stücke mit dem freien Platz im Clip-Ordner. Reicht er nicht oder ist der Datenträger mittendrin voll, bleiben die Stücke mit ihrer Marke liegen, und der Nutzer erfährt einmal, wie viel Platz fehlt, für alles aus einem früheren Lauf zusammen mit einem Hinweis. Alle 10 Sekunden, nach jeder geänderten Einstellung sofort, folgt ein neuer Versuch mit dem Clip-Ordner von jetzt, aber nicht während einer Aufnahme. Der nächste Programmstart versucht es ebenfalls. Unter Windows meldet FFmpeg den vollen Datenträger nicht zuverlässig, deshalb zählt nach einem Fehler auch der freie Platz.

FAT32 nimmt keine Datei über 4 GB. Scheitert eine Aufnahme daran, wartet sie ebenso, und ein eigener Satz rät zu einem Clip-Ordner auf einem anderen Laufwerk. Im selben Ordner versucht es der Motor erst nach einem Neustart wieder, sonst schriebe er alle 10 Sekunden 4 GB umsonst. Linux nennt den Grund (`EFBIG`). Der Treiber von Windows meldet dafür einen vollen Datenträger (`STATUS_DISK_FULL` in `write.c` von fastfat, Windows-driver-samples). Deshalb gilt auch eine Datei als zu groß, die genau an der Grenze abbricht, während noch Platz frei ist (`_stiess_an`). Geprüft ist das nur mit nachgestellten Fehlern, nicht auf einem FAT32-Stick.

### HDR

Als HDR gilt nur, was die Datei selbst als PQ oder HLG kennzeichnet. Beim Umwandeln, Schneiden, für Standbild und Vorschaubild rechnen `zscale` und `tonemap` es nach BT.709 um: 203 nit gelten als Weiß, darüber wird bis 1000 nit gestaucht. Vorher wird ein Bild zur Probe umgerechnet. Fehlt ein Filter oder passt eine Angabe nicht, bleibt es bei der einfachen, blassen Umrechnung. Das Anpassen läuft auf dem Prozessor und macht das Umwandeln deutlich langsamer.

Die Aufnahme eines HDR-Bildschirms bleibt unverändert. `ddagrab` und `gfxcapture` verlangen von Windows 8 Bit BGRA (Vorgabe von `output_fmt`), und `ddagrab` kennzeichnet das Bild als sRGB (`vsrc_ddagrab.c`, FFmpeg 9.0.2). Die Umrechnung macht also Windows. Wie gut sie aussieht, ist auf keinem HDR-Bildschirm geprüft. Mit 10 oder 16 Bit müsste Clipsel jedes Bild selbst anpassen, und die Filter dafür laufen nur auf dem Prozessor. Das geht neben einem Spiel nicht.

### Autostart, Menüeintrag und Terminal unter Linux

`clipping/linuxstart.py` legt `clipsel.desktop` in `$XDG_CONFIG_HOME/autostart` (mit `--leise`) und in `$XDG_DATA_HOME/applications` an, nur beim Umlegen eines Schalters. Beide rufen `/bin/sh start.sh`. Der Stand steht nur in der Datei: `Hidden=true`, dazu beim Autostart `X-GNOME-Autostart-enabled=false` und im Menü `NoDisplay=true`, zählen als aus, ebenso ein `start.sh`, das es nicht mehr gibt. Als eigene erkennt Clipsel nur Dateien mit `X-Clipsel-Start`; andere bleiben unberührt. Mit `CLIPSEL_ORDNER` gibt es beide Schalter nicht.

Wird das Terminal geschlossen, schickt der Kernel SIGHUP an die ganze Prozessgruppe, also auch an FFmpeg. Clipsel sperrt das Signal, bevor GTK seine ersten Threads startet, und holt es in einem eigenen Thread ab. Threads und Kindprozesse erben die Sperre, deshalb läuft FFmpeg weiter, bis der Motor es ordentlich beendet. Meldungen ans verschwundene Terminal gehen nach `/dev/null`. Mit `nohup` gestartet läuft Clipsel weiter.

### Clipsel deinstallieren unter Linux

Den Knopf gibt es nur, wenn das laufende Programm in `/usr/share/clipsel` liegt. `clipping/deinstallieren.py` startet nach der Rückfrage `pkexec apt-get … remove clipsel`. Das Passwort fragt das System, Clipsel sieht es nie. `--no-purge` und `--no-auto-remove` gelten auch gegen eine andere Vorgabe in `apt.conf`: Ohne sie nähme apt dort alles mit, was es gerade für überflüssig hält.

- **Erst das Paket, dann der Rest.** Gelöscht wird erst, wenn die Programmdateien wirklich weg sind. Bis dahin läuft alles weiter, auch der Puffer, und nach einem Abbruch ist nichts anders. Danach endet Clipsel wie immer: Eine laufende Aufnahme wird gespeichert, dann erst räumt `_raeume_auf`.
- **Was danach noch gebraucht wird, ist geladen.** Alle Module lädt schon der Start (`test_deinstallieren.Geladen`), die Seite steht, und FFmpeg, Python und GTK sind eigene Pakete.
- **Nur Eigenes.** Im Puffer gehen die Ordner des Motors, bei Vorschaubildern und kleinen Fassungen nur Namen, wie Clipsel sie vergibt, bei den Webdaten die Ordner von WebKit. Verweise, andere Laufwerke, der Clip-Ordner und alles, was wie ein Clip heißt, bleiben, auch mitten darin. Zuvor schließt Clipsel die Seite, sonst legt WebKit seinen Ordner gleich wieder an.
- **Ungespeichertes bleibt.** Clips und Aufnahmen, die noch eine Marke haben, bleiben im Puffer, und ein wieder installiertes Clipsel speichert sie. Die Rückfrage nennt sie; ging erst das letzte Speichern schief, sagt es ein Fenster am Schluss.
- **Beim Testen nie echt.** Die Tests ersetzen `BEFEHL` durch eine Attrappe, und eine Wache im Testprozess lässt keinen Befehl durch, der etwas entfernen könnte.

### Clipsel deinstallieren unter Windows

Den Knopf gibt es nur, wenn das laufende Programm die installierte Fassung ist: `InstallLocation` unter `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Clipsel` nennt seinen eigenen Ordner, und `Deinstallieren.exe` liegt darin. In der ZIP-Fassung, im Quelltext und mit `CLIPSEL_ORDNER` fehlt er, sonst träfe er ein anderes Clipsel.

- **Clipsel löscht selbst nichts.** Nach der Rückfrage startet `clipping/windows/deinstallieren.py` nur `Deinstallieren.exe`. Das fragt noch einmal, bittet dann das laufende Clipsel, sich zu beenden, und wartet dabei auf eine offene Aufnahme (`beendeClipsel` in `tools/clipsel.nsi`). Bis dahin läuft alles weiter. Ein Abbruch dort ist von außen nicht zu erkennen, deshalb ist der Knopf gleich nach dem Start wieder da.
- **Was bleibt.** Clips, Einstellungen, Sterne und alles in `%LOCALAPPDATA%\clipsel`, also auch Ungespeichertes. Einen Haken zum Löschen der Einstellungen gibt es hier nicht. Ändert sich das in `clipsel.nsi`, muss auch der Text der Rückfrage anders werden.
- **Beim Testen nie echt.** `tests/test_windows_deinstallieren.py` startet nur eine Attrappe im Testordner. Eine Wache im Testprozess lässt weder ein anderes Deinstallationsprogramm noch ein Schreiben bei den installierten Programmen in der Registrierung durch.

### Nach Updates suchen unter Windows

Die Anfrage geht über WinHTTP (`clipping/windows/netz.py`), nicht über Pythons `ssl`. Das brächte gut 7 MB mit OpenSSL ins Paket, und jede Lücke darin verlangte eine neue Fassung von Clipsel. Mit WinHTTP kommen Verschlüsselung (TLS 1.2 oder 1.3), Zertifikate und Proxy von Windows und werden mit ihm aktualisiert. Die Zusagen sind dieselben wie unter Linux:

- Mitgeschickt werden nur die Zeilen aus `KOPF`, dazu `Host` und `Connection`. Cookies und jede Anmeldung, auch die am Proxy, sind abgeschaltet.
- Weiterleitungen folgt `hole` selbst und nur auf https, höchstens fünfmal.
- `WinHttpReadData` wartet, bis der ganze Puffer voll ist. Deshalb fragt `hole` vorher, wie viel da ist, sonst käme es bei einem tröpfelnden Server nie zur Prüfung der Frist.

Eine Version zählt unter Windows nur als Update, wenn sie `Clipsel-Setup.exe` oder `Clipsel-Windows.zip` mitbringt (`FUER_WINDOWS`). Sonst steht dort „Version X gibt es noch nicht für Windows.“, ohne Knopf zur Download-Seite. Gefragt wird nur nach der neuesten Veröffentlichung: Eine ältere mit Windows-Datei, die noch neuer ist als die eigene, erwähnt Clipsel nicht.

Die Download-Seite öffnet `os.startfile` mit einem Arbeitsordner außerhalb von Clipsel, ebenso `dialoge.oeffne_ordner` den Clip-Ordner. Ein Browser oder Dateimanager, der damit erst startet, hielte sonst den Programmordner fest, und der ließe sich nicht entfernen.

### Symbol und Autostart unter Windows

`clipping/windows/leiste.py` zeigt das Symbol neben der Uhr. Sein Menü schickt dieselben Nachrichten wie die Knöpfe der Seite. Fehlt die Leiste noch oder startet der Explorer neu, legt Clipsel das Symbol später wieder an.

Beim Abmelden und Herunterfahren speichert `Programm._abmelden` zuerst die Aufnahme und beendet dann das Programm. Dieselbe Nachricht (`WM_ENDSESSION`) schickt der Restart Manager von Windows, wenn ein Installationsprogramm Dateien ersetzen will, und der beendet den Prozess nicht selbst. Danach startet er Clipsel leise wieder, weil es sich dafür anmeldet (`autostart.melde_neustart_an`, `RegisterApplicationRestart`). Das gilt nur für diesen Fall, nicht nach Absturz, Hänger oder einem Neustart durch ein Update, und nur, wenn Clipsel schon eine Minute lief. Wer es beendet, meldet es damit ab, auch das eigene Installationsprogramm, das Clipsel selbst wieder startet.

Die Taskleiste erkennt Clipsel an der Kennung `Clipsel.Programm`. Sie steht am Prozess, am Fenster (`clipping/windows/taskleiste.py`) und an den Verknüpfungen des Installationsprogramms. Unterscheiden sie sich, erscheint ein angeheftetes Clipsel doppelt oder als „Python“. Wine nimmt die Kennung an, speichert sie aber nicht: Ob sie in der Verknüpfung steht, zeigt nur ein echtes Windows.

Ob Clipsel mit Windows startet, steht nur in der Registrierung: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, Name `Clipsel`. Diesen Wert setzen der Schalter in den Einstellungen und das Installationsprogramm. Der Task-Manager merkt sich ein Abschalten unter `…\Explorer\StartupApproved\Run`, auch das beachtet `clipping/windows/autostart.py`. Im Quelltext und mit `CLIPSEL_ORDNER` gibt es den Schalter nicht, damit eine Probe den echten Eintrag nie ändert. Ein Eintrag, dessen Programm es nicht mehr gibt, zählt als aus.

Das Installationsprogramm ersetzt die Fassung dort, wo sie liegt (`InstallLocation` in der Registrierung), auch in einem mit `/D` gewählten Ordner. Einen vorhandenen Autostart stellt es auf die neue Fassung um, auch wenn er bisher zu einer ZIP-Fassung gehörte. Beim Entfernen bleibt er nur stehen, wenn sein Programm noch da ist. Ein gelöschtes Symbol auf dem Desktop kommt beim Aktualisieren nicht wieder. Clipsel endet vorher von selbst und speichert dabei eine offene Aufnahme; dauert das länger als 15 Sekunden, fragt das Installationsprogramm nach (mit `/S` endet es mit Code 2) und hat bis dahin nichts verändert.

Dasselbe gilt, wenn jemand eine Datei der alten Fassung offen hat oder ein Programm daraus läuft, etwa der Selbsttest: `warteAufDateien` sieht nach, bevor etwas gelöscht wird, und wartet bis zu fünf Sekunden. Gefragt wird nach jeder Datei einzeln und nicht durch probeweises Umbenennen der Ordner, denn das scheitert schon an einem Explorer, der dort nur zusieht. Kommt jemand danach noch dazwischen, ist die Fassung halb ersetzt, aber wegen `AllowSkipFiles off` endet das Setup auch dann mit Code 2. Ab Werk übergeht NSIS die Datei mit `/S` und meldet Erfolg. Ein zweiter Lauf bringt alles in Ordnung.

Belegt ein anderes Programm eine Taste, versucht es Clipsel wieder, sobald sein Fenster nach vorn kommt (Windows) oder die „Einstellungen“ aufgehen (`Ablauf.versuche_tasten`).

### Bild und Ton

| | Linux | Windows |
|---|---|---|
| Bild | `x11grab` | `ddagrab` für Bildschirme, `gfxcapture` für Fenster und als zweiter Weg, `gdigrab` als langsamer Ersatz |
| Encoder der Aufnahme | NVENC, sonst `libx264` | NVENC, dann AMF (AMD), dann Quick Sync (Intel), sonst `libx264` |
| Ton | PulseAudio-Schnittstelle | WASAPI über eine Named Pipe an FFmpeg |

Wechselt unter Windows das Tongerät oder wird es abgezogen, sucht `clipping/windows/ton.py` von selbst das nächste und füllt die Zeit dazwischen mit Stille. Das Gerät hat dafür einen eigenen Thread: Liegt der Ton in der Pipe mehr als etwa 0,25 Sekunden zurück, hält FFmpeg auch das Bild an. Stockt das Gerät kürzer als 0,3 Sekunden, wartet der Schreiber, statt schon Stille zu schreiben: Sonst ginge unter Last echter Ton verloren. Das kostet je Stocken höchstens ein paar wiederholte Bilder.

Fehlt das eingeschaltete Mikrofon fünf Sekunden lang (`AUSFALL_NACH`), sagt es derselbe Hinweis wie unter Linux, je Ausfall einmal. FFmpeg läuft dabei weiter, die Spur ist so lange still. Für den Computerton gibt es unter Windows keinen Hinweis, es steht nur im Protokoll.

Ist ein Bildschirm unter Windows gedreht, fällt `ddagrab` weg: Die Desktop Duplication API liefert das Bild ungedreht, und FFmpeg 9.0.2 dreht nur den Mauszeiger mit (`vsrc_ddagrab.c`). Der Clip läge auf der Seite, und ein Bereich zeigte die falsche Stelle. `lies_dxgi` nennt dafür keinen Ausgang, dann ist `gfxcapture` der erste Weg.

Unter Windows probiert `clipping/windows/strom.py` die Wege kurz aus und nimmt den ersten, der funktioniert. Beim Umwandeln gilt für MP4, MKV und MOV unter Windows dieselbe Reihenfolge der Encoder, unter Linux nur NVENC. AMF und Quick Sync müssen vorher eine Probe bestehen, die Clipsel sich merkt. Scheitern sie später doch oder kommen sie 60 Sekunden nicht voran, übernimmt still der Prozessor, und vor dem nächsten Auftrag gibt es eine neue Probe. Bei der Aufnahme folgen hinter ihren Bildwegen dieselben mit `libx264`.

Solange die Grafikkarte kodiert, soll das Bild nicht vorher auf dem Prozessor umgerechnet werden. In einer Messung unter Linux (2560 × 1440, 60 Bilder pro Sekunde, NVENC, normaler Desktop ohne Spiel) brauchte FFmpeg mit dieser Umrechnung einen ganzen Prozessorkern, ohne sie etwa 13 Prozent eines Kerns. Das war je ein einzelner Lauf auf einem Rechner und lässt sich nicht verallgemeinern.

Bei 1080p und 720p verkleinert unter Windows möglichst die Grafikkarte. `ddagrab` braucht dafür `scale_d3d11`, und das gibt nur NV12 oder P010 aus (`scale_d3d11_configure_processor` in `vf_scale_d3d11.c`, FFmpeg 9.0.2). Auf einer RTX 4060 ließ sich die NV12-Textur nicht anlegen (Fehler 80070057, Ursache nicht geklärt). `gfxcapture` kommt ohne diesen Filter aus: Es zeichnet das Bild mit `resize_mode` selbst in der gewünschten Größe (`render_capture_to_frame` in `vsrc_gfxcapture_winrt.cpp`), in derselben Art von Textur wie ohne Verkleinern. `width` und `height` müssen dann feste Zahlen sein. Bei einem Fenster kommen sie vom Maß ohne Rahmen, und `scale_aspect` hält das Seitenverhältnis, auch wenn sich das Fenster gerade ändert; dabei kann rechts oder unten eine schwarze Linie bleiben. Ein Bereich braucht zusätzlich die Ränder rechts und unten. Der Weg über den Arbeitsspeicher verkleinert weiter mit `scale` und bleibt als unabhängiger Ersatz.

**Farbangaben.** NVENC und `scale` (vor `libx264`) rechnen das RGB des Bildschirms nach BT.601 um. Das muss vollständig im Strom stehen (`aufnahme.FARBANGABEN`): Fehlen Matrix oder Primärfarben, raten WebView2 und Browser nach der Größe des Bilds, und Orange (255, 90, 77) erschien als (255, 105, 74). `ddagrab` und `gfxcapture` kennzeichnen ihre Bilder selbst, mit NVENC reicht das. `tests/test_aufnahme.py` vergleicht Angaben und Rechnung. Für AMF und Quick Sync ist beides nicht gemessen, dort schreibt Clipsel nichts vor.

### Ton darf das Bild nicht anhalten

FFmpeg hält das Bild an, sobald eine Tonspur zurückliegt. `aufnahme.tonteil` baut den Ton deshalb für beide Systeme gleich:

- **Vorsprung.** Die Zeiten des Tons liegen im Ablaufplan 0,3 Sekunden voraus (`TONVORSPRUNG`), `stueckausgabe` nimmt das vor dem Schreiben zurück. Das geschieht im Filter. „-itsoffset“ taugt dafür nicht: Seit FFmpeg 8.1 wirkt es bei rohem Ton aus einer Pipe nicht mehr (`AVFMT_NOTIMESTAMPS` in `pcmdec.c`).
- **Eigener Graph.** Bild und Ton haben je ein „-filter_complex“. Ein Graph mit `ddagrab` darin holt kein neues Bild, während er auf einen seiner Toneingänge wartet (`read_frames` und `choose_input` in `ffmpeg_filter.c`). Zwei Eingänge fragt er nacheinander ab, dann stockt das Bild schon, wenn einer 0,2 Sekunden zurückliegt. Getrennt sind es mit einem wie mit zwei Eingängen 0,25 Sekunden.

Ein größerer Vorsprung verträgt noch mehr, aber mit FFmpeg 6.1 liegt der Ton in den Stücken dann um genauso viel weiter zurück und fehlt am Ende einer Aufnahme. `tests/test_tonvorsprung.py` misst das Stocken und den Gleichlauf, `test_bild_und_ton_gleichauf` in `tests/test_windows_strom.py` dasselbe mit den echten Pipes und dem FFmpeg für Windows.

### Fehlender Ton unter Linux

Ohne erreichbaren Tonserver startet FFmpeg gar nicht. `Strom.gescheitert` erkennt das an der Meldung, lässt die fehlenden Quellen weg und gibt den Satz für den Nutzer zurück. Bricht der Ton im Betrieb ab, stockt FFmpeg zehn Sekunden und macht dann für immer ohne ihn weiter. `Strom.ton_weg` liest das aus `ffmpeg.log`, und der Motor startet nach einer Sekunde neu. Fehlt er weiter, sieht ein eigener Thread nach 5 Sekunden nach, danach in doppelt so langen Abständen bis zu 5 Minuten. Zurück kommt der Ton nie während einer Aufnahme.

Ist das letzte Mikrofon abgezogen, endet in PipeWire nichts: Standardgerät wird der Mitschnitt der Ausgabe, und der laufende Strom hängt ab da an ihm. Der Computerton läge doppelt im Clip. `ton.mikrofonquelle` prüft deshalb vor jedem Start, ob das Standardgerät ein Mitschnitt ist, und `ton.Mikrofonwache` hört während der Aufnahme mit `pactl subscribe` auf An- und Abstecken. Der Prozess schläft, bis der Tonserver etwas meldet, und fragt nur bei Geräten nach. Ohne Mikrofon beginnt FFmpeg neu und lässt es weg; bis dahin liegt noch etwa eine Sekunde Computerton in der Mikrofonspur. Nach dem Anstecken sieht der Motor gleich nach statt erst nach dem nächsten Abstand. Virtuelle Quellen (Rauschfilter) sind für PulseAudio keine Mitschnitte und zählen als Mikrofon.

`x11grab` und `pulse` stempeln mit derselben Uhr, aber FFmpeg zieht von jedem Eingang dessen eigenen Beginn ab. Der Ton käme dadurch um seine Anlaufzeit zu früh, meist knapp 0,1 Sekunden, bei stummem Tonserver über eine. `-isync 0` rechnet ihn auf den Beginn des Bildes um; kennt FFmpeg das nicht, bleibt der Versatz (`aufnahme.isync_da`).

Computerton und Mikrofon haben meist je eine eigene Uhr, und `amix` zählt nur Abtastwerte. Damit das Mikrofon nicht jede Stunde ein paar Zehntelsekunden wegläuft, folgt jeder der beiden Eingänge vorher seinen Zeitstempeln (`GLEICHLAUF`). Unter Windows macht das schon `Zeitachse`.

`amix` sieht auch nicht auf die Anfänge: Er legt die ersten Abtastwerte beider Eingänge aufeinander. FFmpeg öffnet das Mikrofon nach dem Computerton, gemessen fängt es rund 30 ms später an und lag um so viel zu früh im Clip. Deshalb beginnt jeder Eingang vor dem Mischen beim ersten Bild (`first_pts` in `GLEICHLAUF`): Was fehlt, ist Stille, was davor liegt, fällt weg. Das betrifft nur den Start von FFmpeg, nicht die Clips aus der Mitte des Puffers. `tests/test_tonspuren.py` prüft es.

### Störgeräusche unterdrücken

Der Schalter `rauschfilter` (ab Werk aus) setzt FFmpegs Filter `arnndn` in den Weg des Mikrofons (`aufnahme.rauschfilter`): hinter `GLEICHLAUF`, vor der Lautstärke und vor dem Aufteilen. Unter Windows steckt die Lautstärke schon in der Pipe, das Modell sieht dort also den eingestellten Pegel; von 10 bis 200 Prozent nimmt es das Rauschen um mindestens 10 dB zurück (`test_rauschen_geht_stimme_bleibt`). So rechnet er nur einmal, und Mischung und einzelne Spur bekommen dasselbe.

- **Verzögerung.** Der Filter gibt alles 480 Abtastwerte (10 ms) später aus, ohne die Zeiten zu ändern (gemessen mit FFmpeg 7.1.6). Deshalb fällt sein erstes Häppchen weg, und die Zeiten gehen um so viel zurück. Danach lag die Stimme mit und ohne Filter höchstens 0,2 ms auseinander: mit dem echten Befehl an einem eigenen PipeWire, mit und ohne Computerton, auch wenn zuerst alles still war; mit 44,1 kHz nur an künstlichen Eingängen. Den Abstand zum Computerton prüft man an derselben Aufnahme: Zwischen zwei Läufen schwankt er auch ohne Filter um mehr als 10 ms.
- **Volle Häppchen.** `arnndn` liest immer 480 Abtastwerte, auch wenn am Ende des Tons weniger übrig sind (`frame_analysis` und `activate` in `af_arnndn.c`, FFmpeg 8.0 wie der heutige Stand). Dahinter liegt fremder Speicher. Unter Windows mit FFmpeg 9.0.2 waren dann in fast jedem Lauf die letzten 10 ms unbrauchbar (NaN oder riesige Werte, und über `amix` auch im Computerton), und in 2 bis 30 Prozent stürzte FFmpeg ab (0xC0000005). Mit dem echten Befehl endete FFmpeg bei 2 von 60 normalen Enden mit einem Fehler, und bei 28 von 30, wenn das Mikrofon als einziger Ton mitten im Lauf abbrach: Der AAC-Encoder lehnt NaN ab, der Puffer stand. An Threads liegt es nicht. Deshalb füllt `asetnsamples` das letzte Häppchen mit Stille auf. `aformat` muss davor stehen: Sonst fügt FFmpeg das Umrechnen auf 48 kHz zwischen beiden ein, und die Häppchen passen wieder nicht. So liefen 3000 künstliche Befehle und 520 echte mit künstlichem Bild und Ton ohne einen Fehler.
- **Nutzen.** Künstliche Sprache (`flite`), Abstand zwischen Sprache und Pausen: bei Lüfter und Rauschen 12 bis 29 dB mehr, bei Tastaturklicken 8 bis 11 dB. Die Stimme wurde höchstens 0,6 dB leiser, auch wenn sie 20 dB leiser sprach. Sehr leises Rauschen (gemessen bei −68 dB) lässt es stehen. Jeder Kanal eines Stereo-Mikrofons rechnet für sich und behält seine Lautstärke. Mit echten Stimmen und Mikrofonen ist nichts gemessen.
- **Kosten.** 1,5 Prozent eines Kerns bei Stereo (unter Windows grob gemessen 2 bis 3), keine zusätzlich fehlenden Bilder. Hinkt ein Mikrofon 0,24 Sekunden hinterher, stockt das Bild mit Filter, ohne noch nicht; bei 0,2 Sekunden stockt es auch mit Filter nicht.
- **Fehlt er.** `rauschfilter_da` probiert ihn vor jedem Start mit dem echten Modell (0,1 Sekunden), unter Windows bevor die gemeinsame Uhr von Bild und Ton beginnt. Geht er nicht, läuft die Aufnahme ohne ihn. Die Seite fragt dasselbe, wenn die „Einstellungen“ aufgehen, und sagt es unter dem Schalter.
- **Modell.** `clipping/rauschfilter.rnnn` (SHA-256 `a9e43f6e59b83e55e92393d19153651b42060fb43f4e90a241b47a6da2f929c9`) ist das ursprüngliche Modell von RNNoise. `tools/rauschmodell.py` schreibt es aus `src/rnn_data.c` um: [xiph/rnnoise](https://gitlab.xiph.org/xiph/rnnoise), Fassung v0.1.1, Commit `6cbfd53eb348a8d394e0757b4025c6ded34eb2b6`, SHA-256 `7b90ed18f065a34597d80b4c00e140a7c5eb6380ef8c9c6bf265384c944ae708`. Die Lizenz (BSD-3-Clause, die Datei `COPYING` derselben Fassung) liegt in `tools/lizenzen/RNNoise.txt`, steht in `copyright` im .deb und hinter den Zahlen im Modell selbst.

### Startzeit und Grundlast

Clipsel läuft den ganzen Tag neben Spielen. Die Zahlen für Windows stammen aus Wine ohne Grafikkarte, Tongerät und WebView2, taugen also nur für den Vergleich.

- **Start.** Bis Symbol und Tasten bereit sind, vergeht fast die ganze Zeit mit dem Laden der Module, danach folgen gut 0,1 Sekunden für Fenster, Symbol und Tasten. `windows/` lädt deshalb kein `urllib.request` (gut 20 Module mehr, darunter HTTP, E-Mail und TLS) und fragt nicht `platform.version`: Im Paket fehlt `_wmi`, deshalb startet das eigens `cmd /c ver`. Encoder und Bildwege prüft der Motor in seinem Thread, den Clip-Ordner liest der Thread `bibliothek`: Auf beide wartet niemand.
- **Leerlauf.** Der Motor wacht fünfmal je Sekunde auf. Unter Linux kostet das mit laufendem Puffer 0,3 Prozent eines Kerns, die übrigen Threads schlafen. An die Seite geht nur, was sich geändert hat.
- **Ton unter Windows.** Das ist der größte Posten: Je Tonquelle laufen zwei Threads mit `TAKT` = 10 ms. Mit 20 ms halbierte sich ihr Anteil etwa, dafür käme der Ton bis zu 20 ms später bei FFmpeg an. Vorher müsste ein echtes Windows zeigen, dass das Bild dabei nicht stockt.

### Viele Clips in der Übersicht

Bis 200 Clips (`ALLE` in `clipping/ui/clips.js`) stehen alle Karten in der Seite. Darüber sind es nur die um den sichtbaren Ausschnitt, zwei leere Blöcke halten den Platz der übrigen. Sonst blockierten 10 000 Clips die Seite bei jedem Suchen oder Sortieren ein bis zwei Sekunden. Wer alle Clips meint, nimmt deshalb die Liste im Stand und sucht nie nach Karten. Der Platz wird aus der gemessenen Höhe einer Karte berechnet. Deshalb sind alle Karten gleich hoch: Unter dem Bild stehen zwei feste Zeilen, der Name und darunter Zeitpunkt, Größe und Knöpfe.

### Was in den Einstellungen unter „Mehr“ steht

Oben steht, was die meisten einmal einstellen: Länge, Bildschirm, Tasten, Ton, Ordner. Was ab Werk passt oder nicht belegt ist, steht zugeklappt unter „Mehr“, und der Satz daneben nennt alles darin. Kommt dort etwas dazu, gehört es auch in diesen Satz. Ist eine der Tasten darunter belegt, klappt „Mehr“ von selbst auf (`zeigeKonflikt`).

### Hängende Seite unter Linux

Antwortet der Webprozess drei Sekunden nach einem Klick oder Tastendruck nicht, meldet WebKitGTK das (`is-web-process-responsive`). Bleibt es 10 Sekunden dabei (`HAENGT` in `hauptfenster.py`), beendet Clipsel ihn und lädt die Seite neu wie nach einem Absturz. Verloren geht, was im offenen Schnitt in der letzten Sekunde geändert wurde. Anlass war ein Hänger in `test_seite` auf GitHub beim Öffnen und Verlassen von Clips; die Ursache in WebKitGTK ist offen.

### Mikrofon als eigene Tonspur

Sind Computerton und Mikrofon an, liegen beide immer zusätzlich einzeln in der Datei. Die Mischung steht vorn, weil Browser, Discord und die meisten Abspieler nur die erste Spur nehmen.

Die Vorschau beim Bearbeiten spielt nur die Mischung, denn ein Video-Element hat in WebView2 nur eine Tonspur. Stehen beide Regler gleich, stimmt sie trotzdem, sonst sagt ein Satz, dass die Änderung erst im fertigen Clip zu hören ist.

### Bildstreifen beim Bearbeiten

Die kleinen Bilder in der Spur zeichnet die Seite selbst: Ein zweites, unsichtbares Video in der Spur (WebKitGTK zeichnet es nur ab, wenn es im Dokument hängt) springt nach dem ersten großen Bild von Stelle zu Stelle, `drawImage` malt es in kleine `canvas`. Das geht auch bei `file://`; nur zurücklesen darf die Seite die Bilder nicht. Während des Abspielens ruht es. Nach dem letzten Bild und beim Wechsel des Clips oder Bereichs gibt es die Datei frei, weil Windows offene Dateien sperrt. Nach dem Zoomen oder Rollen öffnet es sie nach 250 ms Ruhe noch einmal und holt nur die Bilder des sichtbaren Teils; bis dahin stehen dort die nächstliegenden, die es schon gibt. Braucht ein Bild länger als fünf Sekunden oder geht etwas schief, bleibt die Spur einfarbig.

### Zoom und Tonwelle beim Bearbeiten

Zum Zoomen wird nur `.blatt` breiter, alles darin rechnet in Prozent und merkt davon nichts. Höchstens 64-fach, oder bis ein Bild gut 10 px breit ist; ein sehr kurzer Clip zoomt deshalb gar nicht. Ohne Zoom rundet das Ziehen auf so glatte Zeiten, wie die Maus ohnehin nur treffen kann (`runde`), mit Zoom auf die Millisekunde. Griffe rasten an der Abspielposition und an Teilungen ein, mit Umschalt nicht. Ab 8-fach, bei kurzen Clips ab dem stärksten Zoom, gehen die Pfeiltasten am Griff Bild für Bild: am Anfang auf die Millisekunde aufgerundet, am Ende ab, damit kein Rest eines Nachbarbilds bleibt.

Die Tonwelle rechnet Python (`welle.py`), denn die Seite darf Dateien nicht selbst lesen. Jede Spitze kommt mit ihrer Zeit von FFmpeg, deshalb liegt die Welle auch dann unter dem Bild, wenn der Ton später beginnt oder aussetzt. Mit Stille gefüllt (`aresample=async`) brauchte eine Stunde Lücke 1,6 GB Arbeitsspeicher. Nach zwei Minuten gibt es auf, dann bleibt die Zeile leer.

Gelb heißt Anfang und Ende, Weiß heißt Abspielposition. Das angewählte Stück ist deshalb grau umrandet.

### Griffe und Speichern beim Bearbeiten

Anfang und Ende sind eigene Regler (`.griff`) in `.bahn` neben der Zeitleiste, nicht in ihr: `.spur` schneidet mit `overflow` ab, was über sie hinausragt, und ein `role="slider"` hat für Vorleseprogramme keine Unterelemente. Zum Fassen sind sie 16 px breit, davon 12 px nach außen, deshalb verdecken sich die beiden nie ganz; der gelbe Balken endet genau an der Grenze. Maus und Tasten laufen durch `schiebe`, also durch `grenze` und `aendere`.

Nach dem Ziehen eines Griffs springt das Video dorthin zurück, wo es vorher stand, wenn es die Stelle noch gibt. Esc bricht jedes Ziehen ab, auch das eines Reglers: Beim Drücken der Maustaste merkt sich die Seite den Stand (`vorDemZug`), und bis zum Loslassen ändert `aendere` danach nichts mehr. Neue Dinge zum Ziehen brauchen dafür nur `setPointerCapture` und `aendere`.

### Aufbau der Seite beim Bearbeiten

Ab 840 px Breite passt alles ohne Rollen ins Fenster: links die Bühne, rechts die Wahlen in Reitern, darunter über die ganze Breite die Werkzeuge und die Zeitleiste (`--bahn`, 120 px). Die Bühne bekommt die Höhe, die der Rest übrig lässt (`--rest`), höchstens 16:9. Die rechte Spalte ist genauso hoch (`contain: size`), deshalb rollt ein langer Reiter innen, und Speichern steht darunter fest. Knöpfe werden gesperrt statt versteckt, der Grund steht im `title`.

Darunter steht alles untereinander, und „Speichern“ klebt mit `position: sticky` unten im Fenster. `.wahlen` bekommt dafür `display: contents`, sonst klebte es erst, wenn man dort angekommen ist. Die gemessene Höhe steht in `--speichern`, damit beim Tabben nichts darunter verschwindet.

Die Tasten T, Entf, I, O, Komma, Punkt, Leertaste und Strg+Z/Y gelten auf der ganzen Seite, nur nicht in Textfeldern. Die Leertaste drückt einen Knopf nur, wenn man mit Tab zu ihm kam; nach einem Mausklick spielt sie ab. `zeitleiste.js`, `stueck.js` und `ebenen.js` hängen sich über `window.Editor` ein (`haken`, `orte`, `werkzeug` für weitere Knöpfe in der Werkzeugzeile, `zeigeReiter`).

### Mehrere Stücke beim Bearbeiten

Die Seite führt den ganzen Clip als lückenlose Folge von Stücken, jedes mit dem Merkmal „entfernt“. Anfang und Ende begrenzen diese Folge nur, deshalb ändert ein Griff nie etwas an den Stücken. Angewählt ist immer das Stück unter dem Zeiger. Teilen, „Anfang hier“ und „Ende hier“ gelten auf die Millisekunde genau, ebenso die Griffe, wenn die Zeitleiste gezoomt ist. Gespeichert wird höchstens in 20 Stücken, damit der Befehl für FFmpeg unter Windows nicht zu lang wird.

### Tempo, Lautstärke und Zoom je Stück

`stueck.js` schreibt `tempo`, `laut` und `zoom` in den Eintrag in `wahl.teile`, aber nur, was vom Üblichen abweicht. So zählt ein zurückgestellter Regler nicht als Änderung, und gleiche Nachbarn werden in `behalten` wieder eins. Gemeint ist immer das Stück unter dem Zeiger, während eines Zugs das, bei dem er begann. Die Länge des neuen Clips nennt nur `Editor.dauerNeu()`. Die Vorschau stellt Tempo und Lautstärke in `spieleWieDort` bei jedem Bild, also bis zu ein Bild nach der Naht; genau ist erst der fertige Clip.

Der Zoom vergrößert das Video per `transform` in `.bildrahmen`, das Wasserzeichen liegt daneben und bleibt. Beim Ziehen im Bild hört `stueck.js` vor `bearbeiten.js` zu (`capture` an der Bühne) und behält den Zug für sich, solange sein Bereich zu sehen ist und dort gezoomt wird. Ohne Maus gibt es zwei Regler.

### Rückgängig und gemerkter Schnitt beim Bearbeiten

Alles, was man an einem Clip ändern kann, steht in `frisch` in `bearbeiten.js`, und jede Änderung läuft durch `aendere`. Rückgängig, Wiederholen, „Alles zurücksetzen“ und das Merken je Clip arbeiten mit diesem einen Stand. Ein neues Feld gehört deshalb nur dorthin. Gemerkt wird nur in der Seite, im `sessionStorage`, also bis das Programm endet: beim Schließen des Clips und eine Sekunde nach jeder Änderung, falls der Webprozess abstürzt. Ein umbenannter Clip behält seinen Schnitt. Ein gelöschter verliert ihn, ebenso einer mit anderer Länge.

### Ausschnitt verschieben und Blende beim Bearbeiten

Bei Quadrat, Hochkant und Klassisch füllt das Video den Rahmen (`object-fit: cover`), und `object-position` zeigt in Prozent dieselbe Stelle, die FFmpeg später ausschneidet. Ein Zug beginnt erst nach vier Bildpunkten, bis dahin bleibt es ein Klick zum Abspielen. Die Blende zeigt die Vorschau nicht, sie ist erst im fertigen Clip zu sehen.

### Text im Bild beim Bearbeiten

- **Ein Canvas für beides.** `male` in `ui/ebenen.js` setzt jeden Text in der Größe des fertigen Bildes auf ein Canvas. Dasselbe liegt verkleinert über dem Video und geht beim Speichern als PNG an Python. So gleicht die Vorschau dem Clip auch bei Umbruch, Schrift und Emoji, und FFmpeg braucht weder `drawtext` noch Schriftdateien. Ein Test vergleicht beide Bilder.
- **Nie das Video auf dem Canvas.** Bei `file://` wäre es danach gesperrt und ließe sich nicht auslesen.
- **Getippt wird im Bild.** Über dem Canvas liegt ein Textfeld mit durchsichtiger Schrift, gleich gesetzt und mit `transform` verkleinert. Zu sehen sind davon nur Strich und Markierung. Seine Tasten hält es mit `stopPropagation` bei sich.
- **Gemerkt werden nur die Angaben** (`wahl.texte`: Worte, Größe in Prozent der kürzeren Bildseite, Farbe, Hintergrund, Mitte als Anteil am Bild, Zeiten in Zehntelsekunden), nie ein PNG. Nach einem anderen Ausschnitt wird neu umgebrochen, und was nicht ins Bild passt, kleiner geschrieben.
- **Farben.** Bis FFmpeg 7 rechnet `scale` ein PNG immer nach BT.601 um. `filter_dazu` nennt deshalb die Matrix der Quelle.
- **Passt ein PNG nicht in 1 MB**, malt die Seite es halb so groß, und FFmpeg vergrößert es wieder.

### Lange und große Dateien umwandeln

- **Der Balken** meldet sich mit 0, sobald ein Auftrag dran ist. Durchgänge, die erst am Schluss etwas ausgeben (die Farben eines GIF, der erste bei VP9), bekommen eine zweite Ausgabe ins Leere (`_ZAEHLT`), denn nur daraus liest FFmpeg seinen Fortschritt. Es meldet ihn erst, wenn jede Ausgabe begonnen hat, deshalb kommt vor die Farben ein leeres Bild.
- **Kopien ab 1 GB** (`FASTSTART_BIS`) haben das Verzeichnis am Ende der Datei wie lange Aufnahmen auch. Sonst schriebe FFmpeg sie ein zweites Mal, während der Balken bei 100 Prozent steht.
- **WAV über 4 GB** wird RF64. Kleinere bleiben gewöhnliches WAV, denn RF64 kennt nicht jedes Programm.
- **AVI** hat eine feste Bildrate. Bei wechselnder zählt der kürzeste Abstand zweier Bilder (`_bildrate`), nicht der Mittelwert.

### Clips zusammenfügen

Jeder Clip kommt für sich dran, und der Leser `concat` von FFmpeg hängt das Ergebnis aneinander. So bleiben Arbeitsspeicher und Befehl gleich groß, egal wie viele Clips es sind. Gleiche Clips aus der Aufnahme behalten ihre Bilder unverändert, nur der Ton wird neu kodiert: Jeder AAC-Strom beginnt mit einem Vorlauf, und einfach aneinandergehängt gäbe es an jeder Naht eine Lücke. Bild ohne Ton oder Ton ohne Bild von weniger als 0,05 Sekunden am Rand eines Clips fällt an der Naht weg, sonst stünde dort kurz das Bild.

Während der Arbeit braucht das Zusammenfügen im Clip-Ordner bis zum Doppelten des Ergebnisses an Platz, dazu 11,5 MB je Minute für den Ton.

Beim Kopieren steckt die meiste Zeit im letzten Schritt, der alles schreibt und den Ton kodiert. Danach richtet sich der Balken: 10 Prozent für das Lesen, bis 33 Prozent für den Ton, der Rest für das Aneinanderhängen.

### Klein kopieren

Ein Clip unter der eingestellten Größe (`klein_groesse`) kommt selbst in die Zwischenablage. Sonst macht der Umwandler eine kleinere Fassung, vor allem, was noch wartet, und nur eine zur selben Zeit.

- **Eigener Ordner.** Die Zwischenablage kennt nur den Pfad, die Datei muss also liegen bleiben. Sie liegt als `klein/<Prüfsumme>/<Name des Clips>.mp4` bei den Zwischendaten: im Clip-Ordner sähe sie wie ein Doppel aus, und beim Empfänger soll der Name stimmen. Der vordere Teil der Prüfsumme gilt für Größe und Änderungszeit des Clips und die Grenze, deshalb rechnet derselbe Clip kein zweites Mal und seine Fassungen sind auch nach dem Umbenennen zu finden. Der hintere gilt für den Dateinamen: Was ein Schnittprogramm daneben speichert, passt nicht dazu und bleibt liegen.
- **Heil oder nicht.** Bevor eine vorhandene Fassung noch einmal kopiert wird, prüft `_heil` den Aufbau der MP4-Datei und ob ihr Ende aus Nullen besteht, wie es nach einem Stromausfall vorkommt.
- **Größe.** 1 MB sind hier 1.000.000 Byte. Discord nennt „20 MB“, ohne die Einheit zu erklären; sind es 1024 × 1024, bleibt Luft.
- **Aufräumen** beim Start und nach jeder neuen Fassung, nur in diesen Fächern. Die zuletzt kopierte bleibt immer, jede andere eine Stunde (ein Chat liest die Datei oft erst beim Absenden) und danach bis zu drei Tage, solange alle zusammen unter 1 GB bleiben. Mit einem gelöschten Clip geht auch seine Fassung. Was gerade in der Zwischenablage liegt, bleibt in jedem Fall. Dort sieht Clipsel wirklich nach (`enthaelt`), denn unter Windows überlebt ihr Inhalt einen Neustart von Clipsel.
- **Im Clip-Fenster** steht der Knopf nur bei Clips über der Grenze, an der Stelle von „Umwandeln“. Er zeigt den Fortschritt selbst. Das Fenster schließt trotzdem nach acht Sekunden, das Ergebnis meldet dann ein kurzer Hinweis.
- **Nichts überschreiben.** Hat sich die Zwischenablage während des Rechnens geändert, fragt eine Zeile, statt zu kopieren. Windows zählt die Wechsel selbst (`GetClipboardSequenceNumber`), unter Linux meldet sie GTK (`owner-change`). Auch ein inzwischen gespeicherter Clip zählt als Wechsel.

Unter Linux darf Discord als Snap oder Flatpak den Ordner `~/.cache` meist nicht lesen. Das Einfügen der kleinen Fassung ist dort nicht geprüft.

### Wasserzeichen

Mit der Einstellung `wasserzeichen` steht „made with Clipsel“ unten links in jedem Video, das Clipsel neu kodiert.

- **Nicht im Clip nach dem Tastendruck.** Der wird ohne neues Kodieren gespeichert. Ein Zeichen schon in der Aufnahme hieße, jedes Bild durch den Prozessor zu schicken, und ließe sich nie wieder entfernen. Auch gespeicherte Einzelbilder (PNG) bleiben ohne.
- **Nie nur kopieren.** Mit Zeichen wird immer neu kodiert, auch bei „Klein kopieren“ eines Clips, der schon klein genug ist. Fassungen mit und ohne Zeichen haben verschiedene Prüfsummen, nach dem Umschalten kommt also nie die falsche.
- **Ein Bild statt `drawtext`.** Schriften und `fontconfig` sind auf beiden Systemen unzuverlässig. `tools/wasserzeichen.py` setzt den Text in Noto Sans Medium (SIL Open Font License 1.1). Die Schrift selbst liegt nicht bei. Ändern sich die Maße, nennt das Skript die neuen Zahlen für `wasserzeichen.py` und `bearbeiten.js`; ein Test vergleicht sie.
- **Eigene Eingabe statt `movie`.** Im Filter müsste der Pfad mehrfach maskiert werden, unter Windows schon wegen des Laufwerks.
- **Größe.** Schriftgrad und Abstand sind 2,5 Prozent der kürzeren Bildseite. Unter 11 Bildpunkten laufen die Buchstaben ineinander, kleiner wird die Schrift deshalb nie. Ist das Zeichen damit breiter als 40 Prozent des Bildes (unter etwa 240 Bildpunkten Breite) oder das Bild niedriger als 110 Bildpunkte, entfällt es, und alles läuft wie ohne.
- **Reihenfolge.** Es kommt nach Zuschneiden, Verkleinern und HDR in das fertige Maß und blendet mit dem Bild. Beim Zusammenfügen kommt es nach den Balken, mit Höchstgröße erst beim Verkleinern danach.
- **Zweimal.** Clipsel erkennt nicht, ob eine Datei das Zeichen schon trägt. Wer einen bearbeiteten Clip noch einmal bearbeitet, bekommt es ein zweites Mal, ohne anderen Ausschnitt an derselben Stelle.

### Clips in ein anderes Programm ziehen

Eine Webseite kann keine echte Datei herausgeben. Die Seite erkennt deshalb nur den Beginn (sechs Bildpunkte, linke Maustaste, ohne Strg und Umschalt) und schickt `ziehen`. Python prüft die Pfade und übernimmt die gedrückte Maus: unter Windows mit `DoDragDrop` (`clipping/windows/ziehen.py`), unter Linux mit `drag_begin_with_coordinates`.

- **Nur Kopieren.** Etwas anderes steht dem Empfänger nie zur Wahl. Er bekommt die Pfade der Originale, auch wenn sie für Discord zu groß sind.
- **Klick oder Zug.** Hat der Nutzer schon losgelassen, wenn die Nachricht ankommt, beginnt kein Zug, und in der Seite war es ein gewöhnlicher Klick. Kommt das Loslassen erst nach 0,3 Sekunden bei der Seite an, war es keiner mehr, auch wenn `gezogen` noch fehlt.
- **Wem die Maustaste gehört.** Unter Windows bekommt den Druck der Prozess von WebView2. `zugquelle` fragt deshalb zusätzlich den wahren Zustand der Taste ab: Glaubt OLE mehr als 0,3 Sekunden zu lange an eine gedrückte Taste, bricht der Zug ab, statt an der Maus zu kleben. Dafür schickt `_Wache` OLE ein künstliches Esc, aber nur, bis das Ende feststeht. Unter Linux bekommt WebKit ein künstliches Loslassen, sonst überhört es den nächsten Druck.
- **Nichts friert ein.** `DoDragDrop` läuft im Hauptthread und verteilt dabei dessen Nachrichten, wie ein Dialog. `IDataObjectAsyncCapability` erlaubt dem Explorer, in einem eigenen Thread zu kopieren. Reagiert der Empfänger selbst nicht, wartet Clipsel trotzdem auf ihn; Puffer und Aufnahme laufen in eigenen Threads weiter.
- **Über Clipsel losgelassen** geschieht nichts. Nur wenn gerade die Seite „Umwandeln“ zu sehen ist, nimmt sie die Dateien unter Windows an.

Ein eigenes Vorschaubild an der Maus gibt es unter Windows nicht, dafür müsste das Datenobjekt fremde Daten annehmen (`IDragSourceHelper`).

### Sprache der Seite

Jeder Satz der Seite steht deutsch im Code und läuft durch `t(...)` aus `clipping/ui/sprache.js`, Platzhalter haben Namen: `t('{name} ändern', { name })`. Der deutsche Satz ist zugleich der Schlüssel in `clipping/ui/englisch.js`. Er muss wörtlich im Aufruf stehen und ganz sein: keine Bruchstücke, Einzahl und Mehrzahl getrennt. Zahlen schreibt `App.zahl`, Tasten `App.taste`. Wer in einer Funktion eine Variable `t` nennt, verdeckt die Übersetzung.

`tests/test_seite_sprache.py` findet fehlende und überflüssige Einträge, falsche Platzhalter und Sätze, die an `t` vorbeigehen. Es führt die Seite außerdem auf Englisch durch alle Ansichten und sucht deutsche Reste und zu enge Knöpfe. Neue Ansichten gehören dort in `reise`. Mit `CLIPSEL_BILDER=<Ordner>` entstehen Bilder davon.

## Regeln

- **Nur Standardbibliothek und `ctypes`.** Die Windows-Fassung benutzt keine weiteren Python-Pakete. Unter Linux kommen nur PyGObject und python-xlib dazu. Die Seite benutzt keine fremden Skripte.
- **Netz nur auf Klick.** Kein Konto, kein Hochladen, keine Telemetrie. Die einzige Verbindung ist die Suche nach Updates, und nur wenn der Nutzer in den Einstellungen darauf klickt: nie beim Start, nie im Hintergrund, ohne Zeitplan. Clipsel lädt und startet dabei keine Dateien. `make check` scheitert, sobald in den Quelldateien von `clipping/` außerhalb von `update.py` eine Internetadresse steht. FFmpeg darf bei Dateien des Nutzers nur Dateien und Pipes öffnen und nur echte Medien-Container lesen, keine Playlisten (`NUR_MEDIEN` in `clipping/prozess.py`).
- **Nie in Spiele eingreifen.** Keine Hooks, keine DLL in fremden Prozessen, keine Überwachung der Tastatur. Tasten meldet Clipsel beim System an, mit `XGrabKey` oder `RegisterHotKey`.
- **Fremde Texte nur per `textContent`.** Dateinamen und Meldungen kommen nie als HTML in die Seite. Alle Nachrichten der Seite prüft `pruefe_nachricht` in `clipping/gemeinsam.py`.
- **Nichts überschreiben.** Ergebnisse entstehen als versteckte Teildatei und bekommen am Ende einen freien Namen.
- **Nichts endgültig löschen.** Clips kommen nur in den Papierkorb. Geht das nicht, bleibt die Datei. Nur Windows selbst darf bei einem Laufwerk ohne Papierkorb nachfragen, ob es endgültig löschen soll.
- **Gemeinsames nur einmal schreiben.** Was beide Systeme brauchen, gehört nicht in eine der beiden Schichten.
- **Ein Thread je Aufgabe.** Alles Sichtbare läuft im Hauptthread. Andere Threads geben ihre Ergebnisse mit `im_hauptthread` weiter.
- **Jeder sichtbare Satz geht durch `t`.** Der deutsche Satz ist der Schlüssel, die Übersetzung steht in `clipping/englisch.py`, für die Seite in `clipping/ui/englisch.js`. Sätze sind ganz, haben benannte Platzhalter und getrennte Fassungen für Einzahl und Mehrzahl. Konstanten und alles, was länger stehen bleibt, sind ein `Satz` und werden erst beim Zeigen übersetzt. Protokolle bleiben deutsch. `tests/test_sprache.py` und `tests/test_seite_sprache.py` finden, was fehlt.
- **Stil.** Bezeichner sind deutsch und ohne Umlaute. Funktionen haben Typangaben, jede Python-Datei beginnt mit einem kurzen Satz über ihre Aufgabe, und Kommentare erklären das Warum.

## Während der Entwicklung starten

```sh
./start.sh
CLIPSEL_ORDNER=/tmp/clipsel-probe ./start.sh
```

Mit `CLIPSEL_ORDNER` liegen Einstellungen, Puffer und Protokoll in einem eigenen Ordner, und Clipsel darf neben einem schon laufenden starten. Der Clip-Ordner und die Tasten bleiben dabei die Vorgaben. Stelle sie in der Probe um, damit sich beide nicht in die Quere kommen.

`CLIPSEL_SPRACHE=de` oder `en` ersetzt bei der Einstellung „Automatisch“ die Sprache des Systems.

`CLIPSEL_MESSUNG` nennt eine Datei, in die Clipsel für jeden Clip die Sekunden vom Tastendruck bis zum kleinen Fenster schreibt.

Unter Windows steht das Protokoll in `%LOCALAPPDATA%\clipsel\programm.log`, ohne Kontonamen und ohne Namen von Clips und Videos (`protokoll.py`), denn es wird mit Fehlermeldungen verschickt. Unter Linux erscheinen Warnungen und Fehler im Terminal.

## Tests

### Linux

```sh
make check
```

Das führt alle Tests aus, übersetzt jede Python-Datei zur Probe, prüft die JavaScript-Dateien mit `node --check` und sucht nach Internetadressen außerhalb von `clipping/update.py`. Gebraucht werden die Pakete aus der [README](../README.md#installieren) und Node.js. Mit `make test` laufen nur die Tests.

- Die Tests der Seite brauchen Chromium oder Google Chrome, die des GTK-Fensters `broadwayd`. Fehlt etwas davon, werden sie übersprungen. Achte deshalb am Ende der Ausgabe auf „übersprungen“, dort stehen auch die Gründe.
- Die Tests benutzen künstliche Bilder und Töne. Dein Bildschirm wird dabei nicht aufgenommen.
- Geprüft wird mit Python 3.12 und 3.13. Einen anderen Befehl gibst du mit `make check PYTHON=python3.13` an.
- GitHub führt `make check` unter Linux zweimal aus: auf Ubuntu und in einem Container mit Debian 13, dessen FFmpeg 7.1 sich an manchen Stellen anders verhält als neuere Fassungen. Siehe `.github/workflows/tests.yml`.

`tools/testlauf.py` startet die Testmodule nebeneinander, jedes als eigenen Prozess mit eigenem Ordner für Zwischendateien und höchstens 10 Minuten. Auf vier Kernen dauert alles etwa zweieinhalb Minuten, nacheinander wären es zwölfeinhalb. Einzelnes geht mit `python3 tools/testlauf.py test_motor test_umwandler.Hdr`, nacheinander mit `-j 1`. Ein Modul, das sich nicht laden lässt oder keine Tests enthält, gilt als gescheitert.

- **Reihenfolge.** `DAUERN` nennt gemessene Sekunden: Das Längste beginnt zuerst, und `test_umwandler` ist nach Klassen geteilt. Fehlt dort etwas, läuft es trotzdem.
- **Aufnahmen in echter Zeit** (`IN_ECHTZEIT`) warten fast nur. Zwei davon laufen neben den rechnenden Modulen her, und die lassen ihnen mit `nice` den Vortritt. Neue Tests, die wirklich aufnehmen, gehören in ein solches Modul.
- **Gemeinsamer Bildschirm.** `test_system` und `test_strom` benutzen den X-Bildschirm aus `DISPLAY` und stören sich nicht. Nur dasselbe Modul darf nicht zweimal zugleich laufen: `test_system` benutzt eine eigene Auswahl von X mit festem Namen. `test_vollbild` startet seinen eigenen `Xvfb`.
- **Nichts geht verloren.** Stimmt die Zahl der gelaufenen Tests nicht mit der gefundenen überein, stürzt ein Modul ab oder hängt es, ist der ganze Lauf gescheitert. Nach einem Hänger steht in der Ausgabe, wo.

### Windows

Die Dateien `tests/test_windows_*.py` laufen nur mit Python für Windows. Auch viele der übrigen laufen dort. Welche GitHub nach jedem Hochladen ausführt, steht in `.github/workflows/tests.yml`. Ein neues Testmodul gehört dort in die Liste oder mit Grund in `NICHT_UNTER_WINDOWS` in `tests/test_pruefliste.py`, sonst scheitert `make check`. Dabei muss `ffmpeg` im Suchpfad liegen.

```bat
python -m unittest discover -s tests -p "test_windows_*.py" -v
```

Unter Linux geht das meiste davon auch mit Wine auf einem künstlichen Bildschirm. `PFAD` steht hier für ein Python 3.13 für Windows:

```sh
xvfb-run wine PFAD/python.exe -m unittest tests.test_windows_strom -v </dev/null 2>&1 | cat
```

Mit einem PulseAudio-Server und dessen Adresse in `PULSE_SERVER` öffnet Wine auch Mikrofone, dann läuft `test_mikrofon` mit. Den Ton des Computers kann es nicht mitschneiden.

Ohne die Umleitungen am Ende startet Python unter Wine nicht zuverlässig. Wine ersetzt keinen echten Windows-Rechner. Nur dort lassen sich `ddagrab`, `gfxcapture`, die Encoder der Grafikkarte, der Ton des Computers, das Symbol neben der Uhr, die Darstellung in WebView2 und das Verhalten im Spiel prüfen. Dafür gibt es den Selbsttest, im fertigen Paket als „Selbsttest.cmd“ und nach der Installation im Startmenü.

`tools/windows_selbsttest.py` startet jeden Abschnitt aus `tools/windows_proben.py` als eigenen Prozess mit fester Zeitgrenze und schreibt „Selbsttest-Bericht.txt“. Hängt oder stürzt ein Abschnitt ab, steht das im Bericht, und der nächste ist dran. Nach 172 Sekunden ist Schluss, mit dem Aufräumen bleibt es in jedem Fall unter drei Minuten. Am Ende stehen deshalb die Abschnitte, die frühere Berichte schon beantwortet haben. Alles Eigene liegt in einem Ordner unter `%TEMP%`, der am Ende verschwindet. Die Testdatei für den Papierkorb nimmt er wieder heraus; geht das nicht, nennt der Bericht sie. Mit `--nur mikrofon,seite` laufen einzelne Abschnitte, mit `--ohne-anzeige` öffnet sich am Ende kein Explorer. Der Abschnitt „Lecks bei Fenstern“ zählt GDI-, USER- und Kernel-Objekte vor und nach vielen Runden; Wine nennt dafür immer 0, dort entfällt er. Ein neuer Abschnitt braucht eine Zeile in `ABSCHNITTE` und eine Funktion in `PROBEN`. Im Paket sucht Python wegen `python313._pth` nicht im Ordner des gestarteten Skripts, deshalb setzt `windows_proben.py` seinen Suchpfad selbst. Messen und Urteilen sind getrennt: `tests/test_windows_selbsttest.py` gibt den Funktionen `urteil_…` Werte, die unter Wine nicht vorkommen.

- **„Das ganze Programm“** startet Clipsel in einem eigenen Prozess wie beim Anmelden, mit eigenen Einstellungen. `begleite` merkt sich darin, wann Tasten, Symbol, Puffer und Seite bereit sind, und misst dann je vier Sekunden Rechenzeit und Speicher von Clipsel, WebView2 und FFmpeg: mit Puffer, mit beiden Tonquellen und pausiert. Dazwischen drückt es einmal F24, das hier als Clip-Taste gilt. Auf Alt+F9 zu drücken, könnte die Aufnahme eines Overlays starten.
- **„Taskleiste, Symbol, Tasten“** meldet Alt+F9 probehalber an und nennt laufende Overlays nur nach der festen Liste `OVERLAYS`. Ob ein Overlay eine Taste mithört, die Windows für frei hält, ist von außen nicht zu sehen. Bei NVIDIA stehen dessen Tasten vielleicht in der Registrierung; die Namen dieser Werte sind nirgends zugesagt und auf keinem PC geprüft.
- **„Maß und Ausschnitt je Bildschirm“** stellt in zwei Ecken jedes Bildschirms ein Prüffeld und sucht es in der Aufnahme dort, wo es nach dem Verkleinern liegen muss. Aus den echten Einstellungen nennt er nur die Felder aus `NENNBAR` und die Art der Quelle.
- **Größen in der Ordnerliste** liest `Groessen` neben dem Vergleich der Bildfolge mit, ohne die Stücke zu öffnen: Schon das Öffnen könnte NTFS dazu bringen, die Liste zu berichtigen.

Ob die Aufnahme flüssig ist, misst ein Prüffeld: Es zeigt 60-mal je Sekunde eine neue Nummer als Muster aus 16 hellen und dunklen Feldern mit Prüfsumme. `tools/windows_bildfolge.py` liest die Nummern aus der Aufnahme und vergleicht sie mit den Zeiten, zu denen wirklich gemalt wurde. So zählt nur die Zeit mit Prüffeld, und der Bericht trennt, ob schon das Malen stockte oder erst die Aufnahme. Auch verlorene Nummern ohne Wiederholung zählen als Ruckeln. War das Prüffeld verdeckt oder wurde ungleich gemalt, urteilt der Bericht nicht über die Aufnahme. Der Abschnitt „Bildfolge ohne und mit Ton“ nimmt über `Strom.starte` auf, also mit dem echten Befehl des Puffers: ohne Ton, mit Computerton, mit eigener Mikrofonspur, beides noch einmal mit Stille aus `Tonquelle` und einmal bei 720p. Damit Windows überhaupt Computerton liefert, läuft dabei ein unhörbar leiser Ton. Unter Wine stockt `gdigrab` selbst, dort ist nur der Ablauf prüfbar.

### Bildschirmfotos

`tools/bildschirmfoto.py` zeichnet die Seite unter Linux mit Beispieldaten in eine PNG-Datei. Der Aufruf steht am Anfang der Datei. Verwende für Bilder im Repository nur selbst erzeugte Szenen.

## Linux-Paket bauen

```sh
python3 tools/linux_paket.py ZIEL
```

Im Ordner `ZIEL` liegt danach `clipsel_<Version>_all.deb`. Es enthält nur Clipsel, FFmpeg und die Bibliotheken sind Abhängigkeiten. Der Menüeintrag heißt darin `lokal.clipsel.Programm.desktop`, damit ihn kein `clipsel.desktop` aus einem Quelltext-Ordner verdeckt, und der Autostart ruft `/usr/bin/clipsel`. Wie daraus eine Veröffentlichung wird, steht in [VEROEFFENTLICHEN.md](VEROEFFENTLICHEN.md).

## Windows-Paket bauen

1. Installiere Python 3.13. Das Skript lehnt andere Versionen ab, weil es die Standardbibliothek für genau diese Version übersetzt.
2. Lade die vier Bausteine in einen Ordner und gib ihnen die Namen aus `BAUSTEINE` in [tools/fremde_teile.py](../tools/fremde_teile.py). Dort stehen auch die Adressen und SHA-256-Prüfsummen. Fehlt eine Datei oder passt eine Prüfsumme nicht, bricht der Bau ab.
3. Installiere NSIS, wenn du auch das Installationsprogramm möchtest. Das Skript sucht dafür den Befehl `makensis`, unter Windows auch in `C:\Program Files (x86)\NSIS`.
4. Starte den Bau:

```sh
python3.13 tools/windows_paket.py BAUSTEINE ZIEL
```

Das Ergebnis sind der Ordner `Clipsel`, `Clipsel-Windows.zip` und, mit NSIS, `Clipsel-Setup.exe`. Das Skript nennt zu jeder fertigen Datei Größe und Prüfsumme. Die Versionsnummer steht in `clipping/__init__.py`.

Zwei Läufe mit demselben Stand und denselben Werkzeugen (Python, NSIS) ergeben gleiche Dateien. Dafür trägt jede Datei im Paket das Datum der Version aus dem CHANGELOG und eine Uhrzeit, die aus ihrem Inhalt berechnet ist. Ohne CHANGELOG-Eintrag für die Version bricht der Bau ab. NSIS selbst ist nicht festgelegt, `NSIS.txt` im Installationsprogramm nennt die benutzte Fassung. Git darf die Zeilenenden nicht umschreiben, dafür sorgt `.gitattributes`.

Das Installationsprogramm läuft mit 32 Bit (`Target x86-unicode`), denn mehr bringt NSIS für Windows nicht mit. Was es installiert, ist 64 Bit. `HKCU\Software\…\Uninstall` und `…\Run` sowie die benutzten Ordner sind für beide dieselben, es ersetzt also auch eine Fassung, die noch ein 64-Bit-Setup installiert hat. Auf Windows mit 32 Bit, vor Windows 10 und auf ARM vor Windows 11 bricht es mit einer Meldung ab (`pruefeWindows`). `makensis` braucht `-INPUTCHARSET UTF8`, sonst sind unter Windows die Umlaute in den Meldungen verstümmelt.

`test_paket.Ablauf` installiert und entfernt wirklich, aber mit einem Skript ohne Wirkung auf den PC: `wirkungslos` nimmt die Registrierung heraus, legt Startmenü und Desktop in einen eigenen Ordner und ändert den Namen des Fensters, an dem das Setup ein laufendes Clipsel erkennt. Bleibt in `clipsel.nsi` danach etwas übrig, das nach außen wirkt, scheitert der Test, statt es auszuführen. Ein neuer Zugriff auf Registrierung oder Ordner des Nutzers gehört deshalb auch dorthin.

Das unveränderte `Clipsel-Setup.exe` probiert `tools/windows_setup_pruefung.py` aus, im Lauf „Windows-Setup“ auf GitHub. **Niemals auf einem PC, der jemandem gehört:** Es installiert und entfernt wirklich. Es bricht ab, wenn `GITHUB_ACTIONS=true` oder `RUNNER_ENVIRONMENT=github-hosted` fehlt oder es schon irgendeine Spur von Clipsel gibt (`hindernisse`). Jede Funktion darin, die etwas ändert, fragt das mit `_nur_frei` noch einmal ab, eine neue braucht das auch. Ob es sich weigert, prüft `tests/test_windows_setup.py`.

- **Neu:** ohne Fenster installieren, Dateien, Eintrag unter „Apps“ und Verknüpfungen vergleichen, aus dem Startmenü starten und in den Einstellungen auf „Clipsel deinstallieren“ klicken, einmal abgebrochen und einmal bis zum Ende. Die Seite bedient es über die Entwicklerwerkzeuge von WebView2, die nur für diesen Lauf eingeschaltet sind, über die Richtlinie unter `HKLM`: GitHub startet alles mit Administratorrechten, und dort übergeht WebView2 seine Umgebungsvariablen. Ist die Seite nicht zu erreichen, steht der Grund im Bericht, und das installierte Python öffnet das Deinstallationsprogramm („ERSATZ“).
- **Über eine ältere Fassung:** in einem Ordner mit Umlauten und Leerzeichen, mit Fenster und während sie läuft, danach noch einmal ohne Fenster. Dazu Reste, fremde Dateien, ein gelöschtes Symbol, ein abgeschalteter Autostart, eine Datei, die jemand festhält, und ein Clipsel, das sich nicht beenden lässt.
- **Die ältere Fassung** ist 0.14.0 aus dem Commit, den `tests.yml` nennt: der erste Stand, dessen Setup sich mit dem NSIS für Windows bauen lässt. Gibt es ihn in einer Kopie des Repositorys nicht, baut das Skript den jetzigen Quelltext als 0.0.1, und der Bericht nennt sie „nachgestellt“.
- **Nicht dabei:** Windows 10 und 11 (GitHub stellt einen Windows Server), ein Konto ohne Administratorrechte, SmartScreen, ein Kontoname mit Umlauten und ein Update mitten in einer langen Aufnahme.

### Fremde Teile und ihre Lizenzen

`tools/fremde_teile.py` nennt Fassung, Herkunft, Prüfsumme und Lizenz jedes fremden Teils und schreibt daraus den Ordner `lizenzen` im Paket:

- `LIZENZEN.txt`: Übersicht über alle Teile
- `FFmpeg-Quellen.txt`: Commit, Schalter und Compiler dieses FFmpeg-Baus und zu jeder enthaltenen Bibliothek Fassung, Quelle und Lizenz, dazu eine Liste dessen, was offen ist. Daneben liegt `FFmpeg-Bauskripte.zip`. Zu den Quellen sind es Verweise auf fremde Server, wie sie Abschnitt 6d der GPL 3 zulässt. Wer das Paket anbietet, bleibt nach demselben Abschnitt dafür verantwortlich, dass die Quellen erreichbar sind.
- `RNNoise.txt`: die Lizenz des Modells gegen Störgeräusche. Es ist kein Baustein, sondern liegt im Quelltext.
- `ffmpeg/`, `texte/` und weitere Dateien: die Lizenztexte. Was kein Baustein selbst mitbringt, liegt in `tools/lizenzen/`.

FFmpeg kommt von [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds) (BtbN), Bau `win64-gpl` vom Zweig 9.1. Was darin steckt, liest der Bau aus den Bauskripten (`btbn.zip`): Jedes nennt Quelle und Commit. Schalter und Compiler kommen aus der `ffmpeg.exe`. Kommt ein Skript dazu, fällt eines weg oder passt die `ffmpeg.exe` nicht zu den genannten Ständen, bricht er ab. `MITGELIEFERT` (Teile, die in den Quellen anderer stecken) prüft er nicht.

Auf eine neue Fassung wechseln:

1. Nur den **letzten Bau eines Monats** nehmen, nie die Adresse mit `latest`. BtbN behält die letzten 14 Tage und die letzten Bauten von 24 Monaten, `latest` wird täglich überschrieben. `ffmpeg.zip` und `btbn.zip` sofort selbst sichern.
2. Adresse, Prüfsumme (sie steht im Release in `checksums.sha256`) und die Commits in `tools/fremde_teile.py` eintragen. Das Tag des Release zeigt auf den Commit der Bauskripte.
3. Tabellen und `tools/lizenzen/` anpassen. Lizenzen in der genannten Fassung nachlesen, denn sie können sich ändern: vid.stab wechselte nach 1.1.2 von der GPL zur LGPL.
4. Quellen sichern: `python3.13 tools/ffmpeg_quellen.py BAUSTEINE ZIEL` lädt FFmpeg, alle Bibliotheken und die Bauskripte im benutzten Stand und schreibt `INHALT.txt` mit Herkunft und Prüfsummen. Es braucht Git und Netz.
5. Aufnahme auf echter Hardware prüfen: `tools/windows_selbsttest.py`. Dazu nachsehen, welchen Treiber NVENC mindestens verlangt (`nvenc_print_driver_requirement` in `nvenc.c`, abhängig von nv-codec-headers): hier 570.0, beim Bau 9.0.2 von gyan.dev 610.00.

`tests/test_paket.py` prüft, dass jedes Teil Lizenz und Herkunft hat. Mit `CLIPSEL_BAUSTEINE=<Ordner>` und Python 3.13 baut er Archiv und Installationsprogramm außerdem zweimal und vergleicht.

Zwei Dateien im Paket gibt es nur ohne Quelltext: die Laufzeit von Visual C++ (`vcruntime140*.dll`, nicht frei, gehört zu Python) und den WebView2 Loader (BSD-Lizenz). FFmpeg braucht beide nicht. Das betrifft nur das Windows-Paket. Damit es auch andere weitergeben dürfen, gilt eine zusätzliche Erlaubnis zur GPL, sie steht in der [README](../README.md#mitmachen-und-lizenz). Was die GPL verlangt und was noch zu entscheiden ist, steht in [VEROEFFENTLICHEN.md](VEROEFFENTLICHEN.md#was-die-lizenzen-verlangen).

## Bekannte Grenzen

- **Wayland** wird nicht unterstützt. Aufnahme und Tasten setzen unter Linux X11 voraus.
- **AMD und Intel sind ungetestet.** AMF und Quick Sync sind nach dem Quelltext von FFmpeg 9.0.2 eingerichtet, liefen aber noch auf keiner echten Karte. Geprüft sind nur Auswahl und Rückfall.
- **Tasten unter Linux:** Hält ein anderes Programm die ganze Tastatur fest, etwa ein offenes Menü oder manche Vollbildspiele, kommen die Tasten nicht an.
- **Der Puffer beginnt neu**, wenn sich Aufnahme-Einstellungen ändern oder bei „Aktives Fenster“ das Fenster wechselt (unter Linux schon mit anderer Lage oder Größe). Die Clip-Längen und die Tasten wirken ohne Neubeginn, unter Windows auch Lautstärken und das gewählte Mikrofon.
- **Nur im Vollbild:** Bei „Aktives Fenster“ zählt nur das Fenster vorn: Wer dort neben dem Spiel auf den zweiten Bildschirm klickt, lässt den Puffer ruhen. Ein Wechsel, der kürzer ist als der Abstand zweier Blicke (0,2 Sekunden, unter Last mehr), fällt nicht auf. Eigenständige Bildschirmsperren unter X11 wie `i3lock` lassen das Programm darunter vorn, dann läuft der Puffer weiter.
- **Unterbrochene Aufnahme:** Sie geht von selbst weiter, aber die Zeit der Unterbrechung fehlt, nach einem Hänger bis zu etwa 15 Sekunden Bild.
- **Stehendes Bild mit `gfxcapture`:** Solange sich nichts bewegt, wächst der Puffer nicht. Ein Clip endet dann mit der letzten Bewegung.
- **Signalton:** Er kommt erst, wenn die Datei fertig ist, kann aber in einer laufenden Aufnahme und in späteren Clips zu hören sein.
- **Bildschirm umgestellt:** Dreht jemand den Bildschirm im Betrieb um genau 180 Grad, merkt Clipsel das erst beim nächsten Start, denn Lage und Maße bleiben gleich. Ein gewählter Bereich gilt in festen Koordinaten: Rücken die Bildschirme anders zusammen, liegt er woanders.
- **HDR:** Videos werden beim Umwandeln an SDR angepasst, HDR bleibt dabei nie erhalten. Aufnahmen von einem HDR-Bildschirm rechnet Windows um, sehr helle Stellen können dabei ausfressen.
- **Clip-Ordner auf einem fehlenden Laufwerk:** Clips und Aufnahmen warten im Puffer, ein einzelnes Bild nicht.
- **Hängendes Laufwerk:** Verstummt es mitten im Schreiben, gibt es keine Meldung, bis Windows aufgibt oder das Programm endet. Ob sich ein Prozess mit hängendem Netzzugriff wirklich sofort beenden lässt, entscheidet das System.
- **Reste nach einem Absturz:** Bricht das Programm mitten im Umwandeln ab, kann im Zielordner eine versteckte `.teil`-Datei liegen bleiben, beim Zusammenfügen ein ganzer `.teil`-Ordner. `clipping/reste.py` löscht nur Namen, wie Clipsel sie vergibt, erst nach einer Stunde ohne Änderung (gemessen mit der Uhr des Laufwerks) und nichts, womit das Programm gerade arbeitet (`in_arbeit`).
- **Wenig Speicherplatz:** Unter 5 GB warnt Clipsel einmal. Eine lange Aufnahme startet nur mit mindestens 2 GB freiem Platz auf dem Laufwerk des Puffers. Wird es unterwegs weniger, endet sie und wird gespeichert.
- **Programmname:** Bei einem Bildschirm oder Bereich zählt das Programm im Vollbild auf dem aufgenommenen Bildschirm, auch mit dem Fokus nebenan im Chat. Ist dort keines zu sehen, zählt das Fenster mit Fokus. Java- und Python-Programme nennen unter Windows nur Java oder Python, ihre Clips heißen deshalb weiter „Clip …“. Wer über die Knöpfe im Fenster oder das Symbol speichert, hat Clipsel vorn, auch dann bleibt es dabei.
- **Marke im Bild:** Unter Windows lassen sich Marke und Clip-Fenster erst ab Build 19041 vom Mitschnitt ausnehmen. Unter Linux geht das nicht. Die Marke weicht nach Möglichkeit auf einen anderen Bildschirm aus und schrumpft sonst auf einen Punkt.
- **Tempo, Blende, mehrere Stücke und Schnitte an einem länger stehenden Bild** ergeben eine feste Bildrate, bei schnellerem Tempo höchstens 60 Bilder pro Sekunde (oder die der Quelle, wenn sie höher ist).
- **Höchstgröße mit der Grafikkarte:** Ob die Grafikkarte die Größe im ersten Anlauf trifft, ist auf keiner echten Karte gemessen. Liegt es daneben, wiederholt Clipsel, zuletzt mit dem Prozessor.
- **Zusammenfügen mit der Grafikkarte:** Dass NVENC, AMF und Quick Sync für jeden Clip dieselben Angaben in den Bildstrom schreiben, ist auf keiner echten Karte geprüft.
- **Sprache:** Protokolle und der Selbsttest sind nur deutsch. Meldungen, die Windows oder FFmpeg liefern, bleiben in deren Sprache. Das Menü der Videosteuerung unter Windows wechselt erst mit dem nächsten Start.

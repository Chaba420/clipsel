# Schnittstellen (Vertrag zwischen den Modulen)

Hier steht, was die Module voneinander erwarten dürfen. Aufbau, Gründe und Regeln erklärt [ENTWICKLUNG.md](ENTWICKLUNG.md). Kurze Signaturen ohne Typangaben sind zum Lesen gekürzt, im Code stehen sie vollständig.

## Einstellungen (`einstellungen.py`)

Datei `einstellungen.json`, unter Linux in `~/.config/clipsel`, unter Windows in `%APPDATA%\clipsel` (`pfade.py`). Felder und Vorgaben stehen in `VORGABEN`, geprüft wird in `gueltig(name, wert)`. `Einstellungen.werte` wird bei jeder Änderung durch ein neues dict ersetzt, andere Threads lesen also immer einen ganzen Stand. Felder, die
diese Fassung nicht kennt, bleiben beim Speichern in der Datei: Wer kurz zu ihr zurückkehrt, verliert nichts aus einer neueren. Ein neues Feld gehört
auch in `test_dateien_aller_frueheren_fassungen`.

- **Tasten** heißen wie „Strg+Alt+F9“ (`tastennamen.py`), gespeichert und in Nachrichten immer deutsch; `tastennamen.anzeige` schreibt sie in der gewählten Sprache. `taste_bild` und `taste_clip2` dürfen als einzige leer sein, das ist auch die Vorgabe: Dann meldet `Ablauf.belege_tasten` sie gar nicht an.
- **Zweiter Clip:** `taste_clip2` speichert `laenge2` Sekunden. `pufferlaenge(werte)` sagt, wie viel der Puffer dafür hält, dieselbe Regel steht als `App.pufferlaenge` in `kern.js`.
- **Clip-Ordner:** `ordner_gesehen` ist null oder `[Clip-Ordner, Kennung seines Laufwerks]`. `laufwerk(ordner)` liest es, `ziel()` gibt Ordner und Kennung zusammen, und eine neue Wahl des Ordners setzt es neu.
- **Schon gesagt:** `hinweis_gezeigt`, `platz_gewarnt` und `willkommen_gezeigt` merken sich nur, was der Nutzer schon weiß. Ohne Datei, also beim allerersten Start, ist `willkommen_gezeigt` false.
- `sprache` ist `auto`, `de` oder `en`.
- `klein_groesse` ist 10, 20 oder 50 (MB zu 1.000.000 Byte), Vorgabe 20: die Grenze für „Klein kopieren“.
- `wasserzeichen` ist ab Werk false. `Werkbank` und `Kleinkopie` lesen es, wenn ein Auftrag entsteht; was schon wartet, bleibt, wie es war.
- `mitschneiden` ist `immer` (Vorgabe) oder `vollbild`. Der Motor liest es bei jeder Runde selbst, `neu_einstellen` ist dafür nicht nötig.

## Sprache (`sprache.py`, `englisch.py`)

```python
class Satz(str)                              # ein Satz, der erst beim Zeigen übersetzt wird; als Text gelesen ist er deutsch
def t(satz: str, **werte) -> str             # in der gewählten Sprache; fehlt eine Übersetzung, bleibt es deutsch
def zahl(wert: float, stellen: int = 1) -> str   # mit Komma oder Punkt
def stelle(wahl: str) -> bool                # Wert der Einstellung; True, wenn sich die Sprache dadurch ändert
```

Bis `Ablauf` die Sprache stellt, gilt Deutsch, also auch in Tests. Bei einem Wechsel ruft er an Hauptfenster, Clip-Fenster und Marke (unter Windows auch am Symbol) `neue_sprache()`; in den Listen unten steht es nicht eigens. Das Hauptfenster lädt dabei die Seite mit `#de` oder `#en` neu. Erlaubt sind genau diese beiden Anhänge und keiner.

## Clip (dict aus `bibliothek.py`)

`{pfad, name, dauer (s), zeit (Unix), wann ("Heute, 14:02"), bytes, adresse (file://), bild (file:// oder null), stern, einzeln, ton, fps}`

`einzeln` ist true, wenn der Clip Computerton und Mikrofon auch einzeln enthält (siehe „Einzelne Tonspuren“). `fps` sind die Bilder je Sekunde, bei wechselnder Bildrate im Mittel, oder null: Die Datei nennt
sie nicht, oder der Clip wurde zuletzt von einer Fassung ohne dieses Feld gelesen. Dann holt `welle` sie nach.

`uebersicht(ordner)` startet nie FFmpeg: Es gibt die Clips mit bekannter Dauer zurück und dazu die noch ungelesenen Dateien. `Ablauf.lade_clips`
schickt das Bekannte sofort, liest den Rest Datei für Datei im Thread der Bibliothek (ein neuer Clip kommt immer dazwischen) und schickt etwa jede
Sekunde einen Zwischenstand. Dauern stehen in `vorschau.json` neben dem Vorschauordner, unter Prüfsummen statt Namen: eine Zahl für einen Clip mit Ton, `[Dauer, true]` bei `einzeln`, `[Dauer, false]` ohne Tonspur. Die Bildraten stehen daneben unter `fps`, ältere Fassungen überlesen das. Fehlende Vorschaubilder
entstehen in einem eigenen Thread, sobald die Seite darum bittet; nur ein neuer Clip bekommt seines sofort.

## Tonwelle (`welle.py`)

```python
class Tonwelle:
    def brich_ab(self, warte: bool = True) -> int   # beendet, was läuft, danach ist die Datei frei (ohne `warte` erst gleich); ergibt die Nummer für den nächsten Auftrag
    def rechne(self, nummer: int, pfad: Path, dauer: float) -> Optional[list[int]]   # nie im Hauptthread; None: abgebrochen, leer: kein Ton
```

Höchstens 2000 Spitzenwerte von 0 bis 100, gleichmäßig über die Länge des Clips, aus der ersten Tonspur. FFmpeg rechnet sie selbst aus (`astats`) und nennt je Block
nur Zeit und Spitze. Lücken im Ton füllt es nicht mit Stille, denn die hielte es im Arbeitsspeicher. Umbenennen und Löschen brechen ab, weil Windows die Datei sonst sperrt.

## Sterne (`sterne.py`)

```python
def marke(name: str, groesse: int) -> str        # Prüfsumme; ohne Ordner und Änderungszeit, damit der Clip-Ordner umziehen darf
class Sterne:                                    # gehört der Bibliothek, darf aus jedem Thread benutzt werden
    def __init__(self, datei: Path) -> None      # `hinweis` ist danach None oder ein Satz für den Nutzer
    def hat(self, m: str) -> bool
    def setze(self, m: str, an: bool) -> bool    # speichert gleich; False: ging nicht, alles bleibt wie zuvor
    def umbenannt(self, von: str, nach: str) -> None
    def vergiss(self, m: str) -> None            # gespeichert erst mit `speichere`, das `Ablauf` vor jeder Clip-Liste ruft
    def speichere(self) -> None
```

`sterne.json` liegt neben den Einstellungen, nicht bei den Zwischendaten, denn Sterne lassen sich nicht neu berechnen. Deshalb gibt es auch keine
Höchstzahl, und Marken verschwundener Dateien bleiben stehen: Vielleicht fehlt nur das Laufwerk. Eine kaputte Datei wird zu `sterne.defekt.json`
(`sterne.defekt2.json` und so weiter), was darin lesbar ist, gilt weiter. Geht die Datei nur gerade nicht auf, wird sie nicht ersetzt und später noch
einmal gelesen. Zwei Dateien mit gleichem Namen und gleicher Größe in verschiedenen Ordnern teilen sich einen Stern.

## Motor (`motor.py`, eigene Threads, kein GTK)

```python
class Motor:
    def __init__(self, einstellungen: Einstellungen, melde: Callable[[str, dict], None], puffer: Path,
                 bild: Optional[Sequence[str]] = None) -> None   # bild: künstliche FFmpeg-Eingabe für Tests
    def starte(self) -> None
    def clip(self, gedrueckt: Optional[float] = None, programm: Namensfrage = ohne_programm,
             laenge: int = 0) -> None                             # time.monotonic() des Tastendrucks; Sekunden, 0: `laenge` aus den Einstellungen
    def foto(self, programm: Namensfrage = ohne_programm, warten: float = 0.15) -> None   # das dann neueste Bild des Puffers als PNG
    def aufnahme_umschalten(self, programm: Namensfrage = ohne_programm) -> None   # der Name zählt nur beim Beginnen
    def pause(self, an: bool) -> None                             # pausiert nur den Puffer, nicht eine laufende Aufnahme
    def neu_einstellen(self) -> None                              # Einstellungen haben sich geändert
    def beende(self) -> None                                      # speichert eine laufende Aufnahme, wartet (nicht auf ein stummes Laufwerk), räumt auf
```

Alle Aufrufe kehren sofort zurück (außer `beende`). `melde(ereignis, daten)` kommt aus fremden Threads; `Ablauf` reicht es mit `im_hauptthread` weiter.

| Ereignis | Daten |
|---|---|
| `zustand` | `{puffer: "startet"/"laeuft"/"pausiert"/"wartet"/"fehler", text, gefuellt (s, höchstens `pufferlaenge`), ruht (bool: mit `mitschneiden` = `vollbild` ist gerade keines zu sehen, `puffer` ist dann "wartet", auch neben einer laufenden Aufnahme), stockt (bool: es kommt kein neues Bild, oder die Aufnahme ist unterbrochen), aufnahme_seit (Unix oder null; bleibt während einer Unterbrechung), speichert (Prozent, sobald das Zusammenfügen einer Aufnahme über eine Sekunde dauert, sonst null; auch neben der nächsten Aufnahme und während `beende`), flaeche [x,y,b,h] oder null}`, dazu `ohne_ffmpeg: true`, nur solange FFmpeg fehlt (nur Linux, `puffer` ist dann "fehler"); bei jeder Änderung, `gefuellt` und `speichert` höchstens einmal je Sekunde |
| `gespeichert` | `{art: "clip"/"aufnahme"/"bild", pfad, gedrueckt (monotonic oder null), text, nachgeholt (bool: aus einem früheren Lauf, oder der Nutzer hat schon gelesen, dass die Datei wartet)}`; haben dazwischen das Bildformat oder die Tonspuren gewechselt, können es mehrere sein, `text` sagt dann warum, sonst "" |
| `nachgeholt` | `{anzahl}`: einmal für alle nachgeholten Dateien seit dem letzten Mal, sobald gerade nichts mehr nachzuholen ist |
| `gescheitert` | `{art, text}` (Satz für den Nutzer, schon übersetzt); fehlt nur der Platz oder der Clip-Ordner oder nimmt sein Laufwerk keine so große Datei, folgt später trotzdem noch `gespeichert` |
| `hinweis` | `{text}` (nichts ist gescheitert, der Nutzer soll es trotzdem wissen) |

## Programmname im Clip-Namen (`programmname.py`, `vordergrund.py`)

```python
Namensfrage = Callable[[], str]                              # antwortet sofort; "": nicht oder noch nicht bekannt
def frage_nebenher(merke_vorn) -> Namensfrage                # sucht den Namen in einem eigenen Thread, wirft nie
def saeubere(roh: str) -> str                                # tauglich für Dateinamen, höchstens 40 Zeichen, sonst ""
def merke_vorn(art="fenster", bereich=None) -> Callable[[], str]  # vordergrund.py je System: hält das Fenster fest, der Rückgabewert liest den Namen
```

Nur mit der Einstellung `name_programm` fragt `Ablauf.taste_gedrueckt`, noch im Tastenthread, wer auf dem aufgenommenen Bildschirm im Vollbild zu sehen ist, sonst wer vorn ist. Gelesen werden die Dateibeschreibung
des Programms (Windows) oder WM_CLASS (X11), nie der Fenstertitel. Clipsel selbst, Desktop und Dateimanager zählen nicht. Der Motor nimmt den Namen,
wenn er beim Zusammenfügen da ist, und wartet nie darauf; scheitert das Speichern damit, versucht er es mit dem alten Namen.

## System (GTK-Hauptthread, außer dem Thread in `tasten.py`)

```python
class Tasten:                                    # tasten.py
    def __init__(self, bei_druck: Callable[[str, float], None]) -> None   # (Name der Einstellung, monotonic), aus fremdem Thread
    def belege(self, tasten: dict[str, str]) -> dict[str, Optional[str]]  # je Name None oder ein Satz zum Konflikt
    def pausiere(self, an: bool) -> None         # während der Nutzer eine neue Taste eingibt
    def beende(self) -> None
class Zwischenablage:                            # zwischenablage.py
    @staticmethod
    def lies_bild(pfad: Path) -> Optional[bytes]     # dauert, nie im Hauptthread; None: nur die Datei kopieren
    def lege(self, pfade: Sequence[Path], bild: Optional[bytes] = None) -> bool   # bild aus lies_bild, zusätzlich zur Datei
    def lege_text(self, text: str) -> bool       # reiner Text statt der Dateien
    def stand(self) -> int                       # eine andere Zahl als vorhin: Der Inhalt hat gewechselt; aus jedem Thread
    def enthaelt(self, pfad: Path) -> bool       # liegt gerade diese Datei darin? Im Zweifel ja; aus jedem Thread
class Clipfenster:                               # clipfenster.py, aktion: "ansehen" | "kopieren" | "bearbeiten" | "umwandeln" | "klein_kopieren", dazu der Clip
    def __init__(self, aktion: Callable[[str, dict], None]) -> None
    def zeige(self, clip: dict, kopiert: bool) -> None   # `text` im Clip steht statt der Dauer da, `klein`: „Klein kopieren“ statt „Umwandeln“
    def gezeigt(self) -> Optional[str]           # Pfad des Clips, der gerade zu sehen ist
    def notiz(self, text: str) -> None           # ersetzt beim gezeigten Clip die zweite Zeile, die Zeit beginnt von vorn
    def klein(self, stand: Optional[dict]) -> None   # `klein` aus dem Stand für die Seite, für den Fortschritt im Knopf
    def hinweis(self, text: str) -> None         # Meldung ohne Clip, z. B. „Puffer ist pausiert“; bleibt je nach Länge stehen (`gemeinsam.lesezeit`)
    def schliesse(self) -> None
class Anzeige:                                   # anzeige.py, kleine Marke, immer im Vordergrund
    def __init__(self, bei_klick: Callable[[], None]) -> None
    def setze(self, zustand: dict) -> None       # Daten des Ereignisses `zustand`
    def zeige(self, an: bool) -> None
    fenster_lage: Callable[[], tuple[Optional[Rechteck], bool]]   # = Hauptfenster.lage; die Marke weicht, wenn `gemeinsam.verdeckt`
    def weiche(self) -> None                     # ruft Hauptfenster.bei_lage nach Verschieben, Größe, Zeigen, Verstecken, Fokuswechsel
def waehle_bereich(fertig: Callable[[Optional[list[int]]], None]) -> None   # bereich.py
```

## Umwandler (`umwandler.py`, eigener Thread, kein GTK)

```python
VIDEO = ("mp4", "mkv", "webm", "mov", "avi", "gif")
TON = ("mp3", "m4a", "opus", "ogg", "flac", "wav")
QUALITAET = ("klein", "mittel", "beste")
AUSSCHNITT = ("original", "quadrat", "hochkant", "klassisch")   # 1:1, 9:16, 4:3; wo er sitzt, sagt `lage`
GROESSE = (0, 10, 20, 50)
MIT_GROESSE = ("mp4", "mkv", "webm", "mov")
TEMPO = (0.5, 1, 1.5, 2)
MEISTE_STUECKE = 20

@dataclass(frozen=True)
class Auftrag:
    id: str
    quelle: Path
    ordner: Path                       # wohin das Ergebnis kommt
    stamm: str                         # Dateiname ohne Endung; bei Gleichstand „stamm (2)“ usw.
    format: str
    qualitaet: str = "mittel"
    anfang: float = 0.0
    ende: Optional[float] = None       # None = bis zum Schluss
    ausschnitt: str = "original"
    lautstaerke: int = 100             # 0 bis 150, 0 = ohne Tonspur (bei Tonformaten: stiller Ton)
    groesse: int = 0                   # Höchstgröße in MB (1.000.000 Byte) aus GROESSE, 0 = egal; nur für MIT_GROESSE
    stuecke: tuple[tuple[float, float], ...] = ()   # mehrere Stücke in zeitlicher Folge; ersetzt anfang und ende
    tempo: float = 1.0                 # aus TEMPO, die Tonhöhe bleibt
    lage: float = 0.5                  # Ort des Ausschnitts: 0 ganz links oder oben, 0.5 Mitte, 1 ganz rechts oder unten
    blende: bool = False               # Bild und Ton am Anfang und Ende des Ergebnisses ein- und ausblenden, je 0,5 s, höchstens ein Drittel
    stimmen: Optional[tuple[int, int]] = None   # Computerton und Mikrofon je 0 bis 150, ersetzt lautstaerke; nur bei Clips mit einzelnen Tonspuren
    quellen: tuple[Path, ...] = ()     # 2 bis 100 Clips in dieser Folge zu einem MP4; daneben zählen nur Ordner, Stamm, Qualität, Größe und Wasserzeichen
    wasserzeichen: bool = False        # „made with Clipsel“ unten links; nur in Videos, die groß genug sind, dann wird nie nur kopiert
    eigen: tuple[tuple[float, int, Optional[tuple[float, float, float]]], ...] = ()   # je Stück Tempo aus TEMPO, Lautstärke 0 bis 150 in Fünferschritten, Zoom (x, y, Faktor) oder None; leer oder so viele wie stuecke (ohne stuecke eines)
    texte: tuple[ebenen.Text, ...] = ()   # fertig gemalte Texte über dem Bild, Zeiten in der Quelle; gilt auch für `halte_fest` (dort ohne Zeiten), Tonformate übergehen sie
    mit_egal: bool = True              # nur für den Satz, wenn die Höchstgröße nicht reicht: Gibt es dort die Wahl „Egal“?

def lies(pfad: Path) -> Optional[dict]   # {art: "video"/"ton", dauer (s), breite, hoehe, ton: bool, video_codec, ton_codec}; None = nicht lesbar
class Umwandler:
    def __init__(self, melde: Callable[[str, dict], None]) -> None   # aus fremdem Thread
    def starte(self, auftrag: Auftrag, vorn: bool = False) -> None    # reiht ein, einer nach dem anderen; vorn: vor alle, die noch warten
    def halte_fest(self, auftrag: Auftrag) -> None   # das Bild bei `anfang` als PNG, sofort und neben einem laufenden Auftrag
    def brich_ab(self, id: str) -> None           # auch wartende
    def beende(self) -> None                      # bricht alles ab, wartet, hinterlässt keine halben Dateien
```

`melde`: `("laeuft", {id, anteil 0..1})` gleich zu Beginn mit 0, dann höchstens viermal je Sekunde, am Schluss genau eines von `("fertig", {id, pfad})`,
`("gescheitert", {id, text, quellen})` (`Satz`, noch deutsch; `quellen`: die Dateien des Auftrags), `("abgebrochen", {id})`.

Nennt eine Datei ihre Länge nicht, sucht `_suche_dauer` das Ende mit einem Sprung dahinter, statt alles zu lesen. Bleibt sie unbekannt, ist `dauer` 0
und die Datei trotzdem lesbar.

Matroska und WebM nennen als Länge das Ende. `prozess.ohne_beginn` zieht dort die Startzeit ab, wenn sie negativ ist oder mindestens eine Sekunde.

Mit Höchstgröße ist ein Ergebnis nie größer als `groesse`. Eine Quelle, die schon passt und nicht geändert wird, wird nur kopiert.
Sonst folgt aus Dauer und Grenze die Bitrate, aus ihr Maß und Bildrate (`_plane`). `libx264` und `libvpx-vp9` laufen in zwei Durchgängen,
die Grafikkarte (NVENC, AMF oder Quick Sync) in einem. Danach wird gemessen und notfalls kleiner wiederholt: höchstens zweimal die Karte (nach einem Fehler gar nicht mehr), dreimal der Prozessor. Der Anteil läuft
dabei nie zurück. Bitraten unter 100 kbit/s lehnt der Umwandler ab; `App.groessenSatz` in `kern.js` sagt es mit demselben Satz vorher.

Bei mehreren Stücken oder einem anderen Tempo baut `_fuege` die Filter davor (`vor_video`, `vor_ton` in `info`), `_spur` setzt sie vor die
Filter des Formats. Jedes Bild und jeder Abtastwert bekommt seine neue Zeit ausgerechnet, Bild und Ton getrennt. Ein Stück beginnt mit dem Bild,
das dort schon zu sehen war (`_sichtbar_seit`), der Ton blendet an jeder Schnittstelle 5 ms aus und ein. Lücken über 10 Sekunden überspringt eine
eigene Eingabe, höchstens vier. `laenge` ist überall die Länge des Ergebnisses. Kopiert wird dann nie.

`eigen` geht immer durch `_fuege` und zählt zusätzlich zu `tempo` und `lautstaerke` (malgenommen, das Tempo also 0,25 bis 4). Die Bildrate richtet sich
nach dem schnellsten Stück. Jedes Stück bekommt eigenes `atempo`, über 2 und unter 0,5 mehrere hintereinander. `atempo` gibt den Ton zu früh aus und behält
am Ende etwas für sich, deshalb nimmt `_tonstueck` vorn `_ATEMPO_FRUEH` × Tempo und hinten `_ATEMPO_KURZ` mehr aus der Quelle und schneidet danach auf die
genaue Länge. Den Zoom macht `_vergroessert` mit `zoompan` gleich nach dem Ausschnitt, vor Text und Wasserzeichen; das Maß bleibt. x und y (0 bis 1) nennen
den Punkt, der beim Zoomen stehen bleibt, wie `transform-origin` in der Vorschau: 0 ist der linke oder obere Rand, 1 der rechte oder untere. Gewechselt wird
nach Bildnummern, gerundet wie `fps`. Bei `halte_fest` zählt nur der Zoom des ersten Eintrags.

Auch `blende` geht durch `_fuege`: Eine feste Bildrate sorgt dafür, dass selbst ein stehendes Bild blendet. Den Ton blendet das Ende von `vor_ton`, das Bild
der letzte Filter in `_bildfilter`, weil erst dort die Bildrate des Ergebnisses feststeht. Das erste und das letzte Bild sind ganz schwarz.

Auch ein einfacher Schnitt geht durch `_fuege`, wenn an einer seiner Grenzen ein Bild länger steht (`_steht`, nur bei variabler Bildrate). Hat der Abschnitt
kein Bild oder ein Tonformat dort keinen Ton, scheitert der Auftrag mit einem Satz dazu, statt eine leere Datei abzuliefern. Fehlt nur der Ton zum Bild,
entsteht der Clip ohne ihn.

Endet das Bild mehr als 0,05 Sekunden vor dem Ton (`_bild_endet_frueh`), geht der Auftrag ebenfalls durch `_fuege`, und das letzte Bild steht bis zum Ende.
Das gilt auch, wenn der Schnitt erst dahinter beginnt. Nur eine bloße Kopie bleibt, wie sie ist. Ergebnisse von weniger als zwei Bildern runden auf (`_fps`), sonst wären sie leer.

Beginnt das Bild erst nach dem Anfang des Schnitts (`_beginnt_spaeter`), geht der Auftrag auch durch `_fuege` und liest die Datei von vorn: FFmpeg spränge sonst
gleich zum ersten Bild, und der Ton davor fehlte. „Kein Bild“ heißt, dass der ganze Abschnitt vor dem ersten Bild liegt. Beginnt der Ton später als das Bild,
bekommt AVI Stille davor, die anderen Formate merken sich den Abstand.

Sonst steht die Länge des Schnitts in `info["bis"]`, und `trim`/`atrim` schneiden dort ab: „-t“ zählt je Spur erst ab ihrem ersten Bild oder Ton. Quellen
mit wechselnder Bildrate (`wechselnd`) werden ohne B-Bilder kodiert, wenn am Ende einzelne Bilder
lange stehen (`_lueckig`), sonst stimmt die Länge in MP4 und MOV nicht, und die letzten Bilder fehlen.

Surround mischt `_tonteil` in Kommazahlen auf zwei Spuren und begrenzt danach, für eine einzige Spur nimmt es die Mitte aus beiden. WAV
behält alle Kanäle, FLAC bis zu acht. Was FFmpeg nicht selbst auf Stereo mischt (etwa `FL+FC`, `SL+SR`, Ambisonics oder neun Kanäle ohne Angabe), beschreibt
`_mischung` als `pan`. `_plaetze` gibt den Kanälen vorher übliche Namen, sonst nimmt FFmpeg sie nicht an.

In einem Transport- oder Programmstrom (`strom` in `info`) landet FFmpeg nach `-ss` irgendwo, nicht beim Schlüsselbild davor. `_sprung` sucht deshalb die
Stelle, von der an das gewünschte Bild wirklich kommt, und Schnitte gehen dort immer durch `_fuege`. Bis FFmpeg 6 liest `_mitlesen` die nicht
gebrauchte Spur mit, sonst liegt es nach dem Sprung oft um den Beginn des Stroms daneben. In 7.1 und 9.0.2 ist das behoben, und 7.1 stürzt am Mitlesen oft ab.

Verschieben lässt sich ein Ausschnitt immer nur in einer Richtung, in der anderen füllt er das Bild. `_zuschnitt` und `spielraum` in `bearbeiten.js`
rechnen das gleich. In der Mitte bekommt `crop` keine Stelle genannt, sonst eine gerade.

Mehrere Clips (`quellen`) fügt `_verbinde` zusammen, `verbinden.py` rechnet dafür Maß, Bildrate, Filter und Zeiten aus. Von jedem Clip liest
FFmpeg zuerst alle Bildpakete (`-c copy -f framecrc`). Unverändert bleiben die Bilder nur, wenn alles davon zutrifft: H.264 in 8 Bit und SDR, gleiche
Zeitbasis und gleiche Encoder-Angaben (SPS und PPS), jeder Clip beginnt mit einem IDR-Bild, und die Dekodierzeiten steigen auch über jede Naht hinweg.
Sonst kodiert ein einziger Encoder jeden Clip für sich auf gleiches Maß, feste Rate und BT.709; scheitert er, macht der nächste alle noch
einmal. Maßgeblich ist das Seitenverhältnis mit der meisten Spielzeit, davon das größte Maß, und die höchste Bildrate bis 120. Der Ton wird
in jedem Fall eine einzige lange PCM-Spur, je Clip auf den Abtastwert so lang wie sein Bild, und erst zuletzt zu AAC. Am Ende werden die Pakete nachgezählt.
Mit Höchstgröße geht das Ergebnis danach noch durch `_begrenze`. Zwischendateien liegen in einem Ordner `.….teil` neben dem Ergebnis.

## Wasserzeichen (`wasserzeichen.py`)

```python
EINGABE                                                       # Optionen für FFmpeg, die das Bild als weitere Eingabe lesen
def lage(breite: int, hoehe: int) -> Optional[tuple[int, int, int, int]]   # Breite, Höhe, x, y im fertigen Bild; None: es entfällt
def filter_dazu(eingabe, breite, hoehe, rgb=False) -> str     # gehört ohne Komma hinter den Filter, dessen Bild dieses Maß hat; leer: es entfällt
```

`_mit_zeichen` hängt die Eingabe als letzte an und merkt sich ihre Nummer in `info["zeichen"]`. Zwei Eingaben gehen nur in einem ganzen Graphen, deshalb
steht dann immer etwas in `vor_video`. `_bildfilter` setzt das Zeichen ein, sobald das Maß des Ergebnisses feststeht, vor der Blende. Beim Zusammenfügen
macht das `verbinden.bildfilter`, mit Höchstgröße erst `_begrenze`. `zeichneZeichen` in `bearbeiten.js` rechnet für die Vorschau dasselbe wie `lage`.

## Text im Bild (`ebenen.py`)

```python
MEISTE, GROESSTES, LAENGSTE_SEITE = 8, 1 << 20, 4096          # Texte je Clip, Bytes je PNG, Bildpunkte; dieselben Zahlen in ui/ebenen.js
class Text: bild: bytes; x, y, breite: float; von, bis: float # PNG, linke obere Ecke und Breite als Anteil am fertigen Bild, Sekunden
def lies(roh) -> Optional[tuple[Text, ...]]                   # aus der Nachricht der Seite; None: etwas daran stimmt nicht
def im_ergebnis(texte, stuecke: [(von, bis, tempo), …]) -> tuple[Text, ...]   # Zeiten der Quelle in die des Ergebnisses
def eingabe(datei) -> list[str]                               # Optionen für FFmpeg
def filter_dazu(texte, erste, breite, hoehe, rgb=False, matrix="", immer=False) -> str   # wie in wasserzeichen.py; `erste`: Nummer der ersten Eingabe
```

Die Seite malt, Python prüft und legt darüber. `_mit_texten` schreibt die PNG in einen eigenen Ordner `.….teil` neben dem Ergebnis, hängt sie als Eingaben an und
löscht ihn in jedem Fall wieder; er gehört nur dem eigenen Konto. Ein PNG muss aus genau einem Bild bestehen und wird nie höher gezogen als das Video. `_bildfilter` setzt sie in das fertige, schon verkleinerte Bild ein, unter dem Wasserzeichen und vor der Blende. Ein Auftrag mit Text
geht immer durch `_fuege`, denn in einem stehenden Bild kämen und gingen Texte sonst erst mit dem nächsten.

## Einzelne Tonspuren (`tonspuren.py`)

```python
NAMEN                                                         # Alles zusammen, Computerton, Mikrofon: so heißen und so liegen die Spuren
def benenne() -> list[str]                                    # Optionen für FFmpeg, die sie in die Datei schreiben
def sind_einzeln(namen: Sequence[Collection[str]]) -> bool    # die Namen jeder Tonspur einer Datei; kennt beide Sprachen
```

Sind `ton` und `mikrofon` beide an (`aufnahme.einzelspuren`), schreibt FFmpeg drei Tonspuren: vorn die
fertige Mischung, dahinter Computerton und Mikrofon. `aufnahme.tonteil` baut sie für beide Systeme aus demselben Mischer mit verschiedenen
Gewichten, deshalb haben sie auf den Abtastwert dieselben Zeiten. Ein Ton allein gibt eine Spur; wer einen Ton ein- oder ausschaltet, wechselt `tonart` und Sorte.
Mit der Einstellung `rauschfilter` bekommt `tonteil` in `rein` einen Filter für das Mikrofon, der seine Verzögerung selbst ausgleicht. Beide Systeme holen ihn aus `aufnahme.mikrofonfilter`, das vorher probiert, ob er geht. Umschalten braucht ein neues FFmpeg (`_ARTFELDER` im Motor), die Sorte bleibt gleich.
`zusammenfuegen` zählt die Spuren im ersten Stück (`zaehle_ton`), also auch bei einer geretteten Aufnahme, und gibt ihnen Namen.

Der Umwandler nimmt immer nur die erste Spur, es sei denn, `stimmen` steht im Auftrag: Dann mischt `_tonquelle` die beiden anderen neu und begrenzt
das Ergebnis. (100, 100) ist die fertige Mischung, (0, 0) ist ohne Ton. Jedes Ergebnis hat eine Tonspur ohne Namen. Dateien, deren drei Spuren
anders heißen, behandelt er wie jede andere; ein Auftrag mit `stimmen` scheitert dort.

## Werkbank (`werkbank.py`, ohne GTK)

Hält die Dateiliste der Seite „Umwandeln“, den laufenden Schnitt und das laufende Zusammenfügen, prüft alles, was die Seite schickt, und gibt es an den
Umwandler. Pfade nimmt sie nur aus dem Dateidialog, vom Hineinziehen oder aus dem Clip-Ordner. Ergebnisse landen neben dem
Original, wenn dort nicht geschrieben werden darf, im Clip-Ordner (dann ist `woanders` true, und die Seite nennt den Ort); Bearbeitetes immer im Clip-Ordner als „Name (bearbeitet)“,
Zusammengefügtes dort als „Name des ersten Clips (zusammengefügt)“, Standbilder als „Name (Bild).png“, auf Englisch „(edited)“, „(joined)“ und „(picture)“. Die Liste der Clips zeigt nur Videos, PNG-Dateien tauchen dort nicht auf. `laufende()` nennt je laufendem oder wartendem Auftrag einen Satz, ebenso `Kleinkopie.laufende()`.

## Klein kopieren (`kleinkopie.py`, Hauptthread)

```python
class Kleinkopie:
    def __init__(self, umwandler, ordner, einstellungen, ablage, sende, toast, fenster) -> None   # fenster(text, clip): nur das kleine Fenster
    def kopiere(self, pfad: Path) -> bool         # Clip aus dem Clip-Ordner: gleich kopieren oder erst verkleinern; False: nicht mehr lesbar
    def brich_ab(self) -> None                    # auch: eine fertige oder gescheiterte Zeile ausblenden
    def ereignis(self, art: str, daten: dict) -> None   # Meldungen des Umwandlers, fremde überhört es
    def in_arbeit(self, pfad: Path) -> bool
    def laufende(self) -> list[str]
    def umbenannt(self, alt: Path, neu: Path) -> None
    def geloescht(self, pfad: Path) -> None
    def vergiss(self, pfad: Path, s: os.stat_result) -> None   # Clip ist gelöscht, seine Fassungen gehen mit; aus jedem Thread
    def raeume(self) -> None
```

Löscht nur in `pfade.klein()`, und zwar nur in Fächern, deren Name eine Prüfsumme ist, und darin nur Dateien, deren Name zu dieser Prüfsumme passt. Verknüpfungen folgt es nie.

## Speicherplatz (`speicherplatz.py`, ein eigener Thread)

```python
class Platzwache:
    def __init__(self, clips, puffer, melde, gewarnt=False) -> None   # clips() nennt den Clip-Ordner, melde(stand, warnung) kommt aus dem Thread
    def starte(self) -> None
    def schau(self) -> None                      # jetzt gleich, sonst alle fünf Minuten, bei laufender Aufnahme alle zehn Sekunden
    def setze_aufnahme(self, an: bool) -> None   # dann zählt mit, was die Aufnahme am Ende noch einmal bei den Clips braucht
    def beende(self) -> None
```

```python
def antwortet(ordner: Path, geduld: float, schreibend=False) -> bool   # False: Das Laufwerk schweigt; der einzige Weg, im Hauptthread danach zu fragen
def kennung(ordner: Path) -> str                             # auf welchem Laufwerk der Ordner liegt oder entstünde
def fehlt(ordner: Path, gesehen: str) -> bool                # er läge jetzt auf einem anderen Laufwerk als bisher
def verlange(ordner: Path, gesehen: str, geduld: float) -> None   # OSError, wenn eines von beidem zutrifft
def beschreibbar(ordner: Path) -> bool                       # legt ihn an und probiert es aus
```

Der Stand aus `melde` enthält außer dem, was die Seite bekommt, `gewarnt` und, solange im Clip-Ordner etwas liegt, `gesehen` für `ordner_gesehen`.

Unter 5 GB kommt einmal eine Meldung, auch über einen Neustart hinweg. Erst wenn wieder mehr als 8 GB frei waren, zählt ein neuer Engpass. Gelöscht wird nie etwas.

## Suche nach Updates (`update.py`, `windows/netz.py`)

| Aufruf | Wirkung |
|---|---|
| `suche(adresse=API, frist=FRIST) -> (zustand, version)` | eine GET-Anfrage mit `User-Agent: Clipsel` und `Accept`, sonst nichts; `zustand` wie in `stand.update`. Wartet höchstens `frist` Sekunden, also nie im Hauptthread. Liest höchstens `GROESSE` Bytes, folgt Weiterleitungen nur auf https und nimmt aus der Antwort nur `tag_name` (`vX.Y.Z` oder `X.Y.Z`), unter Windows dazu die Namen in `assets` |
| `oeffne_seite() -> bool` | öffnet `SEITE` im Browser des Systems |
| `FUER_WINDOWS` | Namen der Dateien für Windows. Hat eine neuere Version keine davon, ist der Zustand dort `woanders` |
| `netz.hole(adresse, kopf, frist, groesse) -> (status, inhalt)` | dieselbe Anfrage mit WinHTTP; nur `update.py` ruft es. Wirft `TimeoutError`, `ValueError` bei Unverständlichem und sonst `OSError` |

Nur `Ablauf.nachricht` ruft die Suche, auf `update_suchen`. `update.py` ist die einzige Datei mit Internetadressen, `make check` lässt nur deren zwei Zeilen zu.

## Deinstallieren (`deinstallieren.py`, `windows/deinstallieren.py`)

Unter Linux, nur aus dem .deb:

| | |
|---|---|
| `BEFEHL` | der einzige Befehl, fest und mit ganzen Pfaden; nichts von der Seite gelangt hinein |
| `moeglich() -> bool` | nur, wenn dieses Programm in `ORT` liegt: Aus einem bloß entpackten Paket träfe der Befehl das installierte. Nie mit `CLIPSEL_ORDNER` |
| `entferne() -> str` | wartet auf Passwort und apt, also nie im Hauptthread: „weg“, „abgebrochen“, „verboten“, „fehlt“ (kein `pkexec`) oder „gescheitert“. „weg“ heißt, dass es die Programmdateien nicht mehr gibt; der Rückgabewert von apt entscheidet das nicht |
| `ungespeichert(puffer) -> {(zeit, art): {Ordner}}` | Clips und Aufnahmen, deren Marken noch im Puffer liegen |
| `raeume_zwischendaten(clipordner, klein)`, `raeume_einstellungen(clipordner) -> bool` | erst nach „weg“ |
| `Deinstallation(ablauf)` | führt `stand.deinstallieren`; `Programm` reicht ihr alle Nachrichten der Seite weiter |

Unter Windows, nur nach `Clipsel-Setup.exe`:

| | |
|---|---|
| `moeglich() -> bool` | nur, wenn die Registrierung den eigenen Ordner nennt und `Deinstallieren.exe` darin liegt. Nie mit `CLIPSEL_ORDNER` |
| `oeffne() -> bool` | startet `Deinstallieren.exe` ohne Angaben, nie im Hauptthread |
| `Deinstallation(ablauf)` | dieselbe Rückfrage, in `frage` mit `setup: true`; danach gleich wieder `bereit` oder `fehler` ohne `befehl`. Gelöscht wird nichts, `einstellungen` gilt hier nicht |

`Ablauf.beende(zuletzt)` ruft `zuletzt` im Thread des Beendens, wenn Motor, Umwandler und Bibliothek nichts mehr schreiben; es ruft selbst `verlasse`.

## Clips verwalten (`verwalten.py`, `papierkorb.py`)

```python
class Hindernis(Exception)                                   # Satz für den Nutzer, schon übersetzt; der Clip ist unverändert
class Abgelehnt(Hindernis)                                   # der Nutzer hat Nein gesagt: bei mehreren Clips gilt das auch für die übrigen
def benenne_um(pfad: Path, name: str) -> Path                # verwalten.py; überschreibt nie, wartet unter Windows kurz auf eine offene Datei
def wirf_weg(pfad: Path[, hwnd]) -> bool                     # papierkorb.py je System; False: Windows hat gefragt und endgültig gelöscht
```

Wie lang ein Name sein darf, fragen `benenne_um` und `kuerze` je Ordner nach (`PC_NAME_MAX`, höchstens 255; unter Windows immer 255).

Beide laufen nie im Hauptthread: das Umbenennen im Thread der Bibliothek, der Papierkorb in einem eigenen, weil Windows etwas fragen kann.
`Ablauf` lässt nur Clips aus dem Clip-Ordner zu, mit denen gerade kein Auftrag arbeitet. Die Seite gibt das Video vor beiden Nachrichten frei.

## Hauptfenster (`hauptfenster.py`) und Seite (`ui/`)

```python
class Seitenpost:                                # gemeinsam.py: der Austausch mit der Seite, für beide Systeme
    def sende(self, nachricht: dict) -> None     # vor dem Laden gesammelt, danach sofort
class Hauptfenster(Seitenpost):
    def __init__(self, bei_nachricht: Callable[[str, dict], None]) -> None
    def zeige(self) -> None                      # Schließen versteckt nur; lädt die Seite, wenn sie ruht; war das Fenster zu, meldet es `gezeigt`
    def ziehe(self, pfade: Sequence[Path]) -> None   # übernimmt einen Zug, den die Seite begonnen hat; danach geht immer `gezogen` an die Seite
```

Unter Linux lädt die Seite erst beim ersten `zeige()`. Ist das Fenster `RUHE` Sekunden (10 Minuten) zu, endet der Webprozess; Fenster und Sicht bleiben. Vorher bekommt die Seite das Ereignis `merken`: `bearbeiten.js` legt den offenen Schnitt ab, und Python trägt `sessionStorage['schnitte']` selbst in die neu geladene Seite. Solange sie ruht, fällt jede Nachricht an sie weg (den Stand bringt `bereit`), und `Hauptfenster` meldet selbst `tasten_pause` und `einstellungen_offen` mit `an: false`. Die Seite beginnt danach bei den Clips; was sie sonst nur im Speicher hält, etwa das Format bei „Dateien“ oder die Suche, ist wieder wie beim Programmstart.

Die Seite kommt über `file://` (klassische Skripte, keine Module, kein Server). Eine CSP verbietet alles außer `file:`. Fremde Texte nur über `textContent`.

Die Sprache steht im Anhang der Adresse: `index.html#de` oder `index.html#en`, ohne Anhang Deutsch. Ändert sich nur der Anhang, lädt die Seite sich selbst neu. Sie schickt dann `bereit` und braucht wieder den ganzen Stand, auch `zustand`. Nach einem Wechsel der Einstellung `sprache` („auto“, „de“, „en“) beginnt sie wieder bei den „Einstellungen“; das und die Begrüßung merkt sie sich mit `App.merke(name, wert)` und `App.gemerkt(name)` in `sessionStorage`. Tasten heißen in allen Nachrichten und Einstellungen deutsch, nur `App.taste` zeigt sie übersetzt.

Seite → Python, `App.senden(typ, daten)`:

| typ | Daten |
|---|---|
| `bereit`, `clip`, `aufnahme`, `ordner_oeffnen`, `ordner_waehlen`, `bereich_waehlen` | – |
| `beenden` | – (der Nutzer will beenden: Läuft oder wartet ein Auftrag, kommt erst `stand.beenden`, sonst endet das Programm sofort. Signale, Abmelden und das Installationsprogramm rufen `Ablauf.beende` und fragen nie) |
| `info` | – (die „Einstellungen“ gehen auf: Python sammelt die Angaben und schickt `stand.info`) |
| `info_kopieren` | – (die gesammelten Angaben als Text in die Zwischenablage; was darin steht, bestimmt nur Python, `info.py`) |
| `update_suchen` | – (der Klick auf „Nach Updates suchen“: der einzige Anlass für eine Verbindung; läuft schon eine Suche, passiert nichts) |
| `update_seite` | – (die Download-Seite im Browser öffnen; die Adresse steht fest in `update.py`) |
| `deinstallieren` | – (der Klick auf „Clipsel deinstallieren“, nur in der installierten Fassung; Antwort ist `stand.deinstallieren` mit `frage`. Überall sonst passiert nichts) |
| `deinstallieren_doch` | `{einstellungen}` (true: auch Einstellungen und Sterne löschen, nur unter Linux; gilt nur, solange die Frage steht. Kam inzwischen ein Auftrag dazu, kommt zuerst die Frage noch einmal) |
| `deinstallieren_nicht` | – (schließt die Frage oder die Meldung) |
| `beenden_doch`, `beenden_nicht` | – (Antwort auf `stand.beenden`; `beenden_doch` gilt nur, solange die Frage steht) |
| `pause` | `{an}` |
| `kopieren` | `{pfad}` |
| `klein_kopieren` | `{pfad}` (ein Clip; ist er größer als `klein_groesse`, kommt der Fortschritt als `klein`) |
| `klein_abbrechen` | – (bricht ab oder blendet die Zeile aus) |
| `setze` | `{name, wert}` (nicht für `ordner`, `ordner_gesehen`, `hinweis_gezeigt` und `platz_gewarnt`: Die setzt nur das Programm, `NUR_PROGRAMM` in `gemeinsam.py`) |
| `tasten_pause` | `{an}` |
| `autostart` | `{an}` (Mit Windows starten, unter Linux „Beim Anmelden starten“; danach kommt immer der wahre Stand zurück) |
| `menue` | `{an}` (nur Linux: im Anwendungsmenü anzeigen; danach kommt der wahre Stand zurück) |
| `einstellungen_offen` | `{an}` (die „Einstellungen“ sind zu sehen oder nicht mehr: dann liest Python die Mikrofone neu und misst den Pegel) |
| `dateien_waehlen` | – (Python zeigt den Dateidialog) |
| `fenster` | `{was}`: nur `close` (Strg+W). Bleibt im Fenster und erreicht den Ablauf nicht |
| `zum_umwandeln` | `{pfad}` (ein Clip kommt auf die Liste) |
| `umwandeln` | `{format, qualitaet, groesse, ids}` (`groesse` in MB, 0 = egal; `ids`: die Dateien, die der Knopf meint. Solange passende noch nicht fertig sind, nur diese, sonst alle mit anderem Ziel. Wartende, laufende und Ton bei einem Videoformat lässt Python aus) |
| `datei_abbrechen`, `datei_weg` | `{id}` |
| `schneiden` | `{pfad, anfang, ende, ausschnitt, lautstaerke, format, groesse, kopieren}` (Zahlen in Sekunden, `kopieren`: Ergebnis in die Zwischenablage). Nur wenn benutzt: `stuecke` `[[von, bis], …]`, 2 bis 20, geordnet, zwischen `anfang` und `ende`; `tempo` 0.5, 1.5 oder 2; `lage` 0 bis 1 (Ort des Ausschnitts, 0.5 ist die Mitte); `blende` true; `computer` und `mikrofon` je 0 bis 150, nur bei Clips mit `einzeln`, dann zählen sie statt `lautstaerke`; `eigen` `[[tempo, laut, zoom], …]`, genauso viele wie `stuecke`, die dann immer dabei sind, auch nur eines: `tempo` 0.5, 1, 1.5 oder 2, `laut` 0 bis 150 in Fünferschritten, `zoom` null oder `[x, y, Faktor]` mit x und y 0 bis 1 und Faktor über 1 bis 4. Nachbarn ohne Lücke werden nur eins, wenn ihr `eigen` gleich ist; `texte`, höchstens 8 `{bild, x, y, b, von, bis}`: PNG in Base64 (höchstens 1 MB und 4096 × 4096), linke obere Ecke und Breite als Anteil am fertigen Bild, Zeiten in Sekunden des Originals |
| `standbild` | `{pfad, zeit, ausschnitt}` (das Bild, das bei `zeit` zu sehen ist, als PNG in den Clip-Ordner; Antwort ist ein Toast). `lage` wie bei `schneiden` und `zoom` wie dort in `eigen`, nur wenn benutzt; `texte` wie bei `schneiden`, nur die dort sichtbaren |
| `schnitt_abbrechen` | – |
| `umbenennen` | `{pfad, name}` (Name ohne Endung, die Endung bleibt; Antwort ist `umbenannt`) |
| `stern` | `{pfad, an}` (die Seite zeigt ihn sofort; Antwort ist `stern`, oder ein Toast und die neue Clip-Liste) |
| `loeschen` | `{pfad}` (in den Papierkorb; die Rückfrage hat die Seite schon gestellt) |
| `loeschen_mehrere`, `kopieren_mehrere`, `umwandeln_mehrere` | `{pfade}` (1 bis 5000; was kein Clip aus dem Clip-Ordner ist, bleibt außen vor, danach ein Satz für alle) |
| `ziehen` | `{pfade}` (1 bis 5000; der Nutzer zieht diese Clips gerade aus der Liste. Was kein Clip aus dem Clip-Ordner ist, bleibt außen vor. Antwort ist in jedem Fall `gezogen`) |
| `zusammenfuegen` | `{pfade, groesse}` (2 bis 100 verschiedene Clips in der gewünschten Folge, `groesse` in MB, 0 = egal; der Fortschritt kommt als `verbund`) |
| `zusammenfuegen_abbrechen` | – |
| `welle` | `{pfad}` (der Editor hat diesen Clip geöffnet; Antwort ist `welle`. Ein neuer Clip bricht den vorigen ab; was kein Clip aus dem Clip-Ordner ist, bekommt keine Antwort) |
| `vorschau` | `{pfade}` (alle gerade sichtbaren Clips ohne Bild; ersetzt die vorige Bitte) |

Auf `bereit` bekommt die Seite den ganzen Stand, auch `zustand` und `platz`; das gilt ebenso nach jedem Neuladen. Eine offene `tasten_pause` endet damit.

Fehlt die Datei zu einem `pfad` (im Dateimanager gelöscht), kommt statt der üblichen Antwort der Toast „Diesen Clip gibt es nicht mehr.“ und die neue Clip-Liste, bei `umbenennen` davor `umbenannt` mit `clip: null`. Dasselbe gilt, wenn sie erst während der Arbeit verschwindet. Fehlt nur das Laufwerk des Clip-Ordners, heißt es „Dein Clip-Ordner ist gerade nicht erreichbar.“ und die Liste bleibt stehen, denn eine leere nähme der Seite jeden gemerkten Schnitt (auf `stern` folgt dann `stern` mit dem alten Wert).

Öffnet der Nutzer das geschlossene Fenster wieder, schickt `Hauptfenster` selbst `gezeigt` ohne Felder, und die Liste wird neu gelesen; eine Überwachung des Ordners gibt es nicht. Die Seite darf diesen Typ nicht senden.

Das Menü am Symbol (`windows/leiste.py`) schickt außerdem `bild` ohne Felder (Bild speichern); die Seite darf diesen Typ nicht senden.

Vom Hineinziehen meldet `Hauptfenster` selbst `("dateien", {pfade: [str]})`; die Seite darf diesen Typ nicht senden.

Python → Seite:

| typ | Daten |
|---|---|
| `stand` | nur die geänderten Schlüssel aus der Tabelle darunter |
| `toast` | `{text}` |
| `oeffne` | `{pfad}` (Clip wählen und abspielen) |
| `bearbeite` | `{pfad}` (Clip wählen, ohne abzuspielen) |
| `gehe` | `{seite}`: `clips`, `umwandeln` oder `einstellungen` |
| `gezogen` | – (der Zug ist zu Ende, wie auch immer, oder hat gar nicht begonnen; ist die Maustaste dann noch unten, zählt ihr Loslassen nicht als Klick) |
| `vorschau` | `{pfad, bild}` (Bild fertig; null, wenn es keines gibt) |
| `welle` | `{pfad, werte}` (Tonwelle, siehe oben; leer: kein Ton oder nicht zu lesen. In der Seite das Ereignis `welle` am `document`) |
| `stern` | `{pfad, an}` (gespeichert) |
| `umbenannt` | `{pfad, clip}` (`pfad` ist der alte, `clip` der Clip unter dem neuen Namen oder null, wenn es nicht ging; den Grund nennt ein Toast) |
| `pegel` | `{wert}` (Mikrofon, 0 bis 100, höchstens zehnmal je Sekunde und nur bei Änderung; in der Seite das Ereignis `pegel` am `document`) |

| Schlüssel von `stand` | Inhalt |
|---|---|
| `einstellungen` | alle Werte aus `VORGABEN` |
| `zustand` | die Daten des gleichnamigen Ereignisses vom Motor |
| `clips`, `clips_offen` | die Clip-Liste und dazu die Zahl der noch ungelesenen Dateien |
| `tasten` | `{taste_clip: null oder Satz, taste_aufnahme: …, taste_bild: …, taste_clip2: …}`, nur belegte |
| `monitore` | `[{name, haupt, breite, hoehe}]` |
| `dateien` | `[{id, name, art: "video"/"ton", dauer, bytes, zustand, anteil, text, ergebnis (Pfad oder null), woanders}]`, immer die ganze Liste der Seite „Umwandeln“ |
| `schnitt` | null oder `{pfad, zustand, anteil, text, ergebnis}` |
| `verbund` | das Zusammenfügen: wie `schnitt`, ohne `pfad` |
| `beenden` | null oder `[Satz]`: die Rückfrage vor dem Beenden mit dem, was noch gespeichert wird; null schließt sie |
| `klein` | „Klein kopieren“: null oder `{pfad, name, zustand, anteil, text}`. `fertig` heißt, dass noch jemand auf „Kopieren“ klicken muss (wieder `klein_kopieren`); lag nichts dazwischen, kommt gleich null und ein Toast |
| `info` | null oder `{version, bereit}` für „Angaben kopieren“ unten in den Einstellungen: die Version sofort, `bereit`, sobald die Angaben zum Kopieren da sind |
| `update` | null (noch keine Auskunft, die Seite zeigt dann nichts davon) oder `{zustand, version}` zur Suche nach Updates: `bereit` (noch nicht gesucht), `sucht`, `aktuell`, `neu` und `woanders` (neuer, aber ohne Datei für Windows; nur bei diesen beiden steht in `version` eine Nummer), `leer` (noch nichts veröffentlicht), `offline`, `stumm` (GitHub antwortet nicht oder unverständlich) |
| `deinstallieren` | null (nicht die installierte Fassung, die Seite zeigt dann nichts davon) oder `{zustand}`: `bereit`, `frage` mit `unfertig` (`[Satz]`, was sonst nicht fertig wird) und `saetze` (`[Satz]`, was noch zu sagen ist), dazu unter Windows `setup: true` (kein Haken, kein Passwort, danach fragt das Deinstallationsprogramm), `laeuft` (das System fragt nach dem Passwort, oder apt arbeitet), `weg` (gleich endet das Programm), `fehler` mit `text` und unter Linux `befehl` zum Selbermachen |
| `autostart` | true, false oder null; null heißt nicht verfügbar (Windows aus dem Quelltext, Probe) und blendet die Zeile aus |
| `menue` | wie `autostart`, unter Windows und aus dem .deb immer null. Ist es nicht null, heißt der Schalter darüber „Beim Anmelden starten“ |
| `paket` | true nur aus dem .deb, kommt vor `menue`: Der Schalter heißt dann auch ohne `menue` „Beim Anmelden starten“ |
| `platz` | null oder `{frei, wenig, puffer_frei}`: freie Bytes beim Clip-Ordner (null: nicht zu erfahren), ob das wenig ist, und die freien Bytes beim Puffer, wenn sie auf einem anderen Datenträger knapp sind |
| `mikrofone` | `[{id, name}]` der angeschlossenen Mikrofone oder null, wenn sie nicht gelesen sind oder sich nicht lesen lassen |
| `rauschfilter` | ob „Störgeräusche unterdrücken“ hier geht: true, oder false, dann sagt die Seite es unter dem Schalter. Kommt jedes Mal nach `mikrofone`; vorher fehlt der Schalter |

In `dateien`, `schnitt`, `verbund` und `klein` ist `zustand` eines von `bereit`, `wartet`, `laeuft`, `fertig`, `fehler` und `abgebrochen`, `text` ein Satz in der gewählten Sprache oder "". Fertige Ergebnisse darf die Seite mit `kopieren` in die Zwischenablage legen lassen.

Die Mindestgröße des sichtbaren Fensters ist auf beiden Systemen 640 × 480 (`gemeinsam.mindestmass`), in der Breite höchstens der halbe Arbeitsbereich. Den Rahmen stellt das System.

In der Seite:

| Aufruf | Wirkung |
|---|---|
| `App.stand` | hält alles, was Python geschickt hat |
| `App.beiAenderung((geaendert) => …)` | meldet ein `Set` der geänderten Schlüssel |
| `App.toast(text)` | zeigt eine Meldung |
| `App.waehleTaste(name)` | öffnet die Einstellungen und wartet dort gleich auf die neue Taste; `einstellungen.js` hört dafür auf das Ereignis `taste` am `document` |
| `App.gehe("clips" \| "bearbeiten" \| "umwandeln" \| "einstellungen")` | wechselt die Seite (Ereignis `seite` am `document`) |
| `App.neueAnsicht()` | sagt, dass gerade etwas anderes erschienen ist; der zweite Klick eines Doppelklicks an derselben Stelle gilt dann nicht (`gehe` ruft es selbst) |
| `App.fange(element)` | gibt ihm den Fokus, aber nur, wenn er sonst verloren wäre (sein Element ist verschwunden oder gesperrt) |
| `App.bearbeite(pfad)` | öffnet den Clip zum Bearbeiten (Empfänger: `App.beiBearbeiten(f)`) |
| `App.zumUmwandeln(pfad)` | legt ihn auf die Umwandeln-Liste und wechselt dorthin |
| `App.ziehHinaus(pfade)` | meldet Python den Beginn eines Zugs; bis `gezogen` ist `App.ziehtHinaus()` wahr, Esc gilt nur dem Zug, und Losgelassenes nimmt nur die Seite „Umwandeln“ an |
| `App.beiUmbenannt((alterPfad, clip) => …)` | meldet die Antwort auf `umbenennen`, noch bevor die neue Clip-Liste gezeichnet wird |
| `App.clipleiste` (`clipleiste.js`) | baut Suche, Sortierung, den Filter „Nur Sterne“ (zu sehen ab dem ersten Stern, sein Platz ist immer frei) und die Knöpfe der Auswahl; bei wenigen Clips steht „Auswählen“ in der Titelzeile |
| `App.klein` (`klein.js`) | `kopiere(pfad)` und `hinweis()` für die Knöpfe; die schwebende Zeile mit dem Fortschritt führt es selbst |
| `App.verbinden` (`verbinden.js`) | baut den Dialog zum Zusammenfügen und die Zeile mit dem Fortschritt |

`window.Editor` (`bearbeiten.js`) verbindet den Editor mit `zeitleiste.js`, `stueck.js` und `ebenen.js`. `haken` nimmt Funktionen auf: `zeichnen()` nach jeder Änderung, `zeit(sekunden)`, sooft der Zeiger wandert, `senden(stuecke)` ergibt weitere Felder für `schneiden`, `zu()` gibt beim Schließen die Datei frei. `wahl` rechnet in Zehntelsekunden mit Bruchteilen, `schiebe` rundet eine Grenze auf ganze Millisekunden.

In der Zeitleiste rechnet alles in Prozent von `.spur`; zum Zoomen wird nur `.blatt` breiter. Maßstab, Bilder und Tonwelle entstehen für den sichtbaren Teil und eine Fensterbreite daneben, denn keine Zeichenfläche darf 64 Fenster breit sein. Der Helfer für den Bildstreifen öffnet die Datei erst nach 250 ms Ruhe und gibt sie danach wieder frei.

Karten und Auswahl selbst führt `clips.js`. Ein halb getippter neuer Name übersteht jeden Seitenwechsel: Schließt die Ansicht des Clips, zieht das Feld auf seine Karte um, und öffnet sie sich, wieder zurück.

## Linux und Windows

| Gemeinsam | Linux | Windows (`clipping/windows/`) |
|---|---|---|
| `ablauf.py`: `Ablauf`, der ganze Programmablauf; die Unterklasse ergänzt `im_hauptthread`, `baue_fenster`, `zeige_ordner`, `frage_ordner`, `frage_dateien`, `frage_bereich`, `wirf_weg`, `verlasse` und, wo es sie gibt, den Autostart (`autostart`, `stelle_autostart`) und den Menüeintrag (`menue`, `stelle_menue`) | `programm.py` (GTK) | `programm.py`: dazu DPI, eine Instanz, Protokolldatei, Meldung bei fehlendem WebView2, `leiste.py` und `autostart.py` |
| `motor.py`, `abschnitte.py`, `aufnahme.py` (`kodieren`, `stueckausgabe`), `system.py` wählt `Bildschirm`, `Strom`, `merke_vorn` und `vollbild_vorn` | `strom.py` (x11grab, pulse, SIGINT) | `strom.py` (Bildwege mit Probe, „q“, Job-Objekt), `ton.py` (WASAPI) |
| `flaeche.py`, `gemeinsam.py` (Maße, Rechenteile, `Seitenpost`, `pruefe_nachricht`), `programmname.py` | `bildschirm.py`, `vordergrund.py`, `tasten.py`, `zwischenablage.py`, `papierkorb.py` | gleiche Namen und Methoden |
| `ui/`, `sprache.py`, `englisch.py`, `bibliothek.py`, `sterne.py`, `verwalten.py`, `einstellungen.py`, `pfade.py`, `prozess.py` | `clipfenster.py`, `anzeige.py`, `bereich.py`, `hauptfenster.py` | gleiche Namen, erstes Argument ist die `Schleife`; dazu `schliesse()` auch bei `anzeige.py` und `hauptfenster.py`, `monitore_geaendert()` bei `anzeige.py` und `clipfenster.py` (neue Auflösung, Vergrößerung oder Taskleiste, siehe `schleife.bildschirme_anders`), `hauptfenster.bei_aktiv` und `bei_verstecken`. Beide Hauptfenster haben `lage()` und `bei_lage` für die Marke |

```python
class Bildschirm:                                # je System; gehört dem Thread, der es anlegt
    def monitore(self) -> list[Monitor]
    def quelle(self, art, bereich) -> Optional[Flaeche]    # die aufzunehmende Fläche; None, wenn es sie gerade nicht gibt
    def gibt_es(self, alt) -> bool                         # ist das aufgenommene Fenster noch offen? (Linux: immer ja)
    def wieder(self, alt) -> Optional[Flaeche]             # dasselbe Fenster noch einmal, None, solange es nicht zu sehen ist
def vollbild_vorn(schirm, art, bereich, fenster=None) -> bool   # vordergrund.py je System: Ist auf dem Bildschirm dieser Quelle zuoberst ein Vollbild zu sehen?
                                                 # Der Fokus darf woanders liegen, nur bei „Aktives Fenster“ nicht; `fenster` ist dort die aufgenommene Fläche. Im Thread von `schirm`
class Signalton:                                 # signalton.py, für beide Systeme
    def spiele(self, name) -> None                         # "gespeichert" oder "fehler", kehrt sofort zurück
class Leiste:                                    # windows/leiste.py, Symbol neben der Uhr
    def __init__(self, schleife, symbol, laenge, bei_oeffnen, bei_nachricht) -> None   # bei_nachricht wie von der Seite
    def zeige(self) -> None                                # legt es an, bei Fehlschlag später wieder
    def setze(self, zustand: dict) -> None                 # Daten des Ereignisses `zustand`
    def hinweis(self, text: str) -> bool                   # Benachrichtigung; False, wenn kein Symbol da ist
    def beende(self) -> None                               # „wird beendet …“, nimmt nichts mehr an
    def schliesse(self) -> None                            # entfernt es
def stand() -> Optional[bool]                    # windows/autostart.py, fragt die Registrierung
def stelle(an: bool) -> bool                     # False, wenn danach nicht gilt, was gewünscht war
def melde_neustart_an() -> None                  # Windows startet Clipsel wieder, wenn ein Installationsprogramm es geschlossen hat
def melde_neustart_ab() -> None                  # beim Beenden
class Strom:                                     # gehört dem Motor-Thread
    def starte(self, e, flaeche, ordner) -> Popen          # OSError, wenn FFmpeg nicht startet
    def stoppe(self, prozess, geduld=5.0) -> None          # auch nach einem Absturz: gibt den Ton frei
    def kuerze_meldungen(self) -> None                     # jede Sekunde: hält `ffmpeg.log` klein
    def halte_gleichlauf(self) -> None                     # jede Sekunde: Windows mit `gdigrab`, wenn die Computeruhr langsam nachgestellt wird
    def gescheitert(self, lief, code, meldung) -> str      # nach `lief` guten Sekunden geendet oder hängend (code None): vielleicht nächster Bildweg
                                                           # oder ohne den fehlenden Ton weiter; zurück kommt ein Satz für den Nutzer oder ""
    def nimm_besseren(self) -> bool                        # nur außerhalb einer Aufnahme fragen; True: neu starten, ein besserer Encoder oder der Ton geht wieder
    def hoerbar(self, e) -> Mapping                        # e ohne den Ton, den es gerade nicht gibt (Windows: e, dort kommt Stille)
    def ton_weg(self) -> bool                              # eben brach eine Tonquelle ab oder das Mikrofon ist abgezogen: neu starten (Windows: nie)
    def neuer_ausfall(self) -> str                         # nach `starte` und in jeder Runde: Satz, wenn das Mikrofon fehlt, je Ausfall einmal (Windows: nach `AUSFALL_NACH`)
    def nach_computeruhr(self, begonnen) -> bool           # stempelt FFmpeg gerade mit der Uhr, die sich umstellen lässt?
    def gesperrt(self) -> bool                             # Sperrbildschirm oder UAC-Abfrage: jetzt nichts starten
    def umgeschaltet(self, meldung) -> bool                # sagt FFmpeg damit, dass Windows ihm den Bildschirm wegnahm? (Linux: nie)
    def bild_ruht(self, flaeche, begonnen) -> bool         # es kommt nichts, weil sich nichts bewegt; begonnen: es gab schon ein Bild
    def sorte(self) -> str                                 # Encoder des laufenden FFmpeg: Nur Gleiches passt in eine Datei
    def von_vorn(self) -> None                             # neue Einstellungen
    def tonart(self, e) -> tuple                           # was am Ton ein neues FFmpeg braucht; der Motor vergleicht es
    def stelle_ton(self, e) -> None                        # der Rest, sofort; unter Windows Lautstärken und Mikrofon
def mikrofone() -> Optional[list[dict]]          # ton.py je System, dauert: nie im Hauptthread
class Pegelmesser:                               # ton.py je System, eigener Mitschnitt neben der Aufnahme
    def __init__(self, geraet, melde) -> None              # melde(Spitze 0..1) aus fremdem Thread
    def beende(self) -> None                               # kehrt sofort zurück
class Tonquelle:                                 # windows/ton.py, je Quelle ein Thread am Gerät und einer an der Pipe
    def __init__(self, art, beginn, geraet, prozent) -> None   # beginn auf der Uhr `ton.uhr()`; `name` ist die Pipe für FFmpeg
    def stelle(self, geraet, prozent) -> None              # im laufenden Strom
    def versetze(self, sekunden) -> None                   # so weit geht die Uhr, nach der das Bild zählt, inzwischen vor
    def beende(self) -> None                               # erst nach dem Ende von FFmpeg
```

```python
def ziehe(pfade, abgebrochen=…) -> None          # windows/ziehen.py, im Fensterthread; kehrt nach dem Loslassen zurück, Nachrichten laufen weiter
def datenobjekt(pfade) -> ComObjekt              # IDataObject mit CF_HDROP und „Preferred DropEffect“, dazu IDataObjectAsyncCapability
def zugquelle(abgebrochen=…, entschieden=…) -> ComObjekt   # IDropSource: Loslassen legt ab, Esc oder `abgebrochen()` bricht ab, `entschieden()` läuft am Ende
```

`windows/fensterlage.py` merkt sich Lage und Maße des Hauptfensters in `%LOCALAPPDATA%\clipsel\fenster.json` (`pfade.fensterlage()`), eine Sekunde nach dem letzten Verschieben und beim Schließen. `passe_ein(lage, schirme)` rechnet sie auf die Bildschirme von jetzt um. Maximiert stehen dort die Maße von vorher. `rand` ist der unsichtbare Rahmen (`DWMWA_EXTENDED_FRAME_BOUNDS`): Um ihn darf das Fenster über den Arbeitsbereich ragen, wie Windows es beim Andocken macht.

`windows/taskleiste.py` gibt Prozess und Hauptfenster die Kennung `KENNUNG` aus `clipping/__init__.py`, im fertigen Paket auch Befehl, Name und Symbol zum Anheften. `tools/clipsel.nsi` schreibt dieselbe Kennung in seine Verknüpfungen.

Mit `--leise` startet Clipsel ohne Hauptfenster (`Ablauf.starte(leise=True)`); der Autostart beider Systeme benutzt es. Ein zweiter Start mit `--leise` tut nichts, ein normaler zeigt das Fenster des ersten.

Bei „Aktives Fenster“ zählen unter Windows weder eigene Fenster noch Desktop, Taskleiste, Alt+Tab, Startmenü, Suche und Info-Center (`_gehoert_zu_windows` in `windows/bildschirm.py`): Solange das letzte fremde Fenster zu sehen ist, bleibt es die Quelle.

Bild und Ton hängen unter Windows an derselben Null: Abtastwert n des Tons gehört zu `beginn + n / 48000`, das erste Bild bekommt über `setpts` seine Zeit seit `beginn`.

Ein gewähltes Mikrofon (`mikrofon_geraet`, eine Kennung des Systems) gilt, solange es angeschlossen ist, sonst das Standardgerät. Unter Windows prüft `Geraetewahl` das jede Sekunde, unter Linux der Start von FFmpeg. Ist dort das Standardgerät nur der Mitschnitt einer Ausgabe, gilt das Mikrofon als nicht erreichbar. Die Lautstärke rechnet unter Windows `tonrechnen.Verstaerker`, unter Linux FFmpeg. Bei 100 Prozent wird nichts gerechnet; was übersteuern würde, wird kurz leiser statt abgeschnitten.

# Eine Version veröffentlichen

Checkliste für jede Version, für Linux und Windows. `X.Y.Z` ist die neue Version, zum Beispiel `0.15.0`.

## Nur vor der ersten Veröffentlichung

- [ ] Entschieden, ob die Geschichte von Git so öffentlich werden darf: Autoren, Mailadressen, Commit-Nachrichten, alte Dateien und alle Zweige auf GitHub.
- [ ] Der Standardzweig auf GitHub zeigt den Stand, der veröffentlicht wird (`git clone` in der README holt ihn). Die README dort verweist auf den Download, deshalb folgt das Release gleich danach.
- [ ] Das Repository ist öffentlich.
- [ ] Unter „Settings“ ist „Private vulnerability reporting“ eingeschaltet, sonst führt die Anleitung in [SECURITY.md](../SECURITY.md) ins Leere.

## Vorbereiten

- [ ] Version in `clipping/__init__.py` auf `X.Y.Z` setzen.
- [ ] In `CHANGELOG.md` aus „Noch ohne Version“ die Überschrift `## X.Y.Z (JJJJ-MM-TT)` machen.
- [ ] Die direkten Links auf `.deb` und `Clipsel-Setup.exe` (oben und jeweils Schritt 1 beim Installieren) und der Dateiname des `.deb` in `README.md` und `README.en.md` und die Beispielversion in `.github/ISSUE_TEMPLATE/fehler.yml` nachziehen.
- [ ] Bilder in `bilder/` zeigen die jetzige Oberfläche. Kopfbild, Vorschaubild (`teilen.png`, für „Social preview“ in den Einstellungen des Repositorys) und Knöpfe zeichnet `bilder/quelle/zeichne.sh`.
- [ ] Die Angabe zur Grenze von Discord in der README stimmt noch.
- [ ] `make check` läuft ohne Fehler, übersprungene Tests ansehen.
- [ ] Commit, hochladen und warten, bis die Läufe unter Linux (Ubuntu und Debian 13) und Windows auf GitHub grün sind.

## Paket bauen

`ZIEL` ist ein Ordner außerhalb des Repositorys. Gebaut wird aus dem Commit, der den Tag bekommt, ohne eigene Änderungen daneben.

```sh
python3 tools/linux_paket.py ZIEL
dpkg-deb -I ZIEL/clipsel_X.Y.Z_all.deb
dpkg-deb -c ZIEL/clipsel_X.Y.Z_all.deb
```

`Clipsel-Setup.exe` und `Clipsel-Windows.zip` entstehen wie in [ENTWICKLUNG.md](ENTWICKLUNG.md) unter „Windows-Paket bauen“, aus demselben Commit. Erst wenn alle drei in `ZIEL` liegen, kommen die Prüfsummen:

```sh
cd ZIEL && sha256sum clipsel_X.Y.Z_all.deb Clipsel-Setup.exe Clipsel-Windows.zip > SHA256SUMS.txt
```

- [ ] Version und Abhängigkeiten stimmen, im `.deb` liegen keine fremden Programme, in keinem Paket etwas Privates.

## Auf echtem Linux testen

Mit genau der Datei, die hochgeladen wird, in einer X11-Sitzung.

- [ ] `sudo apt install ./clipsel_X.Y.Z_all.deb` läuft durch, Clipsel steht im Anwendungsmenü und startet.
- [ ] Über eine ältere Version installiert, während Clipsel läuft: nichts geht verloren, nach dem Neustart steht unten in den Einstellungen `X.Y.Z`.
- [ ] „Beim Anmelden starten“ einschalten, ab- und anmelden: Clipsel läuft, nur einmal.
- [ ] Im Spiel: Clip speichern, ansehen, kürzen, kopieren. Mit Mikrofon und Computerton auf Gleichlauf hören.
- [ ] „Nach Updates suchen“: Vor der ersten Veröffentlichung kommt „Es ist noch keine Version veröffentlicht.“
- [ ] `sudo apt remove clipsel`: Clips und Einstellungen bleiben.

## Veröffentlichen

Der Tag heißt `vX.Y.Z`, ihn liest die Suche nach Updates. Eine Beta trägt „Beta“ im Titel, wird aber **nicht** als Vorabversion (`--prerelease`) oder Entwurf (`--draft`) veröffentlicht: Beide zeigt GitHub nicht als neueste Version.

Den Text in `NOTIZEN.md` schreiben: ganz oben die direkten Links auf die Pakete, dann was Clipsel ist, Installation mit dem Hinweis zur Warnung von Windows, Grenzen, Quellen, Prüfsummen.

```sh
git tag -a vX.Y.Z -m "Clipsel X.Y.Z"
git push origin vX.Y.Z
gh release create vX.Y.Z --verify-tag --title "Clipsel X.Y.Z Beta (Windows und Linux)" --notes-file NOTIZEN.md \
  ZIEL/clipsel_X.Y.Z_all.deb ZIEL/Clipsel-Setup.exe ZIEL/Clipsel-Windows.zip ZIEL/SHA256SUMS.txt
```

Den Quelltext hängt GitHub selbst an jedes Release („Source code“).

## Danach prüfen

- [ ] `gh api repos/Chaba420/clipsel/releases/latest --jq .tag_name` nennt `vX.Y.Z`.
- [ ] Im Browser ohne Anmeldung herunterladen, Prüfsumme vergleichen.
- [ ] In der neuen Version sagt die Suche „Clipsel ist aktuell.“
- [ ] Aus dem Quelltext mit kleinerer Versionsnummer sagt sie „Version X.Y.Z ist da.“, und „Download-Seite öffnen“ führt zu diesem Release.

## Windows

Vor dem ersten Windows-Download:

- [ ] Paket bauen wie in [ENTWICKLUNG.md](ENTWICKLUNG.md) unter „Windows-Paket bauen“, Setup und ZIP auf echtem Windows prüfen, mit „Selbsttest.cmd“.
- [ ] Der Lauf „Windows-Setup“ auf GitHub ist für genau diesen Commit grün. Dort wird Clipsel wirklich installiert, aktualisiert und entfernt.
- [ ] `Clipsel-Setup.exe` und `Clipsel-Windows.zip` unter genau diesen Namen anhängen, am besten an dasselbe Release wie das `.deb`: Nur daran erkennt die Suche unter Windows, dass es die Version auch dort gibt.
- [ ] Die Entscheidungen 1 bis 3 [unten](#was-der-nutzer-entscheidet) sind getroffen und umgesetzt.
- [ ] Mit `tools/ffmpeg_quellen.py` die Quellen von FFmpeg gesichert, siehe Entscheidung 2. Die Kopie bleibt, solange das Paket angeboten wird.
- [ ] Neben dem Download stehen: woher die Quellen von FFmpeg kommen, der Hinweis zur Warnung von Windows und die Prüfsummen.

### Was die Lizenzen verlangen

Vorlage für eine Entscheidung, keine Rechtsberatung. Gelesen wurden die GPL 3 ([LICENSE](../LICENSE)), die Lizenz von Python aus `python.nupkg`, die des WebView2 Loaders aus `wv.nupkg` und die [Fragen und Antworten der FSF](https://www.gnu.org/licenses/gpl-faq.html) (Stand 1.1.2027). „§“ meint Abschnitte der GPL 3.

**Clipsel selbst**

- Sicher: Wer das Programm als Paket anbietet, bietet am selben Ort den Quelltext dazu an (§ 6d) und gibt den Lizenztext mit (§ 4). Beides ist erfüllt: GitHub hängt „Source code“ an jedes Release, und im Paket liegen `GPL-3.0.txt` und der Quelltext unter `programm\clipping`.
- Sicher: Den Urheber bindet seine eigene Lizenz nicht. Sie regelt, was andere dürfen. Die Geschichte von Git nennt nur einen Autor. Kommt Code von anderen dazu, gilt das nicht mehr ohne deren Zustimmung.
- § 5 betrifft geänderte Fassungen. Für Clipsel ist daraus wichtig, was eine bloße Zusammenstellung ist (letzter Absatz): Eigenständige Programme nebeneinander in einem Paket stecken sich mit der GPL nicht gegenseitig an.

**FFmpeg**

- Sicher: `ffmpeg.exe` steht als Ganzes unter der GPL 3. Hier ist Clipsel nur Weitergebender, und die Rechte gehören anderen. Auch wer die Datei unverändert weitergibt, muss den vollständigen Quelltext anbieten ([FAQ](https://www.gnu.org/licenses/gpl-faq.html#UnchangedJustBinary)).
- Sicher: Der Quelltext darf auf fremden Servern liegen, wenn **neben dem Download** klar steht, wo er ist (§ 6d). Die Datei `FFmpeg-Quellen.txt` im Paket allein genügt dafür nicht, der Hinweis gehört auch auf die Download-Seite. Verschwindet eine fremde Quelle, bleibt Clipsel in der Pflicht, solange das Paket angeboten wird.
- Sicher: Zum Quelltext gehören auch die eingebauten Bibliotheken und die Skripte für den Bau (§ 1, „Corresponding Source“).
- Ziemlich sicher: Beim Bau von BtbN ist dieser Umfang belegt. Seine Skripte nennen zu jeder Bibliothek Quelle und Commit, sie liegen als `FFmpeg-Bauskripte.zip` im Paket. Die Stände, die in der `ffmpeg.exe` stehen, passen dazu. Nicht festgelegt sind Werkzeuge wie CMake und Meson. Sie gehören nach § 1 nicht zum Quelltext („generally available free programs“), ein neuer Bau ergibt aber nicht dieselbe Datei.
- Sicher: Bauten von BtbN vor dem 7.11.2026 scheiden aus. In ihnen steckt zvbi (Videotext), und vier seiner Dateien stehen nur unter der GPL 2, ohne „oder später“. Das [passt nicht](https://www.gnu.org/licenses/gpl-faq.html#v2v3Compatibility) zu einer `ffmpeg.exe` unter der GPL 3, und Quellen beizulegen heilt es nicht. BtbN hat zvbi deshalb [herausgenommen](https://github.com/FFmpeg-Builds/FFmpeg-Builds/commit/162691525a439dbec17f5d01a8d241f134b7516d). Kommt es wieder dazu, bricht unser Bau ab.
- Auslegung: Clipsel und FFmpeg sind getrennte Programme. Clipsel startet `ffmpeg.exe` mit Argumenten und Pipes, das nennt die [FAQ](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation) als übliches Zeichen dafür. Weil beide unter der GPL 3 stehen, hängt hier nichts davon ab.

**`vcruntime140.dll` und `vcruntime140_1.dll`** (Laufzeit von Visual C++, nicht frei)

- Sicher: Python braucht sie, `ffmpeg.exe` und `WebView2Loader.dll` nicht (nachgesehen in den Dateien). Kein fremder GPL-Code berührt sie. Es geht nur um die Lizenz von Clipsel.
- Sicher: Sie mit Python weiterzugeben, erlaubt `Python.txt` unter „Additional Conditions for this Windows binary build“: unverändert, nur für Windows, ohne mit Microsoft zu werben, nicht in schädlichen Programmen.
- Auslegung: Sind es „System Libraries“, deren Quelltext niemand liefern muss? § 1 zählt zu den Hauptbestandteilen auch den „object code interpreter used to run it“, also Python, und was mit ihm üblicherweise geliefert wird. Das spricht dafür. Die FSF sagt das Gegenteil: Liegen die DLLs dem Programm bei, sind sie es [nicht mehr](https://www.gnu.org/licenses/gpl-faq.html#WindowsRuntimeAndGPL). Im Text der GPL 3 steht diese Bedingung nicht, in dem der GPL 2 schon. Darauf bauen sollte man nicht.

**`WebView2Loader.dll`** (Microsoft, BSD-Lizenz)

- Sicher: Die Lizenz erlaubt die Weitergabe der fertigen Datei, der Lizenztext muss dabei sein. Er liegt bei.
- Ziemlich sicher: Eine „System Library“ ist sie nicht, sie gehört weder zu Windows noch zu Python. Clipsel lädt sie in den eigenen Prozess und ist auf sie angewiesen. Dann zählt ihr Quelltext zu dem von Clipsel (§ 1), und den veröffentlicht Microsoft nicht im Paket.

**Was daraus folgt.** Der Urheber darf das Paket mit beiden DLLs anbieten, denn er verletzt damit nur seine eigene Lizenz. Ohne Zusatz dürften aber andere es nicht weitergeben, obwohl die GPL ihnen genau das verspricht. Dafür gibt es § 7: eine zusätzliche Erlaubnis durch den Urheber.

### Was der Nutzer entscheidet

**1. Zusätzliche Erlaubnis für die zwei Teile von Microsoft.** Entschieden am 1.1.2027: ja, eingetragen.

Sie erweitert die Rechte aller und nimmt keine weg. Nach § 7 steht sie im Quelltext oder ein Hinweis darauf, wo sie steht. Der Wortlaut folgt der [Vorlage der FSF](https://www.gnu.org/licenses/gpl-faq.html#GPLIncompatibleLibs). Er steht in `README.md`, `README.en.md` und `LIZENZEN.txt`, `clipping/windows/webview.py` weist darauf hin:

> Additional permission under GNU GPL version 3 section 7: If you modify this Program, or any covered work, by linking or combining it with the Microsoft Visual C++ Runtime or the Microsoft WebView2 Loader (or a modified version of either), containing parts covered by the terms of their licenses, the licensors of this Program grant you additional permission to convey the resulting work.

Beiträge anderer müssen dieselbe Erlaubnis tragen, das steht in `CONTRIBUTING.md`.

Andere Wege: Ohne `WebView2Loader.dll` müsste Clipsel die Laufzeit selbst suchen und laden. Das geht ([OpenWebView2Loader](https://github.com/jchv/OpenWebView2Loader), ISC-Lizenz, macht es vor), benutzt aber eine Schnittstelle, die Microsoft nicht zusagt. Vom System laden lässt sie sich nicht, Windows bringt sie nicht mit. Ohne `vcruntime140*.dll` müsste jeder erst das Paket von Microsoft installieren.

**2. Wie die Quellen von FFmpeg angeboten werden.** Das Paket enthält den Bau `n9.1-70-g8012bd6348` von BtbN. Davor war es der von gyan.dev, bei dem sich die Quellen nicht lückenlos belegen ließen.

- **a) Nur verweisen.** Auf die Download-Seite kommt der Text unten, `FFmpeg-Quellen.txt` nennt jede Quelle. Das genügt, solange alle rund 100 Quellen bei ihren Projekten im genannten Stand abrufbar sind. Dafür bleibt Clipsel verantwortlich.
- **b) Die Quellen selbst anbieten (empfohlen).** Alles, was `tools/ffmpeg_quellen.py` sammelt, kommt als Archiv ans selbe Release. Dann hängt nichts von anderen ab.
- **c) Später selbst bauen,** mit den Skripten von BtbN und nur dem, was Clipsel benutzt. Am kleinsten, aber der größte Aufwand, auch bei jeder neuen Fassung.

In jedem Fall eine eigene Kopie der Quellen, von `ffmpeg.zip` und `btbn.zip` behalten: BtbN löscht den Bau nach zwei Jahren.

Text für die Download-Seite bei b (bei a ohne den vorletzten Satz):

> Das Windows-Paket enthält FFmpeg n9.1-70-g8012bd6348 (GPL 3), unverändert von github.com/FFmpeg-Builds/FFmpeg-Builds. Quelltext: https://github.com/FFmpeg/FFmpeg, Commit 8012bd6348d71fba31006a7eb94d8d9c3b877be2. Die Bauskripte und die Quellen der eingebauten Bibliotheken stehen in `lizenzen\FFmpeg-Quellen.txt` und `lizenzen\FFmpeg-Bauskripte.zip`, im Paket und hier als eigene Dateien. Den ganzen Quelltext enthält das Archiv `FFmpeg-Quellen.tar` in diesem Release. FFmpeg ist ein eigenes Projekt und steht nicht hinter Clipsel.

**3. Mit oder ohne Signatur veröffentlichen.** Entschieden am 1.1.2027: die erste Beta ohne Signatur, mit ehrlichem Hinweis. Siehe nächster Abschnitt. SignPath lässt sich danach anfragen.

Nicht Teil dieser Lizenzen: Für H.264, HEVC und AAC gibt es Patente. Was FFmpeg dazu sagt, steht auf [ffmpeg.org/legal.html](https://ffmpeg.org/legal.html).

### Nicht signiert: was Windows zeigt

- **SmartScreen** zeigt bei einer heruntergeladenen Datei ohne Signatur „Der Computer wurde durch Windows geschützt“. Starten geht erst über „Weitere Informationen“ und „Trotzdem ausführen“. Der gute Ruf einer Datei wächst mit den Downloads, laut Microsoft über mehrere Wochen und Hunderte Installationen. Ohne Signatur beginnt **jede neue Version wieder bei null** ([Microsoft](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)).
- **Smart App Control** in Windows 11 blockt unbekannte Dateien ohne Signatur ganz, auf manchen PCs ist es an. Für ein einzelnes Programm lässt es sich [nicht umgehen](https://support.microsoft.com/en-us/windows/smart-app-control-frequently-asked-questions-285ea03d-fa88-4d56-882e-6698afdb7003). Dort läuft Clipsel nicht, und niemand soll es deshalb abschalten.
- In Firmen kann „Trotzdem ausführen“ gesperrt sein.

Auch eine Signatur nimmt die Warnung am Anfang nicht weg, auch keine teure mit „EV“. Sie zeigt den Herausgeber, und der gute Ruf bleibt über neue Versionen erhalten.

| Weg | Kosten | Was zu beachten ist |
|---|---|---|
| Ohne Signatur | nichts | Warnung bei jeder Version |
| [SignPath Foundation](https://signpath.org/terms) | nichts für freie Projekte | Als Herausgeber steht dort die Stiftung. Sie verlangt einen Bau auf GitHub, Freigabe jeder Version von Hand, eine Seite mit Regeln, ein schon veröffentlichtes und bekanntes Programm und keine unfreien Teile außer „System Libraries“ nach GPL 3. Wegen `vcruntime140*.dll` und `WebView2Loader.dll` vorher fragen |
| [Certum Open Source](https://shop.certum.eu/open-source-code-signing-on-simplysign.html) | 49 € in der Cloud, [69 €](https://shop.certum.eu/open-source-code-signing.html) mit Karte und Leser. Laufzeit steht dort nicht | Der **echte Name** steht öffentlich in jeder Datei („Open Source Developer …“), ein Nachweis ist nötig |
| [Artifact Signing](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) von Microsoft | ab 9,99 $ im Monat | Privatleute nur aus den USA und Kanada, Firmen auch aus der EU |
| Microsoft Store als MSIX | Anmeldung für [Einzelne](https://learn.microsoft.com/en-us/windows/apps/publish/whats-new-individual-developer) kostenlos, Microsoft signiert | Keine Warnung. Clipsel müsste als MSIX laufen, das ist ungeprüft. Ein normales Setup nimmt der Store nur, wenn [alles darin schon signiert](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msi/app-package-requirements) ist |

Preise und Bedingungen wurden am 1.1.2027 auf den verlinkten Seiten nachgelesen.

Text für die Download-Seite:

> **Windows warnt beim ersten Start.** Clipsel ist nicht signiert, denn das kostet Geld oder verlangt Nachweise. Deshalb kennt Windows den Herausgeber nicht und zeigt „Der Computer wurde durch Windows geschützt“. Wenn du Clipsel von dieser Seite geladen hast und ihm vertraust, klicke auf „Weitere Informationen“ und dann auf „Trotzdem ausführen“. Ob die Datei die richtige ist, zeigt die Prüfsumme: `Get-FileHash Clipsel-Setup.exe` in PowerShell muss dieselbe Zahl nennen wie `SHA256SUMS.txt`. Blockt „Smart App Control“ das Programm ganz, läuft Clipsel auf diesem PC nicht. Schalte den Schutz dafür nicht ab.

> **Windows will warn you on first start.** Clipsel is not code-signed, so Windows does not know the publisher and shows “Windows protected your PC”. If you downloaded it from this page and trust it, click “More info”, then “Run anyway”. To check the file, compare `Get-FileHash Clipsel-Setup.exe` with `SHA256SUMS.txt`. If Smart App Control blocks it, Clipsel won’t run on that PC. Please don’t turn the protection off for it.

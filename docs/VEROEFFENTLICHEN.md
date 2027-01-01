# Eine Version veröffentlichen

Checkliste für die Linux-Beta und jede spätere Version. `X.Y.Z` ist die neue Version, zum Beispiel `0.13.1`.

## Nur vor der ersten Veröffentlichung

- [ ] Entschieden, ob die Geschichte von Git so öffentlich werden darf: Autoren, Mailadressen, Commit-Nachrichten, alte Dateien und alle Zweige auf GitHub.
- [ ] Der Standardzweig auf GitHub zeigt den Stand, der veröffentlicht wird (`git clone` in der README holt ihn). Die README dort verweist auf den Download, deshalb folgt das Release gleich danach.
- [ ] Das Repository ist öffentlich.
- [ ] Unter „Settings“ ist „Private vulnerability reporting“ eingeschaltet, sonst führt die Anleitung in [SECURITY.md](../SECURITY.md) ins Leere.

## Vorbereiten

- [ ] Version in `clipping/__init__.py` auf `X.Y.Z` setzen.
- [ ] In `CHANGELOG.md` aus „Noch ohne Version“ die Überschrift `## X.Y.Z (JJJJ-MM-TT)` machen.
- [ ] Dateiname des Pakets und die direkten Links darauf (gelber Knopf, Schritt 1 beim Installieren) in `README.md` und `README.en.md` und die Beispielversion in `.github/ISSUE_TEMPLATE/fehler.yml` nachziehen.
- [ ] Bilder in `bilder/` zeigen die jetzige Oberfläche. Kopfbild, Vorschaubild (`teilen.png`, für „Social preview“ in den Einstellungen des Repositorys) und Knöpfe zeichnet `bilder/quelle/zeichne.sh`.
- [ ] Die Angabe zur Grenze von Discord in der README stimmt noch.
- [ ] `make check` läuft ohne Fehler, übersprungene Tests ansehen.
- [ ] Commit, hochladen und warten, bis die Läufe unter Linux (Ubuntu und Debian 13) auf GitHub grün sind. Ein roter Windows-Lauf wird angesehen und in die Notizen geschrieben, wenn er Linux betrifft.

## Paket bauen

`ZIEL` ist ein Ordner außerhalb des Repositorys. Gebaut wird aus dem Commit, der den Tag bekommt, ohne eigene Änderungen daneben.

```sh
python3 tools/linux_paket.py ZIEL
dpkg-deb -I ZIEL/clipsel_X.Y.Z_all.deb
dpkg-deb -c ZIEL/clipsel_X.Y.Z_all.deb
cd ZIEL && sha256sum clipsel_X.Y.Z_all.deb > SHA256SUMS.txt
```

- [ ] Version und Abhängigkeiten stimmen, im Paket liegen keine fremden Programme und nichts Privates.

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

Den Text in `NOTIZEN.md` schreiben: ganz oben der direkte Link auf das Paket, dann was Clipsel ist, Installation, Grenzen, Prüfsumme.

```sh
git tag -a vX.Y.Z -m "Clipsel X.Y.Z"
git push origin vX.Y.Z
gh release create vX.Y.Z --verify-tag --title "Clipsel X.Y.Z Beta (Linux)" --notes-file NOTIZEN.md \
  ZIEL/clipsel_X.Y.Z_all.deb ZIEL/SHA256SUMS.txt
```

Den Quelltext hängt GitHub selbst an jedes Release („Source code“).

## Danach prüfen

- [ ] `gh api repos/Chaba420/clipsel/releases/latest --jq .tag_name` nennt `vX.Y.Z`.
- [ ] Im Browser ohne Anmeldung herunterladen, Prüfsumme vergleichen.
- [ ] In der neuen Version sagt die Suche „Clipsel ist aktuell.“
- [ ] Aus dem Quelltext mit kleinerer Versionsnummer sagt sie „Version X.Y.Z ist da.“, und „Download-Seite öffnen“ führt zu diesem Release.

## Windows (kommt später)

Vor dem ersten Windows-Download:

- [ ] Paket bauen wie in [ENTWICKLUNG.md](ENTWICKLUNG.md) unter „Windows-Paket bauen“, Setup und ZIP auf echtem Windows prüfen, mit „Selbsttest.cmd“.
- [ ] Lizenzen klären: Quelltext zu FFmpeg und seinen Bibliotheken beim Download bereitstellen oder genau verlinken; `vcruntime140*.dll` und `WebView2Loader.dll` liegen ohne Quelltext bei.
- [ ] README, Fehlervorlage und Suche nach Updates um Windows ergänzen.

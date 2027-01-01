# Mitmachen bei Clipsel

Schön, dass du helfen möchtest. Du musst dafür nicht programmieren: Auch ein genauer Fehlerbericht oder ein Test auf einem anderen Rechner bringt Clipsel weiter.

*English: Issues and pull requests in English are welcome. Code, comments and interface texts in this project are in German.*

## Einen Fehler melden

Öffne ein [neues Issue](https://github.com/Chaba420/clipsel/issues/new/choose) und fülle die Vorlage aus. Am meisten helfen die genauen Schritte, dein Betriebssystem und deine Grafikkarte.

Issues sind öffentlich. Lies Protokolle und Berichte vor dem Einfügen durch und entferne, was niemand sehen soll, zum Beispiel deinen Namen in Dateipfaden. Hänge keine Clips an, auf denen private Dinge oder andere Menschen zu erkennen sind.

## Auf anderen Rechnern testen

Clipsel ist eine Beta für Windows und Linux. Besonders wertvoll sind Rückmeldungen aus echten Spielen, von Rechnern mit AMD- oder Intel-Grafik, mit mehreren Bildschirmen und mit Mikrofon. Unter Windows fehlen noch Erfahrungen mit Windows 10 und HDR-Bildschirmen, unter Linux mit verschiedenen Oberflächen wie Cinnamon, Xfce oder KDE (jeweils mit X11). Schreib auch, wenn alles klappt, und nenne dabei System, Oberfläche und Grafikkarte. Unter Windows hilft auch der Selbsttest: im Startmenü „Clipsel Selbsttest“, in der ZIP-Fassung „Selbsttest.cmd“. Er schreibt einen Bericht ohne Bildinhalte.

## Etwas vorschlagen

Beschreibe in einem Issue, was dir fehlt und wobei es dir helfen würde. Bei größeren Änderungen lohnt sich das vor dem ersten Code, damit du keine Arbeit umsonst machst.

## Code beitragen

1. Lies [docs/ENTWICKLUNG.md](docs/ENTWICKLUNG.md). Dort stehen der Aufbau, die Tests und die Regeln.
2. Lege einen eigenen Zweig an und halte die Änderung klein. Ein Pull Request soll eine Sache lösen.
3. Schreibe einen Test, der ohne deine Änderung scheitert, wenn das möglich ist.
4. Führe `make check` aus. Es muss ohne Fehler durchlaufen.
5. Beschreibe im Pull Request, was sich für die Nutzer ändert, womit du getestet hast und was ungetestet ist.

Diese Regeln gelten immer:

- Clipsel geht nur ins Netz, wenn der Nutzer auf „Nach Updates suchen“ klickt. Internetadressen stehen im Programm nur in `clipping/update.py`.
- Clipsel greift nie in Spiele oder andere Programme ein.
- Unter Windows kommen nur die Standardbibliothek von Python und `ctypes` zum Einsatz, keine weiteren Python-Pakete.
- Clips und fremde Dateien werden nie überschrieben oder ungefragt gelöscht.
- Code, Kommentare und Texte sind auf Deutsch. Kommentare erklären das Warum.

## Lizenz

Clipsel steht unter der [GPL-3.0](LICENSE). Mit einem Pull Request erklärst du dich einverstanden, dass dein Beitrag unter derselben Lizenz veröffentlicht wird, mit der zusätzlichen Erlaubnis für zwei Teile von Microsoft, die in der [README](README.md#mitmachen-und-lizenz) steht. Fremder Code ist nur möglich, wenn seine Lizenz dazu passt. Nenne dann bitte die Quelle.

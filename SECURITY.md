# Sicherheit

*English below.*

## Eine Lücke melden

Bitte melde Sicherheitslücken nicht in einem öffentlichen Issue, sondern vertraulich: auf GitHub im Reiter „Security“ über „Report a vulnerability“. Beschreibe, was passiert, mit welcher Version und wie es sich wiederholen lässt. Hänge keine Clips oder Protokolle mit privaten Inhalten an.

Fehler werden nur in der neuesten Version behoben.

## Was als Lücke zählt

Clipsel nimmt den Bildschirm auf, und was es aufnimmt, bleibt auf deinem Computer. Ins Netz geht es nur, wenn du in den Einstellungen auf „Nach Updates suchen“ klickst: Dann fragt es GitHub nach der neuesten Version, und GitHub sieht dabei deine IP-Adresse. Besonders wichtig sind deshalb Fehler, durch die

- Clipsel ohne diesen Klick eine Verbindung ins Netz aufbaut,
- bei der Suche mehr mitgeschickt wird als nötig, die Antwort von GitHub etwas ausführt oder eine andere Seite als die Download-Seite öffnet,
- eine Videodatei, ein Dateiname oder ein Fenster- oder Programmname etwas ausführt oder fremde Dateien liest,
- andere Konten oder Programme an Aufnahmen, Puffer oder Ton kommen, die sie sonst nicht sehen könnten,
- Dateien überschrieben oder gelöscht werden, die nicht gelöscht werden sollten.

Lücken in FFmpeg, Python, GTK, WebKitGTK oder WebView2 selbst gehören zu diesen Projekten. Ein Hinweis, dass Clipsel davon betroffen ist, hilft trotzdem.

## English

Please do not report security problems in a public issue. Use “Report a vulnerability” in the “Security” tab on GitHub instead, in English or German. Tell us what happens, which version you use and how to reproduce it, and leave out private clips and logs. Only the latest version gets fixes. Clipsel connects to the internet only when you click “Check for updates”; any other connection counts as a security problem.

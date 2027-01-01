// Seite „Bearbeiten“: Clip zuschneiden, Ausschnitt, Lautstärke und Format wählen, als neuen Clip speichern.
'use strict';
(() => {
  const neu = (tag, klasse = '', text = '', ziel = null) => {
    const e = document.createElement(tag);
    if (klasse) e.className = klasse;
    if (text) e.textContent = text;
    if (tag === 'button') e.type = 'button';
    if (ziel) ziel.appendChild(e);
    return e;
  };
  const setze = (e, wert) => { if (e.textContent !== wert) e.textContent = wert; };
  const seite = document.getElementById('seite-bearbeiten');
  const SYMBOLE = {
    teilen: 'M12,3v18M8,7H4v10h4M16,7h4v10h-4', entfernen: 'M4,7h16M9,7V4h6v3M6,7l1 13h10l1-13', holen: 'M12,5v14M5,12h14',
    anfang: 'M9,4H5v16h4M20,12h-9M15,8l-4 4 4 4', ende: 'M15,4h4v16h-4M4,12h9M9,8l4 4-4 4',
    start: 'M6,5v14M18,6l-8 6 8 6z', davor: 'M14,6l-6 6 6 6', danach: 'M10,6l6 6-6 6', spielen: 'M8,5l11 7-11 7z', pause: 'M8,6v12M16,6v12',
    kopieren: 'M9,9h11v11H9zM5,15H4V4h11v1', zurueck: 'M8,5L4,9l4 4M4,9h10a5.5 5.5 0 0 1 0 11H9', wieder: 'M16,5l4 4-4 4M20,9H10a5.5 5.5 0 0 0 0 11h5',
  };
  // Ein Knopf der Werkzeugzeile: Symbol und Text. Im schmalen Fenster und mit `nurSymbol` bleibt nur das Symbol zu sehen,
  // deshalb steht der Text auch in `aria-label` und die Taste im `title`.
  const werkzeug = (ziel, symbol, text, titel, nurSymbol = false) => {
    const k = neu('button', 'b' + (nurSymbol ? ' q nur-symbol' : ''), '', ziel);
    k.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path/></svg>';
    neu('span', '', '', k);
    beschrifte(k, symbol, text, titel);
    return k;
  };
  const beschrifte = (k, symbol, text, titel) => {
    k.querySelector('path').setAttribute('d', SYMBOLE[symbol] || symbol);
    setze(k.lastChild, text);
    k.setAttribute('aria-label', text);
    k.title = titel;
  };
  // Zeiten werden in ganzen Zehntelsekunden gerechnet, damit 0,1-Schritte nicht driften.
  const ABSTAND = 5;
  // Teilen geht genau an der Abspielposition, dort zählen auch Bruchteile (ganze Millisekunden).
  const KUERZESTES = 2, MEISTE_STUECKE = 20;  // dieselbe Zahl wie in umwandler.py
  const HAEUFIG = [['mp4', 'MP4'], ['gif', 'GIF'], ['mp3', 'MP3']];
  const WEITERE = [['mkv', 'MKV'], ['webm', 'WebM'], ['mov', 'MOV'], ['avi', 'AVI'], ['m4a', 'M4A'], ['opus', 'Opus'], ['ogg', 'OGG'], ['flac', 'FLAC'], ['wav', 'WAV']];
  const NAMEN = Object.fromEntries([...HAEUFIG, ...WEITERE]);
  const NUR_TON = ['mp3', 'm4a', 'opus', 'ogg', 'flac', 'wav'];
  // „12,3 s“, ab einer Minute wie in der Übersicht: „1:27:11,4“. „5231,4 s“ könnte niemand mit dem Video vergleichen
  const sek = (zehntel) => {
    const z = Math.round(zehntel);
    return z < 600 ? App.zahl(z / 10, 1) + ' s' : App.zeit(Math.floor(z / 10)) + App.zahl(z % 10 / 10, 1).slice(1);
  };
  // „0:12,04“ für die Abspielposition
  const genau = (sekunden) => {
    const h = Math.floor(sekunden * 100 + 0.01);
    return App.zeit(Math.floor(h / 100)) + App.zahl(h % 100 / 100, 2).slice(1);
  };

  const kopf = neu('div', 'abspielkopf', '', seite);
  const zurueck = neu('button', 'b q verweis', t('Zurück zu den Clips'), kopf);
  const titel = neu('h1', '', '', kopf);
  const standbild = neu('button', 'b q verweis', t('Bild speichern'), kopf);
  standbild.title = t('Speichert das gezeigte Bild als PNG im Clip-Ordner');
  const zuruecksetzen = neu('button', 'b q verweis', t('Alles zurücksetzen'), kopf);
  // Im breiten Fenster: links die Bühne, rechts die Wahlen, darunter über beide die Werkzeuge und ganz unten die Zeitleiste
  const spalten = neu('div', 'spalten', '', seite);

  const links = neu('section', 'schnitt', '', spalten);
  links.setAttribute('aria-label', t('Vorschau und Schnitt'));
  links.tabIndex = -1;  // nimmt den Fokus beim Öffnen und bei einem Klick ins Bild
  const buehne = neu('div', 'vorschaubuehne', '', links);
  const video = neu('video', '', '', neu('div', 'bildrahmen', '', buehne));  // der Rahmen schneidet ab, was beim Zoom übersteht
  video.preload = 'auto';
  video.playsInline = true;
  video.disablePictureInPicture = true;
  // Das Wasserzeichen, wie es im neuen Clip steht: Der Rahmen liegt genau über dem Video, alles darin rechnet in Prozent
  const zeichenRahmen = neu('div', 'zeichenrahmen', '', buehne), zeichen = neu('img', '', '', zeichenRahmen);
  zeichen.src = 'wasserzeichen.png';
  zeichen.alt = '';  // die Einstellung sagt, was es ist; hier zählt nur, wo es steht
  const stoerung = neu('p', 'leise stoerung', t('Dieser Clip lässt sich hier nicht abspielen. Im Clip-Ordner kannst du ihn mit einem anderen Programm öffnen.'), buehne);

  // Alle Knöpfe sind immer da und höchstens gesperrt, damit nichts verrutscht
  const werkzeuge = neu('div', 'werkzeuge', '', spalten);
  werkzeuge.setAttribute('role', 'group');
  werkzeuge.setAttribute('aria-label', t('Werkzeuge'));
  const schneiden = neu('div', '', '', werkzeuge), abspielen = neu('div', '', '', werkzeuge), rechtsAussen = neu('div', '', '', werkzeuge);
  const teilen = werkzeug(schneiden, 'teilen', t('Teilen'), t('Teilt den Clip an der Abspielposition, damit du ein Stück daraus entfernen kannst (Taste T)'));
  const entfernen = werkzeug(schneiden, 'entfernen', t('Entfernen'), '');
  const anfangHier = werkzeug(schneiden, 'anfang', t('Anfang hier'), t('Der neue Clip beginnt an der Abspielposition (Taste I)'));
  const endeHier = werkzeug(schneiden, 'ende', t('Ende hier'), t('Der neue Clip endet an der Abspielposition (Taste O)'));
  const zumAnfang = werkzeug(abspielen, 'start', t('Zum Anfang'), t('Zum Anfang'), true);
  const bildDavor = werkzeug(abspielen, 'davor', t('Ein Bild zurück'), t('Ein Bild zurück (Komma)'), true);
  const spielen = werkzeug(abspielen, 'spielen', t('Abspielen'), t('Abspielen (Leertaste)'));
  const bildDanach = werkzeug(abspielen, 'danach', t('Ein Bild vor'), t('Ein Bild vor (Punkt)'), true);
  const zeitFeld = neu('span', 'zeit', '', abspielen), jetztFeld = neu('b', '', '', zeitFeld), ganzFeld = neu('span', 'leise', '', zeitFeld);
  const rueckgaengig = werkzeug(rechtsAussen, 'zurueck', t('Rückgängig'), t('Nimmt die letzte Änderung zurück (Strg+Z)'), true);
  const wiederholen = werkzeug(rechtsAussen, 'wieder', t('Wiederholen'), t('Stellt die zurückgenommene Änderung wieder her (Strg+Y)'), true);
  entfernen.classList.add('entfernen');
  spielen.classList.add('spielen');
  const zoomOrt = neu('div', 'zoomort', '', rechtsAussen);  // füllt zeitleiste.js
  const hilfsansage = neu('span', 'nur-vorlesen', '', werkzeuge);
  hilfsansage.setAttribute('role', 'status');

  // Die Zeitleiste: Im rollenden Rahmen liegt ein Blatt, das mit dem Zoom breiter wird. Alles darin rechnet in Prozent, zoomen und
  // ziehen regelt zeitleiste.js. Die Griffe liegen neben der Spur, nicht in ihr: Dort schnitte sie `overflow` am Anschlag halb ab, und
  // Vorleseprogramme kennen in einem Regler keine weiteren. In dieser Reihenfolge kommt auch Tab an ihnen vorbei.
  const bahn = neu('div', 'bahn', '', spalten);
  const innen = neu('div', 'innen', '', neu('div', 'blatt', '', neu('div', 'rahmen', '', bahn)));
  const griffe = [neu('div', 'griff anfang', '', innen)];
  const spur = neu('div', 'spur', '', innen);
  griffe.push(neu('div', 'griff ende', '', innen));
  griffe.forEach((g, i) => {
    g.tabIndex = 0;
    g.setAttribute('role', 'slider');
    g.setAttribute('aria-label', i ? t('Ende') : t('Anfang'));
    g.setAttribute('aria-valuemin', '0');
  });
  spur.tabIndex = 0;
  spur.setAttribute('role', 'slider');
  spur.setAttribute('aria-label', t('Abspielposition'));
  spur.setAttribute('aria-valuemin', '0');
  const auswahl = neu('div', 'auswahl', '', spur), stuecke = neu('div', 'stuecke', '', spur), zeiger = neu('div', 'zeiger', '', spur);
  // `satz` nennt die Grenze mit ihrer Zeit
  const vorn = { griff: griffe[0], hier: anfangHier, satz: (zeit) => t('Anfang: {zeit}', { zeit }) };
  const hinten = { griff: griffe[1], hier: endeHier, satz: (zeit) => t('Ende: {zeit}', { zeit }) };

  const rechts = neu('section', 'wahlen', '', spalten);
  rechts.setAttribute('aria-label', t('Einstellungen für diesen Clip'));
  const reiterzeile = neu('div', 'reiter', '', rechts);
  reiterzeile.setAttribute('role', 'tablist');
  reiterzeile.setAttribute('aria-label', t('Einstellungen für diesen Clip'));
  const reiter = [['bild', t('Bild')], ['text', t('Text')], ['stueck', t('Stück')], ['ton', t('Ton')], ['ausgabe', t('Ausgabe')]].map(([name, text]) => {
    const knopf = neu('button', 'b q', text, reiterzeile), tafel = neu('div', 'tafel', '', rechts);
    knopf.id = 'reiter-' + name;
    knopf.setAttribute('role', 'tab');
    knopf.setAttribute('aria-controls', tafel.id = 'tafel-' + name);
    tafel.setAttribute('role', 'tabpanel');
    tafel.setAttribute('aria-labelledby', knopf.id);
    knopf.addEventListener('click', () => zeigeReiter(name));
    return { name, knopf, tafel };
  });
  const zeigeReiter = (name) => {
    for (const r of reiter) {
      r.tafel.hidden = r.name !== name;
      r.knopf.setAttribute('aria-selected', String(r.name === name));
      r.knopf.tabIndex = r.name === name ? 0 : -1;
    }
  };
  reiterzeile.addEventListener('keydown', (e) => {
    const i = reiter.findIndex((r) => r.knopf === e.target), n = reiter.length;
    const ziel = { ArrowLeft: (i + n - 1) % n, ArrowRight: (i + 1) % n, Home: 0, End: n - 1 }[e.key];
    if (i < 0 || ziel === undefined || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    zeigeReiter(reiter[ziel].name);
    reiter[ziel].knopf.focus();
  });
  const [bildTafel, textTafel, stueckTafel, tonTafel, ausgabeTafel] = reiter.map((r) => r.tafel);
  zeigeReiter('bild');
  const gruppe = (ziel, ueberschrift, klasse, werte, beiWahl) => {
    const feld = neu('div', '', '', ziel);
    neu('h2', '', ueberschrift, feld);
    const reihe = neu('div', klasse, '', feld);
    reihe.setAttribute('role', 'group');
    reihe.setAttribute('aria-label', ueberschrift);
    const knoepfe = werte.map(([wert, text]) => {
      const k = neu('button', 'b', text, reihe);
      k.dataset.wert = wert;
      k.addEventListener('click', () => beiWahl(wert));
      return k;
    });
    return { feld, knoepfe };
  };
  const ausschnitte = gruppe(bildTafel, t('Ausschnitt'), 'wahl zwei', [['original', t('Original')], ['quadrat', t('Quadrat')], ['hochkant', t('Hochkant 9:16')], ['klassisch', t('Klassisch 4:3')]],
    (w) => aendere(() => { wahl.ausschnitt = w; }));
  const ohneBild = neu('p', 'leise grund', '', ausschnitte.feld);
  // Nur zu sehen, wenn neben dem Ausschnitt noch Bild übrig ist
  const lageFeld = neu('div', 'lage', '', ausschnitte.feld);
  const lageSchild = neu('label', '', '', lageFeld);
  neu('span', '', t('Ausschnitt verschieben'), lageSchild);
  const lage = neu('input', 'regler', '', lageSchild);
  lage.type = 'range';
  const zurMitte = neu('button', 'b q verweis', t('Zur Mitte'), lageFeld);
  const blendFeld = neu('div', '', '', bildTafel), blendZeile = neu('div', 'blende', '', blendFeld);
  const blendName = neu('span', '', t('Weich ein- und ausblenden'), blendZeile), blende = neu('button', 'schalter', '', blendZeile);
  const blendSatz = neu('p', 'leise grund', t('Bild und Ton. Du siehst und hörst es erst im fertigen Clip.'), blendFeld);
  blendName.id = 'blend-name';
  blendSatz.id = 'blend-satz';
  blende.setAttribute('role', 'switch');
  blende.setAttribute('aria-labelledby', blendName.id);
  blende.setAttribute('aria-describedby', blendSatz.id);
  const textOrt = neu('div', 'textort', '', textTafel);  // füllt ebenen.js

  const hilfe = neu('p', 'leise grund hilfe', '', stueckTafel);
  const stueckOrt = neu('div', 'stueckort', '', stueckTafel);  // füllt stueck.js

  const lautFeld = neu('div', '', '', tonTafel);
  // `satz` nennt den Ton mit seiner Lautstärke, `stumm` steht bei null
  const baueLaut = (name, klasse, satz, stumm) => {
    const schild = neu('label', 'lautschild' + klasse, '', lautFeld);
    const wert = neu('span', '', '', schild);
    const regler = neu('input', 'regler', '', schild);
    regler.type = 'range';
    regler.min = '0';
    regler.max = '150';
    regler.step = '5';
    regler.addEventListener('input', () => aendere(() => { wahl[name] = Number(regler.value); }, regler));
    return { name, schild, wert, regler, satz, stumm };
  };
  const laut = baueLaut('lautstaerke', '', (n) => t('Lautstärke: {n} %', { n }), t('Lautstärke: stumm'));
  // Statt des einen Reglers bei Clips, in denen beide Töne auch einzeln liegen
  const paar = [baueLaut('computer', ' einzeln', (n) => t('Computerton: {n} %', { n }), t('Computerton: stumm')),
    baueLaut('mikrofon', ' einzeln', (n) => t('Mikrofon: {n} %', { n }), t('Mikrofon: stumm'))];
  const keinTon = neu('p', 'leise grund', t('Dieser Clip hat keinen Ton.'), lautFeld);
  const ohneTon = neu('p', 'leise grund', t('GIF hat keinen Ton.'), lautFeld);
  const zuLaut = neu('p', 'leise grund', t('Über 100 % hörst du erst im fertigen Clip.'), lautFeld);
  // Ein Video-Element spielt nur eine Tonspur, hier die fertige Mischung
  const nurMischung = neu('p', 'leise grund', t('In der Vorschau hörst du beides noch wie aufgenommen. Deine Änderung hörst du im fertigen Clip.'), lautFeld);
  zuLaut.id = 'laut-zu-laut';
  nurMischung.id = 'laut-nur-mischung';

  const formate = gruppe(ausgabeTafel, t('Speichern als'), 'wahl', [...HAEUFIG, ...WEITERE], (w) => aendere(() => { wahl.format = w; }));
  const langsam = neu('p', 'leise grund', t('WebM ist klein, das Speichern dauert länger.'), formate.feld);
  const anderes = neu('button', 'b q verweis anderes', '', formate.feld);

  const groessen = gruppe(ausgabeTafel, t('Größe'), 'wahl vier', Object.entries(App.GROESSEN), (w) => aendere(() => { wahl.groesse = Number(w); }));
  const groessenGrund = neu('p', 'leise grund', '', groessen.feld);
  neu('p', 'leise grund', t('Das Original bleibt immer erhalten.'), ausgabeTafel);

  const unten = neu('div', 'speichern', '', rechts);
  unten.tabIndex = -1;  // nimmt den Fokus auf, solange die Knöpfe gesperrt sind; nicht „Abbrechen“, das träfe ein zweites Enter
  new ResizeObserver(() => { if (unten.offsetHeight) document.documentElement.style.setProperty('--speichern', unten.offsetHeight + 'px'); }).observe(unten);
  // „MP4 · 14,6 s · ohne Grenze“
  const fassung = neu('div', 'fassung', '', unten), formatFeld = neu('span', '', '', fassung), dauerFeld = neu('span', 'auswahldauer', '', fassung), grenzFeld = neu('span', '', '', fassung);
  dauerFeld.title = t('So lang wird der neue Clip');
  const lauf = neu('div', 'lauf', '', unten);
  const balken = neu('div', 'balken', '', lauf);
  balken.setAttribute('role', 'progressbar');
  balken.setAttribute('aria-label', t('Fortschritt beim Speichern'));
  balken.setAttribute('aria-valuemin', '0');
  balken.setAttribute('aria-valuemax', '100');
  const fuellung = neu('span', '', '', balken);
  const meldezeile = neu('div', 'meldezeile', '', lauf);
  const meldung = neu('span', 'meldung', '', meldezeile);
  const ansage = neu('span', 'nur-vorlesen', '', unten);  // ohne die Prozente, sonst läse ein Screenreader jede Zahl vor
  ansage.setAttribute('role', 'status');
  const abbrechen = neu('button', 'b', t('Abbrechen'), meldezeile);
  const kopieren = neu('button', 'b', t('Kopieren'), meldezeile);
  const reihe = neu('div', 'knopfreihe', '', unten);
  const speichern = neu('button', 'b p', t('Neuen Clip speichern'), reihe);
  const speichernKopieren = werkzeug(reihe, 'kopieren', t('Speichern und kopieren'), t('Speichern und kopieren'));
  speichernKopieren.classList.add('kopiert');

  let offen = null;    // pfad des bearbeiteten Clips
  let wunsch = null;   // pfad, der geöffnet wird, sobald er in der Liste steht
  // { anfang, ende, max (Zehntel), teile, frueher, spaeter, ausschnitt, lage, blende, lautstaerke, computer, mikrofon, format, groesse (MB) }
  // computer und mikrofon zählen statt lautstaerke, wenn der Clip beide Töne auch einzeln hat.
  // lage: 0 ist ganz links oder oben, 0.5 die Mitte, 1 ganz rechts oder unten.
  // teile: [{ von, bis, weg, tempo, laut, zoom }] über den ganzen Clip, lückenlos; Anfang und Ende begrenzen sie nur. Die letzten drei
  // füllt stueck.js, nur was vom Üblichen abweicht: 1, 100 %, keiner ([x, y, Faktor]).
  // frueher: die Stände davor, spaeter: die zurückgenommenen, der nächste zuletzt.
  let wahl = null;
  // Was man an einem Clip ändern kann, so wie er beim ersten Öffnen dasteht
  const frisch = (max) => ({ anfang: 0, ende: max, teile: [{ von: 0, bis: max, weg: false }], ausschnitt: 'original', lage: 0.5, blende: false, lautstaerke: 100, computer: 100, mikrofon: 100, format: 'mp4', groesse: 0, texte: [] });
  // Der Stand davon als Text, für Rückgängig, Wiederholen, Zurücksetzen und das Merken
  const abbild = () => { const { max, frueher, spaeter, ...rest } = wahl; return JSON.stringify(rest); };
  // Hier hängen sich zeitleiste.js, stueck.js und ebenen.js ein
  const haken = { zeichnen: [], zeit: [], senden: [], standbild: [], zu: [] };  // zu: Der Clip wird geschlossen, seine Datei muss frei sein
  const geaendert = () => abbild() !== JSON.stringify(frisch(wahl.max));
  // pfad -> { wahl, zeit } der geänderten Clips, bis das Programm endet, auch über das Neuladen für eine andere Sprache
  const gemerkt = new Map(JSON.parse(App.gemerkt('schnitte') || '[]'));
  const halte = () => App.merke('schnitte', JSON.stringify([...gemerkt]));
  let zurStelle = null;       // die gemerkte Stelle, bis das Video sie annehmen kann
  let bild = 0;        // laufende requestAnimationFrame-Nummer
  let alleFormate = false;
  let gesendet = 0;    // sperrt die Knöpfe, bis Python den Stand meldet
  let veraltet = '';   // „Gespeichert als …“, nachdem weiter geändert wurde
  const finde = (pfad) => (App.stand.clips || []).find((c) => c.pfad === pfad);
  const beschaeftigt = (s) => !!s && (s.zustand === 'wartet' || s.zustand === 'laeuft');

  // Die Stücke zwischen Anfang und Ende
  const sichtbare = () => wahl.teile.map((s) => ({ ...s, teil: s, von: Math.max(s.von, wahl.anfang), bis: Math.min(s.bis, wahl.ende) })).filter((s) => s.bis > s.von);
  const gleich = (a, b) => ['tempo', 'laut', 'zoom'].every((n) => JSON.stringify(a[n]) === JSON.stringify(b[n]));
  // Was im neuen Clip bleibt, je [von, bis, Stück]: gleiche Nachbarn zusammengelegt, Splitter an den Grenzen weggelassen
  const behalten = () => {
    const aus = [];
    for (const { von, bis, weg, teil } of sichtbare()) {
      const davor = aus[aus.length - 1];
      if (weg) continue;
      if (davor && davor[1] === von && gleich(davor[2], teil)) davor[1] = bis; else aus.push([von, bis, teil]);
    }
    return aus.filter(([von, bis]) => bis - von >= 1);
  };
  // Zehntel, die nach dem Tempo je Stück übrig bleiben
  const summe = () => behalten().reduce((s, [von, bis, { tempo = 1 }]) => s + (bis - von) / tempo, 0);
  const dauerNeu = () => summe() / 10;  // Sekunden
  // Das Stück unter dem Zeiger; genau auf einer Teilung ist es das rechte. Der Browser rundet Zeiten ein wenig.
  const stelle = (sekunden) => {
    const alle = sichtbare(), t = sekunden * 10 + 0.02;
    return t < wahl.anfang || t > wahl.ende + 0.04 ? -1 : Math.min(alle.length - 1, alle.findIndex((s, i) => t < s.bis || i === alle.length - 1));
  };
  // Das Stück, das für die Vorschau dort zählt: außerhalb von Anfang und Ende das nächste
  const teilBei = (sekunden) => {
    const alle = sichtbare(), i = stelle(sekunden);
    return alle[i >= 0 ? i : sekunden * 10 < wahl.anfang ? 0 : alle.length - 1].teil;
  };

  const VERHAELTNIS = { quadrat: [1, 1], hochkant: [9, 16], klassisch: [4, 3] };
  // Wohin und um wie viele Bildpunkte des Videos sich der Ausschnitt schieben lässt, gerechnet wie `_zuschnitt` in umwandler.py; null: gar nicht
  const spielraum = () => {
    const seiten = VERHAELTNIS[gewaehlt()], b = video.videoWidth, h = video.videoHeight;
    if (!seiten || !b || !h) return null;
    const freiX = b - Math.floor(Math.min(b, h * seiten[0] / seiten[1]) / 2) * 2, freiY = h - Math.floor(Math.min(h, b * seiten[1] / seiten[0]) / 2) * 2;
    return Math.max(freiX, freiY) < 2 ? null : { quer: freiX >= freiY, frei: Math.max(freiX, freiY) };
  };
  // Breite und Höhe des neuen Bildes; mit Höchstgröße kann es noch kleiner werden, das weiß vorher niemand
  const neuesMass = () => {
    let b = video.videoWidth, h = video.videoHeight;
    const seiten = VERHAELTNIS[gewaehlt()];
    if (seiten) [b, h] = [Math.min(b, h * seiten[0] / seiten[1]), Math.min(h, b * seiten[1] / seiten[0])];
    const faktor = wahl.format === 'gif' ? Math.min(1, GIF_BREITE / b) : 1;
    return [b * faktor, h * faktor];
  };
  // Dieselben Zahlen und dieselbe Rechnung wie `lage` in wasserzeichen.py
  const GIF_BREITE = 720, ZEICHEN = { breite: 833, hoehe: 133, schrift: 96, saum: 18 };
  const zeichneZeichen = () => {
    const [b, h] = neuesMass(), kurz = Math.min(b, h), schrift = Math.max(11, kurz * 0.025), faktor = schrift / ZEICHEN.schrift;
    zeichenRahmen.hidden = !App.stand.einstellungen.wasserzeichen || !b || NUR_TON.includes(wahl.format) || ZEICHEN.breite * faktor > b * 0.4 || schrift * 10 > h;
    if (zeichenRahmen.hidden) return;
    const abstand = Math.max(0, kurz * 0.025 - ZEICHEN.saum * faktor);
    zeichen.style.width = ZEICHEN.breite * faktor / b * 100 + '%';
    zeichen.style.left = abstand / b * 100 + '%';
    zeichen.style.bottom = abstand / h * 100 + '%';
  };
  const tonlos = () => (finde(offen) || {}).ton === false;  // ohne Angabe: mit Ton
  const einzeln = () => !!(finde(offen) || {}).einzeln;
  const gewaehlt = () => (NUR_TON.includes(wahl.format) ? 'original' : wahl.ausschnitt);
  const lageSatz = (quer) => {
    const n = Math.round(Math.abs(wahl.lage - 0.5) * 200);
    if (!n) return t('Mitte');
    if (quer) return wahl.lage < 0.5 ? t('{n} % nach links', { n }) : t('{n} % nach rechts', { n });
    return wahl.lage < 0.5 ? t('{n} % nach oben', { n }) : t('{n} % nach unten', { n });
  };

  let gezeigt = '';  // damit beim Abspielen nur gezeichnet wird, was sich ändert
  const zeichneStuecke = () => {
    const alle = sichtbare(), hier = stelle(jetztBei()), mehrere = alle.length > 1;
    const stand = JSON.stringify([alle, hier, wahl.max]);
    if (stand === gezeigt) return;
    gezeigt = stand;
    stuecke.replaceChildren(...(mehrere ? alle : []).map((s, i) => {
      const e = neu('div', 'stueck' + (s.weg ? ' weg' : '') + (i === hier ? ' hier' : ''));
      e.style.left = s.von / wahl.max * 100 + '%';
      e.style.width = (s.bis - s.von) / wahl.max * 100 + '%';
      return e;
    }));
    const s = alle[hier], weg = alle.filter((x) => x.weg).length, zuKurz = s && !s.weg && summe() - (s.bis - s.von) / (s.teil.tempo || 1) < ABSTAND;
    const hatFokus = entfernen === document.activeElement;  // vorher fragen, danach weiß es der Browser nicht mehr
    entfernen.disabled = !mehrere || !s || zuKurz;
    if (s && s.weg) beschrifte(entfernen, 'holen', t('Zurückholen'), t('Holt das Stück an der Abspielposition zurück (Taste Entf)'));
    else beschrifte(entfernen, 'entfernen', t('Entfernen'), !mehrere ? t('Erst teilen, dann lässt sich ein Stück entfernen (Taste Entf)')
      : !s ? t('Die Abspielposition liegt außerhalb von Anfang und Ende') : zuKurz ? t('Ein Stück muss übrig bleiben') : t('Entfernt das Stück an der Abspielposition (Taste Entf)'));
    if (hatFokus) App.fange(teilen);
    hilfe.hidden = !mehrere;
    setze(hilfe, !mehrere ? '' : !weg ? t('Klicke in der Zeitleiste auf das Stück, das weg soll, und dann auf „Entfernen“.')
      : weg === 1 ? t('1 Stück ist entfernt. Beim Abspielen wird es übersprungen.') : t('{n} Stücke sind entfernt. Beim Abspielen werden sie übersprungen.', { n: weg }));
    setze(hilfsansage, hilfe.textContent);
  };
  // So klingt und läuft die Vorschau: was für den ganzen Clip gilt, mal das des Stücks unter dem Zeiger
  let klang = 100;  // Prozent
  // WebKitGTK springt für ein anderes Tempo intern neu an und nennt so lange manchmal eine ältere Stelle. Gälte sie, wechselte das
  // Tempo dort gleich wieder zurück. Ein Sprung, den jemand will, meldet sich mit „seeking“.
  let gewechselt = -Infinity, dort = 0;
  const WECHSELZEIT = 800;  // ms
  const jetztBei = () => {
    const t = video.currentTime || 0;
    if (!video.paused && t < dort && performance.now() - gewechselt < WECHSELZEIT) return dort;
    return dort = t;
  };
  video.addEventListener('seeking', () => { gewechselt = -Infinity; });
  const spieleWieDort = () => {
    const { tempo = 1, laut: eigen = 100 } = teilBei(jetztBei()), prozent = klang * eigen / 100;
    if (video.playbackRate !== tempo) { dort = jetztBei(); gewechselt = performance.now(); video.playbackRate = tempo; }
    video.volume = Math.min(prozent, 100) / 100;
    video.muted = prozent === 0;
  };
  const zeichneZeit = () => {
    if (!wahl) return;
    const jetzt = jetztBei(), ganz = wahl.max / 10 || 1;
    spieleWieDort();
    zeiger.style.left = Math.min(100, jetzt / ganz * 100) + '%';
    zeichneStuecke();
    setze(jetztFeld, genau(jetzt));
    spur.setAttribute('aria-valuenow', jetzt.toFixed(1));
    const alle = sichtbare(), hier = stelle(jetzt), zeit = sek(jetzt * 10), werte = { zeit, n: hier + 1, alle: alle.length };
    spur.setAttribute('aria-valuetext', alle.length < 2 || hier < 0 ? zeit
      : alle[hier].weg ? t('{zeit}, Stück {n} von {alle}, entfernt', werte) : t('{zeit}, Stück {n} von {alle}', werte));
    for (const tu of haken.zeit) tu(jetzt);
  };
  const zeichneSpeichern = () => {
    const s = App.stand.schnitt, meiner = s && s.pfad === offen && JSON.stringify(s) !== veraltet ? s : null, hatFokus = unten.contains(document.activeElement);
    // Ehe das Video sein Maß kennt, lässt sich kein Text malen: Er fehlte still im neuen Clip
    const ohneMass = !!wahl && wahl.texte.length > 0 && !video.videoWidth && !NUR_TON.includes(wahl.format);
    speichern.disabled = speichernKopieren.disabled = !wahl || beschaeftigt(s) || !!gesendet || ohneMass;
    standbild.disabled = ohneMass;
    lauf.hidden = !meiner && !beschaeftigt(s);
    const art = meiner ? meiner.zustand : '';
    lauf.dataset.art = art;
    balken.hidden = !beschaeftigt(meiner);
    abbrechen.hidden = !beschaeftigt(meiner);
    kopieren.hidden = !(art === 'fertig' && meiner.ergebnis);
    const prozent = meiner ? Math.round(meiner.anteil * 100) : 0;
    fuellung.style.transform = 'scaleX(' + prozent / 100 + ')';
    balken.setAttribute('aria-valuenow', String(prozent));
    setze(meldung, !meiner ? t('Es wird noch ein anderer Clip gespeichert.')
      : art === 'wartet' ? t('Wartet …') : art === 'laeuft' ? t('Wird gespeichert … {n} %', { n: prozent }) : meiner.text);
    setze(ansage, art === 'laeuft' ? t('Wird gespeichert …') : lauf.hidden ? '' : meldung.textContent);
    if (hatFokus) App.fange(unten);
  };
  const zeichne = () => {
    if (!wahl) return;
    const { anfang, ende, max, format } = wahl;
    for (const [g, wert] of [[vorn, anfang], [hinten, ende]]) {
      g.griff.setAttribute('aria-valuemax', String(max / 10));
      g.griff.setAttribute('aria-valuenow', String(wert / 10));
      g.griff.setAttribute('aria-valuetext', sek(wert));
      g.griff.style.left = wert / max * 100 + '%';
      g.griff.title = g.satz(sek(wert));
    }
    auswahl.style.left = anfang / max * 100 + '%';
    auswahl.style.width = (ende - anfang) / max * 100 + '%';
    spur.setAttribute('aria-valuemax', String(max / 10));
    setze(dauerFeld, sek(dauerNeu() * 10));
    setze(ganzFeld, ' / ' + genau((finde(offen) || {}).dauer || max / 10));
    setze(formatFeld, NAMEN[format]);
    setze(grenzFeld, !App.mitGroesse(format) ? '' : wahl.groesse ? t('unter {mb} MB', { mb: wahl.groesse }) : t('ohne Grenze'));
    const nurTon = NUR_TON.includes(format), gif = format === 'gif', ohne = tonlos();
    for (const k of ausschnitte.knoepfe) { k.setAttribute('aria-pressed', String(k.dataset.wert === wahl.ausschnitt)); k.disabled = nurTon; }
    for (const k of formate.knoepfe) {
      k.setAttribute('aria-pressed', String(k.dataset.wert === format));
      k.disabled = ohne && NUR_TON.includes(k.dataset.wert);
      k.title = k.disabled ? t('Dieser Clip hat keinen Ton.') : '';
      // Ein gewähltes Format bleibt auch in der kurzen Auswahl sichtbar.
      k.hidden = !alleFormate && k.dataset.wert !== format && !HAEUFIG.some(([w]) => w === k.dataset.wert);
    }
    setze(anderes, alleFormate ? t('Weniger Formate') : t('Weitere Formate'));
    anderes.setAttribute('aria-expanded', String(alleFormate));
    langsam.hidden = format !== 'webm';
    const begrenzbar = App.mitGroesse(format);
    for (const k of groessen.knoepfe) { k.setAttribute('aria-pressed', String(begrenzbar && Number(k.dataset.wert) === wahl.groesse)); k.disabled = !begrenzbar; }
    setze(groessenGrund, begrenzbar ? App.groessenSatz(wahl.groesse, dauerNeu(), ((finde(offen) || {}).bytes || Infinity) * behalten().reduce((n, [von, bis]) => n + bis - von, 0) / max) : t('Eine Höchstgröße gibt es nur für MP4, MKV, WebM und MOV.'));
    ohneBild.hidden = !nurTon;
    setze(ohneBild, t('{format} hat kein Bild.', { format: NAMEN[format] }));
    const masse = video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 16 / 9;
    const seiten = VERHAELTNIS[gewaehlt()], raum = spielraum();
    buehne.style.setProperty('--verhaeltnis', String(seiten ? seiten[0] / seiten[1] : masse));
    links.classList.toggle('schiebbar', !!raum);
    lageFeld.hidden = !raum;
    video.style.objectPosition = raum ? (raum.quer ? wahl.lage * 100 + '% 50%' : '50% ' + wahl.lage * 100 + '%') : '';
    zeichneZeichen();
    video.style.touchAction = raum ? (raum.quer ? 'pan-y' : 'pan-x') : '';  // in der anderen Richtung rollt der Finger weiter die Seite
    video.title = raum ? t('Zum Verschieben ziehen, zum Abspielen klicken') : '';
    if (raum) {
      lage.value = String(wahl.lage * 100);
      lage.setAttribute('aria-valuetext', lageSatz(raum.quer));
      zurMitte.style.visibility = wahl.lage === 0.5 ? 'hidden' : '';  // behält seinen Platz, sonst zuckt der Regler unter der Maus
    }
    blende.setAttribute('aria-checked', String(wahl.blende));
    blendSatz.hidden = !wahl.blende;
    for (const l of [laut, ...paar]) {
      const n = wahl[l.name];
      l.schild.hidden = (l === laut) === einzeln();
      l.regler.value = String(n);
      l.regler.disabled = gif || ohne;
      l.regler.setAttribute('aria-valuetext', n === 0 ? t('stumm') : t('{n} %', { n }));
      setze(l.wert, n === 0 ? l.stumm : l.satz(n));
    }
    // Gleich verschoben klingt die fertige Mischung schon wie das Ergebnis
    const beideGleich = !einzeln() || wahl.computer === wahl.mikrofon, zuHoeren = !beideGleich ? 100 : einzeln() ? wahl.computer : wahl.lautstaerke;
    keinTon.hidden = !ohne;
    ohneTon.hidden = ohne || !gif;
    zuLaut.hidden = ohne || gif || zuHoeren <= 100;
    nurMischung.hidden = ohne || gif || beideGleich;
    // Auch wer den Satz nicht sieht, soll am Regler erfahren, dass die Vorschau anders klingt
    const satz = [zuLaut, nurMischung].find((p) => !p.hidden);
    for (const { regler } of [laut, ...paar]) if (satz) regler.setAttribute('aria-describedby', satz.id); else regler.removeAttribute('aria-describedby');
    klang = gif ? 0 : zuHoeren;
    const hatFokus = [rueckgaengig, wiederholen, zuruecksetzen].includes(document.activeElement);
    rueckgaengig.disabled = !wahl.frueher.length;
    wiederholen.disabled = !wahl.spaeter.length;
    zuruecksetzen.disabled = !geaendert();
    if (hatFokus) App.fange(rueckgaengig.disabled ? wiederholen : rueckgaengig);
    zeichneZeit();
    zeichneSpeichern();
    for (const tu of haken.zeichnen) tu();
  };

  const springe = (sekunden) => {
    let t = Math.max(0, Math.min(sekunden, wahl.max / 10));
    // Beim Abspielen bleibt die Position in dem, was übrig bleibt.
    if (!video.paused) t = weiterBei(t) ?? ersteStelle();
    video.currentTime = t;
    zeichneZeit();
  };
  const ersteStelle = () => behalten()[0][0] / 10;
  // Ab `t` die nächste Stelle, die im neuen Clip vorkommt; null: danach kommt nichts mehr
  const weiterBei = (t) => {
    if (t < wahl.anfang / 10 - 0.002) return null;
    const naechstes = behalten().find(([, bis]) => t < bis / 10 - 0.002);
    return naechstes ? Math.max(t, naechstes[0] / 10) : null;
  };
  const pruefeGrenze = () => {
    if (!wahl || video.paused || video.seeking) return;
    const t = jetztBei(), ziel = video.ended ? null : weiterBei(t) ?? (t < wahl.anfang / 10 ? ersteStelle() : null);
    if (ziel === null) {
      video.pause();
      video.currentTime = ersteStelle();
    } else if (ziel - t > 0.002) video.currentTime = ziel;  // ein entferntes Stück überspringen
  };
  // timeupdate kommt nur etwa viermal je Sekunde, das Ende wäre damit zu ungenau.
  const takt = () => {
    pruefeGrenze();
    zeichneZeit();
    bild = video.paused ? 0 : requestAnimationFrame(takt);
  };
  const umschalten = () => {
    if (!wahl) return;
    if (!video.paused) { video.pause(); return; }
    const t = video.currentTime;
    const ab = video.ended || t < wahl.anfang / 10 ? null : weiterBei(t), letzte = behalten().pop()[1] / 10;
    if (ab === null || ab >= letzte - 0.05) video.currentTime = ersteStelle(); else if (ab - t > 0.002) video.currentTime = ab;
    video.play().catch(() => {});
  };
  spielen.addEventListener('click', umschalten);
  zumAnfang.addEventListener('click', () => { if (wahl) springe(ersteStelle()); });
  // Ein Bild weiter oder zurück, immer auf den Anfang eines Bildes. Ein Hauch dahinter, sonst zeigt der Browser gerundet noch das davor.
  const schritt = (richtung) => {
    if (!wahl) return;
    video.pause();
    const rate = (finde(offen) || {}).fps || 60, n = video.currentTime * rate;
    springe((richtung > 0 ? Math.floor(n + 0.05) + 1 : Math.ceil(n - 0.05) - 1) / rate + 1e-4);
  };
  bildDavor.addEventListener('click', () => schritt(-1));
  bildDanach.addEventListener('click', () => schritt(1));
  // Das Bild folgt der Maus. Erst ab ein paar Bildpunkten ist es ein Ziehen, bis dahin bleibt es ein Klick.
  const ZIEHEN_AB = 4;
  let zug = null, gezogen = false;
  video.addEventListener('pointerdown', (e) => {
    gezogen = false;
    const raum = wahl && e.button === 0 && e.isPrimary ? spielraum() : null;
    if (!raum) return;
    const { width, height } = video.getBoundingClientRect(), stelle = (z) => (raum.quer ? z.clientX : z.clientY);
    zug = { stelle, ab: stelle(e), lage: wahl.lage, weg: raum.frei * Math.max(width / video.videoWidth, height / video.videoHeight) };
    video.setPointerCapture(e.pointerId);
  });
  video.addEventListener('pointermove', (e) => {
    if (!zug || !wahl) return;
    const strecke = zug.stelle(e) - zug.ab;
    if (!gezogen && Math.abs(strecke) < ZIEHEN_AB) return;
    gezogen = true;
    links.classList.add('zieht');
    aendere(() => { wahl.lage = Math.round(Math.max(0, Math.min(1, zug.lage - strecke / zug.weg)) * 1e4) / 1e4; }, video);
  });
  const lasse = () => { zug = null; links.classList.remove('zieht'); };
  video.addEventListener('lostpointercapture', lasse);
  video.addEventListener('click', () => { if (gezogen) gezogen = false; else umschalten(); });
  video.addEventListener('play', () => { beschrifte(spielen, 'pause', t('Pause'), t('Pause (Leertaste)')); if (!bild) bild = requestAnimationFrame(takt); });
  const zeigeAbspielen = () => beschrifte(spielen, 'spielen', t('Abspielen'), t('Abspielen (Leertaste)'));
  video.addEventListener('pause', () => { zeigeAbspielen(); zeichneZeit(); });
  video.addEventListener('timeupdate', () => { pruefeGrenze(); zeichneZeit(); });
  // WebKitGTK meldet „ended“ auch, wenn jemand im Stand ans Ende springt. Dort soll die Stelle bleiben
  let lief = false;
  video.addEventListener('play', () => { lief = true; });
  video.addEventListener('seeking', () => { if (video.paused) lief = false; });
  video.addEventListener('ended', () => { if (wahl && lief) video.currentTime = ersteStelle(); });
  video.addEventListener('seeked', zeichneZeit);
  video.addEventListener('loadedmetadata', () => {
    if (zurStelle !== null) video.currentTime = zurStelle;
    zurStelle = null;
    zeichne();
  });
  video.addEventListener('loadeddata', () => {  // erst das große Bild
    if (finde(offen) && !video.videoWidth) stoerung.hidden = false;  // Handyvideos in HEVC: Ohne passenden Decoder kommt nur der Ton, und kein Fehler
  });
  video.addEventListener('error', () => { if (offen !== null) stoerung.hidden = false; });
  // Wechselt die Anordnung (bearbeiten.css), ist in WebKitGTK das stehende Bild weg, bis ein neues kommt. Ein Sprung um einen Hauch holt es zurück
  matchMedia('(max-width:839px)').addEventListener('change', () => {
    if (wahl && video.paused && video.duration) video.currentTime += video.currentTime + 1e-4 < video.duration ? 1e-4 : -1e-4;
  });

  // Setzt eine Grenze, aber so, dass immer mindestens 0,5 s übrig bleiben. Auch Bruchteile eines Zehntels zählen, auf die Millisekunde.
  const grenze = (g, zehntel) => {
    if (g === vorn) {
      wahl.anfang = Math.max(0, Math.min(zehntel, wahl.ende - ABSTAND));
      while (wahl.anfang > 0 && summe() < ABSTAND) wahl.anfang = Math.max(0, wahl.anfang - 1);
    } else {
      wahl.ende = Math.min(wahl.max, Math.max(zehntel, wahl.anfang + ABSTAND));
      while (wahl.ende < wahl.max && summe() < ABSTAND) wahl.ende = Math.min(wahl.max, wahl.ende + 1);
    }
  };

  // Jede Änderung läuft hier durch und wird ein Schritt für „Rückgängig“. `regler`: Ein Zug daran oder schnell
  // hintereinander gedrückte Pfeiltasten sind zusammen ein Schritt.
  let folge = null, folgeZeit = 0, haelt = false;
  // Wie es beim Drücken der Maustaste stand; Esc stellt das wieder her, was auch immer gerade gezogen wird. `greift`: das Element, das die Maus hält
  let vorDemZug = null, greift = null, abgebrochen = false;
  document.addEventListener('pointerdown', (e) => {
    if (haelt && !e.isPrimary) return;  // ein zweiter Finger beginnt keinen neuen Zug
    haelt = true;
    folge = greift = null;
    abgebrochen = false;
    vorDemZug = wahl && { stand: abbild(), frueher: [...wahl.frueher], spaeter: [...wahl.spaeter], zeit: video.currentTime };
  }, true);
  for (const ende of ['pointerup', 'pointercancel']) document.addEventListener(ende, () => { haelt = abgebrochen = false; folge = greift = vorDemZug = null; }, true);
  document.addEventListener('gotpointercapture', (e) => { greift = { element: e.target, id: e.pointerId }; }, true);
  const brichZugAb = () => {
    if (!vorDemZug || !wahl || abgebrochen) return;
    const { stand, frueher, spaeter, zeit } = vorDemZug;
    abgebrochen = true;  // ein Regler folgt der Maus bis zum Loslassen weiter, das zählt nicht mehr
    if (greift && greift.element.hasPointerCapture(greift.id)) greift.element.releasePointerCapture(greift.id);
    Object.assign(wahl, { frueher, spaeter });
    stelleHer(stand);
    if (video.paused ? video.currentTime !== zeit : greift && greift.element !== video) springe(zeit);
  };
  const aendere = (tu, regler = null) => {
    if (!wahl) return;
    if (abgebrochen) { zeichne(); return; }
    const vorher = abbild();
    tu();
    const nachher = abbild();
    if (nachher !== vorher) {
      const weiter = regler && folge === regler && (haelt || performance.now() - folgeZeit < 1000);
      folge = regler;
      folgeZeit = performance.now();
      wahl.spaeter = [];
      if (!weiter) wahl.frueher.push(vorher);
      else if (wahl.frueher[wahl.frueher.length - 1] === nachher) { wahl.frueher.pop(); folge = null; }  // wieder wie zuvor: kein Schritt
      vergissMeldung();
      merkeBald();
    }
    zeichne();
  };
  // „Gespeichert als …“ gilt nur, bis man weiter ändert
  const vergissMeldung = () => {
    const s = App.stand.schnitt;
    if (s && s.pfad === offen && s.zustand === 'fertig') veraltet = JSON.stringify(s);
  };
  const stelleHer = (stand) => {
    Object.assign(wahl, JSON.parse(stand));
    folge = null;
    merkeBald();
    zeichne();
    if (!video.paused) pruefeGrenze();
  };
  const teile = () => {
    if (!wahl) return;
    const hier = Math.round(video.currentTime * 1000) / 100;
    if (hier < wahl.anfang || hier > wahl.ende) return App.toast(t('Hier lässt sich nicht teilen: Die Stelle liegt außerhalb von Anfang und Ende.'));
    if ([wahl.anfang, wahl.ende, ...wahl.teile.flatMap((s) => [s.von, s.bis])].some((r) => Math.abs(r - hier) < KUERZESTES)) {
      return App.toast(t('Hier lässt sich nicht teilen: Die Stelle liegt zu nah an einem Rand.'));
    }
    if (wahl.teile.length >= MEISTE_STUECKE) return App.toast(t('Mehr als {n} Stücke gehen nicht.', { n: MEISTE_STUECKE }));
    aendere(() => { wahl.teile = wahl.teile.flatMap((s) => (s.von < hier && hier < s.bis ? [{ ...s, bis: hier }, { ...s, von: hier }] : [s])); });
  };
  const entferne = () => {
    if (!wahl || entfernen.disabled) return;
    const dieses = sichtbare()[stelle(video.currentTime)].teil;
    aendere(() => { wahl.teile = wahl.teile.map((s) => (s === dieses ? { ...s, weg: !s.weg } : s)); });
    if (!video.paused) pruefeGrenze();
  };
  const gehSchritt = (von, nach) => {
    if (!wahl || !wahl[von].length) return;
    wahl[nach].push(abbild());
    vergissMeldung();
    stelleHer(wahl[von].pop());
  };
  const nimmZurueck = () => gehSchritt('frueher', 'spaeter'), wiederhole = () => gehSchritt('spaeter', 'frueher');
  const setzeGrenze = (g) => aendere(() => grenze(g, Math.round(video.currentTime * 1000) / 100));
  teilen.addEventListener('click', teile);
  entfernen.addEventListener('click', entferne);
  rueckgaengig.addEventListener('click', nimmZurueck);
  wiederholen.addEventListener('click', wiederhole);
  zuruecksetzen.addEventListener('click', () => aendere(() => Object.assign(wahl, frisch(wahl.max))));
  // Nach einem Mausklick spielt die Leertaste ab, statt den Knopf ein zweites Mal zu drücken. Wer mit Tab zu ihm kam, drückt ihn damit.
  let mitMaus = false;
  document.addEventListener('pointerdown', () => { mitMaus = true; }, true);
  document.addEventListener('keydown', (e) => { if (e.key === 'Tab') mitMaus = false; }, true);
  const TIPPT = 'textarea, select, [contenteditable], input:not([type=range], [type=checkbox], [type=radio], [type=button], [type=color])';
  const TASTEN = { t: teile, delete: entferne, i: () => setzeGrenze(vorn), o: () => setzeGrenze(hinten), ',': () => schritt(-1), '.': () => schritt(1) };
  // Gilt auf der ganzen Seite, wohin auch immer der letzte Klick ging, nur nicht beim Tippen
  document.addEventListener('keydown', (e) => {
    if (seite.hidden || e.defaultPrevented || e.altKey || e.isComposing || document.querySelector('dialog[open]')) return;
    const taste = e.key.toLowerCase(), tippt = e.target.matches(TIPPT);
    if (taste === 'escape') {
      if (e.repeat) { /* gedrückt gehalten, meint nur das Erste */ } else if (haelt) brichZugAb(); else if (tippt) links.focus({ preventScroll: true }); else App.gehe('clips');
    } else if (tippt) return;
    else if (e.ctrlKey || e.metaKey) {
      const tu = taste === 'z' ? (e.shiftKey ? wiederhole : nimmZurueck) : taste === 'y' && !e.shiftKey ? wiederhole : null;
      if (!tu) return;
      if (!e.repeat && !haelt) tu();
    } else if (e.shiftKey) return;
    else if (taste === ' ') {
      if (e.target.tagName === 'BUTTON' && !mitMaus) return;  // der Knopf drückt sich damit selbst
      if (!e.repeat) umschalten();
    } else if (TASTEN[taste]) {
      if (!haelt && (!e.repeat || taste === ',' || taste === '.')) TASTEN[taste]();
    } else return;
    e.preventDefault();
  });
  const mitLage = () => ({ ausschnitt: gewaehlt(), ...(gewaehlt() !== 'original' && wahl.lage !== 0.5 && { lage: wahl.lage }) });
  standbild.addEventListener('click', () => {
    if (wahl) App.senden('standbild', { pfad: offen, zeit: zurStelle ?? video.currentTime, ...mitLage(), ...Object.assign({}, ...haken.standbild.map((tu) => tu())) });
  });
  lage.addEventListener('input', () => aendere(() => { wahl.lage = Number(lage.value) / 100; }, lage));
  zurMitte.addEventListener('click', () => { aendere(() => { wahl.lage = 0.5; }); lage.focus(); });
  blende.addEventListener('click', () => aendere(() => { wahl.blende = !wahl.blende; }));
  // Eine Grenze mit ihrem Griff verschieben, auf ganze Millisekunden; das Video zeigt das Bild dort
  const schiebe = (g, zehntel) => {
    video.pause();
    aendere(() => grenze(g, Math.round(zehntel * 100) / 100), g.griff);
    // am Ende das letzte Bild davor zeigen
    springe(g === vorn ? wahl.anfang / 10 : wahl.ende / 10 - Math.min(0.05, 0.5 / ((finde(offen) || {}).fps || 10)));
  };
  for (const g of [vorn, hinten]) g.hier.addEventListener('click', () => setzeGrenze(g));

  const sende = (kopie) => {
    if (!wahl) return;
    const { format } = wahl, bleibt = behalten().map(([von, bis]) => [von, bis].map((z) => Math.round(z * 100) / 1000));
    // Der Regler kennt nur Zehntel. Steht er ganz rechts, zählt das wahre Ende, sonst fehlten die letzten Bilder
    const letztes = bleibt[bleibt.length - 1];
    if (letztes[1] === wahl.max / 10) letztes[1] = Math.max(letztes[1], (finde(offen) || {}).dauer || 0);
    App.senden('schneiden', {
      pfad: offen, anfang: bleibt[0][0], ende: bleibt[bleibt.length - 1][1], ...mitLage(),
      lautstaerke: format === 'gif' ? 0 : wahl.lautstaerke, format,
      groesse: App.mitGroesse(format) ? wahl.groesse : 0, kopieren: kopie,
      ...(bleibt.length > 1 && { stuecke: bleibt }), ...(wahl.blende && { blende: true }),
      ...(einzeln() && format !== 'gif' && (wahl.computer !== 100 || wahl.mikrofon !== 100) && { computer: wahl.computer, mikrofon: wahl.mikrofon }),
      ...Object.assign({}, ...haken.senden.map((tu) => tu(bleibt))),
    });
    // Lehnt Python ab, kommt kein neuer Stand; dann nach kurzer Zeit wieder freigeben.
    gesendet = setTimeout(() => { gesendet = 0; zeichneSpeichern(); }, 1500);
    zeichneSpeichern();
  };
  speichern.addEventListener('click', () => sende(false));
  speichernKopieren.addEventListener('click', () => sende(true));
  abbrechen.addEventListener('click', () => App.senden('schnitt_abbrechen'));
  kopieren.addEventListener('click', () => App.senden('kopieren', { pfad: App.stand.schnitt.ergebnis }));

  const merkeOffen = () => {
    if (offen === null) return;
    if (wahl.frueher.length || wahl.spaeter.length || geaendert()) gemerkt.set(offen, { wahl, zeit: zurStelle ?? video.currentTime });
    else gemerkt.delete(offen);
    halte();
  };
  // Stürzt der Webprozess ab, lädt Clipsel die Seite neu, und niemand hat sie vorher gefragt. Nicht bei jedem Ruck eines Reglers
  let merkZeit = 0;
  const merkeBald = () => { clearTimeout(merkZeit); merkZeit = setTimeout(merkeOffen, 1000); };
  document.addEventListener('merken', merkeOffen);  // Linux: bevor der Webprozess eines lange geschlossenen Fensters endet
  const schliesse = () => {
    wunsch = null;
    if (offen === null) return;
    merkeOffen();
    offen = null;
    wahl = null;
    zurStelle = folge = null;
    cancelAnimationFrame(bild);
    bild = 0;
    for (const tu of haken.zu) tu();
    lasse();
    video.pause();
    video.removeAttribute('src');
    video.load();
    zeigeAbspielen();
  };
  const oeffne = (pfad) => {
    if (pfad === offen) return;
    schliesse();
    const c = finde(pfad);
    spalten.hidden = standbild.hidden = zuruecksetzen.hidden = !c;
    if (!c) { wunsch = pfad; setze(titel, t('Clip wird geladen …')); return; }
    offen = pfad;
    alleFormate = false;
    const max = Math.max(1, Math.round(c.dauer * 10));
    const bisher = gemerkt.get(pfad), passt = !!bisher && bisher.wahl.max === max;  // eine andere Länge: nicht mehr derselbe Clip
    wahl = passt ? { ...frisch(max), ...bisher.wahl } : { ...frisch(max), max, frueher: [], spaeter: [] };
    zurStelle = passt ? bisher.zeit : null;
    setze(titel, c.name);
    titel.title = c.name;  // in der Zeile vielleicht gekürzt
    stoerung.hidden = true;
    video.src = c.adresse;
    zeichne();
    App.fange(links);
    window.scrollTo(0, 0);
  };
  zurueck.addEventListener('click', () => App.gehe('clips'));
  anderes.addEventListener('click', () => { alleFormate = !alleFormate; zeichne(); });

  window.Editor = { neu, setze, sek, werkzeug, zeigeReiter, video, buehne, spur, bahn, links, rechts, haken, aendere, springe, sichtbare, behalten, stelle, teilBei, dauerNeu, zeichne, orte: { stueck: stueckOrt, text: textOrt, zoom: zoomOrt }, mass: neuesMass, nurTon: () => NUR_TON.includes(wahl.format), wahl: () => wahl, clip: () => finde(offen) };
  Object.assign(window.Editor, { umschalten, schiebe, vorn, hinten });  // für zeitleiste.js
  App.beiBearbeiten(oeffne);
  App.beiUmbenannt((alt, c) => {
    if (!c) return;
    const war = alt === offen;
    if (war) schliesse();  // merkt sich den Schnitt noch unter dem alten Namen
    const bisher = gemerkt.get(alt);
    gemerkt.delete(alt);
    if (bisher) gemerkt.set(c.pfad, bisher); else gemerkt.delete(c.pfad);
    halte();
    if (war) oeffne(c.pfad);
  });
  App.beiAenderung((g) => {
    if (g.has('clips')) {
      if (wunsch !== null && finde(wunsch)) oeffne(wunsch);
      else if (offen !== null && !finde(offen)) { App.gehe('clips'); App.toast(t('Der Clip ist nicht mehr im Ordner.')); }
      // Ein gelöschter Clip verliert seinen Schnitt. Solange noch Clips gelesen werden, fehlt mancher nur vorerst.
      if (!App.stand.clips_offen) {
        for (const pfad of gemerkt.keys()) if (!finde(pfad)) gemerkt.delete(pfad);
        halte();
      }
    }
    if (g.has('einstellungen') && wahl) zeichneZeichen();
    if (g.has('schnitt')) {
      const eben = gesendet;
      if (beschaeftigt(App.stand.schnitt)) veraltet = '';
      clearTimeout(gesendet);
      gesendet = 0;
      zeichneSpeichern();
      if (eben) lauf.scrollIntoView({ block: 'nearest' });  // im kleinen Fenster läge der Fortschritt unter dem Rand
    }
  });
  document.addEventListener('seite', (e) => { if (e.detail !== 'bearbeiten') schliesse(); });
})();

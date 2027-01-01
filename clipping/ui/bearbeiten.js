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

  const kopf = neu('div', 'abspielkopf', '', seite);
  const zurueck = neu('button', 'b q verweis', t('Zurück zu den Clips'), kopf);
  const titel = neu('h1', '', '', kopf);
  const spalten = neu('div', 'spalten', '', seite);

  const links = neu('section', 'schnitt', '', spalten);
  links.setAttribute('aria-label', t('Vorschau und Schnitt'));
  links.tabIndex = -1;  // nimmt den Fokus bei einem Klick ins Bild, sonst gingen T, Entf und Strg+Z danach ins Leere
  const buehne = neu('div', 'vorschaubuehne', '', links);
  const video = neu('video', '', '', buehne);
  video.preload = 'auto';
  video.playsInline = true;
  video.disablePictureInPicture = true;
  // Das Wasserzeichen, wie es im neuen Clip steht: Der Rahmen liegt genau über dem Video, alles darin rechnet in Prozent
  const zeichenRahmen = neu('div', 'zeichenrahmen', '', buehne), zeichen = neu('img', '', '', zeichenRahmen);
  zeichen.src = 'wasserzeichen.png';
  zeichen.alt = '';  // die Einstellung sagt, was es ist; hier zählt nur, wo es steht
  // Nur zu sehen, wenn neben dem Ausschnitt noch Bild übrig ist
  const lageFeld = neu('div', 'lage', '', links);
  const lageSchild = neu('label', '', '', lageFeld);
  neu('span', '', t('Ausschnitt verschieben'), lageSchild);
  const lage = neu('input', 'regler', '', lageSchild);
  lage.type = 'range';
  const zurMitte = neu('button', 'b q verweis', t('Zur Mitte'), lageFeld);
  const stoerung = neu('p', 'leise stoerung', t('Dieser Clip lässt sich hier nicht abspielen. Im Clip-Ordner kannst du ihn mit einem anderen Programm öffnen.'), links);
  const leiste = neu('div', 'leiste', '', links);
  const spielen = neu('button', 'b spielen', t('Abspielen'), leiste);
  // Die Griffe liegen neben der Leiste, nicht in ihr: Dort schnitte sie `overflow` am Anschlag halb ab, und Vorleseprogramme
  // kennen in einem Regler keine weiteren. In dieser Reihenfolge kommt auch Tab an ihnen vorbei.
  const bahn = neu('div', 'bahn', '', leiste);
  const griffe = [neu('div', 'griff anfang', '', bahn)];
  const spur = neu('div', 'spur', '', bahn);
  griffe.push(neu('div', 'griff ende', '', bahn));
  griffe.forEach((g, i) => {
    g.tabIndex = 0;
    g.setAttribute('role', 'slider');
    g.setAttribute('aria-label', i ? t('Ende') : t('Anfang'));
    g.setAttribute('aria-valuemin', '0');
  });
  const streifen = neu('div', 'streifen', '', spur);
  streifen.setAttribute('aria-hidden', 'true');
  spur.tabIndex = 0;
  spur.setAttribute('role', 'slider');
  spur.setAttribute('aria-label', t('Abspielposition'));
  spur.setAttribute('aria-valuemin', '0');
  const auswahl = neu('div', 'auswahl', '', spur), stuecke = neu('div', 'stuecke', '', spur), zeiger = neu('div', 'zeiger', '', spur);
  const dauerFeld = neu('span', 'auswahldauer', '', leiste);
  dauerFeld.title = t('So lang wird der neue Clip');
  const grenzen = neu('div', 'grenzen', '', links);
  // `satz` nennt die Grenze mit ihrer Zeit. Vorn steht der Knopf links von der Zeit, hinten rechts.
  const baueGrenze = (griff, hierText, satz) => {
    const feld = neu('div', '', '', grenzen);
    const hier = neu('button', 'b', hierText, feld), wert = neu('span', '', '', feld);
    if (griff !== griffe[0]) feld.prepend(wert);
    return { satz, wert, griff, hier };
  };
  const vorn = baueGrenze(griffe[0], t('Anfang hier'), (zeit) => t('Anfang: {zeit}', { zeit })), hinten = baueGrenze(griffe[1], t('Ende hier'), (zeit) => t('Ende: {zeit}', { zeit }));
  // Alles für mehrere Stücke außer „Hier teilen“ erscheint erst nach dem ersten Teilen.
  const werkzeuge = neu('div', 'werkzeuge', '', links);
  const teilen = neu('button', 'b', t('Hier teilen'), werkzeuge);
  teilen.title = t('Teilt den Clip an der Abspielposition, damit du ein Stück daraus entfernen kannst (Taste T)');
  const entfernen = neu('button', 'b', t('Stück entfernen'), werkzeuge);
  const rueckgaengig = neu('button', 'b', t('Rückgängig'), werkzeuge);
  rueckgaengig.title = t('Nimmt die letzte Änderung zurück (Strg+Z)');
  const zuruecksetzen = neu('button', 'b q verweis', t('Alles zurücksetzen'), werkzeuge);
  const standbild = neu('button', 'b q verweis standbild', t('Bild speichern'), werkzeuge);
  standbild.title = t('Speichert das gezeigte Bild als PNG im Clip-Ordner');
  const hilfe = neu('p', 'leise grund hilfe', '', links);
  hilfe.setAttribute('role', 'status');
  const blendFeld = neu('div', 'blende', '', links);
  const blendSchild = neu('div', '', '', blendFeld);
  const blendName = neu('span', '', t('Weich ein- und ausblenden'), blendSchild), blendSatz = neu('span', 'leise', t('Bild und Ton. Du siehst und hörst es erst im fertigen Clip.'), blendSchild);
  blendName.id = 'blend-name';
  blendSatz.id = 'blend-satz';
  const blende = neu('button', 'schalter', '', blendFeld);
  blende.setAttribute('role', 'switch');
  blende.setAttribute('aria-labelledby', blendName.id);
  blende.setAttribute('aria-describedby', blendSatz.id);

  const rechts = neu('section', 'wahlen', '', spalten);
  rechts.setAttribute('aria-label', t('Einstellungen für diesen Clip'));
  const gruppe = (ueberschrift, klasse, werte, beiWahl) => {
    const feld = neu('div', '', '', rechts);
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
  const ausschnitte = gruppe(t('Ausschnitt'), 'wahl zwei', [['original', t('Original')], ['quadrat', t('Quadrat')], ['hochkant', t('Hochkant 9:16')], ['klassisch', t('Klassisch 4:3')]],
    (w) => aendere(() => { wahl.ausschnitt = w; }));
  const ohneBild = neu('p', 'leise grund', '', ausschnitte.feld);
  const lautFeld = neu('div', '', '', rechts);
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
  const tempi = gruppe(t('Tempo'), 'wahl vier', [['0.5', App.zahl(0.5, 1) + '×'], ['1', '1×'], ['1.5', App.zahl(1.5, 1) + '×'], ['2', '2×']], (w) => aendere(() => { wahl.tempo = Number(w); }));
  const formate = gruppe(t('Speichern als'), 'wahl', [...HAEUFIG, ...WEITERE], (w) => aendere(() => { wahl.format = w; }));
  const langsam = neu('p', 'leise grund', t('WebM ist klein, das Speichern dauert länger.'), formate.feld);
  const anderes = neu('button', 'b q verweis anderes', '', formate.feld);

  const groessen = gruppe(t('Größe'), 'wahl vier', Object.entries(App.GROESSEN), (w) => aendere(() => { wahl.groesse = Number(w); }));
  const groessenGrund = neu('p', 'leise grund', '', groessen.feld);

  const unten = neu('div', 'speichern', '', rechts);
  unten.tabIndex = -1;  // nimmt den Fokus auf, solange die Knöpfe gesperrt sind; nicht „Abbrechen“, das träfe ein zweites Enter
  new ResizeObserver(() => { if (unten.offsetHeight) document.documentElement.style.setProperty('--speichern', unten.offsetHeight + 'px'); }).observe(unten);
  const reihe = neu('div', 'knopfreihe', '', unten);
  const speichern = neu('button', 'b p', t('Neuen Clip speichern'), reihe);
  const speichernKopieren = neu('button', 'b', t('Speichern und kopieren'), reihe);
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
  neu('p', 'leise grund', t('Das Original bleibt immer erhalten.'), unten);

  let offen = null;    // pfad des bearbeiteten Clips
  let wunsch = null;   // pfad, der geöffnet wird, sobald er in der Liste steht
  // { anfang, ende, max (Zehntel), teile, frueher, tempo, ausschnitt, lage, blende, lautstaerke, computer, mikrofon, format, groesse (MB) }
  // computer und mikrofon zählen statt lautstaerke, wenn der Clip beide Töne auch einzeln hat.
  // lage: 0 ist ganz links oder oben, 0.5 die Mitte, 1 ganz rechts oder unten.
  // teile: [{ von, bis, weg }] über den ganzen Clip, lückenlos; Anfang und Ende begrenzen sie nur. frueher: die Stände davor.
  let wahl = null;
  // Was man an einem Clip ändern kann, so wie er beim ersten Öffnen dasteht
  const frisch = (max) => ({ anfang: 0, ende: max, teile: [{ von: 0, bis: max, weg: false }], tempo: 1, ausschnitt: 'original', lage: 0.5, blende: false, lautstaerke: 100, computer: 100, mikrofon: 100, format: 'mp4', groesse: 0 });
  // Der Stand davon als Text, für Rückgängig, Zurücksetzen und das Merken
  const abbild = () => { const { max, frueher, ...rest } = wahl; return JSON.stringify(rest); };
  const geaendert = () => abbild() !== JSON.stringify(frisch(wahl.max));
  // pfad -> { wahl, zeit } der geänderten Clips, bis das Programm endet, auch über das Neuladen für eine andere Sprache
  const gemerkt = new Map(JSON.parse(App.gemerkt('schnitte') || '[]'));
  const halte = () => App.merke('schnitte', JSON.stringify([...gemerkt]));
  let zurStelle = null;       // die gemerkte Stelle, bis das Video sie annehmen kann
  let bild = 0;        // laufende requestAnimationFrame-Nummer
  let alleFormate = false;
  let gesendet = 0;    // sperrt die Knöpfe, bis Python den Stand meldet
  const finde = (pfad) => (App.stand.clips || []).find((c) => c.pfad === pfad);
  const beschaeftigt = (s) => !!s && (s.zustand === 'wartet' || s.zustand === 'laeuft');

  // Die Stücke zwischen Anfang und Ende
  const sichtbare = () => wahl.teile.map((s) => ({ ...s, teil: s, von: Math.max(s.von, wahl.anfang), bis: Math.min(s.bis, wahl.ende) })).filter((s) => s.bis > s.von);
  // Was im neuen Clip bleibt: Nachbarn zusammengelegt, Splitter an den Grenzen weggelassen
  const behalten = () => {
    const aus = [];
    for (const { von, bis, weg } of sichtbare()) {
      const davor = aus[aus.length - 1];
      if (weg) continue;
      if (davor && davor[1] === von) davor[1] = bis; else aus.push([von, bis]);
    }
    return aus.filter(([von, bis]) => bis - von >= 1);
  };
  const summe = () => behalten().reduce((s, [von, bis]) => s + bis - von, 0);
  // Das Stück unter dem Zeiger; genau auf einer Teilung ist es das rechte. Der Browser rundet Zeiten ein wenig.
  const stelle = (sekunden) => {
    const alle = sichtbare(), t = sekunden * 10 + 0.02;
    return t < wahl.anfang || t > wahl.ende + 0.04 ? -1 : Math.min(alle.length - 1, alle.findIndex((s, i) => t < s.bis || i === alle.length - 1));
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
    const alle = sichtbare(), hier = stelle(video.currentTime || 0), mehrere = alle.length > 1;
    const stand = JSON.stringify([alle, hier, wahl.max]);
    if (stand === gezeigt) return;
    gezeigt = stand;
    stuecke.replaceChildren(...(mehrere ? alle : []).map((s, i) => {
      const e = neu('div', 'stueck' + (s.weg ? ' weg' : '') + (i === hier ? ' hier' : ''));
      e.style.left = s.von / wahl.max * 100 + '%';
      e.style.width = (s.bis - s.von) / wahl.max * 100 + '%';
      return e;
    }));
    const hatFokus = entfernen === document.activeElement;  // vorher fragen, danach weiß es der Browser nicht mehr
    entfernen.hidden = !mehrere;
    const s = alle[hier], weg = alle.filter((x) => x.weg).length;
    setze(entfernen, s && s.weg ? t('Stück zurückholen') : t('Stück entfernen'));
    entfernen.disabled = !s || (!s.weg && summe() - (s.bis - s.von) < ABSTAND);
    entfernen.title = entfernen.disabled ? t('Ein Stück muss übrig bleiben') : t('Taste Entf');
    if (hatFokus) App.fange(teilen);
    hilfe.hidden = !mehrere;
    setze(hilfe, !mehrere ? '' : !weg ? t('Klicke in der Leiste auf das Stück, das weg soll, und dann auf „Stück entfernen“.')
      : weg === 1 ? t('1 Stück ist entfernt. Beim Abspielen wird es übersprungen.') : t('{n} Stücke sind entfernt. Beim Abspielen werden sie übersprungen.', { n: weg }));
  };
  const zeichneZeit = () => {
    if (!wahl) return;
    const jetzt = video.currentTime || 0, ganz = wahl.max / 10 || 1;
    zeiger.style.left = Math.min(100, jetzt / ganz * 100) + '%';
    zeichneStuecke();
    spur.setAttribute('aria-valuenow', jetzt.toFixed(1));
    const alle = sichtbare(), hier = stelle(jetzt), zeit = sek(jetzt * 10), werte = { zeit, n: hier + 1, alle: alle.length };
    spur.setAttribute('aria-valuetext', alle.length < 2 || hier < 0 ? zeit
      : alle[hier].weg ? t('{zeit}, Stück {n} von {alle}, entfernt', werte) : t('{zeit}, Stück {n} von {alle}', werte));
  };
  const zeichneSpeichern = () => {
    const s = App.stand.schnitt, meiner = s && s.pfad === offen ? s : null, hatFokus = unten.contains(document.activeElement);
    speichern.disabled = speichernKopieren.disabled = !wahl || beschaeftigt(s) || !!gesendet;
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
    const { anfang, ende, max, format, tempo } = wahl, bleibt = summe();
    for (const [g, wert] of [[vorn, anfang], [hinten, ende]]) {
      g.griff.setAttribute('aria-valuemax', String(max / 10));
      g.griff.setAttribute('aria-valuenow', String(wert / 10));
      g.griff.setAttribute('aria-valuetext', sek(wert));
      g.griff.style.left = wert / max * 100 + '%';
      setze(g.wert, g.satz(sek(wert)));
    }
    auswahl.style.left = anfang / max * 100 + '%';
    auswahl.style.width = (ende - anfang) / max * 100 + '%';
    spur.setAttribute('aria-valuemax', String(max / 10));
    setze(dauerFeld, sek(bleibt / tempo));
    video.playbackRate = video.defaultPlaybackRate = tempo;  // ein neu geladenes Video beginnt mit der Vorgabe
    for (const k of tempi.knoepfe) k.setAttribute('aria-pressed', String(Number(k.dataset.wert) === tempo));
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
    setze(groessenGrund, begrenzbar ? App.groessenSatz(wahl.groesse, bleibt / 10 / tempo, ((finde(offen) || {}).bytes || Infinity) * bleibt / max) : t('Eine Höchstgröße gibt es nur für MP4, MKV, WebM und MOV.'));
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
    const gleich = !einzeln() || wahl.computer === wahl.mikrofon, zuHoeren = !gleich ? 100 : einzeln() ? wahl.computer : wahl.lautstaerke;
    keinTon.hidden = !ohne;
    ohneTon.hidden = ohne || !gif;
    zuLaut.hidden = ohne || gif || zuHoeren <= 100;
    nurMischung.hidden = ohne || gif || gleich;
    // Auch wer den Satz nicht sieht, soll am Regler erfahren, dass die Vorschau anders klingt
    const satz = [zuLaut, nurMischung].find((p) => !p.hidden);
    for (const { regler } of [laut, ...paar]) if (satz) regler.setAttribute('aria-describedby', satz.id); else regler.removeAttribute('aria-describedby');
    video.volume = Math.min(zuHoeren, 100) / 100;
    video.muted = gif || zuHoeren === 0;
    const hatFokus = [rueckgaengig, zuruecksetzen].includes(document.activeElement);
    rueckgaengig.hidden = !wahl.frueher.length;
    zuruecksetzen.hidden = !geaendert();
    if (hatFokus) App.fange(rueckgaengig.hidden ? teilen : rueckgaengig);
    zeichneZeit();
    zeichneSpeichern();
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
    const t = video.currentTime, ziel = video.ended ? null : weiterBei(t) ?? (t < wahl.anfang / 10 ? ersteStelle() : null);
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
  video.addEventListener('play', () => { setze(spielen, t('Pause')); if (!bild) bild = requestAnimationFrame(takt); });
  video.addEventListener('pause', () => { setze(spielen, t('Abspielen')); zeichneZeit(); });
  video.addEventListener('timeupdate', () => { pruefeGrenze(); zeichneZeit(); });
  video.addEventListener('ended', () => { if (wahl) video.currentTime = ersteStelle(); });
  video.addEventListener('seeked', zeichneZeit);
  video.addEventListener('loadedmetadata', () => {
    if (zurStelle !== null) video.currentTime = zurStelle;
    zurStelle = null;
    zeichne();
  });
  video.addEventListener('loadeddata', () => {  // erst das große Bild
    const c = finde(offen);
    if (!c) return;
    if (!video.videoWidth) { stoerung.hidden = false; return; }  // Handyvideos in HEVC: Ohne passenden Decoder kommt nur der Ton, und kein Fehler
    baueStreifen(c.adresse);
  });
  video.addEventListener('error', () => { if (offen !== null) stoerung.hidden = false; });

  // Bildstreifen: Ein zweites, unsichtbares Video springt von Stelle zu Stelle und wird abgezeichnet. Zeichnen geht auch
  // bei file://, nur zurücklesen dürfte man die Bilder nicht. Ohne Bilder bleibt die Spur einfarbig.
  const BILDZEIT = 5000;  // ms; wer für ein Bild länger braucht, bekommt keinen Streifen
  let haltStreifen = () => {};
  const baueStreifen = (adresse) => {
    haltStreifen();
    const helfer = document.createElement('video');
    helfer.muted = true;
    helfer.preload = 'auto';
    let wecker = 0, stelle = 0, bilder = [], lebt = true;
    const lasseLos = () => {  // Windows sperrt die Datei, solange das Video sie offen hat
      lebt = false;
      clearTimeout(wecker);
      video.removeEventListener('pause', weiter);
      helfer.removeAttribute('src');
      helfer.load();
    };
    const gibAuf = () => { lasseLos(); spur.classList.remove('mit-bildern'); streifen.replaceChildren(); };
    function weiter() {
      if (!lebt || !bilder.length) return;
      clearTimeout(wecker);
      if (!video.paused) return;  // das Abspielen geht vor, „pause“ macht hier weiter
      wecker = setTimeout(gibAuf, BILDZEIT);
      helfer.currentTime = (stelle + 0.5) / bilder.length * helfer.duration;
    }
    helfer.addEventListener('loadeddata', () => {  // nicht früher: ohne ein erstes Bild bliebe das erste Feld manchmal leer
      if (!lebt) return;
      if (!helfer.videoWidth || !Number.isFinite(helfer.duration)) return gibAuf();
      const hoch = spur.clientHeight || 44, breit = Math.round(hoch * helfer.videoWidth / helfer.videoHeight);
      const dichte = Math.min(2, window.devicePixelRatio || 1);
      const anzahl = Math.max(4, Math.min(24, Math.round(spur.clientWidth / breit)));
      bilder = Array.from({ length: anzahl }, () => {
        const b = document.createElement('canvas');
        b.width = Math.round(breit * dichte);
        b.height = Math.round(hoch * dichte);
        return b;
      });
      streifen.replaceChildren(...bilder);
      weiter();
    });
    helfer.addEventListener('seeked', () => {
      if (!lebt || !bilder.length) return;
      const b = bilder[stelle];
      try { b.getContext('2d').drawImage(helfer, 0, 0, b.width, b.height); } catch (_) { return gibAuf(); }
      spur.classList.add('mit-bildern');
      stelle += 1;
      clearTimeout(wecker);
      if (stelle < bilder.length) wecker = setTimeout(weiter, 30); else lasseLos();
    });
    helfer.addEventListener('error', () => { if (lebt) gibAuf(); });
    video.addEventListener('pause', weiter);
    wecker = setTimeout(gibAuf, BILDZEIT * 2);
    helfer.src = adresse;
    haltStreifen = gibAuf;
  };

  const klickeSpur = (e) => {
    if (!wahl) return;
    const r = spur.getBoundingClientRect();
    springe((e.clientX - r.left) / r.width * wahl.max / 10);
  };
  spur.addEventListener('pointerdown', (e) => { if (e.button === 0) { spur.setPointerCapture(e.pointerId); klickeSpur(e); } });
  spur.addEventListener('pointermove', (e) => { if (spur.hasPointerCapture(e.pointerId)) klickeSpur(e); });
  spur.addEventListener('keydown', (e) => {
    if (!wahl) return;
    const t = video.currentTime;
    const ziel = { ArrowLeft: t - 0.1, ArrowDown: t - 0.1, ArrowRight: t + 0.1, ArrowUp: t + 0.1, PageDown: t - 1, PageUp: t + 1, Home: 0, End: wahl.max / 10 }[e.key];
    if (e.key === ' ' || e.key === 'Enter') umschalten(); else if (ziel !== undefined) springe(ziel); else return;
    e.preventDefault();
  });

  // Setzt eine Grenze, aber so, dass immer mindestens 0,5 s übrig bleiben.
  const grenze = (g, zehntel) => {
    if (g === vorn) {
      wahl.anfang = Math.max(0, Math.min(zehntel, wahl.ende - ABSTAND));
      while (wahl.anfang > 0 && summe() < ABSTAND) wahl.anfang -= 1;
    } else {
      wahl.ende = Math.min(wahl.max, Math.max(zehntel, wahl.anfang + ABSTAND));
      while (wahl.ende < wahl.max && summe() < ABSTAND) wahl.ende += 1;
    }
  };

  // Jede Änderung läuft hier durch und wird ein Schritt für „Rückgängig“. `regler`: Ein Zug daran oder schnell
  // hintereinander gedrückte Pfeiltasten sind zusammen ein Schritt.
  let folge = null, folgeZeit = 0, haelt = false;
  document.addEventListener('pointerdown', () => { haelt = true; folge = null; }, true);
  for (const ende of ['pointerup', 'pointercancel']) document.addEventListener(ende, () => { haelt = false; folge = null; }, true);
  const aendere = (tu, regler = null) => {
    if (!wahl) return;
    const vorher = abbild();
    tu();
    const nachher = abbild();
    if (nachher !== vorher) {
      const weiter = regler && folge === regler && (haelt || performance.now() - folgeZeit < 1000);
      folge = regler;
      folgeZeit = performance.now();
      if (!weiter) wahl.frueher.push(vorher);
      else if (wahl.frueher[wahl.frueher.length - 1] === nachher) { wahl.frueher.pop(); folge = null; }  // wieder wie zuvor: kein Schritt
    }
    zeichne();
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
    if (!wahl || entfernen.hidden || entfernen.disabled) return;
    const dieses = sichtbare()[stelle(video.currentTime)].teil;
    aendere(() => { wahl.teile = wahl.teile.map((s) => (s === dieses ? { ...s, weg: !s.weg } : s)); });
    if (!video.paused) pruefeGrenze();
  };
  const nimmZurueck = () => {
    if (!wahl || !wahl.frueher.length) return;
    Object.assign(wahl, JSON.parse(wahl.frueher.pop()));
    folge = null;
    zeichne();
    if (!video.paused) pruefeGrenze();
  };
  teilen.addEventListener('click', teile);
  entfernen.addEventListener('click', entferne);
  rueckgaengig.addEventListener('click', nimmZurueck);
  zuruecksetzen.addEventListener('click', () => aendere(() => Object.assign(wahl, frisch(wahl.max))));
  links.addEventListener('keydown', (e) => {
    if (e.altKey || e.repeat || e.ctrlKey || e.metaKey) return;
    if (e.key.toLowerCase() === 't') teile();
    else if (e.key === 'Delete') entferne();
    else return;
    e.preventDefault();
  });
  // Gilt auf der ganzen Seite, wohin auch immer der letzte Klick ging
  document.addEventListener('keydown', (e) => {
    if (seite.hidden || e.defaultPrevented || e.altKey || e.shiftKey || e.isComposing || document.querySelector('dialog[open]')) return;
    if (e.ctrlKey || e.metaKey) {
      if (e.key.toLowerCase() !== 'z') return;
      if (!e.repeat) nimmZurueck();
    } else if (e.key === 'Escape') {
      if (!e.repeat) App.gehe('clips');
    } else if (e.key === ' ' && e.target.tagName !== 'BUTTON') {  // ein Knopf drückt sich damit selbst
      if (!e.repeat) umschalten();
    } else return;
    e.preventDefault();
  });
  const mitLage = () => ({ ausschnitt: gewaehlt(), ...(gewaehlt() !== 'original' && wahl.lage !== 0.5 && { lage: wahl.lage }) });
  standbild.addEventListener('click', () => {
    if (wahl) App.senden('standbild', { pfad: offen, zeit: video.currentTime, ...mitLage() });
  });
  lage.addEventListener('input', () => aendere(() => { wahl.lage = Number(lage.value) / 100; }, lage));
  zurMitte.addEventListener('click', () => { aendere(() => { wahl.lage = 0.5; }); lage.focus(); });
  blende.addEventListener('click', () => aendere(() => { wahl.blende = !wahl.blende; }));
  const wertVon = (g) => (g === vorn ? wahl.anfang : wahl.ende);
  // Eine Grenze mit ihrem Griff verschieben, das Video zeigt das Bild dort
  const schiebe = (g, zehntel) => {
    video.pause();
    aendere(() => grenze(g, Math.round(zehntel)), g.griff);
    // am Ende das letzte Bild davor zeigen
    springe(g === vorn ? wahl.anfang / 10 : wahl.ende / 10 - 0.05);
  };
  for (const g of [vorn, hinten]) {
    let daneben = 0;  // so weit neben der Grenze wurde der Griff gefasst, dorthin soll er nicht springen
    g.griff.addEventListener('pointerdown', (e) => {
      if (!wahl || e.button !== 0 || !e.isPrimary) return;
      const r = spur.getBoundingClientRect();
      daneben = e.clientX - r.left - wertVon(g) / wahl.max * r.width;
      g.griff.setPointerCapture(e.pointerId);  // hält auch außerhalb der Leiste; pointerup und pointercancel lösen ihn
    });
    g.griff.addEventListener('pointermove', (e) => {
      if (!wahl || !g.griff.hasPointerCapture(e.pointerId)) return;
      const r = spur.getBoundingClientRect();
      schiebe(g, (e.clientX - daneben - r.left) / r.width * wahl.max);
    });
    g.griff.addEventListener('keydown', (e) => {
      if (!wahl || e.altKey || e.ctrlKey || e.metaKey) return;
      const weit = e.shiftKey ? 10 : 1, ist = wertVon(g);
      const ziel = { ArrowLeft: ist - weit, ArrowDown: ist - weit, ArrowRight: ist + weit, ArrowUp: ist + weit, PageDown: ist - 10, PageUp: ist + 10, Home: 0, End: wahl.max }[e.key];
      if (ziel === undefined) return;
      e.preventDefault();
      schiebe(g, ziel);
    });
    g.hier.addEventListener('click', () => aendere(() => grenze(g, Math.round(video.currentTime * 10))));
  }

  const sende = (kopie) => {
    if (!wahl) return;
    const { format, tempo } = wahl, bleibt = behalten().map((s) => s.map((z) => Math.round(z * 100) / 1000));
    // Der Regler kennt nur Zehntel. Steht er ganz rechts, zählt das wahre Ende, sonst fehlten die letzten Bilder
    const letztes = bleibt[bleibt.length - 1];
    if (letztes[1] === wahl.max / 10) letztes[1] = Math.max(letztes[1], (finde(offen) || {}).dauer || 0);
    App.senden('schneiden', {
      pfad: offen, anfang: bleibt[0][0], ende: bleibt[bleibt.length - 1][1], ...mitLage(),
      lautstaerke: format === 'gif' ? 0 : wahl.lautstaerke, format,
      groesse: App.mitGroesse(format) ? wahl.groesse : 0, kopieren: kopie,
      ...(bleibt.length > 1 && { stuecke: bleibt }), ...(tempo !== 1 && { tempo }), ...(wahl.blende && { blende: true }),
      ...(einzeln() && format !== 'gif' && (wahl.computer !== 100 || wahl.mikrofon !== 100) && { computer: wahl.computer, mikrofon: wahl.mikrofon }),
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
    if (wahl.frueher.length || geaendert()) gemerkt.set(offen, { wahl, zeit: zurStelle ?? video.currentTime });
    else gemerkt.delete(offen);
    halte();
  };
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
    haltStreifen();
    lasse();
    video.pause();
    video.removeAttribute('src');
    video.load();
    setze(spielen, t('Abspielen'));
  };
  const oeffne = (pfad) => {
    if (pfad === offen) return;
    schliesse();
    const c = finde(pfad);
    spalten.hidden = !c;
    if (!c) { wunsch = pfad; setze(titel, t('Clip wird geladen …')); return; }
    offen = pfad;
    alleFormate = false;
    const max = Math.max(1, Math.round(c.dauer * 10));
    const bisher = gemerkt.get(pfad), passt = !!bisher && bisher.wahl.max === max;  // eine andere Länge: nicht mehr derselbe Clip
    wahl = passt ? bisher.wahl : { ...frisch(max), max, frueher: [] };
    zurStelle = passt ? bisher.zeit : null;
    setze(titel, c.name);
    titel.title = c.name;  // in der Zeile vielleicht gekürzt
    stoerung.hidden = true;
    video.src = c.adresse;
    zeichne();
    App.fange(links);  // dort gelten T, Entf und Strg+Z
    window.scrollTo(0, 0);
  };
  zurueck.addEventListener('click', () => App.gehe('clips'));
  anderes.addEventListener('click', () => { alleFormate = !alleFormate; zeichne(); });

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
      clearTimeout(gesendet);
      gesendet = 0;
      zeichneSpeichern();
      if (eben) lauf.scrollIntoView({ block: 'nearest' });  // im kleinen Fenster läge der Fortschritt unter dem Rand
    }
  });
  document.addEventListener('seite', (e) => { if (e.detail !== 'bearbeiten') schliesse(); });
})();

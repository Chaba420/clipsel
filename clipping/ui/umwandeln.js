// Seite „Umwandeln“: Dateiliste, Zielformat, Qualität und das Hineinziehen von Dateien.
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
  const zeige = (e, an) => { if (e.hidden === an) e.hidden = !an; };
  const sperre = (e, aus) => { if (e.disabled !== aus) e.disabled = aus; };

  const VIDEO = { mp4: 'MP4', mkv: 'MKV', webm: 'WebM', mov: 'MOV', avi: 'AVI', gif: 'GIF' };
  const TON = { mp3: 'MP3', m4a: 'M4A', opus: 'Opus', ogg: 'OGG', flac: 'FLAC', wav: 'WAV' };
  const NAMEN = { ...VIDEO, ...TON };
  const SAETZE = {
    mp4: t('MP4 läuft fast überall.'),
    mkv: t('MKV fasst fast jeden Inhalt, manche Geräte kennen es nicht.'),
    webm: t('WebM ist klein und für das Web gedacht, das Umwandeln dauert länger.'),
    mov: t('MOV passt zu Apple und vielen Schnittprogrammen.'),
    avi: t('AVI ist für ältere Programme und Geräte.'),
    gif: t('GIF ist ein bewegtes Bild ohne Ton, gut für kurze Ausschnitte.'),
    mp3: t('MP3 spielt fast jedes Gerät.'),
    m4a: t('M4A klingt bei gleicher Größe meist etwas besser als MP3.'),
    opus: t('Opus klingt auch klein sehr gut, nicht jedes Gerät spielt es ab.'),
    ogg: t('OGG ist ein freies Format, oft in Spielen.'),
    flac: t('FLAC speichert ohne Verlust und ist kleiner als WAV.'),
    wav: t('WAV ist unkomprimiert, die Dateien werden groß.'),
    klein: t('Kleine Datei, die Qualität leidet sichtbar oder hörbar.'),
    mittel: t('Guter Ausgleich zwischen Größe und Qualität.'),
    beste: t('So nah am Original wie möglich, größere Datei.'),
  };
  const OHNE_QUALITAET = t('Bei FLAC und WAV wirkt die Qualität nicht: Beide speichern den Ton ohne Verlust.');
  const BESCHAEFTIGT = ['wartet', 'laeuft'];
  let format = 'mp4', qualitaet = 'mittel', groesse = 0;  // groesse in MB, 0: egal
  const gesendet = new Map();  // id → Ziel des letzten Auftrags: dasselbe noch einmal gibt es nicht zu tun

  const seite = document.getElementById('seite-umwandeln');
  neu('h1', '', t('Umwandeln'), seite);
  const spalten = neu('div', 'um-spalten', '', seite);

  const links = neu('section', 'um-links', '', spalten);
  links.setAttribute('aria-label', t('Dateien'));
  const flaeche = neu('button', 'um-ablage', '', links);
  neu('span', 'um-gross', t('Dateien hier hineinziehen'), flaeche);
  neu('span', 'um-klein', t('oder klicken und auswählen. Video und Ton, auch mehrere auf einmal.'), flaeche);
  const liste = neu('ul', 'um-liste', '', links);
  const ansage = neu('p', 'nur-vorlesen', '', links);  // sagt einem Screenreader, wenn eine Datei fertig oder gescheitert ist
  ansage.setAttribute('role', 'status');
  flaeche.addEventListener('click', () => App.senden('dateien_waehlen'));

  const rechts = neu('section', 'um-rechts', '', spalten);
  rechts.setAttribute('aria-label', t('Zielformat'));
  const gruppe = (titel, werte, waehle, klasse, reihenart = 'wahl') => {
    const feld = neu('div', klasse, '', rechts);
    feld.setAttribute('role', 'group');
    feld.setAttribute('aria-label', titel);
    neu('h2', '', titel, feld);
    const reihe = neu('div', reihenart, '', feld);
    const knoepfe = Object.entries(werte).map(([wert, name]) => {
      const k = neu('button', 'b', name, reihe);
      k.dataset.wert = wert;
      k.addEventListener('click', () => { waehle(wert); zeichne(); });
      return k;
    });
    return { knoepfe, satz: neu('p', 'leise um-satz', '', feld) };
  };
  const video = gruppe(t('Video'), VIDEO, (w) => { format = w; }, 'um-video');
  const ton = gruppe(t('Nur Ton'), TON, (w) => { format = w; }, 'um-ton');
  const guete = gruppe(t('Qualität'), { klein: t('Klein'), mittel: t('Mittel'), beste: t('Beste') }, (w) => { qualitaet = w; }, 'um-guete');
  const grenze = gruppe(t('Größe'), App.GROESSEN, (w) => { groesse = Number(w); }, 'um-groesse', 'wahl vier');
  const los = neu('button', 'b p um-los', '', rechts);
  neu('p', 'leise um-satz', t('Ergebnisse liegen neben dem Original. Nichts wird überschrieben.'), rechts);

  const mb = () => (App.mitGroesse(format) ? groesse : 0);
  const ziel = () => [format, qualitaet, mb(), format in VIDEO && Boolean(App.stand.einstellungen.wasserzeichen)].join(' ');
  const passt = (d) => !(d.art === 'ton' && format in VIDEO);
  // Fertiges kommt erst wieder dran, wenn alles Passende fertig ist, und dann nur für ein anderes Ziel
  const zuTun = () => {
    const passend = App.stand.dateien.filter(passt), offen = passend.filter((d) => d.zustand !== 'fertig');
    return offen.length ? offen.filter((d) => !BESCHAEFTIGT.includes(d.zustand)) : passend.filter((d) => gesendet.get(d.id) !== ziel());
  };
  los.addEventListener('click', () => {
    const ids = zuTun().map((d) => (gesendet.set(d.id, ziel()), d.id));
    App.senden('umwandeln', { format, qualitaet, groesse: mb(), ids });
  });

  const zeilen = new Map();  // id → Elemente; bleiben beim Aktualisieren bestehen, sonst geht der Fokus verloren
  const baueZeile = (id) => {
    const el = neu('li', 'um-zeile');
    const angaben = neu('div', 'um-angaben', '', el);
    const name = neu('div', 'um-name', '', angaben);
    const notiz = neu('div', 'um-notiz', '', angaben);
    const balken = neu('div', 'balken', '', angaben);
    balken.setAttribute('role', 'progressbar');
    balken.setAttribute('aria-valuemin', '0');
    balken.setAttribute('aria-valuemax', '100');
    const fuellung = neu('span', '', '', balken);
    const knoepfe = neu('div', 'um-knoepfe', '', el);
    const kopieren = neu('button', 'b q verweis', t('Kopieren'), knoepfe);
    const abbrechen = neu('button', 'b q', t('Abbrechen'), knoepfe);
    const weg = neu('button', 'b q', t('Entfernen'), knoepfe);
    const zeile = { el, name, notiz, balken, fuellung, kopieren, abbrechen, weg, ergebnis: null };
    kopieren.addEventListener('click', () => App.senden('kopieren', { pfad: zeile.ergebnis }));
    abbrechen.addEventListener('click', () => App.senden('datei_abbrechen', { id }));
    weg.addEventListener('click', () => App.senden('datei_weg', { id }));
    zeilen.set(id, zeile);
    return zeile;
  };
  const notiz = (d) => {
    if (d.zustand === 'wartet') return t('Wartet');
    if (d.zustand === 'laeuft') return t('Wird umgewandelt, {n} %', { n: Math.floor(d.anteil * 100) });
    if (d.zustand === 'fertig' || d.zustand === 'fehler') return d.text;
    if (!passt(d)) return t('Nur Ton, bitte ein Tonformat wählen');
    return d.zustand === 'abgebrochen' ? d.text || t('Abgebrochen') : t('Wird zu {format}', { format: NAMEN[format] });
  };
  const fuelle = (z, d) => {
    const laeuft = BESCHAEFTIGT.includes(d.zustand), hatte = z.el.contains(document.activeElement) && document.activeElement;
    z.ergebnis = d.ergebnis;
    setze(z.name, d.name);
    setze(z.notiz, (d.dauer > 0 ? App.zeit(d.dauer) + ' · ' : '') + notiz(d));
    if (BESCHAEFTIGT.includes(z.el.dataset.zustand) && ['fertig', 'fehler'].includes(d.zustand)) setze(ansage, d.name + ': ' + d.text);
    z.el.dataset.zustand = d.zustand;
    z.el.classList.toggle('um-unpassend', !passt(d) && !laeuft && d.zustand !== 'fertig');
    zeige(z.balken, laeuft);
    const prozent = String(Math.floor(d.anteil * 100));
    if (z.balken.getAttribute('aria-valuenow') !== prozent) {
      z.balken.setAttribute('aria-valuenow', prozent);
      z.fuellung.style.transform = 'scaleX(' + d.anteil + ')';
    }
    zeige(z.abbrechen, laeuft);
    zeige(z.weg, !laeuft);
    zeige(z.kopieren, d.zustand === 'fertig' && d.ergebnis !== null);
    const { name } = d;
    z.balken.setAttribute('aria-label', t('Fortschritt {name}', { name }));
    z.kopieren.setAttribute('aria-label', t('{name} Ergebnis kopieren', { name }));
    z.abbrechen.setAttribute('aria-label', t('{name} abbrechen', { name }));
    z.weg.setAttribute('aria-label', t('{name} entfernen', { name }));
    // der Knopf unter dem Fokus ist verschwunden: beim Nachbarn weitermachen, am Ende bei „Kopieren“
    if (hatte && hatte.hidden) (laeuft ? z.abbrechen : z.kopieren.hidden ? z.weg : z.kopieren).focus({ preventScroll: true });
  };
  const zeichneListe = () => {
    const dateien = App.stand.dateien, da = new Set(dateien.map((d) => d.id));
    for (const [id, z] of zeilen) {
      if (da.has(id)) continue;
      const fokus = z.el.contains(document.activeElement);
      const nachbar = z.el.nextElementSibling || z.el.previousElementSibling;
      z.el.remove();
      zeilen.delete(id);
      gesendet.delete(id);
      if (fokus) ((nachbar && nachbar.querySelector('button:not([hidden])')) || flaeche).focus({ preventScroll: true });
    }
    dateien.forEach((d, i) => {
      const z = zeilen.get(d.id) || baueZeile(d.id);
      if (liste.children[i] !== z.el) liste.insertBefore(z.el, liste.children[i] || null);
      fuelle(z, d);
    });
  };
  const zeichne = () => {
    const verlustfrei = format === 'flac' || format === 'wav';
    for (const g of [video, ton]) {
      g.knoepfe.forEach((k) => k.setAttribute('aria-pressed', String(k.dataset.wert === format)));
    }
    setze(video.satz, format in VIDEO ? SAETZE[format] : '');
    setze(ton.satz, format in TON ? SAETZE[format] : '');
    guete.knoepfe.forEach((k) => {
      k.setAttribute('aria-pressed', String(!verlustfrei && k.dataset.wert === qualitaet));
      sperre(k, verlustfrei);
    });
    setze(guete.satz, verlustfrei ? OHNE_QUALITAET : SAETZE[qualitaet]);
    const begrenzbar = App.mitGroesse(format);
    grenze.knoepfe.forEach((k) => {
      k.setAttribute('aria-pressed', String(begrenzbar && Number(k.dataset.wert) === groesse));
      sperre(k, !begrenzbar);
    });
    // Am meisten leidet die längste, die nicht schon klein genug ist
    const offen = zuTun(), zuGross = offen.filter((d) => !(d.bytes <= groesse * 9.6e5));
    const laengste = (zuGross.length ? zuGross : offen).reduce((a, d) => (a && a.dauer >= d.dauer ? a : d), null);
    setze(grenze.satz, begrenzbar ? App.groessenSatz(groesse, laengste ? laengste.dauer : 0, laengste ? laengste.bytes : 0) : t('Eine Höchstgröße gibt es nur für MP4, MKV, WebM und MOV.'));
    zeichneListe();
    const n = offen.length, werte = { n, format: NAMEN[format] };
    setze(los, n === 0 ? t('In {format} umwandeln', werte) : n === 1 ? t('1 Datei in {format} umwandeln', werte) : t('{n} Dateien in {format} umwandeln', werte));
    const hatte = document.activeElement === los;
    sperre(los, n === 0);
    // Gesperrt verliert er den Fokus. Weiter geht es bei der ersten Datei, die läuft.
    if (hatte && los.disabled) {
      const dran = App.stand.dateien.find((d) => BESCHAEFTIGT.includes(d.zustand));
      if (dran) zeilen.get(dran.id).abbrechen.focus({ preventScroll: true });
    }
  };
  App.beiAenderung((g) => { if (g.has('dateien') || g.has('einstellungen')) zeichne(); });
  zeichne();

  // Hineinziehen. Unter Linux fängt GTK die Dateien selbst ab und ruft nur App.ziehen;
  // unter Windows kommen sie hier an, und WebView2 reicht Python mit den File-Objekten die Pfade weiter.
  App.ziehen = (an) => flaeche.classList.toggle('um-darueber', an);
  const mitDateien = (e) => Boolean(e.dataTransfer) && [...e.dataTransfer.types].includes('Files');
  // Ein Clip aus der Übersicht, über Clipsel selbst losgelassen: Nur hier auf der Seite ist damit etwas gemeint
  const eigene = () => App.ziehtHinaus() && seite.hidden;
  const darueber = (e) => {
    if (!mitDateien(e)) return;
    e.preventDefault();
    if (eigene()) { e.dataTransfer.dropEffect = 'none'; return; }
    e.dataTransfer.dropEffect = 'copy';
    App.ziehen(true);
  };
  document.addEventListener('dragenter', darueber);
  document.addEventListener('dragover', darueber);
  document.addEventListener('dragleave', (e) => { if (e.relatedTarget === null) App.ziehen(false); });
  document.addEventListener('dragstart', (e) => e.preventDefault());  // eigene Vorschaubilder sind keine neuen Dateien
  document.addEventListener('drop', (e) => {
    if (!mitDateien(e)) return;
    e.preventDefault();  // sonst lädt der Browser die Datei als Seite
    App.ziehen(false);
    if (eigene()) return;
    const kanal = window.chrome && window.chrome.webview;
    if (kanal && kanal.postMessageWithAdditionalObjects) {
      kanal.postMessageWithAdditionalObjects(JSON.stringify({ typ: 'abgelegt' }), e.dataTransfer.files);
      App.gehe('umwandeln');
    } else {
      App.toast(t('Hineinziehen geht hier nicht. Klicke auf die Fläche und wähle die Dateien aus.'));
    }
  });
})();

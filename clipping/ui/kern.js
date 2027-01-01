// Verbindung zu Python, gemeinsamer Stand und Seitenwechsel.
'use strict';
const App = (() => {
  const stand = { einstellungen: {}, zustand: { puffer: 'startet', text: '', gefuellt: 0, aufnahme_seit: null }, clips: null, clips_offen: 0, tasten: {}, monitore: [], dateien: [], schnitt: null, verbund: null, klein: null, autostart: null, mikrofone: null, platz: null, beenden: null, info: null };
  const hoerer = [], oeffner = [], bearbeiter = [], umbenenner = [], bildner = [];
  let toastZeit = 0, hier = 'clips', clipsRolle = 0;
  // Übersteht das Neuladen der Seite, aber nicht das Ende des Programms. Sperrt der Browser das, geht es ohne.
  const merke = (name, wert) => { try { if (wert === null) sessionStorage.removeItem(name); else sessionStorage.setItem(name, wert); } catch (_) { /* dann nicht */ } };
  const gemerkt = (name) => { try { return sessionStorage.getItem(name); } catch (_) { return null; } };
  const senden = (typ, daten = {}) => {
    // WebKitGTK unter Linux, WebView2 unter Windows
    const kanal = (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.app)
      || (window.chrome && window.chrome.webview);
    if (kanal) kanal.postMessage(JSON.stringify({ typ, ...daten }));
  };
  const toast = (text) => {
    const feld = document.getElementById('toast');
    feld.textContent = text;
    feld.classList.add('an');
    clearTimeout(toastZeit);
    toastZeit = setTimeout(() => feld.classList.remove('an'), Math.max(3200, text.length * 55));
  };
  // Hat nichts den Fokus, weil sein Element verschwunden oder gesperrt ist? Dann gingen Tasten ins Leere, und Tab begänne ganz oben.
  // Die Seiten selbst nehmen ihn nur auf, bis sich etwas Besseres findet.
  const ohneFokus = () => {
    const e = document.activeElement;
    return !e || e === document.body || e.parentNode.tagName === 'MAIN' || e.disabled || !e.getClientRects().length;
  };
  const fange = (ziel) => { if (ohneFokus()) ziel.focus({ preventScroll: true }); };
  // Wer Enter gedrückt hält, meint den Knopf vom Anfang, nicht den, der den Fokus inzwischen bekommen hat, etwa „In den Papierkorb“
  let gedrueckt = null;
  document.addEventListener('keydown', (e) => {
    if (!e.repeat) gedrueckt = e.target;
    else if (e.target !== gedrueckt && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  // Der zweite Klick eines Doppelklicks gilt dem ersten Ziel. Ist an der Stelle inzwischen eine andere Ansicht, träfe er etwa einen
  // fremden Clip oder die Zeitleiste. Erkannt am Ort, denn `pointerdown` zählt nicht mit.
  const DOPPELKLICK = 500;
  let ansichtSeit = -Infinity, davor = { x: 0, y: 0, zeit: -Infinity }, schluckt = false;
  const neueAnsicht = () => { ansichtSeit = performance.now(); };
  document.addEventListener('pointerdown', (e) => {
    const zeit = performance.now();
    schluckt = ansichtSeit >= davor.zeit && zeit - davor.zeit < DOPPELKLICK && Math.hypot(e.clientX - davor.x, e.clientY - davor.y) < 5;
    if (!schluckt) davor = { x: e.clientX, y: e.clientY, zeit };
  }, true);
  for (const art of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'dblclick']) {
    document.addEventListener(art, (e) => {
      if (schluckt && (art !== 'click' || e.detail)) { e.preventDefault(); e.stopPropagation(); }  // ohne `detail` kommt er von der Tastatur
    }, true);
  }
  const gehe = (seite) => {
    const gewechselt = seite !== hier;
    if (gewechselt) neueAnsicht();
    if (gewechselt && hier === 'clips') clipsRolle = window.scrollY;
    hier = seite;
    if (seite !== 'einstellungen') merke('beginn', null);
    for (const name of ['clips', 'bearbeiten', 'umwandeln', 'einstellungen']) document.getElementById('seite-' + name).hidden = name !== seite;
    document.querySelectorAll('[data-seite]').forEach((k) => {
      if (k.dataset.seite === (seite === 'bearbeiten' ? 'clips' : seite)) k.setAttribute('aria-current', 'page'); else k.removeAttribute('aria-current');
    });
    document.dispatchEvent(new CustomEvent('seite', { detail: seite }));
    if (gewechselt) fange(document.getElementById('seite-' + seite));
    if (gewechselt) window.scrollTo(0, seite === 'clips' ? clipsRolle : 0);  // sonst begänne sie dort, wohin die vorige gerollt war
  };
  // Clips in ein anderes Programm ziehen: Die Seite kann keine Dateien herausgeben, deshalb übernimmt Python die Maus, sobald der Zug
  // begonnen hat, und meldet sein Ende mit „gezogen“. Ließ der Nutzer vorher los, bleibt es hier ein gewöhnlicher Klick.
  let hinaus = false;
  let haelt = false, rest = false;  // rest: Der Zug ist vorbei, die Maustaste noch unten. Ihr Loslassen über der Karte ist dann kein Klick
  let seit = 0;  // Nach so langer Zeit hat Python die Maus sicher schon. Kommt das Loslassen trotzdem hier an, war es auch kein Klick
  const HAT_DIE_MAUS = 300;
  const ziehHinaus = (pfade) => { hinaus = haelt = true; seit = performance.now(); senden('ziehen', { pfade }); };
  for (const ende of ['pointerup', 'pointercancel']) document.addEventListener(ende, () => { haelt = false; }, true);
  document.addEventListener('pointerdown', () => { haelt = rest = false; }, true);
  document.addEventListener('click', (e) => {
    const zogSchon = rest || hinaus && performance.now() - seit > HAT_DIE_MAUS;
    if (zogSchon && e.detail) { e.preventDefault(); e.stopPropagation(); }  // ohne `detail` kommt er von der Tastatur
    rest = false;
  }, true);
  document.addEventListener('keydown', (e) => { if (hinaus && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); } }, true);  // bricht nur den Zug ab
  const bearbeite = (pfad) => { gehe('bearbeiten'); bearbeiter.forEach((f) => f(pfad)); };
  const zumUmwandeln = (pfad) => { senden('zum_umwandeln', { pfad }); gehe('umwandeln'); };
  // Öffnet die Einstellungen und wartet dort gleich auf die neue Taste
  const waehleTaste = (name) => { gehe('einstellungen'); document.dispatchEvent(new CustomEvent('taste', { detail: name })); };
  const empfange = (n) => {
    if (n.typ === 'toast') return toast(n.text);
    if (n.typ === 'oeffne') return oeffner.forEach((f) => f(n.pfad));
    if (n.typ === 'bearbeite') return bearbeite(n.pfad);
    if (n.typ === 'gehe') return gehe(n.seite);
    if (n.typ === 'gezogen') { rest = haelt; hinaus = haelt = false; return; }
    if (n.typ === 'pegel') return document.dispatchEvent(new CustomEvent('pegel', { detail: n.wert }));
    if (n.typ === 'welle') return document.dispatchEvent(new CustomEvent('welle', { detail: n }));
    if (n.typ === 'vorschau') return bildner.forEach((f) => f(n.pfad, n.bild));
    if (n.typ === 'stern') {  // von Python und, damit es sofort zu sehen ist, schon vom Klick in clips.js
      const c = (stand.clips || []).find((x) => x.pfad === n.pfad);
      if (!c || Boolean(c.stern) === n.an) return;
      c.stern = n.an;
      return hoerer.forEach((f) => f(new Set(['clips'])));
    }
    if (n.typ === 'umbenannt') {  // clip: der Clip unter dem neuen Namen oder null, wenn es nicht ging
      if (n.clip) stand.clips = (stand.clips || []).map((c) => (c.pfad === n.pfad ? n.clip : c));
      umbenenner.forEach((f) => f(n.pfad, n.clip));  // zuerst: offene Ansichten sollen dem Clip folgen
      return n.clip ? hoerer.forEach((f) => f(new Set(['clips']))) : undefined;
    }
    if (n.typ !== 'stand') return;
    const geaendert = new Set(Object.keys(n).filter((k) => k in stand));
    geaendert.forEach((k) => { stand[k] = n[k]; });
    hoerer.forEach((f) => f(geaendert));
  };
  document.querySelectorAll('[data-seite]').forEach((k) => k.addEventListener('click', () => gehe(k.dataset.seite)));
  // „bereit“ zuerst: Darauf stellt Python alles auf Anfang, auch „einstellungen_offen“, das `gehe` schickt.
  // `beginn` steht nur nach einem Wechsel der Sprache auf der Seite „Einstellungen“ da.
  window.addEventListener('load', () => { senden('bereit'); gehe(gemerkt('beginn') || 'clips'); });
  // Die Kopfzeile bleibt beim Rollen stehen und wird im schmalen Fenster höher; stil.css hält alles andere darunter
  const kopf = document.getElementById('kopf');
  new ResizeObserver(() => document.documentElement.style.setProperty('--kopf', kopf.offsetHeight + 'px')).observe(kopf);
  // Sekunden als „0:30“, „12:34“ oder „1:02:03“
  const zeit = (sekunden) => {
    const s = Math.max(0, Math.round(sekunden)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
    const zwei = (z) => String(z).padStart(2, '0');
    return (h ? h + ':' + zwei(m) : m) + ':' + zwei(s % 60);
  };
  // Zahl in der Schreibweise der Sprache: „1.234,5“ oder “1,234.5”
  const zahl = (wert, stellen = 0, weiteres = {}) => wert.toLocaleString(SPRACHE === 'en' ? 'en-US' : 'de-DE', { minimumFractionDigits: stellen, maximumFractionDigits: stellen, ...weiteres });
  // „Alt+F9“ als „Alt + F9“, so steht es auf den Knöpfen. Gespeichert und gesendet werden immer die deutschen Namen.
  const TASTENWORTE = {
    Strg: t('Strg'), Umschalt: t('Umschalt'), Druck: t('Druck'), Rollen: t('Rollen'), Einfg: t('Einfg'), Entf: t('Entf'),
    Pos1: t('Pos1'), Ende: t('Ende'), 'Bild auf': t('Bild auf'), 'Bild ab': t('Bild ab'),
    ...(window.chrome && window.chrome.webview ? { Super: t('Windows-Taste') } : {}),  // wie in tastennamen.py
  };
  const taste = (name) => String(name || '').split('+').map((wort) => TASTENWORTE[wort] || wort).join(' + ');
  const laenge = (sekunden) => (sekunden < 60 ? sekunden + ' s' : sekunden / 60 + ' min');
  // So viele Sekunden hält der Puffer, dieselbe Regel wie `pufferlaenge` in einstellungen.py
  const pufferlaenge = ({ laenge = 30, laenge2 = 0, taste_clip2: zweite }) => (zweite ? Math.max(laenge, laenge2) : laenge);
  // Höchstgröße in MB. MINDESTRATE und der Satz „zu lang“ stehen genauso in umwandler.py.
  const MINDESTRATE = 100000, GROESSEN = { 0: t('Egal'), 10: '10 MB', 20: '20 MB', 50: '50 MB' };
  const mitGroesse = (format) => ['mp4', 'mkv', 'webm', 'mov'].includes(format);
  // Was zu erwarten ist, nach Länge und Größe der Quelle; was im Bild zu sehen ist, weiß vorher niemand.
  const groessenSatz = (mb, sekunden, bytes) => {
    if (!mb) return t('Ohne Grenze zählt nur das gute Bild. Für Discord ohne Nitro nimm 20 MB.');
    const rate = sekunden > 0 ? mb * 8e6 / sekunden : Infinity;
    if (bytes <= mb * 9.6e5 || rate >= 8e6) return t('Das Ergebnis bleibt unter {mb} MB.', { mb });
    if (rate < MINDESTRATE) {
      const minuten = Math.floor(mb * 8e6 / MINDESTRATE / 60);
      return mb < 50 ? t('Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide kürzer oder wähle eine größere Grenze.', { mb, minuten })
        : t('Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide kürzer oder wähle „Egal“.', { mb, minuten });
    }
    if (rate < 7e5) return t('Bei dieser Länge wird das Bild klein und deutlich unscharf, damit es in {mb} MB passt.', { mb });
    if (rate < 2.5e6) return t('Bei dieser Länge wird das Bild kleiner und sichtbar unschärfer, damit es in {mb} MB passt.', { mb });
    return t('Damit es in {mb} MB passt, kann das Bild etwas kleiner und unschärfer werden.', { mb });
  };
  return { stand, senden, toast, gehe, neueAnsicht, rolleClips: (y) => { clipsRolle = y; }, ziehHinaus, ziehtHinaus: () => hinaus, fange, empfange, merke, gemerkt, zeit, zahl, taste, laenge, pufferlaenge, GROESSEN, mitGroesse, groessenSatz, beiAenderung: (f) => hoerer.push(f), beiOeffnen: (f) => oeffner.push(f), bearbeite, waehleTaste, zumUmwandeln, beiBearbeiten: (f) => bearbeiter.push(f), beiUmbenannt: (f) => umbenenner.push(f), beiVorschau: (f) => bildner.push(f) };
})();
window.App = App;

// Rückfrage vor dem Beenden, solange noch gespeichert wird. Python stellt und schließt sie über `stand.beenden`.
(() => {
  const neu = (tag, klasse, ziel, text = '') => Object.assign(ziel.appendChild(document.createElement(tag)), { className: klasse, textContent: text });
  const frage = Object.assign(document.createElement('dialog'), { className: 'frage' });  // steht nur in der Seite, solange er offen ist
  neu('h2', '', frage, t('Trotzdem beenden?')).id = 'beenden-titel';
  const liste = neu('div', '', frage);
  liste.id = 'beenden-was';
  neu('p', 'leise', frage, t('Beendest du jetzt, wird das nicht fertig. Deine Originale bleiben unverändert.'));
  frage.setAttribute('aria-labelledby', 'beenden-titel');
  frage.setAttribute('aria-describedby', liste.id);
  const reihe = neu('div', 'knopfreihe', frage);
  const weiter = neu('button', 'b p', reihe, t('Weiter speichern')), doch = neu('button', 'b', reihe, t('Trotzdem beenden'));
  weiter.type = doch.type = 'button';
  let davor = null;
  const zu = () => { if (!frage.open) return; frage.close(); frage.remove(); if (davor && davor.isConnected) davor.focus({ preventScroll: true }); };
  const nein = () => { zu(); App.senden('beenden_nicht'); };
  weiter.addEventListener('click', nein);
  doch.addEventListener('click', () => { zu(); App.senden('beenden_doch'); });
  frage.addEventListener('cancel', (e) => { e.preventDefault(); nein(); });
  App.beiAenderung((g) => {
    if (!g.has('beenden')) return;
    const saetze = App.stand.beenden;
    if (!saetze) { zu(); return; }
    liste.replaceChildren(...saetze.map((satz) => Object.assign(document.createElement('p'), { textContent: satz })));
    if (frage.open) return;
    davor = document.activeElement;
    document.body.append(frage);
    frage.showModal();
    weiter.focus();
  });
})();

// Strg+W schließt das Fenster, Strg+Q beendet Clipsel
document.addEventListener('keydown', (e) => {
  const taste = e.key.toLowerCase();
  if (!e.ctrlKey || e.altKey || e.shiftKey || e.metaKey || e.defaultPrevented || !['w', 'q'].includes(taste)) return;
  e.preventDefault();
  if (e.repeat) return;
  if (taste === 'q') App.senden('beenden'); else App.senden('fenster', { was: 'close' });
});

// Kopfzeile rechts: Zustand, Puffer anhalten, Aufnahme, Clip speichern.
(() => {
  const ziel = document.getElementById('kopf-rechts');
  const neu = (tag, klasse) => {
    const e = document.createElement(tag);
    e.className = klasse;
    if (tag === 'button') e.type = 'button';
    ziel.appendChild(e);
    return e;
  };
  const anzeige = neu('span', '');
  anzeige.id = 'zustand';
  const punkt = document.createElement('span'), text = document.createElement('span'), uhr = document.createElement('span');
  punkt.className = 'punkt';
  punkt.setAttribute('aria-hidden', 'true');
  text.setAttribute('role', 'status');
  uhr.className = 'uhr';
  anzeige.append(punkt, text, uhr);
  const pause = neu('button', 'b q'), aufnahme = neu('button', 'b'), clip = neu('button', 'b p');
  pause.id = 'knopf-pause';
  pause.title = t('Im Puffer merkt sich Clipsel, was zuletzt zu sehen war. Daraus werden deine Clips.');
  aufnahme.id = 'knopf-aufnahme';
  clip.id = 'knopf-clip';
  const worte = { startet: t('Startet …'), laeuft: t('Bereit'), pausiert: t('Puffer pausiert'), wartet: t('Wartet'), fehler: t('Fehler') };
  const setze = (e, wert) => { if (e.textContent !== wert) e.textContent = wert; };
  const tickt = () => {
    const { aufnahme_seit: seit, speichert } = App.stand.zustand;
    setze(uhr, seit == null ? (speichert == null ? '' : t('{n} %', { n: speichert })) : App.zeit(Math.floor(Date.now() / 1000 - seit)));
  };
  const zeichne = () => {
    const z = App.stand.zustand, nimmtAuf = z.aufnahme_seit != null;
    const fehlt = z.puffer === 'wartet' || z.puffer === 'fehler';
    anzeige.dataset.art = z.stockt ? 'stockt' : nimmtAuf ? 'aufnahme' : z.puffer;
    setze(text, z.stockt ? t('Gerade kommt kein neues Bild an') : nimmtAuf ? t('Aufnahme') : z.speichert != null ? t('Aufnahme wird gespeichert') : (fehlt && z.text) || worte[z.puffer] || '');
    anzeige.title = z.text || '';
    tickt();
    setze(pause, z.puffer === 'pausiert' ? t('Puffer fortsetzen') : t('Puffer pausieren'));
    setze(aufnahme, nimmtAuf ? t('Aufnahme stoppen') : t('Aufnahme starten'));
    setze(clip, t('Letzte {dauer} speichern', { dauer: App.laenge(App.stand.einstellungen.laenge || 30) }));
    pause.disabled = clip.disabled = z.puffer === 'startet';
    // Pausiert kann Speichern nur scheitern, auch während einer Aufnahme (motor.py): Dann ist Fortsetzen die Hauptaktion
    const pausiert = z.puffer === 'pausiert';
    pause.className = pausiert ? 'b p' : 'b q';
    clip.className = pausiert ? 'b' : 'b p';
  };
  pause.addEventListener('click', () => App.senden('pause', { an: App.stand.zustand.puffer !== 'pausiert' }));
  aufnahme.addEventListener('click', () => App.senden('aufnahme'));
  clip.addEventListener('click', () => App.senden('clip'));
  setInterval(() => { if (App.stand.zustand.aufnahme_seit != null) tickt(); }, 500);
  App.beiAenderung((g) => { if (g.has('zustand') || g.has('einstellungen')) zeichne(); });
  zeichne();
})();

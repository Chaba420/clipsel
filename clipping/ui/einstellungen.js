// Einstellungsseite: wird einmal aufgebaut, danach nur nachgeführt; jede Änderung geht sofort an Python.
'use strict';
(() => {
  const seite = document.getElementById('seite-einstellungen');

  const neu = (art, eigenschaften = {}, ...kinder) => {
    const knoten = Object.assign(document.createElement(art), eigenschaften);
    knoten.append(...kinder);
    return knoten;
  };
  const schreibe = (knoten, text) => { if (knoten.textContent !== text) knoten.textContent = text; };
  const zeile = (...kinder) => neu('div', { className: 'row' }, ...kinder);
  const titel = (text) => neu('h2', { textContent: text });
  const untertitel = (text) => neu('h3', { textContent: text });
  const knopf = (text, bei) => {
    const k = neu('button', { type: 'button', className: 'b', textContent: text });
    k.addEventListener('click', bei);
    return k;
  };
  const setze = (name, wert) => App.senden('setze', { name, wert });

  // ---- Auswahlfelder ----
  const fuelle = (feld, eintraege) => feld.replaceChildren(...eintraege.map(([wert, text]) => new Option(text, String(wert))));
  const zeigeWert = (feld, name) => {
    const wert = App.stand.einstellungen[name];
    if (wert !== undefined) feld.value = String(wert);
  };
  const auswahl = (name, text, eintraege, gewaehlt) => {
    const feld = neu('select', { id: 'e-' + name, className: 'sel' });
    fuelle(feld, eintraege);
    feld.addEventListener('change', () => {
      const wert = feld.value;
      zeigeWert(feld, name); // gezeigt wird nur, was Python zurückmeldet
      gewaehlt(wert);
    });
    return { feld, zeile: zeile(neu('label', { htmlFor: feld.id, textContent: text }), feld) };
  };

  const LAENGEN = [[15, t('15 Sekunden')], [30, t('30 Sekunden')], [60, t('1 Minute')], [120, t('2 Minuten')], [300, t('5 Minuten')]];
  const laenge = auswahl('laenge', t('Clip-Länge'), LAENGEN, (w) => setze('laenge', Number(w)));
  const quelle = auswahl('quelle', t('Was aufnehmen'), [], (w) => {
    // ohne gespeicherte Fläche zuerst wählen lassen; Python stellt die Quelle danach um
    if (w === 'bereich' && !App.stand.einstellungen.bereich) App.senden('bereich_waehlen');
    else setze('quelle', w);
  });
  const mitschneiden = auswahl('mitschneiden', t('Mitschneiden'), [['immer', t('Immer')], ['vollbild', t('Nur im Vollbild')]], (w) => setze('mitschneiden', w));
  const mitSatz = neu('p', { className: 'hinweis', id: 'e-mitschneiden-satz' });
  mitschneiden.feld.setAttribute('aria-describedby', mitSatz.id);
  const zeigeMitschneiden = ({ mitschneiden: wann }) => schreibe(mitSatz, wann === 'vollbild'
    ? t('Der Puffer läuft nur, solange auf dem aufgenommenen Bildschirm etwas im Vollbild zu sehen ist: Spiele, aber auch Videos. Eine von dir gestartete Aufnahme läuft trotzdem weiter.')
    : t('Im Puffer liegt immer, was zuletzt zu sehen war, auch vom Desktop.'));
  const aufloesung = auswahl('aufloesung', t('Auflösung'),
    [['original', t('Wie Bildschirm')], ['1080', '1920 × 1080'], ['720', '1280 × 720']], (w) => setze('aufloesung', w));
  const fps = auswahl('fps', t('Bilder pro Sekunde'), [[30, '30'], [60, '60'], [120, '120']], (w) => setze('fps', Number(w)));

  // Höchstrate in Mbit/s, dieselben Zahlen wie HOECHSTRATE in aufnahme.py
  const RATEN = { klein: 25, mittel: 50, hoch: 80 };
  const qualitaet = auswahl('qualitaet', t('Qualität'), [['klein', t('Klein')], ['mittel', t('Mittel')], ['hoch', t('Hoch')]], (w) => setze('qualitaet', w));
  const platzSatz = neu('p', { className: 'hinweis', id: 'e-qualitaet-platz' });
  qualitaet.feld.setAttribute('aria-describedby', platzSatz.id);
  const zeigePlatz = (werte) => {
    const { laenge: s, qualitaet: q } = werte, lang = App.pufferlaenge(werte);
    if (!s || !RATEN[q]) return;
    const platz = (sekunden) => {
      const mb = RATEN[q] / 8 * (sekunden + 2); // zwei Sekunden Vorschuss erlaubt der Encoder
      return mb < 1000 ? `${Math.ceil(mb / 10) * 10} MB` : `${App.zahl(Math.ceil(mb / 100) / 10, 1, { minimumFractionDigits: 0 })} GB`;
    };
    const menge = platz(s);
    schreibe(platzSatz, lang > s ? t('Ein Clip dieser Länge belegt höchstens etwa {menge}, bei ruhigem Bild viel weniger. Der Puffer braucht für den zweiten Clip dauernd bis zu etwa {puffer}.', { menge, puffer: platz(lang) })
      : t('Ein Clip dieser Länge belegt höchstens etwa {menge}, bei ruhigem Bild viel weniger. Der Puffer braucht dauernd ungefähr so viel Platz wie ein Clip.', { menge }));
  };

  const klein = auswahl('klein_groesse', t('Größe bei „Klein kopieren“'), Object.entries(App.GROESSEN).filter(([mb]) => Number(mb)), (w) => setze('klein_groesse', Number(w)));
  const kleinSatz = neu('p', { className: 'hinweis', id: 'e-klein-satz', textContent: t('Größere Clips werden dafür verkleinert. Discord ohne Nitro nimmt höchstens 20 MB.') });
  klein.feld.setAttribute('aria-describedby', kleinSatz.id);

  const fensterSatz = neu('p', { className: 'hinweis', textContent: t('Beim Fensterwechsel beginnt der Puffer neu.') });
  const bereichText = neu('span', { className: 'leise' });
  const bereichZeile = zeile(bereichText, knopf(t('Bereich wählen'), () => App.senden('bereich_waehlen')));
  fensterSatz.hidden = bereichZeile.hidden = true;

  let quellenStand = '';
  const zeigeQuellen = () => {
    const gewaehlt = App.stand.einstellungen.quelle;
    const bildschirm = (m) => ['bildschirm:' + m.name, t('Bildschirm {name} ({breite} × {hoehe})', m)];
    const weitere = (App.stand.monitore || []).filter((m) => !m.haupt || 'bildschirm:' + m.name === gewaehlt).map(bildschirm);
    if (gewaehlt && gewaehlt.startsWith('bildschirm:') && !weitere.some(([w]) => w === gewaehlt)) {
      weitere.push([gewaehlt, t('Bildschirm {name} (nicht angeschlossen)', { name: gewaehlt.slice(11) })]);
    }
    const eintraege = [['bildschirm', t('Hauptbildschirm')], ...weitere, ['fenster', t('Aktives Fenster')], ['bereich', t('Eigener Bereich')]];
    const marke = JSON.stringify(eintraege);
    if (marke !== quellenStand) { // ein offenes Feld nicht ohne Grund neu füllen
      quellenStand = marke;
      fuelle(quelle.feld, eintraege);
    }
    zeigeWert(quelle.feld, 'quelle');
  };

  // Python lädt die Seite danach in der neuen Sprache. Dann geht es wieder hier weiter, bei dieser Auswahl.
  const sprache = auswahl('sprache', t('Sprache'), [['auto', t('Automatisch')], ['de', 'Deutsch'], ['en', 'English']], (w) => {
    App.merke('beginn', 'einstellungen');
    setze('sprache', w);
  });
  let zurSprache = App.gemerkt('beginn') !== null;

  // ---- Schalter ----
  const schalterListe = [];
  const schalter = (name, text, bei = () => setze(name, !App.stand.einstellungen[name])) => {
    const beschriftung = neu('span', { id: 'e-' + name + '-text', textContent: text });
    const k = neu('button', { type: 'button', className: 'schalter', id: 'e-' + name });
    k.setAttribute('role', 'switch');
    k.setAttribute('aria-checked', 'false');
    k.setAttribute('aria-labelledby', beschriftung.id);
    k.addEventListener('click', bei);
    schalterListe.push([name, k]);
    return zeile(beschriftung, k);
  };
  const tonSatz = neu('p', { className: 'hinweis', id: 'e-signalton-satz',
    textContent: t('Sagt dir auch im Vollbild, ob das Speichern geklappt hat. Der Ton kann in einer laufenden Aufnahme und in späteren Clips zu hören sein.') });
  const signalton = schalter('signalton', t('Signalton'));
  signalton.lastChild.setAttribute('aria-describedby', tonSatz.id);
  const marke = schalter('anzeige', t('Puffer-Anzeige auf dem Bildschirm')), markeSatz = neu('p', { className: 'hinweis', id: 'e-anzeige-satz', textContent: t('Die kleine Marke oben rechts am Rand. Sie zeigt, wie voll der Puffer ist und ob gerade aufgenommen wird. Aus heißt nur unsichtbar, Clipsel schneidet weiter mit.') });
  marke.lastChild.setAttribute('aria-describedby', markeSatz.id);
  const nameZeile = schalter('name_programm', t('Programmname im Clip-Namen')), nameSatz = neu('p', { className: 'hinweis', id: 'e-name_programm-satz',
    textContent: t('Zum Beispiel „Mein Spiel 2026-12-29 14-30-12“. Wer die Datei bekommt, sieht auch diesen Namen.') });
  nameZeile.lastChild.setAttribute('aria-describedby', nameSatz.id);
  const zeichenZeile = schalter('wasserzeichen', t('Wasserzeichen „made with Clipsel“')), zeichenSatz = neu('p', { className: 'hinweis', id: 'e-wasserzeichen-satz',
    textContent: t('Steht klein unten links in Videos, die du bearbeitest, umwandelst, zusammenfügst oder klein kopierst. Der Clip direkt nach dem Tastendruck bleibt ohne.') });
  zeichenZeile.lastChild.setAttribute('aria-describedby', zeichenSatz.id);
  // beide stehen nicht in den Einstellungen, sondern im System selbst; null heißt: hier nicht möglich
  const autostart = schalter('autostart', t('Mit Windows starten'), () => App.senden('autostart', { an: !App.stand.autostart }));
  App.stand.menue = null;  // nur Linux schickt etwas anderes, und daran hängt auch der Name des Schalters darüber
  const menue = schalter('menue', t('Im Anwendungsmenü anzeigen'), () => App.senden('menue', { an: !App.stand.menue }));
  App.stand.paket = false;  // true: aus dem .deb; dort ist `menue` null wie unter Windows

  // ---- Ton ----
  // Beim Ziehen ändert sich nur die Zahl. Gesendet wird erst nach dem Loslassen: Unter Linux beginnt der Puffer dabei neu.
  const lautstaerke = (name, text) => {
    const wert = neu('span', { className: 'wert' });
    const feld = neu('input', { type: 'range', className: 'regler', id: 'e-' + name, min: '0', max: '200', step: '10' });
    feld.setAttribute('aria-label', text);
    let warten = 0, offen = false, gesendet = null;  // gesendet: der letzte Wert, der bei Python ist
    const zeige = () => { const n = feld.value; schreibe(wert, t('{n} %', { n })); feld.setAttribute('aria-valuetext', t('{n} Prozent', { n })); };
    feld.addEventListener('input', () => { offen = true; clearTimeout(warten); zeige(); });
    const bald = () => {
      clearTimeout(warten);
      offen = true;
      warten = setTimeout(() => { offen = false; setze(name, gesendet = Number(feld.value)); }, 400); // mehrere Pfeiltasten zählen als eine Änderung
    };
    feld.addEventListener('change', bald);
    // Gleich noch einmal angefasst und dort losgelassen, wo er stand, meldet der Regler kein `change`, und der Wert von eben fehlte
    for (const ende of ['pointerup', 'pointercancel']) feld.addEventListener(ende, () => { if (offen && Number(feld.value) !== gesendet) bald(); else offen = false; });
    const z = neu('div', { className: 'row unter' }, neu('span', { className: 'leise', textContent: t('Lautstärke') }), neu('span', { className: 'schiene' }, feld, wert));
    return { zeile: z, zeige: (w) => { if (!offen && w !== undefined) { gesendet = w; feld.value = String(w); zeige(); } } };
  };
  const tonLaut = lautstaerke('ton_laut', t('Lautstärke des Computertons'));
  const mikrofonLaut = lautstaerke('mikrofon_laut', t('Lautstärke des Mikrofons'));
  const mikrofonGeraet = auswahl('mikrofon_geraet', t('Gerät'), [], (w) => setze('mikrofon_geraet', w));
  mikrofonGeraet.zeile.classList.add('unter', 'leise');
  mikrofonGeraet.feld.setAttribute('aria-label', t('Mikrofon auswählen'));
  const mikrofonSatz = neu('p', { className: 'hinweis', id: 'e-mikrofon-satz' });
  mikrofonSatz.setAttribute('role', 'status');
  App.stand.rauschfilter = null;  // bis Python nachgesehen hat; false: FFmpeg kann es hier nicht
  const rauschZeile = schalter('rauschfilter', t('Störgeräusche unterdrücken')), rauschSatz = neu('p', { className: 'hinweis', id: 'e-rauschfilter-satz' });
  rauschZeile.classList.add('unter', 'leise');
  rauschZeile.lastChild.setAttribute('aria-describedby', rauschSatz.id);
  const pegel = neu('span'), pegelBalken = neu('div', { className: 'balken' }, pegel);
  pegelBalken.setAttribute('role', 'meter');
  pegelBalken.setAttribute('aria-label', t('Pegel des Mikrofons'));
  pegelBalken.setAttribute('aria-valuemin', '0');
  pegelBalken.setAttribute('aria-valuemax', '100');
  const pegelZeile = neu('div', { className: 'row unter' }, neu('span', { className: 'leise', textContent: t('Pegel') }), neu('span', { className: 'schiene' }, pegelBalken));
  const zeigePegel = (wert) => {
    pegel.style.transform = `scaleX(${wert / 100})`;
    pegelBalken.setAttribute('aria-valuenow', String(wert));
  };
  zeigePegel(0);
  document.addEventListener('pegel', (e) => zeigePegel(e.detail));

  const danachRausch = neu('span', { textContent: ' ' + t('Das gilt auch für „Störgeräusche unterdrücken“.') });

  let mikrofonStand = '';
  const zeigeTon = () => {
    const werte = App.stand.einstellungen, da = App.stand.mikrofone, gewaehlt = werte.mikrofon_geraet || '';
    tonLaut.zeile.hidden = !werte.ton;
    mikrofonGeraet.zeile.hidden = mikrofonLaut.zeile.hidden = pegelZeile.hidden = !werte.mikrofon;
    tonLaut.zeige(werte.ton_laut);
    mikrofonLaut.zeige(werte.mikrofon_laut);
    const eintraege = [['', t('Standardgerät')], ...(da || []).map((m) => [m.id, m.name])];
    const fehlt = Boolean(gewaehlt) && !eintraege.some(([id]) => id === gewaehlt);
    if (fehlt) eintraege.push([gewaehlt, da ? t('Nicht angeschlossen') : t('Gewähltes Mikrofon')]);
    const marke = JSON.stringify(eintraege);
    if (marke !== mikrofonStand) {
      mikrofonStand = marke;
      fuelle(mikrofonGeraet.feld, eintraege);
    }
    zeigeWert(mikrofonGeraet.feld, 'mikrofon_geraet');
    schreibe(mikrofonSatz, !werte.mikrofon || !da ? '' : !da.length ? t('Gerade ist kein Mikrofon angeschlossen.')
      : fehlt ? t('Das gewählte Mikrofon ist nicht angeschlossen. Bis es wieder da ist, gilt das Standardgerät.') : '');
    mikrofonSatz.hidden = !mikrofonSatz.textContent;
    const filter = App.stand.rauschfilter;
    rauschZeile.hidden = rauschSatz.hidden = !werte.mikrofon || filter === null;
    schreibe(rauschSatz, filter === false ? t('Das geht auf diesem Computer gerade nicht. Dein Mikrofon wird unverändert aufgenommen.')
      : t('Lüfter, Rauschen und Tastatur werden leiser, deine Stimme bleibt.'));
    danachRausch.hidden = rauschZeile.hidden;
  };

  // Python liest die Mikrofone neu und misst den Pegel, solange diese Seite zu sehen ist
  let gemeldet = false;
  const meldeOffen = () => {
    const an = !seite.hidden && !document.hidden;
    if (an !== gemeldet) App.senden('einstellungen_offen', { an: gemeldet = an });
  };
  document.addEventListener('seite', meldeOffen);
  document.addEventListener('visibilitychange', meldeOffen);

  // ---- Tasten ----
  const TASTEN = { taste_clip: t('Clip speichern'), taste_clip2: t('Zweiter Clip'), taste_aufnahme: t('Aufnahme starten und stoppen'), taste_bild: t('Bild speichern') };
  const ENTBEHRLICH = ['taste_bild', 'taste_clip2']; // dürfen leer sein, dann ist keine Taste belegt
  const MIT_NAMEN = { Insert: 'Einfg', Delete: 'Entf', Home: 'Pos1', End: 'Ende', PageUp: 'Bild auf', PageDown: 'Bild ab' };
  const ZUSATZ = ['Control', 'Shift', 'Alt', 'AltGraph', 'Meta', 'Super', 'OS', 'Hyper', 'CapsLock', 'NumLock'];
  const tastenFelder = {};
  let eingabe = null; // Name der Einstellung, für die gerade eine Taste erwartet wird
  let fehler = '';
  let superUnten = false;

  const zeigeTaste = (name) => {
    const { knopf: k, weg, meldung, zeile: z } = tastenFelder[name];
    const aktiv = eingabe === name, taste = App.stand.einstellungen[name];
    schreibe(k, aktiv ? t('Taste drücken …') : taste === '' ? t('Nicht belegt') : App.taste(taste));
    if (weg) weg.hidden = !taste;
    k.classList.toggle('wartet', aktiv);
    const satz = (aktiv && fehler) || (App.stand.tasten || {})[name] || '';
    schreibe(meldung, satz);
    z.classList.toggle('mit-meldung', satz !== '');
  };
  const beende = () => {
    const name = eingabe;
    if (!name) return;
    eingabe = null;
    fehler = '';
    superUnten = false;
    App.senden('tasten_pause', { an: false });
    zeigeTaste(name);
  };
  const beginne = (name) => {
    if (eingabe === name) return;
    beende();
    eingabe = name;
    tastenFelder[name].knopf.focus(); // ohne Fokus käme kein Verlassen und keine Taste an
    App.senden('tasten_pause', { an: true });
    zeigeTaste(name);
  };

  // Name wie in tastennamen.py. Buchstaben nach der Tastaturbelegung (event.key), Ziffern nach der Lage
  // (event.code), weil Umschalt auf der deutschen Tastatur aus „2“ ein Anführungszeichen macht.
  const tastenName = (e) => {
    if (/^Numpad/.test(e.code)) return null; // der Zehnerblock hat eigene Keysyms
    if (/^F([1-9]|1\d|2[0-4])$/.test(e.key)) return e.key;
    if (e.code === 'PrintScreen' || e.key === 'PrintScreen' || e.key === 'Print') return 'Druck';
    if (e.code === 'Pause' || e.key === 'Pause') return 'Pause';
    if (e.code === 'ScrollLock' || e.key === 'ScrollLock') return 'Rollen';
    if (MIT_NAMEN[e.key]) return MIT_NAMEN[e.key];
    if (/^Digit\d$/.test(e.code)) return e.code.slice(5);
    if (/^[a-z0-9]$/i.test(e.key)) return e.key.toUpperCase();
    // Schriften ohne lateinische Buchstaben, etwa Kyrillisch: Dort zählt die Lage, genauso wie in windows/tasten.py
    if (/^Key[A-Z]$/.test(e.code) && /^\p{L}$/u.test(e.key) && !/^\p{Script=Latin}$/u.test(e.key)) return e.code.slice(3);
    return null;
  };
  // `wert` in der gespeicherten Schreibweise, die immer deutsch ist; App.taste zeigt sie in der Sprache der Seite
  const pruefe = (e) => {
    if (e.getModifierState && e.getModifierState('AltGraph')) return { satz: t('AltGr geht nicht als Zusatztaste.') };
    const taste = tastenName(e);
    if (!taste) return { satz: t('Diese Taste geht nicht. Nimm eine F-Taste oder etwas wie Strg + Alt + R.') };
    const zusatz = [e.ctrlKey && 'Strg', e.altKey && 'Alt', e.shiftKey && 'Umschalt', (e.metaKey || superUnten) && 'Super'].filter(Boolean);
    const allein = /^F\d+$/.test(taste) || ['Druck', 'Pause', 'Rollen'].includes(taste);
    if (!allein && !zusatz.some((z) => z !== 'Umschalt')) {
      return { satz: window.chrome && window.chrome.webview ? t('Diese Taste braucht zusätzlich Strg, Alt oder die Windows-Taste.') : t('Diese Taste braucht zusätzlich Strg, Alt oder Super.') };
    }
    return { wert: [...zusatz, taste].join('+') };
  };

  const bei_druck = (name, e) => {
    if (eingabe !== name) return;
    if (e.key === 'Tab') { beende(); return; } // der Fokus wandert wie gewohnt weiter
    e.preventDefault();
    e.stopPropagation();
    if (['Meta', 'Super', 'OS'].includes(e.key) || /^(Meta|OS)(Left|Right)$/.test(e.code)) superUnten = true;
    if (e.repeat || ZUSATZ.includes(e.key) || /^(Control|Shift|Alt|Meta|OS)(Left|Right)$/.test(e.code)) return;
    if (e.key === 'Escape') { beende(); return; }
    const { wert, satz } = pruefe(e);
    const andere = Object.keys(TASTEN).find((n) => n !== name && App.stand.einstellungen[n] === wert);
    if (satz || andere) {
      fehler = satz || t('Schon für „{aktion}“ belegt.', { aktion: TASTEN[andere] });
      zeigeTaste(name);
      return;
    }
    setze(name, wert);
    beende();
  };

  const tastenZeile = (name) => {
    const beschriftung = neu('span', { id: 'e-' + name + '-text', textContent: TASTEN[name] });
    const k = knopf('', () => beginne(name));
    k.id = 'e-' + name;
    k.classList.add('taste');
    k.setAttribute('aria-labelledby', `${beschriftung.id} ${k.id}`);
    const meldung = neu('p', { className: 'meldung', id: 'e-' + name + '-meldung' });
    meldung.setAttribute('role', 'status');
    k.setAttribute('aria-describedby', [meldung.id, { taste_clip2: 'e-laenge2-satz', taste_bild: 'e-taste_bild-satz' }[name]].filter(Boolean).join(' '));
    k.addEventListener('keydown', (e) => bei_druck(name, e));
    k.addEventListener('keyup', (e) => {
      if (['Meta', 'Super', 'OS'].includes(e.key)) superUnten = false;
      if (eingabe === name) e.preventDefault(); // Leertaste würde sonst den Knopf auslösen
      if (tastenName(e) === 'Druck') bei_druck(name, e); // Windows meldet diese Taste nur beim Loslassen
    });
    k.addEventListener('blur', () => { if (eingabe === name) beende(); });
    const z = zeile(beschriftung, k);
    let weg = null;
    if (ENTBEHRLICH.includes(name)) {
      weg = knopf(t('Entfernen'), () => { setze(name, ''); k.focus(); }); // der Knopf selbst verschwindet gleich
      weg.classList.add('q', 'ohne');
      weg.setAttribute('aria-label', t('Taste für „{aktion}“ entfernen', { aktion: TASTEN[name] }));
      k.before(weg);
    }
    tastenFelder[name] = { knopf: k, weg, meldung, zeile: z };
    return [z, meldung];
  };

  // Die Länge gehört zur Taste: Ohne sie gäbe es nichts einzustellen
  const laenge2 = auswahl('laenge2', t('Länge'), LAENGEN, (w) => setze('laenge2', Number(w)));
  laenge2.zeile.classList.add('unter', 'leise');
  laenge2.zeile.hidden = true;
  laenge2.feld.setAttribute('aria-label', t('Länge des zweiten Clips'));
  const zweiterSatz = neu('p', { className: 'hinweis', id: 'e-laenge2-satz' });
  laenge2.feld.setAttribute('aria-describedby', zweiterSatz.id);
  const zeigeZweiten = ({ taste_clip2: belegt }) => {
    laenge2.zeile.hidden = !belegt;
    schreibe(zweiterSatz, belegt ? t('Der Puffer wird so lang wie die längere deiner beiden Clip-Längen.')
      : t('Speichert mit einer eigenen Taste eine andere Länge, zum Beispiel die letzten 2 Minuten.'));
  };

  const bildSatz = neu('p', { className: 'hinweis', id: 'e-taste_bild-satz',
    textContent: t('Speichert, was gerade zu sehen ist, als PNG in deinem Clip-Ordner. Das geht, solange der Puffer oder eine Aufnahme läuft.') });

  document.addEventListener('seite', (e) => { if (e.detail !== 'einstellungen') beende(); });
  document.addEventListener('taste', (e) => beginne(e.detail));
  document.addEventListener('visibilitychange', () => { if (document.hidden) beende(); });
  window.addEventListener('blur', beende); // Fenster verlassen: die Tasten dürfen nicht pausiert bleiben
  document.addEventListener('pointerdown', (e) => { if (eingabe && e.target !== tastenFelder[eingabe].knopf) beende(); });

  // ---- Aufbau ----
  const ordnerText = neu('span', { className: 'pfad' });
  const freiSatz = neu('p', { className: 'hinweis', id: 'e-frei', hidden: true });
  const zeigeFrei = () => {
    const { platz, clips, clips_offen: offen } = App.stand, { groesse, summe } = App.clipleiste;
    const belegt = clips && clips.length && !offen ? groesse(summe(clips)) : '';  // erst, wenn alle gelesen sind
    const frei = platz && platz.frei !== null ? groesse(platz.frei) : '';
    const wenig = Boolean(platz) && (platz.wenig || platz.puffer_frei !== null);
    const saetze = [
      belegt && t('Deine Clips belegen {belegt}.', { belegt }),
      frei && (platz.wenig ? t('Auf diesem Datenträger sind nur noch {frei} frei.', { frei }) : t('Auf diesem Datenträger sind {frei} frei.', { frei })),
      wenig && platz.puffer_frei !== null && t('Auf dem Datenträger des Puffers sind nur noch {frei} frei.', { frei: groesse(platz.puffer_frei) }),
    ].filter(Boolean);
    schreibe(freiSatz, saetze.join(' '));
    freiSatz.classList.toggle('knapp', wenig);
    freiSatz.hidden = !saetze.length;
  };
  // Seltenes steht zugeklappt unter „Mehr“; die Zeile daneben nennt, was dort zu finden ist
  const mehr = neu('div', { className: 'raster', id: 'e-mehr', hidden: true },
    neu('section', {}, untertitel(t('Aufnahme')), aufloesung.zeile, fps.zeile,
      untertitel(t('Dateien')), klein.zeile, kleinSatz,
      nameZeile, nameSatz, zeichenZeile, zeichenSatz),
    neu('section', {}, untertitel(t('Weitere Tasten')), ...tastenZeile('taste_clip2'), laenge2.zeile, zweiterSatz, ...tastenZeile('taste_bild'), bildSatz));
  const mehrKnopf = knopf(t('Mehr'), () => klappe(mehr.hidden));
  const klappe = (auf) => {
    mehr.hidden = !auf;
    App.merke('mehr', auf ? 'auf' : null);
    mehrKnopf.setAttribute('aria-expanded', String(auf));
  };
  mehrKnopf.id = 'e-mehr-knopf';
  mehrKnopf.setAttribute('aria-controls', mehr.id);
  const mehrSatz = neu('p', { className: 'hinweis', id: 'e-mehr-satz', textContent: t('Auflösung, Bilder pro Sekunde, Größe bei „Klein kopieren“, Clip-Namen, Wasserzeichen, Tasten für einen zweiten Clip und für Bilder') });
  mehrKnopf.setAttribute('aria-describedby', mehrSatz.id);
  klappe(zurSprache && App.gemerkt('mehr') !== null);  // nach einem Wechsel der Sprache bleibt es, wie es war
  // Ist eine Taste darin belegt, darf das nicht verborgen bleiben. Jeder Satz klappt nur einmal auf, damit sich „Mehr“ danach wieder zuklappen
  // lässt: Während jemand irgendeine Taste neu wählt, sind alle Sätze kurz weg und kommen danach wieder.
  const gezeigt = {};
  const zeigeKonflikt = () => ENTBEHRLICH.forEach((name) => {
    const satz = (App.stand.tasten || {})[name];
    if (!satz || satz === gezeigt[name]) return;
    gezeigt[name] = satz;
    klappe(true);
  });

  // Ein neues FFmpeg gibt es erst nach der Aufnahme. Ohne den Satz glaubte jemand, sein Mikrofon sei schon aus
  const danachSatz = neu('p', { className: 'hinweis', hidden: true,
    textContent: t('Gerade läuft eine Aufnahme. Quelle, Auflösung, Bilder pro Sekunde, Qualität und das Ein- oder Ausschalten von Ton und Mikrofon ändern sich erst danach.') });
  danachSatz.setAttribute('role', 'status');
  danachSatz.append(danachRausch);

  // Für eine Fehlermeldung. Python sammelt die Angaben, sobald diese Seite aufgeht, und bestimmt, was darin steht
  const version = neu('span', { className: 'leise' }), angaben = knopf(t('Angaben kopieren'), () => App.senden('info_kopieren'));
  angaben.id = 'e-angaben';
  angaben.title = t('Für eine Fehlermeldung: Version, System und Grafikkarte. Keine Namen und keine Pfade.');
  const zeigeInfo = () => {
    const i = App.stand.info;
    schreibe(version, i ? t('Version {version}', { version: i.version }) : '');
    angaben.disabled = !i || !i.bereit;
  };
  document.addEventListener('seite', (e) => { if (e.detail === 'einstellungen') App.senden('info'); });
  zeigeInfo();

  // Nur dieser Klick geht ins Netz. Die Seite schickt keine Adresse, die kennt allein Python.
  const updateMeldung = neu('span', { className: 'leise', id: 'e-update-meldung' });
  updateMeldung.setAttribute('role', 'status');
  const updateSeite = knopf(t('Download-Seite öffnen'), () => App.senden('update_seite'));
  const updateSuchen = knopf('', () => App.senden('update_suchen'));
  updateSeite.id = 'e-update-seite';
  updateSuchen.id = 'e-update';
  updateSuchen.setAttribute('aria-describedby', 'e-update-satz');
  const updateZeile = zeile(updateMeldung, neu('span', { className: 'knoepfe' }, updateSeite, updateSuchen));
  const updateSatz = neu('p', { className: 'hinweis', id: 'e-update-satz', textContent: t('Erst mit diesem Klick fragt Clipsel bei GitHub nach der neuesten Version. Von selbst sucht es nie.') });
  App.stand.update = null;  // ohne Auskunft von Python fehlt die Zeile
  const zeigeUpdate = () => {
    const { zustand, version: neue } = App.stand.update || {};
    updateZeile.hidden = updateSatz.hidden = !zustand;
    schreibe(updateMeldung, {
      aktuell: t('Clipsel ist aktuell.'), neu: t('Version {version} ist da.', { version: neue }), leer: t('Es ist noch keine Version veröffentlicht.'),
      woanders: t('Version {version} gibt es noch nicht für Windows.', { version: neue }),
      offline: t('Keine Verbindung. Prüfe dein Internet und versuche es noch einmal.'),
      stumm: t('GitHub antwortet gerade nicht. Versuche es später noch einmal.'),
    }[zustand] || '');
    updateSeite.hidden = zustand !== 'neu';
    schreibe(updateSuchen, zustand === 'sucht' ? t('Suche …') : t('Nach Updates suchen'));
    const gesperrt = updateSuchen.disabled;
    updateSuchen.disabled = zustand === 'sucht';
    if (gesperrt && !updateSuchen.disabled) App.fange(updateSuchen);
  };
  zeigeUpdate();

  // Nur installiert, unter Linux aus dem .deb. Python stellt und schließt das Fenster über `stand.deinstallieren`, den Befehl kennt allein
  // Python. Mit `setup` (Windows) fragt danach das Deinstallationsprogramm, und gelöscht werden nur die Programmdateien.
  const wegKnopf = knopf(t('Clipsel deinstallieren'), () => App.senden('deinstallieren'));
  const wegZeile = zeile(neu('span', { className: 'leise', textContent: t('Deine Clips bleiben dabei erhalten.') }), wegKnopf);
  const wegTitel = neu('h2', { id: 'weg-titel' }), wegInhalt = neu('div', { id: 'weg-was' }), wegReihe = neu('div', { className: 'knopfreihe' });
  const wegHaken = neu('input', { type: 'checkbox' });
  const wegFrage = neu('dialog', { className: 'frage weg' }, wegTitel, wegInhalt, wegReihe);  // steht nur in der Seite, solange es offen ist
  const wegNein = () => App.senden('deinstallieren_nicht');
  wegKnopf.id = 'e-weg';
  wegFrage.setAttribute('aria-labelledby', wegTitel.id);
  wegFrage.setAttribute('aria-describedby', wegInhalt.id);
  wegFrage.addEventListener('cancel', (e) => { e.preventDefault(); if (wegReihe.hasChildNodes()) wegNein(); });
  App.stand.deinstallieren = null;  // bleibt es dabei, fehlt die Zeile
  const zeigeWeg = () => {
    const { zustand, setup, unfertig = [], saetze = [], text, befehl } = App.stand.deinstallieren || {};
    wegZeile.hidden = !zustand;
    if (!zustand || zustand === 'bereit') {
      if (!wegFrage.open) return;
      wegFrage.close();
      wegFrage.remove();
      App.fange(wegKnopf);
      return;
    }
    const absatz = (satz, className = '') => neu('p', { className, textContent: satz });
    const nein = knopf(zustand === 'frage' ? t('Abbrechen') : t('Schließen'), wegNein);
    nein.classList.add('p');
    wegTitel.textContent = { frage: t('Clipsel deinstallieren?'), laeuft: t('Clipsel deinstallieren'), weg: t('Clipsel ist deinstalliert'), fehler: t('Clipsel ist noch installiert') }[zustand];
    wegInhalt.replaceChildren(...{
      frage: () => [...(setup ? [absatz(t('Deine Clips bleiben, wo sie sind. Einstellungen, Sterne und Zwischendaten bleiben auch.'))]
        : [absatz(t('Deine Clips bleiben, wo sie sind. Einstellungen und Sterne bleiben auch, außer du setzt den Haken.')),
          neu('label', {}, wegHaken, t('Auch Einstellungen und Sterne löschen'))]),
        ...unfertig.map((satz) => absatz(satz)), ...(unfertig.length ? [absatz(t('Deinstallierst du jetzt, wird das nicht fertig. Deine Originale bleiben unverändert.'))] : []),
        ...saetze.map((satz) => absatz(satz)), absatz(setup ? t('Danach öffnet sich das Deinstallationsprogramm. Brichst du dort ab, läuft Clipsel einfach weiter.')
          : t('Danach fragt dein System nach deinem Passwort.'), 'leise')],
      laeuft: () => [absatz(t('Dein System fragt jetzt nach deinem Passwort. Danach dauert das Entfernen ein paar Sekunden.'))],
      weg: () => [absatz(t('Clipsel beendet sich gleich. Läuft noch eine Aufnahme, wird sie vorher gespeichert.'))],
      fehler: () => [absatz(text), ...(befehl ? [absatz(t('Du kannst es auch selbst im Terminal entfernen:')), neu('code', { textContent: befehl })] : [])],
    }[zustand]());
    wegReihe.replaceChildren(...{
      frage: () => [nein, knopf(t('Deinstallieren'), () => App.senden('deinstallieren_doch', { einstellungen: wegHaken.checked }))], fehler: () => [nein],
    }[zustand]?.() || []);
    if (!wegFrage.open) {
      wegHaken.checked = false;
      document.body.append(wegFrage);
      wegFrage.showModal();
    }
    if (nein.isConnected) nein.focus(); else wegFrage.focus();
  };
  zeigeWeg();

  seite.append(
    neu('h1', { textContent: t('Einstellungen') }), danachSatz,
    neu('div', { className: 'raster' },
      neu('section', {},
        titel(t('Aufnahme')), laenge.zeile, quelle.zeile, fensterSatz, bereichZeile, mitschneiden.zeile, mitSatz, qualitaet.zeile, platzSatz, marke, markeSatz,
        titel(t('Tasten')), ...tastenZeile('taste_clip'), ...tastenZeile('taste_aufnahme'),
        titel(t('Nach dem Clip')), schalter('fenster_zeigen', t('Kleines Fenster zeigen')), schalter('kopieren', t('Automatisch in die Zwischenablage')), signalton, tonSatz),
      neu('section', {},
        titel(t('Ton')), schalter('ton', t('Ton vom Computer')), tonLaut.zeile,
        schalter('mikrofon', t('Mikrofon')), mikrofonGeraet.zeile, mikrofonSatz, mikrofonLaut.zeile, pegelZeile, rauschZeile, rauschSatz,
        titel(t('Speicherort')), zeile(ordnerText, knopf(t('Ordner ändern'), () => App.senden('ordner_waehlen'))), freiSatz,
        neu('p', { className: 'hinweis', textContent: t('Clips bleiben auf diesem Computer. Es wird nichts hochgeladen.') }),
        titel(t('Programm')), sprache.zeile, autostart, menue,
        zeile(neu('span', { className: 'leise', textContent: t('Danach nimmt Clipsel nichts mehr auf.') }), knopf(t('Clipsel beenden'), () => App.senden('beenden'))),
        zeile(version, angaben), updateZeile, updateSatz, wegZeile)),
    neu('div', { className: 'mehrkopf' }, neu('h2', {}, mehrKnopf), mehrSatz),
    mehr);

  // ---- Nachführen ----
  const zeigeStand = () => {
    const werte = App.stand.einstellungen;
    [[laenge, 'laenge'], [laenge2, 'laenge2'], [mitschneiden, 'mitschneiden'], [aufloesung, 'aufloesung'], [fps, 'fps'], [qualitaet, 'qualitaet'], [klein, 'klein_groesse'], [sprache, 'sprache']].forEach(([a, name]) => zeigeWert(a.feld, name));
    zeigePlatz(werte);
    zeigeZweiten(werte);
    zeigeMitschneiden(werte);
    zeigeQuellen();
    fensterSatz.hidden = werte.quelle !== 'fenster';
    bereichZeile.hidden = werte.quelle !== 'bereich';
    const b = werte.bereich;
    schreibe(bereichText, b ? t('{breite} × {hoehe} ab {x}, {y}', { x: b[0], y: b[1], breite: b[2], hoehe: b[3] }) : t('Noch kein Bereich gewählt'));
    autostart.hidden = App.stand.autostart === null;
    menue.hidden = App.stand.menue === null;
    schreibe(autostart.firstChild, App.stand.menue === null && !App.stand.paket ? t('Mit Windows starten') : t('Beim Anmelden starten'));
    schalterListe.forEach(([name, k]) => {
      k.setAttribute('aria-checked', String(Boolean(name === 'autostart' || name === 'menue' ? App.stand[name] : werte[name])));
    });
    zeigeTon();
    Object.keys(TASTEN).forEach(zeigeTaste);
    zeigeKonflikt();
    schreibe(ordnerText, werte.ordner || '');
  };
  App.beiAenderung((geaendert) => {
    if (geaendert.has('info')) zeigeInfo();
    if (geaendert.has('update')) zeigeUpdate();
    if (geaendert.has('deinstallieren')) zeigeWeg();
    if (geaendert.has('zustand')) danachSatz.hidden = App.stand.zustand.aufnahme_seit == null;
    if (['platz', 'clips', 'clips_offen'].some((k) => geaendert.has(k))) zeigeFrei();
    if (['einstellungen', 'tasten', 'monitore', 'autostart', 'menue', 'mikrofone', 'rauschfilter'].some((k) => geaendert.has(k))) zeigeStand(); // `zustand` kommt jede Sekunde und zählt hier nicht
    if (zurSprache && geaendert.has('einstellungen')) { zurSprache = false; if (!seite.hidden) sprache.feld.focus(); }  // erst jetzt steht alles an seinem Platz
  });
  zeigeStand();
})();

// Text im Bild. Hängt sich über window.Editor in bearbeiten.js ein.
// Vorschau und fertiger Clip zeigen dasselbe Canvas: Hier liegt es über dem Video, beim Speichern geht es als PNG an FFmpeg.
// Auf dem Canvas steht nur der Text, nie ein Bild des Videos, sonst ließe es sich nicht auslesen.
'use strict';
(() => {
  const { neu, setze, sek, video, buehne, spur, links, haken, aendere, springe, orte } = window.Editor;
  const MEISTE = 8, LAENGSTE_SEITE = 4096, GROESSTES = 1 << 20;  // dieselben Zahlen wie in ebenen.py
  const FARBEN = [['#ffffff', t('Weiß')], ['#ffd23f', t('Gelb')], ['#ff5a4d', t('Rot')], ['#6ee787', t('Grün')], ['#5cc8ff', t('Blau')]];
  const SCHRIFT = 'Ubuntu, system-ui, sans-serif', RAND = 0.04;  // Anteil der kürzeren Bildseite; so weit vom Rand rastet ein Text ein
  const DAUER = 30, KUERZESTE = 5;  // Zehntelsekunden
  const texte = () => { const w = window.Editor.wahl(); return (w && w.texte) || []; };
  const begrenze = (wert, von, bis) => Math.max(von, Math.min(bis, wert));
  // Das fertige Bild in geraden Zahlen, wie `_zuschnitt` in umwandler.py; null, solange das Video sein Maß nicht kennt
  const mass = () => {
    const [b, h] = window.Editor.mass().map((z) => Math.floor(z / 2) * 2);
    return b > 1 && h > 1 ? [b, h] : null;
  };

  // ---- Malen ----

  const stift = document.createElement('canvas').getContext('2d');
  const buchstaben = (wort) => (window.Intl && Intl.Segmenter ? [...new Intl.Segmenter().segment(wort)].map((s) => s.segment) : Array.from(wort));
  const breiteVon = (zeile) => stift.measureText(zeile).width;
  // Bricht an Leerzeichen um, ein zu langes Wort mittendrin
  const umbrochen = (text, hoechstens) => text.split('\n').flatMap((absatz) => {
    const zeilen = [''];
    absatz.split(' ').forEach((wort, i) => {
      const mit = i ? zeilen[zeilen.length - 1] + ' ' + wort : wort;
      if (breiteVon(mit) <= hoechstens) { zeilen[zeilen.length - 1] = mit; return; }
      if (i) zeilen.push('');
      if (breiteVon(wort) <= hoechstens) { zeilen[zeilen.length - 1] = wort; return; }
      for (const b of buchstaben(wort)) {
        if (zeilen[zeilen.length - 1] && breiteVon(zeilen[zeilen.length - 1] + b) > hoechstens) zeilen.push('');
        zeilen[zeilen.length - 1] += b;
      }
    });
    return zeilen;
  });
  // Schrift, Zeilen und Kasten in einem Bild dieser Größe. Was nicht hineinpasst, wird kleiner geschrieben
  const setzeSatz = ({ text, groesse, grund }, breite, hoehe) => {
    for (let schrift = Math.min(breite, hoehe) * groesse / 100; ; schrift *= 0.9) {
      const font = `800 ${schrift}px ${SCHRIFT}`, randX = schrift * (grund ? 0.35 : 0.12), randY = schrift * (grund ? 0.16 : 0.08);
      stift.font = font;
      const zeilen = umbrochen(text, breite * 0.92 - 2 * randX), m = stift.measureText('Äg');
      const auf = m.fontBoundingBoxAscent || schrift * 0.95, zeile = auf + (m.fontBoundingBoxDescent || schrift * 0.25);
      const b = Math.ceil((Math.max(schrift * 0.3, ...zeilen.map(breiteVon)) + 2 * randX) / 2) * 2, h = Math.ceil((zeile * zeilen.length + 2 * randY) / 2) * 2;
      if ((h <= hoehe * 0.92 && b <= breite) || schrift < 2) return { schrift, font, randX, randY, zeilen, auf, zeile, b: Math.min(b, breite), h: Math.min(h, hoehe) };
    }
  };
  const male = (text, breite, hoehe) => {
    const satz = setzeSatz(text, breite, hoehe), { schrift, font, randY, zeilen, auf, zeile, b, h } = satz;
    // Ohne `willReadFrequently` malt WebKitGTK größere Flächen mit der Grafikkarte und zeigt sie nicht wieder, wenn sie einmal ausgeblendet waren
    const flaeche = document.createElement('canvas'), c = flaeche.getContext('2d', { willReadFrequently: true });
    flaeche.width = b;
    flaeche.height = h;
    Object.assign(c, { font, textAlign: 'center', lineJoin: 'round', lineWidth: schrift * 0.16 });
    if (text.grund) {
      const r = schrift * 0.22;
      c.fillStyle = '#0e1011d1';
      c.beginPath();
      c.moveTo(r, 0);
      for (const [x1, y1, x2, y2] of [[b, 0, b, h], [b, h, 0, h], [0, h, 0, 0], [0, 0, b, 0]]) c.arcTo(x1, y1, x2, y2, r);
      c.fill();
    }
    // erst alle Konturen, sonst läge die einer Zeile auf den Buchstaben der vorigen
    for (const art of text.grund ? ['fillText'] : ['strokeText', 'fillText']) {
      c.strokeStyle = '#0e1011';
      c.fillStyle = text.farbe;
      zeilen.forEach((z, i) => c[art](z, b / 2, randY + auf + i * zeile));
    }
    return { ...satz, flaeche };
  };
  const fertige = new Map();  // beim Ziehen ändert sich nur der Ort, gemalt ist schon
  const gemalt = (text, breite, hoehe) => {
    const name = JSON.stringify([text.text, text.groesse, text.farbe, text.grund, breite, hoehe]);
    if (!fertige.has(name)) {
      if (fertige.size >= 2 * MEISTE) fertige.clear();
      fertige.set(name, { ...male(text, breite, hoehe), name });
    }
    return fertige.get(name);
  };
  // Linke obere Ecke; gerade Stellen wie in ebenen.py, und immer ganz im Bild
  const ecke = (text, { b, h }, breite, hoehe) => [[text.x, b, breite], [text.y, h, hoehe]].map(([mitte, seite, ganz]) => begrenze(Math.round((mitte * ganz - seite / 2) / 2) * 2, 0, ganz - seite));

  // ---- Zum Speichern ----

  const istZuSehen = (text, zehntel) => text.von <= zehntel + 0.02 && (zehntel + 0.02 < text.bis || text.bis >= window.Editor.wahl().max);
  const verpackt = (welche) => {
    const ganz = mass();
    if (!ganz || window.Editor.nurTon()) return {};
    const { max } = window.Editor.wahl(), dauer = (window.Editor.clip() || {}).dauer || 0;
    const aus = welche.filter((text) => text.text.trim()).map((text) => {
      for (let faktor = Math.min(1, LAENGSTE_SEITE / Math.max(...ganz)); ; faktor /= 2) {
        const [breite, hoehe] = ganz.map((z) => Math.max(2, Math.round(z * faktor / 2) * 2)), g = gemalt(text, breite, hoehe), [x, y] = ecke(text, g, breite, hoehe);
        const bild = g.flaeche.toDataURL('image/png').split(',')[1];
        if (bild.length * 3 / 4 > GROESSTES) continue;  // kaum zu erreichen; dann lieber etwas unschärfer
        return { bild, x: x / breite, y: y / hoehe, b: g.b / breite, von: text.von / 10, bis: text.bis >= max ? Math.max(max / 10, dauer) : text.bis / 10 };
      }
    });
    return aus.length ? { texte: aus } : {};
  };
  haken.senden.push(() => verpackt(texte()));
  haken.standbild.push(() => verpackt(texte().filter((text) => istZuSehen(text, video.currentTime * 10))));

  // ---- Im Bild ----

  const rahmen = neu('div', 'textrahmen');
  buehne.insertBefore(rahmen, buehne.querySelector('.zeichenrahmen'));  // das Wasserzeichen liegt auch im Ergebnis darüber
  const felder = [];  // je Text, was über dem Bild liegt
  let gewaehlt = 0, tippt = null;  // tippt: { feld, wahl }, solange jemand schreibt
  const passeAn = () => { const ganz = window.Editor.wahl() && mass(); if (ganz) rahmen.style.setProperty('--k', rahmen.clientWidth / ganz[0]); };
  new ResizeObserver(passeAn).observe(rahmen);

  const waehle = (i) => { if (gewaehlt !== i) { gewaehlt = i; window.Editor.zeichne(); } };
  const zeigeWerkzeug = () => { if (window.Editor.zeigeReiter) window.Editor.zeigeReiter('text'); };  // dort stehen Größe und Farbe
  const schreibe = (i) => {
    video.pause();
    zeigeWerkzeug();
    gewaehlt = i;
    tippt = { feld: felder[i], wahl: window.Editor.wahl() };
    window.Editor.zeichne();
    felder[i].eingabe.focus({ preventScroll: true });
    felder[i].eingabe.select();
  };
  const entferne = (i) => {
    const hatFokus = felder[i].kasten.contains(document.activeElement);
    tippt = null;
    aendere(() => { window.Editor.wahl().texte = texte().filter((_, n) => n !== i); });
    if (hatFokus) links.focus({ preventScroll: true });
  };
  // Nach dem Tippen: Ein leerer Text wäre nirgends mehr zu sehen
  const hoereAuf = (feld) => {
    if (!tippt || tippt.feld !== feld) return;
    const i = felder.indexOf(feld), meiner = tippt.wahl === window.Editor.wahl();
    tippt = null;
    if (!meiner) return;
    if (texte()[i] && !texte()[i].text.trim()) entferne(i); else window.Editor.zeichne();
  };
  const ZIEHEN_AB = 4, RASTET = 7;  // Bildpunkte auf dem Bildschirm
  const stelleHin = (i, x, y, regler) => {
    const [breite, hoehe] = mass(), g = gemalt(texte()[i], breite, hoehe), halb = [g.b / 2 / breite, g.h / 2 / hoehe];
    const [nx, ny] = [x, y].map((z, n) => Math.round(begrenze(z, halb[n], 1 - halb[n]) * 1e4) / 1e4);
    aendere(() => { Object.assign(texte()[i], { x: nx, y: ny }); }, regler);
  };
  const baueFeld = (i) => {
    const kasten = neu('div', 'textbild', '', rahmen), griff = neu('button', 'textgriff', '', kasten), eingabe = neu('textarea', 'textfeld', '', kasten);
    const feld = { kasten, griff, eingabe, name: '' };
    griff.title = t('Ziehen verschiebt den Text, Klicken ändert ihn. Genauer geht es mit den Pfeiltasten.');
    eingabe.maxLength = 200;
    eingabe.spellcheck = false;
    eingabe.setAttribute('aria-label', t('Text im Bild'));
    let zug = null, gezogen = false;
    griff.addEventListener('pointerdown', (e) => {
      gezogen = false;
      if (e.button !== 0 || !e.isPrimary) return;
      const [breite, hoehe] = mass(), g = gemalt(texte()[i], breite, hoehe), [x, y] = ecke(texte()[i], g, breite, hoehe);
      zug = { ab: [e.clientX, e.clientY], mitte: [(x + g.b / 2) / breite, (y + g.h / 2) / hoehe], halb: [g.b / 2 / breite, g.h / 2 / hoehe], rand: [breite, hoehe].map((z) => Math.min(breite, hoehe) * RAND / z) };
      griff.setPointerCapture(e.pointerId);
      zeigeWerkzeug();
      waehle(i);
    });
    griff.addEventListener('pointermove', (e) => {
      if (!zug || !texte()[i]) return;
      const weg = [e.clientX - zug.ab[0], e.clientY - zug.ab[1]];
      if (!gezogen && Math.hypot(...weg) < ZIEHEN_AB) return;
      gezogen = true;
      const ganz = [rahmen.clientWidth, rahmen.clientHeight];
      const hin = weg.map((w, n) => {
        const frei = zug.mitte[n] + w / ganz[n], nah = (z) => Math.abs(z - frei) * ganz[n] < RASTET;
        return [0.5, zug.rand[n] + zug.halb[n], 1 - zug.rand[n] - zug.halb[n]].find(nah) ?? frei;
      });
      rahmen.classList.toggle('mitte-x', hin[0] === 0.5);
      rahmen.classList.toggle('mitte-y', hin[1] === 0.5);
      stelleHin(i, ...hin, griff);
    });
    griff.addEventListener('lostpointercapture', () => { zug = null; rahmen.classList.remove('mitte-x', 'mitte-y'); });
    griff.addEventListener('click', () => { if (gezogen) gezogen = false; else schreibe(i); });
    griff.addEventListener('focus', () => waehle(i));
    griff.addEventListener('keydown', (e) => {
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      const [breite, hoehe] = mass(), weit = Math.min(breite, hoehe) * (e.shiftKey ? 0.05 : 0.005);
      const weg = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (weg) stelleHin(i, texte()[i].x + weg[0] * weit / breite, texte()[i].y + weg[1] * weit / hoehe, griff);
      else if (e.key === 'Delete') entferne(i);
      else return;
      e.preventDefault();
      e.stopPropagation();  // die Seite entfernte sonst auch noch das Stück
    });
    eingabe.addEventListener('input', () => aendere(() => { texte()[i].text = eingabe.value; }, eingabe));
    eingabe.addEventListener('keydown', (e) => {
      if (e.ctrlKey && ['w', 'q'].includes(e.key.toLowerCase())) return;  // gelten überall
      e.stopPropagation();  // T, Entf, Leertaste und Strg+Z gehören hier dem Text
      const taste = e.key.toLowerCase(), zurueck = taste === 'z' && !e.shiftKey ? 'undo' : taste === 'z' || taste === 'y' ? 'redo' : '';
      if (zurueck && e.ctrlKey && !e.altKey) {  // WebKitGTK kennt diese Tasten in Textfeldern nicht
        e.preventDefault();
        document.execCommand(zurueck);
      }
      if (e.key !== 'Escape' || e.isComposing) return;
      e.preventDefault();
      hoereAuf(feld);
      (griff.getClientRects().length ? griff : links).focus({ preventScroll: true });
    });
    eingabe.addEventListener('blur', () => hoereAuf(feld));
    return feld;
  };

  // ---- Wann: schmale Balken auf der Zeitleiste ----

  const balken = neu('div', 'textbalken', '', spur);
  const zeichneBalken = () => {
    const { max } = window.Editor.wahl(), reihen = [];
    balken.replaceChildren(...texte().map((text, i) => {
      const e = neu('i', i === gewaehlt ? 'hier' : ''), frei = reihen.findIndex((ende) => ende <= text.von), reihe = (frei < 0 ? reihen.length : frei);
      reihen[reihe] = text.bis;
      Object.assign(e.style, { left: text.von / max * 100 + '%', width: (text.bis - text.von) / max * 100 + '%', bottom: reihe % 3 * 6 + 'px' });
      return e;
    }));
  };

  // ---- Rechts: Einstellungen des gewählten Textes ----

  const ort = neu('div', 'text', '', orte.text);
  const leerSatz = neu('p', 'leise grund', t('Der Text erscheint an der Abspielposition mitten im Bild. Du kannst ihn dann verschieben.'), ort);
  const liste = neu('div', 'textliste', '', ort), werkzeug = neu('div', 'textwerkzeug', '', ort);
  liste.setAttribute('role', 'group');
  liste.setAttribute('aria-label', t('Texte in diesem Clip'));
  const aendereEinen = (tu, regler) => aendere(() => { if (texte()[gewaehlt]) tu(texte()[gewaehlt]); }, regler);
  const groesseSchild = neu('label', 'textgroesse', '', werkzeug);
  neu('span', '', t('Schriftgröße'), groesseSchild);
  const groesse = neu('input', 'regler', '', groesseSchild);
  Object.assign(groesse, { type: 'range', min: '4', max: '24', step: '1' });
  groesse.addEventListener('input', () => aendereEinen((text) => { text.groesse = Number(groesse.value); }, groesse));
  const farben = neu('div', 'textfarben', '', werkzeug);
  farben.setAttribute('role', 'group');
  farben.setAttribute('aria-label', t('Schriftfarbe'));
  const farbknoepfe = FARBEN.map(([farbe, name]) => {
    const k = neu('button', '', '', farben);
    k.title = name;
    k.setAttribute('aria-label', name);
    k.style.setProperty('--farbe', farbe);
    k.addEventListener('click', () => aendereEinen((text) => { text.farbe = farbe; }));
    return k;
  });
  const grundFeld = neu('div', 'textgrund', '', werkzeug);
  neu('span', '', t('Hintergrund'), grundFeld).id = 'text-grund';
  const grund = neu('button', 'schalter', '', grundFeld);
  grund.setAttribute('role', 'switch');
  grund.setAttribute('aria-labelledby', 'text-grund');
  grund.addEventListener('click', () => aendereEinen((text) => { text.grund = !text.grund; }));
  const zeiten = neu('div', 'wahl zwei', '', werkzeug);
  const abHier = neu('button', 'b', t('Ab hier'), zeiten), bisHier = neu('button', 'b', t('Bis hier'), zeiten);
  abHier.title = t('Der Text erscheint an der Abspielposition');
  bisHier.title = t('Der Text verschwindet an der Abspielposition');
  // Liegt die neue Grenze hinter der anderen, wandert der Text mit seiner Länge mit
  abHier.addEventListener('click', () => aendereEinen((text) => {
    const { max } = window.Editor.wahl(), lang = text.bis - text.von;
    text.von = begrenze(Math.floor(video.currentTime * 10 + 0.02), 0, Math.max(0, max - KUERZESTE));
    if (text.bis - text.von < KUERZESTE) text.bis = Math.min(max, text.von + lang);
  }));
  bisHier.addEventListener('click', () => aendereEinen((text) => {
    const { max } = window.Editor.wahl(), lang = text.bis - text.von;
    text.bis = begrenze(Math.ceil(video.currentTime * 10 - 0.02), Math.min(max, KUERZESTE), max);
    if (text.bis - text.von < KUERZESTE) text.von = Math.max(0, text.bis - lang);
  }));
  const unten = neu('div', 'textknoepfe', '', ort);
  const hinzu = neu('button', 'b', t('Text hinzufügen'), unten), weg = neu('button', 'b q verweis', t('Text entfernen'), unten);
  // Ein Klick auf die Knöpfe unterbricht das Tippen nicht
  ort.addEventListener('mousedown', (e) => { if (tippt && e.target.closest('button')) e.preventDefault(); });
  weg.addEventListener('click', () => { entferne(gewaehlt); App.fange(hinzu); });
  hinzu.addEventListener('click', () => {
    const w = window.Editor.wahl();
    if (!w || !mass() || w.texte.length >= MEISTE) return;
    if (tippt) hoereAuf(tippt.feld);
    const von = begrenze(Math.floor(video.currentTime * 10 + 0.02), 0, Math.max(0, w.max - KUERZESTE)), bis = Math.min(w.max, von + DAUER);
    const wie = w.texte[gewaehlt] || { groesse: 10, farbe: FARBEN[0][0], grund: false };
    let y = 0.5;  // steht dort schon einer, darunter
    while (y < 0.8 && w.texte.some((text) => text.von < bis && von < text.bis && Math.abs(text.x - 0.5) < 0.2 && Math.abs(text.y - y) < 0.1)) y += 0.15;
    aendere(() => { w.texte = [...w.texte, { text: t('Dein Text'), groesse: wie.groesse, farbe: wie.farbe, grund: wie.grund, x: 0.5, y: Math.round(y * 100) / 100, von, bis }]; });
    schreibe(w.texte.length - 1);
  });

  // ---- Zeichnen ----

  const zeichneZeit = (jetzt) => {
    texte().forEach((text, i) => { if (felder[i]) felder[i].kasten.hidden = !istZuSehen(text, jetzt * 10) && !(tippt && tippt.feld === felder[i]); });
  };
  const zeichneListe = () => {
    const alle = texte();
    while (liste.children.length > alle.length) liste.lastChild.remove();
    while (liste.children.length < alle.length) {
      const i = liste.children.length, k = neu('button', 'b', '', liste);
      neu('span', '', '', k);
      neu('span', 'leise', '', k);
      k.addEventListener('click', () => {
        if (!istZuSehen(texte()[i], video.currentTime * 10)) springe(texte()[i].von / 10);
        waehle(i);
      });
    }
    alle.forEach((text, i) => {
      const k = liste.children[i];
      k.setAttribute('aria-pressed', String(i === gewaehlt));
      setze(k.firstChild, text.text.trim() || t('Noch leer'));
      setze(k.lastChild, t('{von} bis {bis}', { von: sek(text.von), bis: sek(text.bis) }));
    });
  };
  const zeichne = () => {
    const alle = texte(), ganz = mass(), nurTon = window.Editor.nurTon();
    if (tippt && tippt.wahl !== window.Editor.wahl()) tippt = null;
    gewaehlt = begrenze(gewaehlt, 0, Math.max(0, alle.length - 1));
    const verloren = felder.slice(alle.length).some((f) => f.kasten.contains(document.activeElement));
    for (const f of felder.splice(alle.length)) f.kasten.remove();
    if (verloren) App.fange(links);
    while (felder.length < alle.length) felder.push(baueFeld(felder.length));
    rahmen.hidden = nurTon || !ganz;
    if (ganz) {
      passeAn();
      alle.forEach((text, i) => {
        const f = felder[i], g = gemalt(text, ...ganz), [x, y] = ecke(text, g, ...ganz), schreibt = !!tippt && tippt.feld === f;
        if (f.name !== g.name) {
          f.name = g.name;
          // Zwei gleiche Texte teilen sich ein fertiges Canvas, im Dokument steht es aber nur einmal
          const bild = g.flaeche.isConnected ? male(text, ...ganz).flaeche : g.flaeche, alt = f.kasten.querySelector('canvas');
          if (alt) alt.replaceWith(bild); else f.kasten.prepend(bild);
        }
        Object.assign(f.kasten.style, { left: x / ganz[0] * 100 + '%', top: y / ganz[1] * 100 + '%', width: g.b / ganz[0] * 100 + '%', height: g.h / ganz[1] * 100 + '%' });
        f.griff.setAttribute('aria-label', t('Text im Bild: {text}', { text: text.text }));
        f.griff.hidden = schreibt;
        f.eingabe.hidden = !schreibt;
        if (f.eingabe.value !== text.text) f.eingabe.value = text.text;
        // Das Feld liegt in der Größe des fertigen Bildes über dem Canvas und wird mit ihm verkleinert: So sitzt der Strich genau im Text
        Object.assign(f.eingabe.style, { font: g.font, lineHeight: g.zeile + 'px', padding: `${g.randY}px ${g.randX - 1}px`, width: g.b + 'px', height: g.h + 'px' });
      });
    }
    zeichneZeit(video.currentTime || 0);
    zeichneBalken();
    zeichneListe();
    const text = alle[gewaehlt], voll = alle.length >= MEISTE;
    leerSatz.hidden = !!texte().length;
    liste.hidden = werkzeug.hidden = weg.hidden = !text;
    hinzu.disabled = nurTon || voll || !ganz;
    hinzu.title = voll ? t('Mehr als {n} Texte gehen nicht.', { n: MEISTE }) : '';
    if (!text) return;
    groesse.value = String(text.groesse);
    groesse.setAttribute('aria-valuetext', t('{n} %', { n: text.groesse }));
    farbknoepfe.forEach((k, i) => k.setAttribute('aria-pressed', String(FARBEN[i][0] === text.farbe)));
    grund.setAttribute('aria-checked', String(text.grund));
  };
  haken.zeichnen.push(zeichne);
  haken.zeit.push(zeichneZeit);
})();

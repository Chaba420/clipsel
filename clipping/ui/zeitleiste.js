// Die Zeitleiste im Editor: Maßstab, Zoom, Bildstreifen, Tonwelle, Griffe und Zeiger. Hängt sich über window.Editor in bearbeiten.js ein.
'use strict';
(() => {
  const { neu, setze, video, bahn, spur, haken, springe, schiebe, vorn, hinten, sichtbare, stelle } = window.Editor;
  const rahmen = bahn.querySelector('.rahmen'), blatt = bahn.querySelector('.blatt');
  const SAUM = 12;  // px neben dem Blatt, damit die Griffe auch am Anschlag ganz zu sehen sind; wie in zeitleiste.css
  const MEIST = 64, BILDBREIT = 10.5;  // stärkster Zoom; breiter als so viele Bildpunkte muss ein Bild nie werden
  const EINZELBILDER = 8;  // ab diesem Zoom gehen die Pfeiltasten am Griff Bild für Bild, bei kurzen Clips ab dem stärksten
  const FANG = 6;  // px, so nah rastet ein Griff ein
  const ABSTAND = { stufe: 70, rand: 46 };  // px zwischen zwei Zeiten im Maßstab und vor seinem Ende

  const massstab = neu('div', 'massstab'), streifen = neu('div', 'streifen'), welle = neu('canvas', 'welle');
  const davor = neu('div', 'aussen davor'), danach = neu('div', 'aussen danach');
  spur.prepend(massstab, streifen, welle, davor, danach);
  for (const e of [massstab, streifen, welle]) e.setAttribute('aria-hidden', 'true');
  const schild = neu('div', 'zeitschild', '', bahn);
  schild.setAttribute('aria-hidden', 'true');
  schild.hidden = true;
  const ort = window.Editor.orte.zoom;
  const knopf = (symbol, zeichen, name, titel, tu) => {
    const { werkzeug } = window.Editor, k = werkzeug ? werkzeug(ort, symbol, name, titel, true) : neu('button', 'b', zeichen, ort);
    k.title = titel;
    k.setAttribute('aria-label', name);
    k.addEventListener('click', tu);
    return k;
  };
  const kleiner = knopf('M5,12h14', '−', t('Zeitleiste verkleinern'), t('Zeitleiste verkleinern (Taste −)'), () => stufe(0.5));
  const groesser = knopf('M12,5v14M5,12h14', '+', t('Zeitleiste vergrößern'), t('Zeitleiste vergrößern (Taste +)'), () => stufe(2));
  const ganz = knopf('M4,5v14M20,5v14M8,12h8M10,9l-3 3 3 3M14,9l3 3-3 3', t('Einpassen'), t('Einpassen'), t('Zeigt den ganzen Clip in der Zeitleiste'), () => setzeZoom(1, 0));
  ganz.classList.add('einpassen');

  // „0:12,04“
  const genau = (sekunden) => {
    const h = Math.floor(sekunden * 100 + 0.01);
    return App.zeit(Math.floor(h / 100)) + App.zahl(h % 100 / 100, 2).slice(1);
  };

  let zoom = 1, offen = null, werte = [];
  let zug = null;      // { zeige(x), x }: Griff oder Zeiger wird gezogen
  let gesehen = -1;    // die Stelle, der der Ausschnitt zuletzt gefolgt ist
  let inRuhe = 0;      // bis dahin folgt er nicht: Der Nutzer hat selbst gerollt
  const wahl = () => window.Editor.wahl(), clip = () => window.Editor.clip() || {};
  const laenge = () => wahl().max / 10;
  const sicht = () => Math.max(0, rahmen.clientWidth - 2 * SAUM), breite = () => sicht() * zoom;
  const hoechster = () => (sicht() ? Math.max(1, Math.min(MEIST, BILDBREIT * (clip().fps || 60) * laenge() / sicht())) : 1);
  const klemme = (x, von, bis) => Math.max(von, Math.min(bis, x));

  // Maßstab und Tonwelle entstehen nur für den sichtbaren Teil und je eine Fensterbreite daneben: So ruckelt beim Rollen nichts,
  // und keine Zeichenfläche wird breiter, als ein Browser erlaubt.
  let gemalt = [0, 0], geplant = 0;
  const STUFEN = [[0.1, 5], [0.2, 4], [0.5, 5], [1, 5], [2, 4], [5, 5], [10, 5], [15, 3], [30, 6], [60, 6], [120, 4], [300, 5], [600, 5], [900, 3], [1800, 6], [3600, 6]];
  const maleMassstab = (von, bis) => {
    const jeSekunde = breite() / laenge();
    const [schritt, teile] = STUFEN.find(([s]) => s * jeSekunde >= ABSTAND.stufe) || STUFEN[STUFEN.length - 1];
    const fein = schritt / teile, striche = [];
    for (let i = Math.max(0, Math.floor(von / jeSekunde / fein)); i * fein <= laenge() && i * fein * jeSekunde <= bis; i += 1) {
      const x = i * fein * jeSekunde, haupt = i % teile === 0;
      const e = neu('span', haupt ? 'haupt' : '');
      e.style.left = x / breite() * 100 + '%';
      if (haupt && x <= breite() - ABSTAND.rand) {
        const z = Math.round(i * fein * 10);
        e.textContent = App.zeit(Math.floor(z / 10)) + (schritt < 1 ? App.zahl(z % 10 / 10, 1).slice(1) : '');
      }
      striche.push(e);
    }
    massstab.replaceChildren(...striche);
  };
  const maleWelle = (von, bis) => {
    const dichte = Math.min(2, window.devicePixelRatio || 1), hoch = welle.clientHeight, b = Math.max(1, Math.round(bis - von));
    welle.style.left = von / breite() * 100 + '%';
    welle.style.width = (bis - von) / breite() * 100 + '%';
    welle.width = b * dichte;
    welle.height = hoch * dichte;
    const stift = welle.getContext('2d'), n = werte.length;
    if (!n) return;
    stift.scale(dichte, dichte);
    stift.fillStyle = getComputedStyle(welle).color;
    for (let x = 0; x < b; x += 1) {
      const a = (von + x) / breite() * n, e = (von + x + 1) / breite() * n;
      let laut = 0;
      if (e - a >= 1) for (let i = Math.floor(a); i < e && i < n; i += 1) laut = Math.max(laut, werte[i]);
      else {  // weniger als ein Wert je Bildpunkt: gerade Linien zwischen den Mitten
        const m = klemme((a + e) / 2 - 0.5, 0, n - 1), i = Math.floor(m);
        laut = werte[i] + ((werte[i + 1] ?? werte[i]) - werte[i]) * (m - i);
      }
      const h = Math.max(1, Math.sqrt(laut / 100) * (hoch - 4));  // die Wurzel lässt auch Leises noch sehen
      stift.fillRect(x, (hoch - h) / 2, 1, h);
    }
  };
  const male = () => {
    geplant = 0;
    if (!wahl() || !sicht()) return;
    gemalt = [Math.max(0, rahmen.scrollLeft - sicht()), Math.min(breite(), rahmen.scrollLeft + 2 * sicht())];
    maleMassstab(...gemalt);
    maleWelle(...gemalt);
    belege();
    planeBilder();
  };
  const plane = () => { if (!geplant) geplant = requestAnimationFrame(male); };

  const setzeZoom = (neuer, anker) => {  // anker: px vom linken Rand des Ausschnitts, dort bleibt das Bild stehen
    if (!wahl()) return;
    const vorher = zoom, stelleDort = (rahmen.scrollLeft + anker) / breite();
    zoom = klemme(neuer, 1, hoechster());
    if (zoom < 1.01) zoom = 1;
    if (zoom !== vorher) {
      blatt.style.width = `calc((100% - ${2 * SAUM}px) * ${zoom} + ${2 * SAUM}px)`;
      rahmen.scrollLeft = stelleDort * breite() - anker;
      schild.hidden = true;
      plane();
    }
    const hatFokus = [kleiner, groesser, ganz].includes(document.activeElement);
    kleiner.disabled = ganz.disabled = zoom === 1;
    groesser.disabled = zoom >= hoechster() - 0.01;
    if (hatFokus) App.fange(groesser.disabled && !kleiner.disabled ? kleiner : groesser.disabled ? spur : groesser);
  };
  // Knöpfe und Tasten zoomen auf den Zeiger, solange er zu sehen ist
  const stufe = (faktor) => {
    if (!wahl()) return;
    const x = video.currentTime / laenge() * breite() - rahmen.scrollLeft;
    setzeZoom(zoom * faktor, x >= 0 && x <= sicht() ? x : sicht() / 2);
  };
  rahmen.addEventListener('wheel', (e) => {
    if (!wahl() || e.altKey) return;
    const px = (d) => d * (e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? 800 : 1);
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();  // sonst zoomte der Browser die ganze Seite
      setzeZoom(zoom * 1.25 ** klemme(-px(e.deltaY) / 100, -3, 3), e.clientX - rahmen.getBoundingClientRect().left - SAUM);
    } else if (zoom > 1) {
      e.preventDefault();
      rahmen.scrollLeft += px(Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY);
      inRuhe = performance.now() + 2000;
    }
  }, { passive: false });
  rahmen.addEventListener('pointerdown', (e) => { if (e.target === rahmen) inRuhe = performance.now() + 2000; });  // der Rollbalken
  rahmen.addEventListener('scroll', () => {
    const links = rahmen.scrollLeft, rechts = links + sicht(), rest = sicht() * 0.3;
    if ((gemalt[0] > 0 && links - gemalt[0] < rest) || (gemalt[1] < breite() && gemalt[1] - rechts < rest)) plane(); else planeBilder();
  });
  document.addEventListener('keydown', (e) => {
    if (!wahl() || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.isComposing || document.querySelector('dialog[open]')) return;
    if (!['+', '-', '−'].includes(e.key) || e.target.matches('textarea, select, input:not([type=range])') || e.target.isContentEditable) return;
    e.preventDefault();
    stufe(e.key === '+' ? 2 : 0.5);
  });
  new ResizeObserver(() => {
    if (!wahl() || !sicht()) return;
    setzeZoom(zoom, 0);
    plane();
  }).observe(rahmen);

  // Beim Abspielen bleibt der Zeiger in den ersten drei Vierteln, nach einem Sprung ist er zu sehen
  haken.zeit.push((jetzt) => {
    if (jetzt === gesehen) return;
    gesehen = jetzt;
    if (zoom === 1 || zug || performance.now() < inRuhe) return;
    const x = jetzt / laenge() * breite(), links = rahmen.scrollLeft, b = sicht();
    if (x < links || x > links + b) rahmen.scrollLeft = x - b * (video.paused ? 0.5 : 0.25);
    else if (!video.paused && x > links + b * 0.75) rahmen.scrollLeft = x - b * 0.75;
  });

  // Die Zeit über dem Maßstab: gelb am Griff, sonst unter der Maus
  let schildWecker = 0;
  const zeigeZeit = (sekunden, amGriff) => {
    clearTimeout(schildWecker);
    schild.hidden = false;
    schild.classList.toggle('am-griff', amGriff);
    setze(schild, genau(sekunden));
    const halb = schild.offsetWidth / 2;
    schild.style.top = rahmen.offsetTop + 'px';
    schild.style.left = klemme(sekunden / laenge() * breite() - rahmen.scrollLeft, halb - SAUM, sicht() + SAUM - halb) + 'px';
  };
  const wertVon = (g) => (g === vorn ? wahl().anfang : wahl().ende);
  const zeitBei = (x) => klemme((x - spur.getBoundingClientRect().left) / breite(), 0, 1) * laenge();

  // Ziehen: Am Rand des Ausschnitts rollt er mit, auch wenn die Maus dort stillhält
  const rolle = () => {
    if (!zug || !wahl()) return;
    const r = rahmen.getBoundingClientRect(), nah = 24;
    const weit = Math.min(0, zug.x - r.left - nah) + Math.max(0, zug.x - r.right + nah), vorher = rahmen.scrollLeft;
    if (weit && zug.bewegt) rahmen.scrollLeft += klemme(weit / 2, -24, 24);
    if (rahmen.scrollLeft !== vorher) zug.zeige();
    requestAnimationFrame(rolle);
  };
  const beginne = (e, element, zeige) => {
    element.setPointerCapture(e.pointerId);  // hält auch außerhalb der Leiste; pointerup und pointercancel lösen ihn
    zug = { x: e.clientX, ab: e.clientX, umschalt: e.shiftKey, bewegt: false, zeit: video.currentTime, zeige };
    requestAnimationFrame(rolle);
  };
  const bewege = (e, element, abWann) => {
    if (!zug || !wahl() || !element.hasPointerCapture(e.pointerId)) return false;
    zug.x = e.clientX;
    zug.umschalt = e.shiftKey;
    zug.bewegt = zug.bewegt || Math.abs(zug.x - zug.ab) >= abWann;
    if (zug.bewegt) zug.zeige();
    return true;
  };
  const lasse = () => { zug = null; schild.hidden = true; };

  const klicke = () => {
    const sekunden = zeitBei(zug.x);
    springe(sekunden);
    zeigeZeit(sekunden, false);
  };
  spur.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || !wahl()) return;
    beginne(e, spur, klicke);
    // Ein entferntes Stück übersprünge das Abspielen sofort wieder, und niemand könnte es auswählen
    const s = sichtbare()[stelle(zeitBei(e.clientX))];
    if (s && s.weg) video.pause();
    klicke();
  });
  spur.addEventListener('pointermove', (e) => {
    if (!bewege(e, spur, 0) && wahl() && !zug && e.pointerType !== 'touch') zeigeZeit(zeitBei(e.clientX), false);
  });
  spur.addEventListener('pointerleave', () => { if (!zug) schild.hidden = true; });
  spur.addEventListener('lostpointercapture', lasse);
  spur.addEventListener('keydown', (e) => {
    if (!wahl()) return;
    const ist = video.currentTime;
    const ziel = { ArrowLeft: ist - 0.1, ArrowDown: ist - 0.1, ArrowRight: ist + 0.1, ArrowUp: ist + 0.1, PageDown: ist - 1, PageUp: ist + 1, Home: 0, End: laenge() }[e.key];
    if (e.key === ' ' || e.key === 'Enter') window.Editor.umschalten(); else if (ziel !== undefined) springe(ziel); else return;
    inRuhe = 0;
    e.preventDefault();
  });

  // Auf ganze Millisekunden. Ohne Zoom so grob, wie die Maus ohnehin nur zielen kann: Das gibt glatte Zeiten
  const runde = (zehntel) => {
    const jePixel = laenge() / breite() * 10;  // Zehntel
    const schritt = zoom > 1 ? 0.01 : [0.01, 0.02, 0.05, 0.1, 0.2, 0.5].find((s) => s >= jePixel) || 1;
    return Math.round(zehntel / schritt) * schritt;
  };
  for (const g of [vorn, hinten]) {
    let daneben = 0;  // so weit neben der Grenze wurde der Griff gefasst, dorthin soll er nicht springen
    let marken = [];  // wo er einrastet; der Zeiger zählt dort, wo er vor dem Ziehen stand, denn dabei geht er mit
    g.griff.addEventListener('pointerdown', (e) => {
      if (!wahl() || e.button !== 0 || !e.isPrimary) return;
      const ist = wertVon(g), jePixel = laenge() / breite() * 10;
      daneben = e.clientX - spur.getBoundingClientRect().left - ist / jePixel;
      // Woran er schon steht, hielte ihn nur fest. Nach den Pfeiltasten am Ende steht der Zeiger knapp davor, auch das zählt als dort
      marken = [Math.round(video.currentTime * 1000) / 100, ...wahl().teile.flatMap((s) => [s.von, s.bis])].filter((m) => Math.abs(m - ist) > Math.max(jePixel, 0.51));
      beginne(e, g.griff, () => {
        const roh = (zug.x - daneben - spur.getBoundingClientRect().left) * laenge() / breite() * 10;
        const fang = FANG * laenge() / breite() * 10, nah = zug.umschalt ? [] : marken.filter((m) => Math.abs(m - roh) <= fang);
        schiebe(g, nah.length ? nah.reduce((a, b) => (Math.abs(b - roh) < Math.abs(a - roh) ? b : a)) : runde(roh));
        zeigeZeit(wertVon(g) / 10, true);
      });
    });
    g.griff.addEventListener('pointermove', (e) => bewege(e, g.griff, 2));  // ein Zittern beim Klicken verschiebt nichts
    g.griff.addEventListener('lostpointercapture', () => {  // der Zeiger geht dorthin zurück, wo er war, wenn es die Stelle noch gibt
      const vorher = zug && zug.bewegt ? zug.zeit : null;
      lasse();
      if (!wahl() || vorher === null || stelle(vorher) < 0) return;
      inRuhe = performance.now() + 2000;  // der Ausschnitt bleibt beim Griff
      springe(vorher);
    });
    g.griff.addEventListener('blur', () => { if (!zug) schild.hidden = true; });
    g.griff.addEventListener('keydown', (e) => {
      if (!wahl() || e.altKey || e.ctrlKey || e.metaKey) return;
      const ist = wertVon(g), fps = clip().fps;
      const nach = (richtung) => {
        if (e.shiftKey) return ist + richtung * 10;
        if (zoom === 1 || zoom < Math.min(EINZELBILDER, hoechster() - 0.01) || !fps) return ist + richtung;
        // Auf die nächste Grenze zwischen zwei Bildern, gerundet so, dass vorn kein Rest des Bildes davor bleibt und hinten keiner danach
        const ms = (Math.round(ist / 10 * fps) + richtung) / fps * 1000;
        return (g === vorn ? Math.ceil(ms - 0.01) : Math.floor(ms + 0.01)) / 100;
      };
      const ziel = { ArrowLeft: nach(-1), ArrowDown: nach(-1), ArrowRight: nach(1), ArrowUp: nach(1), PageDown: ist - 10, PageUp: ist + 10, Home: 0, End: wahl().max }[e.key];
      if (ziel === undefined) return;
      e.preventDefault();
      inRuhe = 0;
      schiebe(g, ziel);
      zeigeZeit(wertVon(g) / 10, true);
      schildWecker = setTimeout(() => { schild.hidden = true; }, 1500);
    });
  }

  // Bildstreifen: Ein zweites, unsichtbares Video springt von Stelle zu Stelle und wird abgezeichnet. Zeichnen geht auch
  // bei file://, nur zurücklesen dürfte man die Bilder nicht. Ohne Bilder bleibt die Spur einfarbig.
  const BILDZEIT = 5000;  // ms; wer für ein Bild länger braucht, bekommt keinen Streifen
  const PAUSE = 250;  // ms Ruhe nach dem Zoomen und Rollen, bevor die Datei noch einmal aufgeht
  const BEHALTEN = 150;  // so viele Bilder eines Zooms bleiben im Speicher
  let felder = 0, bilder = new Map(), alle = new Map();  // Zahl der Felder über den ganzen Clip, ihre Bilder nach Nummer; `alle`: die vom ganzen Clip
  let helfer = null, wecker = 0, adresse = '';
  const lasseLos = () => {  // Windows sperrt die Datei, solange das Video sie offen hat
    clearTimeout(wecker);
    if (!helfer) return;
    const h = helfer;
    helfer = null;
    h.removeAttribute('src');
    h.load();
    h.remove();
  };
  const ohneBilder = () => {
    lasseLos();
    adresse = '';
    felder = 0;
    bilder = new Map();
    alle = new Map();
    spur.classList.remove('mit-bildern');
    streifen.replaceChildren();
  };
  const feldBei = (x) => klemme(Math.floor(x / breite() * felder), 0, felder - 1);
  // Legt die Felder des sichtbaren Teils an. Bis ihr Bild da ist, steht dort das nächstliegende, das es schon gibt.
  const belege = () => {
    if (!adresse || !sicht() || !video.videoWidth) return;
    const hoch = streifen.clientHeight, breit = Math.round(hoch * video.videoWidth / video.videoHeight), dichte = Math.min(2, window.devicePixelRatio || 1);
    const anzahl = Math.max(4, Math.round(breite() / Math.max(breit, sicht() / 24)));
    let vorrat = [];
    if (anzahl !== felder) {
      const nimm = (m, n) => [...m].filter(([, b]) => b.fertig).map(([i, b]) => [(i + 0.5) / n, b.flaeche]);
      vorrat = [...nimm(alle, alle.felder), ...nimm(bilder, felder)];
      felder = anzahl;
      bilder = anzahl === alle.felder ? alle : new Map();
      if (zoom === 1) { bilder.felder = anzahl; alle = bilder; }
    } else if (bilder !== alle) vorrat = [...alle].filter(([, b]) => b.fertig).map(([i, b]) => [(i + 0.5) / alle.felder, b.flaeche]);
    const zuSehen = [];
    for (let i = feldBei(gemalt[0]), bis = feldBei(gemalt[1]); i <= bis; i += 1) {
      let b = bilder.get(i);
      if (!b) {
        b = { flaeche: neu('canvas'), fertig: false };
        b.stift = b.flaeche.getContext('2d', { willReadFrequently: true });  // siehe `male` in ebenen.js
        b.flaeche.width = Math.round(breit * dichte);
        b.flaeche.height = Math.round(hoch * dichte);
        b.flaeche.style.left = i / felder * 100 + '%';
        b.flaeche.style.width = `calc(${100 / felder}% + 1px)`;  // sonst blitzt zwischen zweien der Grund durch
        const mitte = (i + 0.5) / felder;
        if (vorrat.length) b.stift.drawImage(vorrat.reduce((a, v) => (Math.abs(v[0] - mitte) < Math.abs(a[0] - mitte) ? v : a))[1], 0, 0, b.flaeche.width, b.flaeche.height);
      }
      bilder.delete(i);  // wieder hinten anstellen: Vorn steht, was am längsten nicht zu sehen war
      bilder.set(i, b);
      zuSehen.push(b.flaeche);
    }
    if (bilder !== alle) for (const i of bilder.keys()) { if (bilder.size <= Math.max(BEHALTEN, zuSehen.length)) break; bilder.delete(i); }
    streifen.replaceChildren(...zuSehen);
  };
  const naechstes = () => {
    if (!felder) return -1;
    for (let i = feldBei(rahmen.scrollLeft - SAUM), bis = feldBei(rahmen.scrollLeft + sicht() + SAUM); i <= bis; i += 1) if (bilder.has(i) && !bilder.get(i).fertig) return i;
    return -1;
  };
  const planeBilder = (ruhe = PAUSE) => {
    if (helfer || !adresse) return;  // ein laufender Helfer sieht selbst nach, was jetzt fehlt
    clearTimeout(wecker);
    wecker = setTimeout(() => { if (video.paused && naechstes() >= 0) ladeBilder(); }, ruhe);  // das Abspielen geht vor, „pause“ macht hier weiter
  };
  const ladeBilder = () => {
    const h = neu('video', 'helfer', '', spur);  // im Dokument, sonst zeichnet WebKitGTK es nicht ab
    helfer = h;
    h.setAttribute('aria-hidden', 'true');
    h.muted = true;
    h.preload = 'auto';
    let feld = null, platz = -1;  // das Feld, zu dem der Helfer gerade springt
    const gibAuf = () => { if (helfer !== h) return; if (spur.classList.contains('mit-bildern')) { if (feld) feld.fertig = true; lasseLos(); planeBilder(); } else ohneBilder(); };
    const weiter = () => {
      if (helfer !== h) return;
      clearTimeout(wecker);
      if (!video.paused) return lasseLos();
      platz = naechstes();
      if (platz < 0) return lasseLos();
      feld = bilder.get(platz);
      wecker = setTimeout(gibAuf, BILDZEIT);
      h.currentTime = (platz + 0.5) / felder * h.duration;
    };
    h.addEventListener('loadeddata', () => {  // nicht früher: ohne ein erstes Bild bliebe das erste Feld manchmal leer
      if (helfer !== h) return;
      if (!h.videoWidth || !Number.isFinite(h.duration)) return gibAuf();
      weiter();
    });
    h.addEventListener('seeked', () => {
      if (helfer !== h || !feld) return;
      try { feld.stift.drawImage(h, 0, 0, feld.flaeche.width, feld.flaeche.height); } catch (_) { return ohneBilder(); }
      feld.fertig = true;
      spur.classList.add('mit-bildern');
      clearTimeout(wecker);
      if (naechstes() < 0) lasseLos(); else wecker = setTimeout(weiter, 30);
    });
    h.addEventListener('error', gibAuf);
    wecker = setTimeout(gibAuf, BILDZEIT * 2);
    h.src = adresse;
  };
  video.addEventListener('play', () => { inRuhe = 0; });
  video.addEventListener('pause', () => planeBilder());
  video.addEventListener('loadeddata', () => {  // erst das große Bild
    if (!video.videoWidth || !window.Editor.clip()) return;
    ohneBilder();
    adresse = window.Editor.clip().adresse;
    male();
    planeBilder(0);
  });

  document.addEventListener('welle', (e) => {
    if (!wahl() || e.detail.pfad !== offen) return;
    werte = e.detail.werte;
    plane();
  });
  haken.zu.push(() => {
    offen = null;
    werte = [];
    gesehen = -1;
    lasse();
    ohneBilder();
  });
  haken.zeichnen.push(() => {
    const { anfang, ende, max } = wahl(), { pfad } = clip();
    davor.style.width = anfang / max * 100 + '%';
    danach.style.left = ende / max * 100 + '%';
    for (const [g, wert] of [[vorn, anfang], [hinten, ende]]) if (!Number.isInteger(wert)) g.griff.setAttribute('aria-valuetext', genau(wert / 10));
    if (!pfad || pfad === offen) return;
    offen = pfad;
    zoom = 1;
    blatt.style.width = '';
    setzeZoom(1, 0);
    plane();
    App.senden('welle', { pfad });
  });
})();

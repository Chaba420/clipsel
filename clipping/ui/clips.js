// Übersicht der Clips als Karten, das große Abspielen und das Verwalten: Menü „Mehr“, Umbenennen, Papierkorb, Mehrfachauswahl.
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
  const setzeMerkmal = (e, name, wert) => { if (e.getAttribute(name) !== wert) e.setAttribute(name, wert); };  // auch dasselbe kostet sonst neues Layout
  const sternbild = document.createElement('template');
  sternbild.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12,3.2l2.7,5.6,6.1,.8-4.5,4.2,1.1,6.1L12,17l-5.4,2.9,1.1-6.1L3.2,9.6l6.1-.8z"/></svg>';
  const seite = document.getElementById('seite-clips');
  // Auf den Karten stehen die Monate kurz, damit die Größe daneben Platz hat. März, Mai, Juni und Juli sind schon kurz.
  const MONATE = { Januar: 'Jan.', Februar: 'Feb.', April: 'Apr.', August: 'Aug.', September: 'Sept.', Oktober: 'Okt.', November: 'Nov.', Dezember: 'Dez.' };
  const kurz = (wann) => (SPRACHE === 'en' ? wann.replace(/\b(January|February|March|April|June|July|August|September|October|November|December)\b/, (m) => m.slice(0, 3))
    : wann.replace(/Januar|Februar|April|August|September|Oktober|November|Dezember/, (m) => MONATE[m]));

  // Übersicht
  const uebersicht = neu('div', '', '', seite);
  const titelzeile = neu('div', 'titelzeile', '', uebersicht);
  neu('h1', '', t('Deine Clips'), titelzeile);
  const anzahl = neu('span', 'leise anzahl', '', titelzeile);
  anzahl.setAttribute('role', 'status');
  const tastenhinweis = neu('span', 'leise hinweis', '', titelzeile);
  const andereTaste = neu('button', 'b q verweis hinweis', '', titelzeile);  // an seiner Stelle, wenn die Taste nichts speichert
  andereTaste.addEventListener('click', () => App.waehleTaste('taste_clip'));
  const ordner = neu('button', 'b', t('Ordner öffnen'), titelzeile);
  const leiste = App.clipleiste.baue(uebersicht, anzahl, neu, {
    geaendert: () => { ordne(); zeichneHinweise(); },
    waehlen: () => (waehlt ? beendeWahl() : beginneWahl(true)),
    alle: () => waehleAlle(),
    fertig: () => beendeWahl(),
    kopieren: () => fuerGewaehlte('kopieren', 'kopieren_mehrere'),
    umwandeln: () => { if (fuerGewaehlte('zum_umwandeln', 'umwandeln_mehrere')) App.gehe('umwandeln'); },
    verbinden: () => verbinden.oeffne(gewaehlte().sort((a, b) => finde(a).zeit - finde(b).zeit)),  // zuerst nach Aufnahmezeit
    loeschen: () => frageLoeschen(gewaehlte()),
  }, titelzeile, ordner);
  const verbinden = App.verbinden.baue(uebersicht, neu, () => beendeWahl());
  const leer = neu('p', 'leise leer', '', uebersicht);
  // Begrüßung, nur beim allerersten Start und nur, solange es noch keinen Clip gibt
  const willkommen = neu('div', 'willkommen', '', uebersicht);
  willkommen.hidden = true;
  neu('h2', '', t('Willkommen bei Clipsel'), willkommen);
  const begruessung = neu('p', 'leise', '', willkommen);
  const punkteliste = neu('dl', '', '', willkommen);
  const [zurTaste, zumOrdner, zumSymbol] = [0, 1, 2].map(() => {
    const zeile = neu('div', '', '', punkteliste);
    return [neu('dt', '', '', zeile), neu('dd', '', '', zeile)];
  });
  const davor = neu('div', '', '', uebersicht);  // so hoch wie die Karten, die vor und nach den gebauten fehlen, damit der Rollbalken stimmt
  const raster = neu('div', 'raster', '', uebersicht);
  const danach = neu('div', '', '', uebersicht);
  ordner.addEventListener('click', () => App.senden('ordner_oeffnen'));

  // Abspielen
  const ansicht = neu('div', '', '', seite);
  ansicht.hidden = true;
  ansicht.tabIndex = -1;  // nimmt beim Öffnen den Fokus, sonst gingen F2 und Entf ins Leere
  ansicht.setAttribute('role', 'group');
  const abspielkopf = neu('div', 'abspielkopf', '', ansicht);
  const zurueck = neu('button', 'b q verweis', t('Zurück zu den Clips'), abspielkopf);
  const titel = neu('h1', '', '', abspielkopf);
  titel.id = 'abspiel-titel';
  ansicht.setAttribute('aria-labelledby', titel.id);
  const video = neu('video', 'buehne', '', ansicht);
  video.controls = true;
  video.preload = 'auto';
  const stoerung = neu('p', 'leise', t('Dieser Clip lässt sich hier nicht abspielen. Im Clip-Ordner kannst du ihn mit einem anderen Programm öffnen.'), ansicht);
  const reihe = neu('div', 'knopfreihe', '', ansicht);
  const kopieren = neu('button', 'b p', t('Kopieren'), reihe);
  const klein = neu('button', 'b', t('Klein kopieren'), reihe);
  const bearbeiten = neu('button', 'b', t('Bearbeiten'), reihe);
  const umwandeln = neu('button', 'b', t('Umwandeln'), reihe);
  const mehr = neu('button', 'b', t('Mehr'), reihe);
  mehr.setAttribute('aria-haspopup', 'menu');
  mehr.setAttribute('aria-expanded', 'false');

  const karten = new Map();  // pfad → Elemente der Karte; bleibt beim Aktualisieren bestehen
  let offen = null;          // pfad des gezeigten Clips
  let wunsch = null;         // pfad, der geöffnet wird, sobald er in der Liste steht
  let rollen = 0;
  let angehalten = null;     // { zeit, lief }, solange das Video für das Umbenennen losgelassen ist
  let verzeichnis = { clips: null, jePfad: new Map() };
  const finde = (pfad) => {
    const { clips } = App.stand;
    if (verzeichnis.clips !== clips) verzeichnis = { clips, jePfad: new Map((clips || []).map((c) => [c.pfad, c])) };
    return verzeichnis.jePfad.get(pfad);
  };

  const betitle = (name) => { setze(titel, name); titel.title = name; };  // in der Zeile vielleicht gekürzt
  // Windows sperrt offene Dateien: Vor dem Umbenennen und Löschen muss das Video die Datei hergeben.
  const lasseLos = () => {
    video.pause();
    video.removeAttribute('src');
    video.load();
  };
  const schliesse = () => {
    wunsch = null;
    schliesseMenue();
    schliesseFrage();
    behalteGetipptes();
    beendeWahl();
    if (offen === null) return;
    offen = null;
    angehalten = null;
    App.neueAnsicht();
    lasseLos();
    ansicht.hidden = true;
    uebersicht.hidden = false;
  };
  const oeffne = (pfad) => {
    const c = finde(pfad);
    if (!c) { wunsch = pfad; return; }
    wunsch = null;
    angehalten = null;
    schliesseMenue();
    schliesseFrage();
    behalteGetipptes();
    beendeWahl();
    if (offen === null) rollen = window.scrollY;
    App.neueAnsicht();
    offen = pfad;
    betitle(c.name);
    stoerung.hidden = true;
    uebersicht.hidden = true;
    ansicht.hidden = false;
    video.src = c.adresse;
    video.play().catch(() => {});  // dann startet der Nutzer selbst
    if (umbenennung && umbenennung.pfad === pfad) verlegeFeld(abspielkopf, abspielkopf, ansicht);
    App.fange(umbenennung && umbenennung.pfad === pfad ? umbenennung.feld : ansicht);
    window.scrollTo(0, 0);
  };
  const gehZurueck = () => {
    const karte = karten.get(offen);
    schliesse();
    window.scrollTo(0, rollen);
    if (karte && !karte.el.hidden) karte.knopf.focus({ preventScroll: true });
  };
  zurueck.addEventListener('click', gehZurueck);
  kopieren.addEventListener('click', () => App.senden('kopieren', { pfad: offen }));
  klein.addEventListener('click', () => App.klein.kopiere(offen));
  bearbeiten.addEventListener('click', () => App.bearbeite(offen));
  umwandeln.addEventListener('click', () => App.zumUmwandeln(offen));
  const zeigeStoerung = () => { if (offen !== null && !angehalten) stoerung.hidden = false; };
  video.addEventListener('error', zeigeStoerung);
  video.addEventListener('loadeddata', () => { if (!video.videoWidth) zeigeStoerung(); });  // nur Ton: Der Decoder für das Bild fehlt, etwa für HEVC

  // Menü „Mehr“: gibt es nur, solange es offen ist
  let menue = null;          // { el, knopf, oben }
  const schliesseMenue = (fokus = false) => {
    if (!menue) return;
    const { el, knopf } = menue;
    menue = null;
    if (fokus) knopf.focus({ preventScroll: true });
    el.remove();
    knopf.setAttribute('aria-expanded', 'false');
  };
  const oeffneMenue = (knopf, name, punkte) => {
    schliesseMenue();
    const el = neu('div', 'menue', '', document.body);
    el.setAttribute('role', 'menu');
    el.setAttribute('aria-label', t('Mehr zu {name}', { name }));
    const eintraege = punkte.map(([text, tu, hinweis]) => {
      const e = neu('button', 'b q', text, el);
      if (hinweis) e.title = hinweis;
      e.setAttribute('role', 'menuitem');
      e.tabIndex = -1;
      e.addEventListener('click', () => { schliesseMenue(true); tu(); });
      return e;
    });
    // unter dem Knopf, auf den Karten rechtsbündig; ist dort kein Platz, darüber
    const r = knopf.getBoundingClientRect(), breite = document.documentElement.clientWidth;
    el.style.left = Math.max(8, Math.min(knopf === mehr ? r.left : r.right - el.offsetWidth, breite - el.offsetWidth - 8)) + 'px';
    el.style.top = Math.max(8, r.bottom + 4 + el.offsetHeight <= window.innerHeight ? r.bottom + 4 : r.top - 4 - el.offsetHeight) + 'px';
    el.addEventListener('keydown', (e) => {
      const i = eintraege.indexOf(document.activeElement), n = eintraege.length;
      const ziel = { ArrowDown: (i + 1) % n, ArrowUp: (i + n - 1) % n, Home: 0, End: n - 1 }[e.key];
      if (ziel !== undefined) eintraege[ziel].focus();
      else if (e.key === 'Escape' || e.key === 'Tab') schliesseMenue(true);
      else return;
      e.preventDefault();
    });
    menue = { el, knopf, oben: r.top };
    knopf.setAttribute('aria-expanded', 'true');
    eintraege[0].focus({ preventScroll: true });
  };
  const schalteMenue = (knopf, name, punkte) => {
    if (menue && menue.knopf === knopf) schliesseMenue(true); else oeffneMenue(knopf, name, punkte);
  };
  document.addEventListener('pointerdown', (e) => {
    if (menue && !menue.el.contains(e.target) && !menue.knopf.contains(e.target)) schliesseMenue();
  });
  window.addEventListener('scroll', () => { if (menue && menue.knopf.getBoundingClientRect().top !== menue.oben) schliesseMenue(true); }, { passive: true });
  window.addEventListener('resize', () => schliesseMenue(true));

  // Rückfrage vor dem Papierkorb
  const frage = neu('dialog', 'frage', '', document.body);
  const frageTitel = neu('h2', '', t('In den Papierkorb legen?'), frage);
  frageTitel.id = 'frage-titel';
  frage.setAttribute('aria-labelledby', frageTitel.id);
  const frageName = neu('p', '', '', frage);
  frageName.id = 'frage-name';
  frage.setAttribute('aria-describedby', frageName.id);
  const frageReihe = neu('div', 'knopfreihe', '', frage);
  const frageJa = neu('button', 'b p', t('In den Papierkorb'), frageReihe);
  const frageNein = neu('button', 'b', t('Abbrechen'), frageReihe);
  let gefragt = null;        // { pfade, fokus }
  const fuelleFrage = () => {
    const clips = gefragt.pfade.map(finde), n = clips.length;
    setze(frageTitel, n === 1 ? t('In den Papierkorb legen?') : t('{n} Clips in den Papierkorb legen?', { n: App.zahl(n) }));
    setze(frageName, n === 1 ? clips[0].name : t('Zusammen {groesse}', { groesse: App.clipleiste.groesse(App.clipleiste.summe(clips)) }));
  };
  const schliesseFrage = () => {
    if (!gefragt) return;
    const { fokus } = gefragt;
    gefragt = null;
    App.neueAnsicht();
    frage.close();
    if (fokus) fokus.focus({ preventScroll: true });
  };
  const frageLoeschen = (gemeint) => {
    const pfade = gemeint.filter(finde);
    if (!pfade.length || zuViele(pfade) || umbenennung && umbenennung.laeuft) return;
    beendeUmbenennen();
    gefragt = { pfade, fokus: document.activeElement };
    fuelleFrage();
    App.neueAnsicht();
    frage.showModal();
    frageJa.focus();
  };
  frageJa.addEventListener('click', () => {
    const { pfade } = gefragt;
    schliesseFrage();
    if (pfade[0] === offen) gehZurueck();
    beendeWahl();
    if (pfade.length === 1) App.senden('loeschen', { pfad: pfade[0] }); else App.senden('loeschen_mehrere', { pfade });
  });
  frageNein.addEventListener('click', schliesseFrage);
  frage.addEventListener('cancel', (e) => { e.preventDefault(); schliesseFrage(); });  // Esc
  frage.addEventListener('click', (e) => { if (e.target === frage) schliesseFrage(); });  // neben dem Kasten

  // Umbenennen direkt am Namen
  let umbenennung = null;    // { pfad, el, feld, fokus, laeuft }
  const beendeUmbenennen = () => {
    if (!umbenennung) return;
    const { el, huelle, fokus } = umbenennung, hatte = huelle.contains(document.activeElement);
    umbenennung = null;
    el.classList.remove('benennt');
    if (hatte && fokus) fokus.focus({ preventScroll: true });
    huelle.remove();
  };
  const verlegeFeld = (el, ort, fokus) => {
    umbenennung.el.classList.remove('benennt');
    el.classList.add('benennt');
    ort.append(umbenennung.huelle);
    Object.assign(umbenennung, { el, fokus });
  };
  // Die Ansicht wechselt, oft ohne Zutun des Nutzers: Ein angefangener Name bleibt stehen, notfalls auf der Karte seines Clips.
  // Wird dieser Clip abgespielt, kommt das Feld wieder in die Ansicht (`oeffne`), sonst sähe es aus, als wäre der Name weg.
  const behalteGetipptes = () => {
    if (!umbenennung) return;
    const { pfad, el, feld, laeuft } = umbenennung, c = finde(pfad), karte = karten.get(pfad);
    if (!karte || !laeuft && (!c || feld.value === c.name)) { beendeUmbenennen(); return; }
    if (el !== karte.el) verlegeFeld(karte.el, karte.name.parentNode, karte.knopf);
  };
  // `el` bekommt die Klasse „benennt“ und versteckt damit den Namen, `ort` nimmt das Eingabefeld auf
  const benenneUm = (pfad, el, ort) => {
    const c = finde(pfad);
    if (!c || umbenennung && umbenennung.laeuft) return;
    beendeUmbenennen();
    const fokus = document.activeElement;
    const huelle = neu('div', 'umbenennen', '', ort);
    const feld = neu('input', '', '', huelle);
    const hilfe = neu('span', 'leise', t('Enter speichert, Esc bricht ab'), huelle);
    hilfe.id = 'umbenennen-hilfe';
    feld.type = 'text';
    feld.value = c.name;
    feld.spellcheck = false;
    feld.autocomplete = 'off';
    feld.setAttribute('aria-label', t('Neuer Name für {name}', { name: c.name }));
    feld.setAttribute('aria-describedby', hilfe.id);
    el.classList.add('benennt');
    umbenennung = { pfad, el, huelle, feld, fokus, laeuft: false };
    feld.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== 'Escape' || e.isComposing) return;
      e.preventDefault();
      if (umbenennung.laeuft) return;
      const name = feld.value.trim();
      if (e.key === 'Escape' || name === c.name) { beendeUmbenennen(); return; }
      umbenennung.laeuft = feld.readOnly = true;
      if (pfad === offen) {
        angehalten = { zeit: video.currentTime, lief: !video.paused && !video.ended };
        lasseLos();
      }
      App.senden('umbenennen', { pfad, name });
    });
    // Wer nichts geändert hat und woanders hinklickt, ist fertig; Getipptes bleibt stehen
    feld.addEventListener('blur', () => {
      if (document.hasFocus() && umbenennung && umbenennung.feld === feld && !umbenennung.laeuft && feld.value === c.name) beendeUmbenennen();
    });
    feld.focus();
    feld.select();
  };
  App.beiUmbenannt((alt, c) => {
    if (c && karten.has(alt)) {
      const k = karten.get(alt);
      karten.delete(alt);
      k.pfad = c.pfad;
      karten.set(c.pfad, k);
    }
    if (offen === alt) {
      if (c) { offen = c.pfad; betitle(c.name); }
      const halt = angehalten, da = finde(offen);
      angehalten = null;
      if (halt && da) {
        video.addEventListener('loadedmetadata', () => { video.currentTime = halt.zeit; }, { once: true });
        video.src = da.adresse;
        if (halt.lief) video.play().catch(() => {});
      }
    }
    if (!umbenennung || umbenennung.pfad !== alt) return;
    if (c) { beendeUmbenennen(); return; }
    umbenennung.laeuft = umbenennung.feld.readOnly = false;  // Der Grund steht in der Meldung, der Text zum Verbessern noch da
    umbenennung.feld.focus();
  });

  // Mehrere auswählen: gewählt ist nur, was auch zu sehen ist, sonst träfe eine Aktion Clips, an die niemand mehr denkt
  let waehlt = null;         // { pfade: Set, anker, knopf } während der Auswahl; knopf: über „Auswählen“ begonnen
  let gezeigt = [];          // pfade der sichtbaren Karten in ihrer Reihenfolge
  const gewaehlte = () => gezeigt.filter((p) => waehlt.pfade.has(p));
  const zeichneWahl = () => {
    raster.classList.toggle('waehlt', waehlt !== null);
    for (const k of karten.values()) zeichneKarte(k);
    zeichneLeiste();
  };
  const zeichneKarte = (k) => {
    const an = waehlt !== null && waehlt.pfade.has(k.pfad);
    if (k.el.classList.contains('gewaehlt') !== an) k.el.classList.toggle('gewaehlt', an);
    const name = k.name.textContent;
    setzeMerkmal(k.knopf, 'aria-label', waehlt ? t('{name} auswählen', { name }) : t('{name} öffnen', { name }));
    if (waehlt) setzeMerkmal(k.knopf, 'aria-pressed', String(an)); else k.knopf.removeAttribute('aria-pressed');
    if (k.stern.inert !== (waehlt !== null)) k.stern.inert = waehlt !== null;  // dann zeigt er nur noch an, und der Klick geht an die Karte
  };
  const beginneWahl = (knopf = false) => {
    if (umbenennung && umbenennung.laeuft) return;
    schliesseMenue();
    beendeUmbenennen();
    waehlt = { pfade: new Set(), anker: null, knopf };
    zeichneWahl();
  };
  const beendeWahl = () => {
    if (!waehlt) return;
    const fokus = leiste.hat(document.activeElement), anker = karten.get(waehlt.anker);
    waehlt = null;
    zeichneWahl();
    if (fokus && !leiste.fokus() && anker) anker.knopf.focus({ preventScroll: true });
  };
  const waehle = (pfad, bereich) => {
    if (!waehlt) beginneWahl();
    if (!waehlt) return;
    const { pfade, anker } = waehlt, von = gezeigt.indexOf(anker), bis = gezeigt.indexOf(pfad);
    if (bereich && von >= 0) gezeigt.slice(Math.min(von, bis), Math.max(von, bis) + 1).forEach((p) => pfade.add(p));
    else {
      if (!pfade.delete(pfad)) pfade.add(pfad);
      waehlt.anker = pfad;
    }
    if (!pfade.size && !waehlt.knopf) beendeWahl(); else zeichneWahl();
  };
  const waehleAlle = () => {
    if (!waehlt) beginneWahl();
    if (!waehlt) return;
    gezeigt.forEach((p) => waehlt.pfade.add(p));
    zeichneWahl();
  };
  const zuViele = (pfade) => {
    if (pfade.length <= App.clipleiste.HOECHSTENS) return false;
    App.toast(t('Das sind zu viele auf einmal. Höchstens {n} Clips gehen zusammen.', { n: App.zahl(App.clipleiste.HOECHSTENS) }));
    return true;
  };
  const fuerGewaehlte = (einer, mehrere) => {
    const pfade = gewaehlte();
    if (!pfade.length || zuViele(pfade)) return false;
    if (pfade.length === 1) App.senden(einer, { pfad: pfade[0] }); else App.senden(mehrere, { pfade });
    return true;
  };
  document.addEventListener('keydown', (e) => {
    if (seite.hidden || offen !== null || frage.open || verbinden.offen() || e.defaultPrevented || e.altKey || e.shiftKey || e.metaKey) return;
    const tippt = ['INPUT', 'SELECT'].includes(e.target.tagName), taste = e.key.toLowerCase();
    if (e.ctrlKey) {
      if (taste === 'f' && karten.size) leiste.springe();
      else if (taste === 'a' && !tippt) { if (gezeigt.length) waehleAlle(); }  // nie den Text der ganzen Seite markieren
      else return;
    } else if (e.key === 'Escape' && waehlt) beendeWahl();
    else if (e.key === 'Escape' && leiste.sucht()) leiste.leere();
    else if (e.key === 'Delete' && waehlt && !tippt && !e.repeat) frageLoeschen(gewaehlte());
    else return;
    schliesseMenue();
    e.preventDefault();
  });

  // F2 und Entf auf einer Karte oder beim Abspielen
  const beiTaste = (el, pfad, umbenennen) => el.addEventListener('keydown', (e) => {
    if (waehlt || e.target.tagName === 'INPUT' || e.ctrlKey || e.altKey || e.shiftKey || e.metaKey || e.repeat) return;
    if (e.key === 'F2') umbenennen(); else if (e.key === 'Delete') frageLoeschen([pfad()]); else return;
    e.preventDefault();
  });
  const benenneOffenen = () => benenneUm(offen, abspielkopf, abspielkopf);
  mehr.addEventListener('click', () => schalteMenue(mehr, titel.textContent, [
    [t('Umbenennen'), benenneOffenen], [t('In den Papierkorb'), () => frageLoeschen([offen])]]));
  beiTaste(ansicht, () => offen, benenneOffenen);

  // Fehlende Vorschaubilder macht Python erst, wenn ihre Karte zu sehen ist oder gleich ins Bild rollt
  const zuKarte = new WeakMap();
  let erbeten = new Set(), bildZeit = 0;
  const bitteUmBilder = () => {
    clearTimeout(bildZeit);
    bildZeit = setTimeout(() => {
      const pfade = [...karten.values()].filter((k) => k.sichtbar && k.bild.hidden && !k.bildlos).map((k) => k.pfad);
      if (pfade.every((p) => erbeten.has(p))) return;
      erbeten = new Set(pfade);
      App.senden('vorschau', { pfade });
    }, 80);
  };
  const waechter = new IntersectionObserver((eintraege) => {
    eintraege.forEach((e) => { zuKarte.get(e.target).sichtbar = e.isIntersecting; });
    bitteUmBilder();
  }, { rootMargin: '300px 0px' });
  App.beiVorschau((pfad, bild) => {
    const c = finde(pfad), k = karten.get(pfad);
    erbeten.delete(pfad);
    if (!c || !k) return;
    c.bild = bild;
    k.bildlos = bild === null;
    fuelle(k, c);
  });

  // Zu sehen ist er sofort; Python speichert ihn und schickt danach den wahren Stand
  const setzeStern = (pfad, an) => {
    App.senden('stern', { pfad, an });
    App.empfange({ typ: 'stern', pfad, an });
  };

  // Vom Vorschaubild in ein anderes Programm ziehen. Mit Strg oder Umschalt ist immer Auswählen gemeint.
  const ZIEHEN_AB = 6;
  let griff = null;          // { pfad, x, y }, solange die Maustaste auf einem Vorschaubild gedrückt und noch nicht weit gewandert ist
  const beiGriff = (karte) => (e) => {
    if (e.button === 0 && e.pointerType === 'mouse' && !e.ctrlKey && !e.shiftKey) griff = { pfad: karte.pfad, x: e.clientX, y: e.clientY };
  };
  document.addEventListener('pointerdown', () => { griff = null; }, true);
  document.addEventListener('pointermove', (e) => {  // am ganzen Dokument: Ein schneller Zug verlässt das Bild schon mit der ersten Bewegung
    if (!griff || Math.hypot(e.clientX - griff.x, e.clientY - griff.y) < ZIEHEN_AB) return;
    const { pfad } = griff;
    griff = null;
    if (!(e.buttons & 1)) return;  // das Loslassen kam hier nie an
    const pfade = waehlt && waehlt.pfade.has(pfad) ? gewaehlte() : [pfad];
    if (!zuViele(pfade)) App.ziehHinaus(pfade);
  });
  for (const ende of ['pointerup', 'pointercancel']) document.addEventListener(ende, () => { griff = null; }, true);

  const baueKarte = (pfad) => {
    const el = neu('article', 'karte');
    const knopf = neu('button', 'vorschau', '', el);
    const bild = neu('img', '', '', knopf);
    bild.alt = '';
    bild.title = t('Du kannst Clips in andere Programme ziehen, etwa in einen Chat.');
    bild.loading = 'lazy';  // vor `src`, sonst lädt der Browser alle auf einmal
    bild.decoding = 'async';
    const dauer = neu('span', 'dauer', '', knopf);
    const stern = neu('button', 'stern', '', el);
    stern.title = t('Stern');
    stern.append(sternbild.content.cloneNode(true));
    const unten = neu('div', 'unterzeile', '', el);
    const angaben = neu('div', 'angaben', '', unten);
    const name = neu('div', 'name', '', angaben);
    const wann = neu('div', 'wann', '', angaben);
    neu('span', '', '', wann);
    neu('span', '', '', wann);
    const kopie = neu('button', 'b q verweis', t('Kopieren'), unten);
    const punkte = neu('button', 'b q punkte', '', unten);
    punkte.title = t('Mehr');
    punkte.setAttribute('aria-haspopup', 'menu');
    punkte.setAttribute('aria-expanded', 'false');
    const karte = { pfad, el, knopf, bild, dauer, stern, name, wann, kopie, punkte, sichtbar: false, bildlos: false };  // pfad ändert sich beim Umbenennen
    const umbenennen = () => benenneUm(karte.pfad, el, angaben);
    knopf.addEventListener('click', () => oeffne(karte.pfad));
    knopf.addEventListener('pointerdown', beiGriff(karte));
    stern.addEventListener('click', () => setzeStern(karte.pfad, !finde(karte.pfad).stern));
    kopie.addEventListener('click', () => App.senden('kopieren', { pfad: karte.pfad }));
    punkte.addEventListener('click', () => schalteMenue(punkte, name.textContent, [
      [t('Klein kopieren'), () => App.klein.kopiere(karte.pfad), App.klein.hinweis()], [t('Bearbeiten'), () => App.bearbeite(karte.pfad)], [t('Umwandeln'), () => App.zumUmwandeln(karte.pfad)],
      [t('Umbenennen'), umbenennen], [t('In den Papierkorb'), () => frageLoeschen([karte.pfad])]]));
    beiTaste(el, () => karte.pfad, umbenennen);
    // Strg und Umschalt wählen aus, während der Auswahl auch ein einfacher Klick; zuerst hier, vor den Knöpfen der Karte
    el.addEventListener('click', (e) => {
      if (!waehlt && !e.ctrlKey && !e.shiftKey || e.target.closest('.umbenennen')) return;
      e.stopPropagation();
      waehle(karte.pfad, e.shiftKey);
    }, true);
    el.addEventListener('mousedown', (e) => {
      if (!e.shiftKey || e.target.closest('.umbenennen')) return;
      e.preventDefault();  // sonst markiert Umschalt+Klick den Text dazwischen
      knopf.focus({ preventScroll: true });
    });
    karten.set(pfad, karte);
    zuKarte.set(el, karte);
    waechter.observe(el);
    return karte;
  };
  const fuelle = (k, c) => {
    if (c.bild === null) { k.bild.removeAttribute('src'); k.bild.hidden = true; }
    else if (k.bild.getAttribute('src') !== c.bild) { k.bild.src = c.bild; k.bild.hidden = false; }
    setze(k.dauer, App.zeit(c.dauer));
    setze(k.name, c.name);
    // Dasselbe Video in zwei Formaten hieße sonst gleich.
    const endung = c.pfad.slice(c.pfad.lastIndexOf('.') + 1).toUpperCase();
    // Und ob ein Clip klein genug zum Verschicken ist, sagt sein Name nie.
    const [datum, rest] = k.wann.children;
    setze(datum, kurz(c.wann));
    setze(rest, ['', c.bytes && App.clipleiste.groesse(c.bytes), endung !== 'MP4' && endung].filter((x) => x !== false && x !== 0 && x !== undefined).join('\u00a0·\u00a0'));
    setzeMerkmal(k.wann, 'title', c.wann);
    setzeMerkmal(k.name, 'title', c.name);
    zeichneKarte(k);
    setzeMerkmal(k.stern, 'aria-pressed', String(Boolean(c.stern)));
    setzeMerkmal(k.stern, 'aria-label', t('Stern für {name}', { name: c.name }));
    setzeMerkmal(k.kopie, 'aria-label', t('{name} kopieren', { name: c.name }));
    setzeMerkmal(k.punkte, 'aria-label', t('Mehr zu {name}', { name: c.name }));
  };
  const zeichneListe = () => {
    const clips = App.stand.clips || [], da = new Set(clips.map((c) => c.pfad));
    if (gefragt && !gefragt.pfade.every((p) => da.has(p))) {
      gefragt.pfade = gefragt.pfade.filter((p) => da.has(p));
      if (gefragt.pfade.length) fuelleFrage(); else schliesseFrage();
    }
    if (umbenennung && !umbenennung.laeuft && !da.has(umbenennung.pfad)) beendeUmbenennen();
    for (const [pfad, k] of karten) {
      if (da.has(pfad)) continue;
      if (menue && menue.knopf === k.punkte) schliesseMenue(true);
      const nachbar = k.el.contains(document.activeElement) && (nebenan(k.el, 'nextElementSibling') || nebenan(k.el, 'previousElementSibling'));
      waechter.unobserve(k.el);
      k.el.remove();
      karten.delete(pfad);
      if (nachbar) nachbar.querySelector('button').focus({ preventScroll: true }); else if (nachbar === null) ordner.focus({ preventScroll: true });
    }
    ordne(true);
    bitteUmBilder();
  };
  const nebenan = (el, richtung) => {
    let e = el[richtung];
    while (e && e.hidden) e = e[richtung];
    return e;
  };
  // Reihenfolge und Suche; die Karten bleiben dieselben
  const ordne = (neuerStand = false) => {
    const fokus = document.activeElement;
    passend = leiste.ordne((App.stand.clips || []).filter(leiste.passt));
    gezeigt = passend.map((c) => c.pfad);
    stelle(neuerStand);
    if (document.activeElement !== fokus && raster.contains(fokus)) fokus.focus({ preventScroll: true });  // beim Verschieben verloren
    const versteckt = raster.contains(fokus) && fokus.closest('.karte[hidden]');  // umbenannt oder Stern weg und passt nicht mehr
    if (versteckt) {
      const nachbar = nebenan(versteckt, 'nextElementSibling') || nebenan(versteckt, 'previousElementSibling');
      (nachbar ? nachbar.querySelector('button') : ordner).focus({ preventScroll: true });
    }
    if (waehlt) {
      const da = new Set(gezeigt), vorher = waehlt.pfade.size;
      for (const p of waehlt.pfade) if (!da.has(p)) waehlt.pfade.delete(p);
      if (vorher && !waehlt.pfade.size) beendeWahl(); else zeichneWahl();
    } else zeichneLeiste();
  };
  // Mit 10 000 Karten stand die Seite beim Sortieren mehr als zwei Sekunden. Ab `ALLE` Clips gibt es deshalb nur die Karten rund um das,
  // was zu sehen ist; davor und danach steht leerer Platz. `gezeigt` nennt trotzdem alle, die passen.
  const ALLE = 200;
  let passend = [], von = 0, bis = 0;
  let mass = { hoehe: 270, spalten: 4 };  // einer Reihe mit Abstand; gemessen, sobald eine zu sehen ist
  let gebautMit = 0;         // Spalten, für die der Ausschnitt gilt
  let gemerkt = null;        // { pfad, oben }: die Karte in der Mitte des Fensters, damit sie bei anderer Breite dort bleibt
  let haelt = 0;             // so viele Bilder lang wird das noch nachgestellt: Ungezeichnete Karten sind erst nur geschätzt hoch
  let verlassen = null;      // pfad der Karte, die den Fokus hatte, als sie aus dem Bild rollte
  const zuSehen = () => !seite.hidden && !uebersicht.hidden;
  const messe = () => {
    const stil = getComputedStyle(raster), karte = [...karten.values()].find((k) => k.sichtbar && !k.el.hidden);
    mass = { hoehe: karte ? karte.el.offsetHeight + (parseFloat(stil.rowGap) || 0) : mass.hoehe, spalten: stil.gridTemplateColumns.split(' ').length };
  };
  const merke = () => {
    if (haelt || passend.length <= ALLE || !zuSehen()) return;
    const mitte = window.innerHeight / 2, { spalten, hoehe } = mass;
    const oben = (i) => karten.get(passend[i].pfad).el.getBoundingClientRect().top;
    let i = von + Math.floor((mitte - raster.getBoundingClientRect().top) / hoehe) * spalten;  // geschätzt, von da aus zur richtigen Reihe
    i = Math.max(von, Math.min(von + Math.floor((bis - von - 1) / spalten) * spalten, i));
    while (i + spalten < bis && oben(i + spalten) <= mitte) i += spalten;
    while (i > von && oben(i) > mitte) i -= spalten;
    gemerkt = { pfad: passend[i].pfad, oben: oben(i) };
  };
  const halte = () => {
    const k = karten.get(gemerkt.pfad);
    if (k && !k.el.hidden) window.scrollBy(0, k.el.getBoundingClientRect().top - gemerkt.oben);
  };
  const ausschnitt = (um) => {
    const n = passend.length;
    if (n <= ALLE) return [0, n];
    const { hoehe, spalten } = mass, menge = Math.max(ALLE, Math.ceil(5 * window.innerHeight / hoehe) * spalten);
    const mitte = um >= 0 ? um : zuSehen() ? (window.innerHeight / 2 - davor.getBoundingClientRect().top) / hoehe * spalten : (von + bis) / 2;
    const ab = Math.ceil(Math.max(0, Math.min(mitte - menge / 2, n - menge)) / spalten) * spalten;
    return [ab, Math.min(n, ab + Math.ceil(menge / spalten) * spalten)];
  };
  const stelle = (neuerStand) => {
    if (passend.length > ALLE && zuSehen()) messe();
    const um = gemerkt && gebautMit !== mass.spalten && passend.length > ALLE && zuSehen() ? passend.findIndex((c) => c.pfad === gemerkt.pfad) : -1;
    gebautMit = mass.spalten;
    [von, bis] = ausschnitt(um);
    const teil = passend.slice(von, bis), dran = new Set(teil.map((c) => c.pfad));
    // Was stehen bleibt, soll nicht springen, auch wenn der Platz davor nur ungefähr stimmt
    const anker = um < 0 && von > 0 && zuSehen() ? [...karten.values()].find((k) => dran.has(k.pfad) && !k.el.hidden && k.el.getBoundingClientRect().bottom > 0) : undefined;
    const oben = anker && anker.el.getBoundingClientRect().top;
    for (const [pfad, k] of karten) {
      if (dran.has(pfad)) continue;
      if (!k.el.hidden) k.el.hidden = true;
      if (karten.size < 3 * ALLE || k.el.contains(document.activeElement) || umbenennung && umbenennung.pfad === pfad || pfad === offen) continue;
      waechter.unobserve(k.el);  // wer lange rollt, soll nicht alle ansammeln
      k.el.remove();
      karten.delete(pfad);
    }
    let platz = raster.firstElementChild;
    for (const c of teil) {
      const k = karten.get(c.pfad) || baueKarte(c.pfad), { el } = k;
      if (neuerStand || el.hidden || !el.isConnected) fuelle(k, c);
      while (platz && platz.hidden && platz !== el) platz = platz.nextElementSibling;
      if (el === platz) platz = platz.nextElementSibling; else raster.insertBefore(el, platz);
      el.hidden = false;
    }
    davor.style.height = von / mass.spalten * mass.hoehe + 'px';
    danach.style.height = Math.ceil((passend.length - bis) / mass.spalten) * mass.hoehe + 'px';
    if (anker) window.scrollBy(0, anker.el.getBoundingClientRect().top - oben);
    if (um >= 0) { haelt = 3; halte(); rolle(); }
    merke();
  };
  // Beim Rollen und bei neuer Fensterbreite: Fehlt bald etwas, rückt der Ausschnitt nach
  let rollt = 0;
  const ruecke = () => {
    rollt = 0;
    if (passend.length <= ALLE || !zuSehen()) return;
    if (haelt) { haelt--; halte(); rolle(); }
    const h = window.innerHeight, r = raster.getBoundingClientRect();
    messe();
    if (mass.spalten === gebautMit && (von === 0 || r.top < -h) && (bis === passend.length || r.bottom > 2 * h)) { merke(); return; }
    const fokus = document.activeElement, karte = [...karten.values()].find((k) => k.el.contains(fokus));
    stelle(false);
    if (karte && karte.el.hidden) { verlassen = karte.pfad; seite.focus({ preventScroll: true }); }
    else if (verlassen !== null && karten.has(verlassen) && !karten.get(verlassen).el.hidden) {
      const wieder = karten.get(verlassen);
      verlassen = null;
      App.fange(umbenennung && umbenennung.el === wieder.el ? umbenennung.feld : wieder.knopf);
    }
    if (menue && !menue.knopf.getClientRects().length) schliesseMenue();
    bitteUmBilder();
  };
  const rolle = () => { if (!rollt) rollt = requestAnimationFrame(ruecke); };
  window.addEventListener('scroll', rolle, { passive: true });
  new ResizeObserver(rolle).observe(raster);
  const zeichneLeiste = () => {
    const da = new Set(gezeigt), clips = App.stand.clips || [];
    leiste.zeichne(clips, clips.filter((c) => da.has(c.pfad)), App.stand.clips_offen, waehlt && waehlt.pfade.size);
  };
  // null: noch nicht entschieden. Wer als Erstes die Sprache wechselt, soll die Begrüßung nach dem Neuladen noch sehen.
  let begruesst = App.gemerkt('beginn') && App.gemerkt('begruesst') ? true : null;
  // Drei ganze Sätze je Länge des Clips: Sekunden, eine Minute, mehrere Minuten
  const jeLaenge = (laenge, sekunden, minute, minuten) => (laenge === 60 ? minute : laenge > 60 ? minuten : sekunden);
  const zeichneWillkommen = (taste, laenge, knopf) => {
    const { clips, clips_offen: offeneDateien, einstellungen } = App.stand;
    if (begruesst === null && clips !== null && !offeneDateien && einstellungen.willkommen_gezeigt === false && !document.hidden) {
      begruesst = clips.length === 0;
      if (begruesst) App.merke('begruesst', 'ja');
      App.senden('setze', { name: 'willkommen_gezeigt', wert: true });
    }
    if (begruesst && clips !== null && clips.length) { begruesst = false; App.merke('begruesst', null); }
    willkommen.hidden = !begruesst;
    if (!begruesst) return;
    const inWorten = (s) => (s > 60 ? s / 60 : s);
    const puffer = App.pufferlaenge(einstellungen), n = inWorten(laenge);
    setze(begruessung, jeLaenge(puffer,
      t('Clipsel merkt sich laufend die letzten {n} Sekunden von deinem Bildschirm. Erst wenn du speicherst, wird daraus ein Clip.', { n: inWorten(puffer) }),
      t('Clipsel merkt sich laufend die letzte Minute von deinem Bildschirm. Erst wenn du speicherst, wird daraus ein Clip.'),
      t('Clipsel merkt sich laufend die letzten {n} Minuten von deinem Bildschirm. Erst wenn du speicherst, wird daraus ein Clip.', { n: inWorten(puffer) })));
    setze(zurTaste[0], taste || t('Clip speichern'));
    setze(zurTaste[1], !taste ? t('Klicke oben auf „{knopf}“. Eine freie Taste dafür wählst du in den Einstellungen.', { knopf }) : jeLaenge(laenge,
      t('Speichert die letzten {n} Sekunden, auch mitten im Spiel.', { n }), t('Speichert die letzte Minute, auch mitten im Spiel.'),
      t('Speichert die letzten {n} Minuten, auch mitten im Spiel.', { n })));
    setze(zumOrdner[0], t('Ordner'));
    setze(zumOrdner[1], einstellungen.ordner ? t('Deine Clips liegen in {ordner}. Sie bleiben auf diesem Computer.', { ordner: einstellungen.ordner })
      : t('Deine Clips liegen in deinem Clip-Ordner. Sie bleiben auf diesem Computer.'));
    const windows = Boolean(window.chrome && window.chrome.webview);
    setze(zumSymbol[0], windows ? t('Symbol neben der Uhr') : t('Marke am Bildschirmrand'));
    setze(zumSymbol[1], windows ? t('Clipsel läuft weiter, wenn du dieses Fenster schließt. Ein Klick auf das Symbol öffnet es wieder, ein Rechtsklick zeigt mehr.')
      : t('Clipsel läuft weiter, wenn du dieses Fenster schließt. Ein Klick auf die Marke öffnet es wieder.'));
  };
  document.addEventListener('visibilitychange', () => { if (begruesst === null) zeichneHinweise(); });
  const zeichneHinweise = () => {
    const taste = App.taste(App.stand.einstellungen.taste_clip);
    const belegt = App.stand.tasten.taste_clip;
    const clips = App.stand.clips;
    setze(tastenhinweis, taste ? t('Taste {taste} speichert jederzeit, auch im Spiel', { taste }) : '');
    setze(andereTaste, t('{taste} ist belegt. Andere Taste wählen', { taste }));
    tastenhinweis.hidden = Boolean(belegt) || clips !== null && clips.length === 0;
    andereTaste.hidden = !belegt || !taste;
    const liest = App.stand.clips_offen > 0;
    leer.hidden = clips !== null && gezeigt.length > 0;
    const laenge = App.stand.einstellungen.laenge || 30;
    const knopf = t('Letzte {dauer} speichern', { dauer: App.laenge(laenge) });
    zeichneWillkommen(belegt ? '' : taste, laenge, knopf);
    if (!willkommen.hidden) { leer.hidden = true; return; }
    if (clips !== null && clips.length > 0) { setze(leer, leiste.nichts()); return; }
    const werte = { taste, knopf, n: laenge > 60 ? laenge / 60 : laenge };
    setze(leer, clips === null || liest ? t('Clips werden geladen …') : taste && !belegt ? jeLaenge(laenge,
      t('Noch keine Clips. Drücke {taste}, um die letzten {n} Sekunden zu speichern.', werte),
      t('Noch keine Clips. Drücke {taste}, um die letzte Minute zu speichern.', werte),
      t('Noch keine Clips. Drücke {taste}, um die letzten {n} Minuten zu speichern.', werte)) : jeLaenge(laenge,
      t('Noch keine Clips. Klicke oben auf „{knopf}“, um die letzten {n} Sekunden zu speichern.', werte),
      t('Noch keine Clips. Klicke oben auf „{knopf}“, um die letzte Minute zu speichern.', werte),
      t('Noch keine Clips. Klicke oben auf „{knopf}“, um die letzten {n} Minuten zu speichern.', werte)));
  };

  App.beiAenderung((g) => {
    if (g.has('clips')) {
      zeichneListe();
      if (wunsch !== null && finde(wunsch)) oeffne(wunsch);
      else if (offen !== null && !finde(offen)) { schliesse(); App.fange(seite); App.toast(t('Der Clip ist nicht mehr im Ordner.')); }
    }
    if (g.has('einstellungen')) setzeMerkmal(klein, 'title', App.klein.hinweis());
    if (g.has('clips') || g.has('einstellungen') || g.has('tasten')) zeichneHinweise();
  });
  App.beiOeffnen((pfad) => { App.gehe('clips'); oeffne(pfad); });
  // Wer von einer Karte aus zum Bearbeiten oder Umwandeln geht, ist danach wieder bei ihr
  let zuletzt = null;
  document.addEventListener('seite', (e) => {
    const karte = karten.get(offen) || [...karten.values()].find((k) => k.el.contains(document.activeElement));
    const tippt = umbenennung && umbenennung.huelle.contains(document.activeElement);
    if (karte) zuletzt = karte;
    const sah = offen !== null;
    if (sah) App.rolleClips(rollen);  // gerollt war die Übersicht, nicht der offene Clip
    schliesse();
    if (e.detail !== 'clips') return;
    if (sah) window.scrollTo(0, rollen);
    if (tippt && umbenennung) umbenennung.feld.focus({ preventScroll: true });
    if (zuletzt && zuletzt.el.isConnected && !zuletzt.el.hidden) App.fange(umbenennung && umbenennung.el === zuletzt.el ? umbenennung.feld : zuletzt.knopf);
    zuletzt = null;
  });
  zeichneHinweise();
})();

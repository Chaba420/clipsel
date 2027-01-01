// Leiste über den Clips: Suchen, Sortieren, Auswählen; dazu die Aktionen für mehrere Clips. Die Karten selbst gehören clips.js.
'use strict';
App.clipleiste = (() => {
  const AB = 9;  // ab so vielen Clips erscheint die Leiste; bis acht passen ohne Rollen ins Fenster
  const HOECHSTENS = 5000;  // mehr Pfade nimmt Python in einer Nachricht nicht an (MEISTE in gemeinsam.py)
  const namen = new Intl.Collator(SPRACHE, { numeric: true, sensitivity: 'base' });
  const FOLGE = {
    neueste: [t('Neueste'), (a, b) => b.zeit - a.zeit],
    aelteste: [t('Älteste'), (a, b) => a.zeit - b.zeit],
    name: [t('Name'), (a, b) => namen.compare(a.name, b.name)],
    laengste: [t('Längste'), (a, b) => b.dauer - a.dauer],
    groesste: [t('Größte'), (a, b) => (b.bytes || 0) - (a.bytes || 0)],
  };

  // Umlaute egal: „Übung“ passt zu „ubung“ und zu „uebung“. Deshalb zwei Schreibweisen je Name.
  const ohne = (text) => text.normalize('NFD').replace(/\p{M}/gu, '').replace(/ß/g, 'ss');
  const falte = (text) => {
    const klein = text.normalize('NFC').toLowerCase();
    return [ohne(klein), ohne(klein.replace(/[äöü]/g, (z) => ({ ä: 'ae', ö: 'oe', ü: 'ue' }[z])))];
  };
  const { zahl } = App;
  // rechnet wie der Explorer: 1 KB sind 1024 Bytes
  const groesse = (bytes) => {
    if (bytes >= 1024 ** 3) return zahl(bytes / 1024 ** 3, 1) + '\u00a0GB';
    return bytes >= 1024 ** 2 ? zahl(bytes / 1024 ** 2, 0) + '\u00a0MB' : zahl(Math.ceil(bytes / 1024), 0) + '\u00a0KB';
  };
  const summe = (clips) => clips.reduce((s, c) => s + (c.bytes || 0), 0);
  const anzahl = (n) => (n === 1 ? t('{n} Clip', { n }) : t('{n} Clips', { n: zahl(n) }));

  /* `bei`: geaendert() nach Suche, Filter oder Sortierung, waehlen() schaltet die Auswahl um,
     alle(), kopieren(), umwandeln(), verbinden(), loeschen() und fertig() sind die Knöpfe der Auswahl.
     `kopf` nimmt „Auswählen“ vor dem Knopf `davor` auf, solange die Leiste bei wenigen Clips fehlt. */
  const baue = (ziel, anzeige, neu, bei, kopf, davor) => {
    const setze = (e, wert) => { if (e.textContent !== wert) e.textContent = wert; };
    const el = neu('div', 'clipleiste', '', ziel);
    el.setAttribute('role', 'group');
    el.setAttribute('aria-label', t('Clips suchen und sortieren'));
    const suche = neu('input', 'suche', '', el);
    suche.id = 'clip-suche';
    suche.type = 'search';
    suche.placeholder = t('Clips suchen');
    suche.spellcheck = false;
    suche.autocomplete = 'off';
    suche.setAttribute('aria-label', t('Clips suchen'));
    const folge = neu('select', 'sel', '', el);
    folge.id = 'clip-sortierung';
    folge.setAttribute('aria-label', t('Sortieren'));
    folge.append(...Object.entries(FOLGE).map(([wert, [text]]) => new Option(text, wert)));
    const sterne = neu('button', 'b filter', t('Nur Sterne'), el);
    sterne.setAttribute('aria-pressed', 'false');
    const waehlen = neu('button', 'b', t('Auswählen'), el);

    const wahl = neu('div', 'wahlleiste', '', ziel);
    // Je nach Fensterbreite, Schrift und Sprache ist sie ein- bis vierzeilig; stil.css hält die Clips darüber
    new ResizeObserver(() => {
      if (wahl.offsetHeight) document.documentElement.style.setProperty('--wahlleiste', wahl.offsetHeight + 'px');
    }).observe(wahl);
    wahl.setAttribute('role', 'group');
    wahl.setAttribute('aria-label', t('Ausgewählte Clips'));
    const zaehler = neu('span', 'zaehler', '', wahl);
    zaehler.setAttribute('role', 'status');
    const alle = neu('button', 'b q', t('Alle auswählen'), wahl);
    const kopieren = neu('button', 'b p', t('Kopieren'), wahl);
    const umwandeln = neu('button', 'b', t('Umwandeln'), wahl);
    const verbinden = neu('button', 'b', t('Zusammenfügen'), wahl);
    verbinden.title = t('Macht aus mindestens zwei Clips einen neuen');
    const loeschen = neu('button', 'b', t('In den Papierkorb'), wahl);
    const fertig = neu('button', 'b q', t('Fertig'), wahl);
    el.hidden = wahl.hidden = true;

    // Ein gesperrter Knopf verliert den Fokus
    const zeichneKnoepfe = (auswahl, alles) => {
      const hatte = wahl.contains(document.activeElement);
      kopieren.disabled = umwandeln.disabled = loeschen.disabled = auswahl === 0;
      verbinden.disabled = auswahl < 2;
      alle.disabled = alles;
      if (hatte) App.fange(auswahl ? kopieren : fertig);
    };

    let gerufen = false;  // Strg+F zeigt die Leiste auch bei wenigen Clips
    let begriffe = [], nurSterne = false;
    const lies = () => { const [a, b] = falte(suche.value).map((t) => t.split(/\s+/).filter(Boolean)); begriffe = a.map((t, i) => [t, b[i]]); };
    const leere = () => { suche.value = ''; lies(); bei.geaendert(); };
    suche.addEventListener('input', () => { lies(); bei.geaendert(); });
    suche.addEventListener('blur', () => { if (gerufen && !suche.value && document.hasFocus()) { gerufen = false; bei.geaendert(); } });
    suche.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || e.isComposing || !suche.value) return;
      e.preventDefault();
      leere();
    });
    folge.addEventListener('change', bei.geaendert);
    sterne.addEventListener('click', () => {
      nurSterne = !nurSterne;
      sterne.setAttribute('aria-pressed', String(nurSterne));
      bei.geaendert();
    });
    waehlen.addEventListener('click', bei.waehlen);
    alle.addEventListener('click', bei.alle);
    fertig.addEventListener('click', bei.fertig);
    [[kopieren, bei.kopieren], [umwandeln, bei.umwandeln], [verbinden, bei.verbinden], [loeschen, bei.loeschen]].forEach(([k, tu]) => k.addEventListener('click', tu));

    const gefaltet = new Map();  // Name → beide Schreibweisen, erst wenn jemand sucht
    const faltung = (name) => {
      if (!gefaltet.has(name)) gefaltet.set(name, falte(name));
      return gefaltet.get(name);
    };

    return {
      passt: (c) => {
        if (nurSterne && !c.stern) return false;
        if (!begriffe.length) return true;
        const [x, y] = faltung(c.name);
        return begriffe.every(([a, b]) => x.includes(a) || y.includes(b));
      },
      ordne: (clips) => [...clips].sort(FOLGE[folge.value][1]),
      sucht: () => begriffe.length > 0,
      nichts: () => {  // der Satz, wenn kein Clip zu sehen ist
        const begriff = suche.value.trim();
        if (!nurSterne) return t('Kein Clip passt zu „{begriff}“.', { begriff });
        return begriffe.length ? t('Kein Clip mit Stern passt zu „{begriff}“.', { begriff }) : t('Kein Clip hat einen Stern.');
      },
      leere,
      springe: () => { gerufen = true; el.hidden = false; suche.focus(); suche.select(); },
      hat: (e) => wahl.contains(e),
      fokus: () => { waehlen.focus({ preventScroll: true }); return document.activeElement === waehlen; },
      // `auswahl`: Zahl der gewählten Clips oder null, wenn gerade nicht ausgewählt wird
      zeichne: (clips, gezeigt, offen, auswahl) => {
        // Eine andere Sortierung und der Filter bleiben sichtbar, sonst fehlte der neueste Clip vorn, und niemand wüsste, warum
        const fokus = document.activeElement;
        el.hidden = clips.length === 0 || clips.length < AB && !gerufen && !suche.value && !nurSterne && folge.value === 'neueste' && ![folge, sterne].includes(fokus);
        // Vor dem ersten Stern gibt es nichts zu filtern; der Platz bleibt frei, damit später nichts verrutscht
        sterne.classList.toggle('unnuetz', !nurSterne && fokus !== sterne && !clips.some((c) => c.stern));
        if (el.hidden !== (waehlen.parentNode === kopf)) {
          const hatte = document.activeElement === waehlen;
          if (el.hidden) kopf.insertBefore(waehlen, davor); else el.append(waehlen);
          if (hatte) waehlen.focus({ preventScroll: true });
        }
        kopf.classList.toggle('mit-wahl', el.hidden && clips.length > 1);
        waehlen.hidden = el.hidden && clips.length < 2 && auswahl === null;  // mit einem Clip gibt es nichts auszuwählen
        const bytes = summe(gezeigt);
        const n = zahl(offen || 0), von = { n: zahl(gezeigt.length), alle: zahl(clips.length) };
        const liest = offen && (clips.length ? (offen === 1 ? t('{n} weiterer wird gelesen', { n }) : t('{n} weitere werden gelesen', { n }))
          : offen === 1 ? t('{n} Clip wird gelesen', { n }) : t('{n} Clips werden gelesen', { n }));
        const da = clips.length && (!begriffe.length && !nurSterne ? anzahl(clips.length) : clips.length === 1 ? t('{n} von {alle} Clip', von) : t('{n} von {alle} Clips', von));
        setze(anzeige, [da, bytes && groesse(bytes), liest].filter(Boolean).join(' · '));
        setze(waehlen, auswahl === null ? t('Auswählen') : t('Auswahl beenden'));
        wahl.hidden = auswahl === null;
        if (auswahl === null) return;
        setze(zaehler, t('{n} ausgewählt', { n: zahl(auswahl) }));
        zeichneKnoepfe(auswahl, auswahl === gezeigt.length);
      },
    };
  };
  return { baue, falte, groesse, summe, anzahl, HOECHSTENS };
})();

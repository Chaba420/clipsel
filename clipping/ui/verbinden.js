// Clips zusammenfügen: der Dialog mit Reihenfolge und Größe und die Zeile mit dem Fortschritt über den Clips.
'use strict';
App.verbinden = (() => {
  const HOECHSTENS = 100;  // dieselbe Zahl wie MEISTE in verbinden.py
  const setze = (e, wert) => { if (e.textContent !== wert) e.textContent = wert; };
  const finde = (pfad) => (App.stand.clips || []).find((c) => c.pfad === pfad);
  const beschaeftigt = () => ['wartet', 'laeuft'].includes((App.stand.verbund || {}).zustand);

  /* `fertig()` ruft der Dialog, sobald der Auftrag abgeschickt ist. */
  const baue = (ziel, neu, fertig) => {
    const dialog = neu('dialog', 'frage verbinden');  // steht wie das Menü nur in der Seite, solange er offen ist
    const titel = neu('h2', '', t('Clips zusammenfügen'), dialog);
    titel.id = 'verbinden-titel';
    dialog.setAttribute('aria-labelledby', titel.id);
    const angaben = neu('p', 'leise', '', dialog);
    const liste = neu('ol', 'folge', '', dialog);
    liste.setAttribute('aria-label', t('Reihenfolge'));
    const ansage = neu('span', 'nur-vorlesen', '', dialog);
    ansage.setAttribute('role', 'status');
    const feld = neu('div', '', '', dialog);
    feld.setAttribute('role', 'group');
    feld.setAttribute('aria-label', t('Größe'));
    neu('h2', '', t('Größe'), feld);
    const wahl = neu('div', 'wahl vier', '', feld);
    const groessen = Object.entries(App.GROESSEN).map(([wert, text]) => {
      const k = neu('button', 'b', text, wahl);
      k.addEventListener('click', () => { groesse = Number(wert); zeichne(); });
      return [Number(wert), k];
    });
    const grund = neu('p', 'leise grund', '', feld);
    const reihe = neu('div', 'knopfreihe', '', dialog);
    const los = neu('button', 'b p', t('Zusammenfügen'), reihe);
    const nein = neu('button', 'b', t('Abbrechen'), reihe);

    let groesse = 0;
    let zeilen = [];           // { pfad, el, nr, hoch, runter } in der gewählten Reihenfolge
    let fokus = null;          // bekommt ihn nach dem Schließen zurück
    let zug = null;            // { zeile, y } beim Ziehen
    let letzte = null;         // { pfade, groesse } des letzten Auftrags, für „Noch einmal“

    const zeichne = () => {
      const clips = zeilen.map((z) => finde(z.pfad)), n = clips.length;
      const dauer = clips.reduce((s, c) => s + c.dauer, 0);
      setze(angaben, t('{n} Clips, zusammen {dauer} lang. Zieh sie in die Reihenfolge, in der sie laufen sollen, oder nimm die Pfeile.', { n, dauer: App.zeit(dauer) }));
      zeilen.forEach((z, i) => {
        setze(z.nr, String(i + 1));
        z.hoch.disabled = i === 0;
        z.runter.disabled = i === n - 1;
      });
      groessen.forEach(([wert, k]) => k.setAttribute('aria-pressed', String(wert === groesse)));
      setze(grund, App.groessenSatz(groesse, dauer, App.clipleiste.summe(clips)));
    };
    const verschiebe = (z, nach) => {
      const von = zeilen.indexOf(z);
      if (nach < 0 || nach >= zeilen.length || nach === von) return false;
      zeilen.splice(von, 1);
      zeilen.splice(nach, 0, z);
      liste.insertBefore(z.el, nach > von ? liste.children[nach].nextSibling : liste.children[nach]);
      zeichne();
      setze(ansage, t('{name} ist jetzt Nummer {n}', { name: finde(z.pfad).name, n: nach + 1 }));
      return true;
    };
    const baueZeile = (c) => {
      const el = neu('li', 'folgezeile', '', liste);
      const z = { pfad: c.pfad, el, nr: neu('span', 'nr', '', el) };
      const bild = neu('span', 'kleinbild', '', el);
      if (c.bild) { const i = neu('img', '', '', bild); i.alt = ''; i.draggable = false; i.src = c.bild; }
      const text = neu('span', 'folgetext', '', el);
      neu('span', 'name', c.name, text).title = c.name;
      neu('span', 'wann', c.wann + ' · ' + App.zeit(c.dauer), text);
      // Am Rand ist einer der Pfeile gesperrt und verlöre den Fokus, dann bekommt ihn der andere
      const pfeil = (zeichen, titel, satz, schritt) => {
        const k = neu('button', 'b q pfeil', zeichen, el);
        k.title = titel;
        k.setAttribute('aria-label', satz);
        k.addEventListener('click', () => {
          verschiebe(z, zeilen.indexOf(z) + schritt);
          (k.disabled ? (k === z.hoch ? z.runter : z.hoch) : k).focus({ preventScroll: true });
          el.scrollIntoView({ block: 'nearest' });
        });
        return k;
      };
      z.hoch = pfeil('↑', t('Weiter nach vorn'), t('{name} weiter nach vorn', { name: c.name }), -1);
      z.runter = pfeil('↓', t('Weiter nach hinten'), t('{name} weiter nach hinten', { name: c.name }), 1);
      return z;
    };

    // Ziehen: Die Liste behält den Zeiger, denn wer seinen Platz im Dokument wechselt, verliert ihn
    const ruecke = () => {
      if (!zug) return;
      const r = liste.getBoundingClientRect(), i = zeilen.indexOf(zug.zeile);
      if (zug.y < r.top + 24) liste.scrollTop -= 8; else if (zug.y > r.bottom - 24) liste.scrollTop += 8;
      const mitte = (z) => { const m = z.el.getBoundingClientRect(); return m.top + m.height / 2; };
      if (i > 0 && zug.y < mitte(zeilen[i - 1])) verschiebe(zug.zeile, i - 1);
      else if (i < zeilen.length - 1 && zug.y > mitte(zeilen[i + 1])) verschiebe(zug.zeile, i + 1);
      requestAnimationFrame(ruecke);
    };
    const lasseLos = () => {
      if (!zug) return;
      zug.zeile.el.classList.remove('gezogen');
      zug = null;
    };
    liste.addEventListener('pointerdown', (e) => {
      const zeile = zeilen.find((z) => z.el.contains(e.target));
      if (e.button !== 0 || e.pointerType === 'touch' || !zeile || e.target.closest('button')) return;
      e.preventDefault();
      liste.setPointerCapture(e.pointerId);
      zug = { zeile, y: e.clientY };
      zeile.el.classList.add('gezogen');
      requestAnimationFrame(ruecke);
    });
    liste.addEventListener('pointermove', (e) => { if (zug) zug.y = e.clientY; });
    liste.addEventListener('lostpointercapture', lasseLos);

    const schliesse = () => {
      if (!dialog.open) return;
      lasseLos();
      dialog.close();
      dialog.remove();
      liste.replaceChildren();
      zeilen = [];
      if (fokus && fokus.isConnected) fokus.focus({ preventScroll: true });
    };
    const oeffne = (pfade, mb = 0) => {
      const clips = pfade.map(finde).filter(Boolean);
      if (beschaeftigt()) { App.toast(t('Es werden noch Clips zusammengefügt.')); return; }
      if (clips.length > HOECHSTENS) { App.toast(t('Höchstens {n} Clips lassen sich zusammenfügen.', { n: HOECHSTENS })); return; }
      if (clips.length < 2) { App.toast(t('Diese Clips sind nicht mehr da.')); return; }
      fokus = document.activeElement;
      groesse = mb;
      zeilen = clips.map(baueZeile);
      setze(ansage, '');
      zeichne();
      document.body.append(dialog);
      dialog.showModal();
      liste.scrollTop = 0;
      los.focus();
    };
    los.addEventListener('click', () => {
      letzte = { pfade: zeilen.map((z) => z.pfad), groesse };
      schliesse();
      fertig();
      App.senden('zusammenfuegen', letzte);
    });
    nein.addEventListener('click', schliesse);
    dialog.addEventListener('cancel', (e) => { e.preventDefault(); schliesse(); });  // Esc
    let daneben = false;  // Wer eine Zeile zieht und neben dem Kasten loslässt, wollte ihn nicht schließen
    dialog.addEventListener('pointerdown', (e) => { daneben = e.target === dialog; });
    dialog.addEventListener('click', (e) => { if (e.target === dialog && daneben) schliesse(); });

    // Fortschritt über den Clips; bleibt nach dem Ende stehen, bis er ausgeblendet oder die Seite gewechselt wird, nach einem Fehler bis zum Ausblenden
    const lauf = neu('div', 'verbund', '', ziel);
    lauf.hidden = true;
    const balken = neu('div', 'balken', '', lauf);
    balken.setAttribute('role', 'progressbar');
    balken.setAttribute('aria-label', t('Fortschritt beim Zusammenfügen'));
    balken.setAttribute('aria-valuemin', '0');
    balken.setAttribute('aria-valuemax', '100');
    const fuellung = neu('span', '', '', balken);
    const zeile = neu('div', 'verbundzeile', '', lauf);
    const meldung = neu('span', 'meldung', '', zeile);
    const laufAnsage = neu('span', 'nur-vorlesen', '', ziel);  // ohne die Prozente, sonst läse ein Screenreader jede Zahl vor
    laufAnsage.setAttribute('role', 'status');
    const kopieren = neu('button', 'b', t('Kopieren'), zeile);
    const nochmal = neu('button', 'b', t('Noch einmal versuchen'), zeile);
    const abbrechen = neu('button', 'b', t('Abbrechen'), zeile);
    const weg = neu('button', 'b q', t('Ausblenden'), zeile);
    kopieren.addEventListener('click', () => App.senden('kopieren', { pfad: App.stand.verbund.ergebnis }));
    nochmal.addEventListener('click', () => oeffne(letzte.pfade, letzte.groesse));
    abbrechen.addEventListener('click', () => App.senden('zusammenfuegen_abbrechen'));
    weg.addEventListener('click', () => { lauf.hidden = true; App.fange(document.getElementById('seite-clips')); });

    App.beiAenderung((g) => {
      if (g.has('clips') && dialog.open && !zeilen.every((z) => finde(z.pfad))) {
        lasseLos();
        zeilen.filter((z) => !finde(z.pfad)).forEach((z) => z.el.remove());
        zeilen = zeilen.filter((z) => finde(z.pfad));
        if (zeilen.length < 2) { schliesse(); App.toast(t('Diese Clips sind nicht mehr da.')); } else zeichne();
      }
      if (!g.has('verbund')) return;
      const v = App.stand.verbund, arbeitet = beschaeftigt(), neuDa = arbeitet && lauf.hidden;
      if (arbeitet) lauf.hidden = false; else if (!v) lauf.hidden = true;
      if (!v) return;
      const prozent = Math.round(v.anteil * 100), aktiv = document.activeElement;
      lauf.dataset.art = v.zustand;
      balken.hidden = abbrechen.hidden = !arbeitet;
      kopieren.hidden = v.zustand !== 'fertig';
      nochmal.hidden = !letzte || !['fehler', 'abgebrochen'].includes(v.zustand);
      weg.hidden = arbeitet;
      if (zeile.contains(aktiv) && aktiv.hidden) (weg.hidden ? abbrechen : weg).focus({ preventScroll: true });
      fuellung.style.transform = 'scaleX(' + prozent / 100 + ')';
      balken.setAttribute('aria-valuenow', String(prozent));
      setze(meldung, v.zustand === 'wartet' ? t('Wartet …') : arbeitet ? t('Clips werden zusammengefügt … {n} %', { n: prozent }) : v.text);
      setze(laufAnsage, v.zustand === 'laeuft' ? t('Clips werden zusammengefügt …') : meldung.textContent);
      if (neuDa) lauf.scrollIntoView({ block: 'nearest' });
    });
    App.beiUmbenannt((alt, c) => { if (c && letzte) letzte.pfade = letzte.pfade.map((p) => (p === alt ? c.pfad : p)); });
    document.addEventListener('seite', () => { schliesse(); if (!beschaeftigt() && lauf.dataset.art !== 'fehler') lauf.hidden = true; });
    return { oeffne, offen: () => dialog.open };
  };
  return { baue };
})();

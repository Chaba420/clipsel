// „Klein kopieren“: die schwebende Zeile mit dem Fortschritt. Sie steht über jeder Seite, denn das Verkleinern läuft beim Wechseln weiter.
'use strict';
App.klein = (() => {
  const el = document.getElementById('klein');
  const neu = (tag, klasse, text, ziel) => {
    const e = document.createElement(tag);
    e.className = klasse;
    e.textContent = text;
    if (tag === 'button') e.type = 'button';
    ziel.appendChild(e);
    return e;
  };
  const setze = (e, wert) => { if (e.textContent !== wert) e.textContent = wert; };
  el.setAttribute('role', 'group');
  el.setAttribute('aria-label', t('Klein kopieren'));
  const balken = neu('div', 'balken', '', el);
  balken.setAttribute('role', 'progressbar');
  balken.setAttribute('aria-label', t('Fortschritt beim Verkleinern'));
  balken.setAttribute('aria-valuemin', '0');
  balken.setAttribute('aria-valuemax', '100');
  const fuellung = neu('span', '', '', balken);
  const zeile = neu('div', 'kleinzeile', '', el);
  const meldung = neu('span', 'meldung', '', zeile);
  meldung.setAttribute('role', 'status');  // ohne die Prozente, sonst läse ein Screenreader jede Zahl vor
  const prozente = neu('span', 'leise', '', zeile);
  prozente.setAttribute('aria-hidden', 'true');
  const kopieren = neu('button', 'b p', t('Kopieren'), zeile);
  const nochmal = neu('button', 'b', t('Noch einmal versuchen'), zeile);
  const abbrechen = neu('button', 'b', t('Abbrechen'), zeile);
  const weg = neu('button', 'b q', t('Ausblenden'), zeile);

  new ResizeObserver(() => { if (el.offsetHeight) document.documentElement.style.setProperty('--klein', el.offsetHeight + 'px'); }).observe(el);

  const kopiere = (pfad) => App.senden('klein_kopieren', { pfad });
  [kopieren, nochmal].forEach((k) => k.addEventListener('click', () => kopiere(App.stand.klein.pfad)));
  [abbrechen, weg].forEach((k) => k.addEventListener('click', () => App.senden('klein_abbrechen')));
  App.beiAenderung((g) => {
    if (!g.has('klein')) return;
    const k = App.stand.klein, arbeitet = Boolean(k) && ['wartet', 'laeuft'].includes(k.zustand), hatte = el.contains(document.activeElement);
    el.hidden = !k;
    if (k) {
      const n = Math.round(k.anteil * 100);
      el.dataset.art = k.zustand;
      balken.hidden = abbrechen.hidden = !arbeitet;
      kopieren.hidden = k.zustand !== 'fertig';
      nochmal.hidden = k.zustand !== 'fehler';
      weg.hidden = arbeitet;
      prozente.hidden = k.zustand !== 'laeuft';
      fuellung.style.transform = 'scaleX(' + k.anteil + ')';
      balken.setAttribute('aria-valuenow', String(n));
      setze(prozente, t('{n} %', { n }));
      setze(meldung, k.zustand === 'wartet' ? t('Wartet …') : arbeitet ? t('„{name}“ wird verkleinert …', { name: k.name }) : k.text);
    }
    if (hatte) App.fange(!k ? document.querySelector('main > section:not([hidden])') : arbeitet ? abbrechen : weg);
  });
  // Was der Knopf tut, für den Mauszeiger und den Screenreader
  const hinweis = () => t('Macht den Clip höchstens {mb} MB groß und kopiert ihn', { mb: App.stand.einstellungen.klein_groesse || 20 });
  return { kopiere, hinweis };
})();

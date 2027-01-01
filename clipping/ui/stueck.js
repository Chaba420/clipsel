// Tempo, Lautstärke und Zoom für ein einzelnes Stück. Hängt sich über window.Editor in bearbeiten.js ein.
'use strict';
(() => {
  const { neu, setze, video, buehne, spur, haken, aendere, orte: { stueck: ort } } = window.Editor;
  const NUR_TON = ['mp3', 'm4a', 'opus', 'ogg', 'flac', 'wav'];
  const mal = (n) => App.zahl(n, Number.isInteger(n) ? 0 : 1) + '×';

  const titel = neu('h2', '', '', ort), satz = neu('p', 'leise grund', '', ort);
  const tempoFeld = neu('div', '', '', ort);
  neu('span', 'stueckschild', t('Tempo'), tempoFeld);
  const reihe = neu('div', 'wahl vier', '', tempoFeld);
  reihe.setAttribute('role', 'group');
  reihe.setAttribute('aria-label', t('Tempo dieses Stücks'));
  const tempi = [0.5, 1, 1.5, 2].map((wert) => {
    const k = neu('button', 'b', mal(wert), reihe);
    k.dataset.wert = wert;
    k.addEventListener('click', () => stelle({ tempo: wert }));
    return { k, wert };
  });
  const baueRegler = (von, bis, schritt, beiZug, ziel = ort) => {
    const schild = neu('label', 'stueckschild', '', ziel), wert = neu('span', '', '', schild), regler = neu('input', 'regler', '', schild);
    Object.assign(regler, { type: 'range', min: von, max: bis, step: schritt });
    regler.addEventListener('input', () => beiZug(Number(regler.value), regler));
    return { schild, wert, regler };
  };
  const laut = baueRegler(0, 150, 5, (n, regler) => stelle({ laut: n }, regler));
  const zuLaut = neu('p', 'leise grund', t('Über 100 % hörst du erst im fertigen Clip.'), ort);
  zuLaut.id = 'stueck-zu-laut';
  const zoom = baueRegler(1, 4, 0.1, (n, regler) => { const [x, y] = hier().zoom || [0.5, 0.5]; stelle({ zoom: [x, y, n] }, regler); });
  // Die Stelle im Bild, auch ohne Maus
  const stellen = neu('div', 'zoomstelle', '', ort);
  const quer = baueRegler(0, 100, 1, (n, regler) => { const [, y, f] = hier().zoom; stelle({ zoom: [n / 100, y, f] }, regler); }, stellen);
  const hoch = baueRegler(0, 100, 1, (n, regler) => { const [x, , f] = hier().zoom; stelle({ zoom: [x, n / 100, f] }, regler); }, stellen);
  setze(quer.wert, t('Waagerecht'));
  setze(hoch.wert, t('Senkrecht'));
  const ziehSatz = neu('p', 'leise grund', t('Zieh im Bild, wohin gezoomt wird.'), stellen);
  const fuerAlle = neu('button', 'b', t('Für alle Stücke übernehmen'), ort);
  const schilder = neu('div', 'schilder', '', spur);
  schilder.setAttribute('aria-hidden', 'true');

  // Gemeint ist das Stück unter dem Zeiger. Läuft das Video weiter, bleibt es während eines Zugs das, bei dem er begann
  let nummer = 0, haelt = false;
  const hier = () => window.Editor.wahl().teile[nummer];
  const findeHier = () => { if (!haelt) nummer = window.Editor.wahl().teile.indexOf(window.Editor.teilBei(video.currentTime || 0)); };
  ort.addEventListener('pointerdown', () => { haelt = true; });
  for (const ende of ['pointerup', 'pointercancel']) document.addEventListener(ende, () => { haelt = false; });
  // Was dem Üblichen entspricht, steht nicht im Stück: So zählt es nicht als Änderung, und gleiche Nachbarn werden wieder eins
  const mit = (stueck, { tempo = 1, laut: n = 100, zoom: z }) => {
    const { von, bis, weg } = stueck;
    return { von, bis, weg, ...(tempo !== 1 && { tempo }), ...(n !== 100 && { laut: n }), ...(z && z[2] > 1 && { zoom: z }) };
  };
  const stelle = (neues, regler = null) => {
    findeHier();
    aendere(() => { const { teile } = window.Editor.wahl(); teile[nummer] = mit(teile[nummer], { ...teile[nummer], ...neues }); }, regler);
  };
  fuerAlle.addEventListener('click', () => {
    findeHier();
    aendere(() => { const w = window.Editor.wahl(); w.teile = w.teile.map((s) => mit(s, hier())); });
  });

  const ohneBild = () => NUR_TON.includes(window.Editor.wahl().format);
  const ohneTon = () => window.Editor.wahl().format === 'gif' || (window.Editor.clip() || {}).ton === false;
  const zoomHier = () => (ohneBild() ? null : window.Editor.teilBei(video.currentTime || 0).zoom) || null;

  let gezeigt = '';
  const zeichne = () => {
    findeHier();
    const alle = window.Editor.sichtbare(), teil = hier(), i = alle.findIndex((s) => s.teil === teil), { tempo = 1, laut: n = 100, zoom: z = null, weg } = teil;
    const stand = JSON.stringify([alle.length, i, teil, ohneBild(), ohneTon()]);
    if (stand === gezeigt) return;
    gezeigt = stand;
    const mehrere = alle.length > 1;
    setze(titel, mehrere ? t('Stück {n} von {alle}', { n: i + 1, alle: alle.length }) : t('Ganzer Clip'));
    setze(satz, mehrere ? t('Dieses Stück ist entfernt.') : t('Mit „Teilen“ bekommst du einzelne Stücke, jedes mit eigenem Tempo, eigener Lautstärke und eigenem Zoom.'));
    satz.hidden = mehrere && !weg;
    for (const { k, wert } of tempi) { k.setAttribute('aria-pressed', String(wert === tempo)); k.disabled = weg; }
    const zeige = ({ wert, regler }, steht, text, vorlesen) => { regler.value = String(steht); regler.disabled = weg; setze(wert, text); regler.setAttribute('aria-valuetext', vorlesen); };
    zeige(laut, n, n ? t('Lautstärke: {n} %', { n }) : t('Lautstärke: stumm'), n ? t('{n} %', { n }) : t('stumm'));
    zeige(zoom, z ? z[2] : 1, t('Zoom: {n}', { n: mal(z ? z[2] : 1) }), mal(z ? z[2] : 1));
    laut.schild.hidden = ohneTon();
    zuLaut.hidden = ohneTon() || n <= 100;
    if (zuLaut.hidden) laut.regler.removeAttribute('aria-describedby'); else laut.regler.setAttribute('aria-describedby', zuLaut.id);
    zoom.schild.hidden = ohneBild();
    stellen.hidden = !z || ohneBild();
    if (z) for (const [r, wert] of [[quer, z[0]], [hoch, z[1]]]) { r.regler.value = String(wert * 100); r.regler.disabled = weg; }
    ziehSatz.hidden = weg;
    fuerAlle.hidden = !mehrere;
    fuerAlle.disabled = weg;
  };
  // Der Zoom in der Vorschau. Derselbe Punkt bleibt stehen wie bei `_vergroessert` in umwandler.py
  let gezoomt = '';
  const zoome = () => {
    const z = zoomHier(), wie = z ? `scale(${z[2]})` : '', um = z ? `${z[0] * 100}% ${z[1] * 100}%` : '';
    if (wie + um === gezoomt) return;
    gezoomt = wie + um;
    video.style.transform = wie;
    video.style.transformOrigin = um;
  };
  const zeichneSchilder = () => {
    const { max } = window.Editor.wahl();
    schilder.replaceChildren(...window.Editor.sichtbare().filter((s) => !s.weg).flatMap(({ von, bis, teil }) => {
      const texte = [teil.tempo && mal(teil.tempo), !ohneTon() && (teil.laut === 0 ? t('stumm') : teil.laut && t('{n} %', { n: teil.laut })), !ohneBild() && teil.zoom && t('Zoom')].filter(Boolean);
      if (!texte.length) return [];
      const platz = neu('div');
      platz.style.left = von / max * 100 + '%';
      platz.style.width = (bis - von) / max * 100 + '%';
      for (const text of texte) neu('span', '', text, platz);
      return [platz];
    }));
  };
  haken.zeit.push(() => { zeichne(); zoome(); });
  haken.zeichnen.push(() => { zeichneSchilder(); merkeZiehbar(); });
  haken.senden.push((bleibt) => {
    const eigen = window.Editor.behalten().map(([, , { tempo = 1, laut: n = 100, zoom: z = null }]) => [tempo, ohneTon() ? 100 : n, ohneBild() ? null : z]);
    const [[schnell]] = eigen;
    if (eigen.every(([tempo, n, z]) => tempo === schnell && n === 100 && !z)) return schnell === 1 ? {} : { tempo: schnell };  // eines für alles
    return { stuecke: bleibt, eigen };
  });
  haken.standbild.push(() => (zoomHier() ? { zoom: zoomHier() } : {}));

  // Ziehen im Bild verschiebt den Zoom, solange dieser Bereich zu sehen ist. Er hört vor bearbeiten.js zu, dort zöge man den Ausschnitt.
  const ZIEHEN_AB = 4;
  let zug = null, gezogen = false;
  const ziehbar = () => !!window.Editor.wahl() && ort.offsetParent !== null && !!zoomHier();
  const merkeZiehbar = () => {
    const ja = ziehbar();
    buehne.classList.toggle('zoombar', ja);
    if (ja) video.title = t('Zum Verschieben ziehen, zum Abspielen klicken');
  };
  const hoere = (art, tu) => buehne.addEventListener(art, (e) => { if (e.target === video) tu(e); }, true);
  hoere('pointerenter', merkeZiehbar);  // welcher Reiter offen ist, erfährt hier niemand
  hoere('pointerdown', (e) => {
    gezogen = false;
    if (e.button !== 0 || !e.isPrimary || !ziehbar()) return;
    e.stopPropagation();
    findeHier();
    const { width, height } = video.parentElement.getBoundingClientRect(), [x, y, f] = hier().zoom;
    zug = { x, y, f, vonX: e.clientX, vonY: e.clientY, breit: width * (f - 1), hoch: height * (f - 1) };
    haelt = true;
    video.setPointerCapture(e.pointerId);
  });
  hoere('pointermove', (e) => {
    if (!zug) return;
    e.stopPropagation();
    const weitX = e.clientX - zug.vonX, weitY = e.clientY - zug.vonY;
    if (!gezogen && Math.hypot(weitX, weitY) < ZIEHEN_AB) return;
    gezogen = true;
    const ab = (wert) => Math.round(Math.max(0, Math.min(1, wert)) * 1e4) / 1e4;
    stelle({ zoom: [ab(zug.x - weitX / zug.breit), ab(zug.y - weitY / zug.hoch), zug.f] }, video);
  });
  hoere('lostpointercapture', () => { zug = null; });
  hoere('click', (e) => { if (gezogen) { gezogen = false; e.stopPropagation(); } });
})();

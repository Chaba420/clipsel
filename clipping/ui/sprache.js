// Sprache der Seite: Python hängt sie an die Adresse, `#de` oder `#en`. Diese Datei läuft vor allen anderen Skripten.
'use strict';
const SPRACHE = location.hash === '#en' ? 'en' : 'de';
// Schlüssel ist der deutsche Satz mit benannten Platzhaltern: t('{n} Clips', { n }). Ohne Übersetzung erscheint er selbst.
// Eingesetzt wird in einem Durchgang, damit ein „{n}“ in einem Dateinamen stehen bleibt.
const t = (satz, werte = {}) => ((SPRACHE === 'en' && window.ENGLISCH[satz]) || satz)
  .replace(/\{(\w+)\}/g, (platz, name) => (name in werte ? String(werte[name]) : platz));

document.documentElement.lang = SPRACHE;
// Die festen Texte aus index.html
document.querySelectorAll('[data-t]').forEach((e) => { e.textContent = t(e.textContent); });
document.querySelectorAll('[aria-label]').forEach((e) => e.setAttribute('aria-label', t(e.getAttribute('aria-label'))));
// Ändert sich nur der Anhang, lädt der Browser nicht von selbst neu
window.addEventListener('hashchange', () => location.reload());

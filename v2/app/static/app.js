// PrintVault 2: Oberfläche ohne Baukasten. Alle Texte laufen durch h(), nichts Fremdes landet roh im HTML.
const $ = (s, w = document) => w.querySelector(s);
const h = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const norm = (s) => String(s).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ß/g, 'ss');
const DRUCK = { SLA: 'Resin (SLA)', FDM: 'Filament (FDM)' };
const REIHE = ['Miniaturen', 'Cosplay', 'Deko', 'Funktional'];
// deutsch und englisch meinen dasselbe
const SYN = [['ork', 'orc'], ['helm', 'helmet'], ['kopf', 'kopfe', 'head'], ['schwert', 'klinge', 'sword', 'blade'], ['waffe', 'gewehr', 'rifle', 'gun', 'weapon'],
  ['hand', 'hande'], ['arm', 'arme'], ['korper', 'torso', 'body', 'chest'], ['bein', 'beine', 'leg'], ['schraube', 'screw', 'bolt'], ['haken', 'hook'], ['halter', 'holder', 'mount'], ['klon', 'clone'], ['schild', 'shield'], ['flugel', 'wing']];
const I = {
  such: '<circle cx="11" cy="11" r="7"/><path d="M16.5 16.5 21 21"/>', liste: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
  kacheln: '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z"/>', filter: '<path d="M4 7h16M7 12h10M10 17h4"/>', merk: '<path d="M6 4h12v16l-6-4-6 4z"/>',
  frage: '<path d="M9 9a3 3 0 1 1 4 2.8c-.7.3-1 .8-1 1.7v.5M12 18h.01"/>', rueck: '<path d="M15 5 8 12l7 7"/>', haken: '<path d="M5 12.5 10 17.5 19 7"/>',
  neu: '<path d="M12 4v11M7 10.5l5 5 5-5M4 20h16"/>', weiter: '<path d="m9 5 7 7-7 7"/>',
  rad: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-2.8 1.17V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0-1.17-2.8H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.6a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 2.8 1.18l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
};
const svg = (n) => `<svg viewBox="0 0 24 24" aria-hidden="true">${I[n]}</svg>`;
let M = [], T = {}, info = {}, geladen = '';
const S = { tab: 'modelle', q: '', cat: '', grp: '', f: {}, liste: false, n: 48, blatt: false, offen: null, bild: 0, teile: null, tq: '', tg: '', wahl: new Set(), sup: true, sort: 'name', fach: '' };
try { S.liste = localStorage.pvListe === '1'; S.sort = ['neu', 'alt'].includes(localStorage.pvSort) ? localStorage.pvSort : 'name'; } catch { /* privater Modus */ }
const breit = () => innerWidth >= 820;
const mm = (i) => M.find((m) => m.i === i);
const zahl = (n, a, b) => `${n.toLocaleString('de-DE')} ${n === 1 ? a : b}`;
const gr = (b) => b >= 1e9 ? (b / 1e9).toFixed(1).replace('.', ',') + ' GB' : b >= 1e6 ? Math.round(b / 1e6) + ' MB' : 'unter 1 MB';
const mass = (d) => d ? d.map((x) => Math.max(1, Math.round(x))).join(' × ') + ' mm' : '';
const ort = (m) => m.c === '?' ? 'Noch nicht einsortiert' : m.g && m.g !== 'Sonstiges' ? m.g : m.c;

async function api(pfad, daten, extra) {
  const r = await fetch(pfad, daten === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(daten), ...extra });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.fehler || 'Der Server antwortet nicht richtig');
  return j;
}

// ---------- Suche
const formen = (w) => { const s = SYN.find((l) => l.some((x) => x === w || x + 's' === w || x + 'e' === w)); return s ? [...new Set([w, ...s])] : [w]; };
const worte = (q) => norm(q).split(/[\s\-_/,]+/).filter(Boolean).map(formen);
const drin = (t, W) => W.some((w) => w.length > 1 ? t.includes(w) : t.split(/[^a-z0-9]+/).includes(w));
function vorbereiten() {
  for (const m of M) m.such = norm([m.n, m.c, m.g, m.by, m.t.join(' '), m.o, m.d].join(' '));
  const rang = (m) => (REIHE.indexOf(m.c) + 1) || 9;
  M.sort((a, b) => rang(a) - rang(b) || a.n.localeCompare(b.n, 'de', { numeric: true }));
}
const fig = (p) => p[3] === 'Ohne Unterordner' ? '' : p[3];
const teilText = (p) => p.such ??= norm([p[1], p[2], p[3]].join(' '));
function treffer() {
  const W = worte(S.q), an = Object.keys(S.f).filter((k) => S.f[k]), pr = an.filter((k) => DRUCK[k]);
  const passt = (m) => m.c !== '?' && (!pr.length || pr.includes(m.d)) && (!S.f.sup || m.s) && (!S.f.uns || m.u)
    && (!S.f.sli || m.x.some((x) => ['Lychee', 'Chitubox', '3MF'].includes(x[0]))) && (S.f.done === S.f.open || (S.f.done ? m.k : !m.k)) && W.every((w) => drin(m.such, w));
  const L = M.filter(passt), C = S.cat ? L.filter((m) => m.c === S.cat) : L, z = {};
  C.forEach((m) => { z[m.g] = (z[m.g] || 0) + 1; });
  let P = [];
  if (W.length && !an.length && S.q.trim().length > 1) {
    const q = norm(S.q).trim();
    for (const m of M) {
      if (m.p < 2 || (S.cat && m.c !== S.cat) || (S.grp && m.g !== S.grp)) continue;
      for (const p of T[m.i] || []) {
        const e = teilText(p);
        if (W.every((w) => drin(e, w) || drin(m.such, w)) && W.some((w) => drin(e, w) && !drin(m.such, w))) P.push([m, p, e.includes(q) ? 0 : 1]);
      }
    }
    P.sort((a, b) => a[2] - b[2]);
  }
  const alle = S.grp ? C.filter((m) => m.g === S.grp) : C;
  if (S.sort !== 'name') alle.sort((a, b) => S.sort === 'neu' ? b.ab - a.ab : a.ab - b.ab);
  return { alle, gruppen: z, P, an };
}
const tag = (s) => {
  const d = new Date(s * 1000), H = new Date(), G = new Date(H.getFullYear(), H.getMonth(), H.getDate() - 1);
  return !s ? 'Unbekannt' : d.toDateString() === H.toDateString() ? 'Heute' : d.toDateString() === G.toDateString() ? 'Gestern' : d.toLocaleDateString('de-DE', { day: 'numeric', month: 'long', year: 'numeric' });
};
function kacheln(L) {
  let zuletzt = '';
  return L.map((m) => {
    const t = S.sort === 'name' ? '' : tag(m.ab), k = t !== zuletzt ? `<h2 class="tag">${t}</h2>` : '';
    zuletzt = t; return k + (S.liste ? reihe : kachel)(m);
  }).join('');
}

// ---------- Bilder
const img = (u, a = '') => `<img data-src="${h(u)}" alt="${h(a)}" loading="lazy" decoding="async">`;
const fb = (f) => `bild/${f}.webp`;
function bild(m) {
  if (m.eigen) return `<span class="b">${img(`eigen/${m.i}.webp?${m.eigen}`)}`;
  const c = m.cv ? [m.cv] : m.std;
  if (!c.length) return `<span class="b"><span class="leer">Kein Bild möglich</span>`;
  return c.length < 4 ? `<span class="b">${img(fb(c[0]))}` : `<span class="b vier">${c.map((f) => `<span>${img(fb(f))}</span>`).join('')}`;
}
const versuche = new WeakMap();
const seher = new IntersectionObserver((L) => L.forEach((e) => { if (e.isIntersecting) { seher.unobserve(e.target); laden(e.target); } }), { rootMargin: '300px' });
function laden(el) {
  if (!el.isConnected) return;
  const n = (versuche.get(el) || 0) + 1; versuche.set(el, n);
  const u = el.dataset.src;
  el.onload = () => el.classList.add('da');
  el.onerror = async () => {
    // 503 heißt: wird gerade gezeichnet. 404 heißt: geht nicht.
    const r = await fetch(u).catch(() => null);
    if (r?.ok) return laden(el);
    if (r?.status === 404 || n > 40) { el.replaceWith(Object.assign(document.createElement('span'), { className: 'leer', textContent: 'Kein Bild möglich' })); return; }
    setTimeout(() => laden(el), Math.min(3000 + n * 1000, 12000));
  };
  el.src = u + (n > 1 ? (u.includes('?') ? '&' : '?') + 'v=' + n : '');
}
const bilder = (w) => w.querySelectorAll('img[data-src]:not([src])').forEach((e) => seher.observe(e));

// ---------- Bausteine
const knopf = (a, inh, c = '', d = {}, an) => `<button class="${c}" data-a="${a}"${Object.entries(d).map(([k, v]) => ` data-${k}="${h(v)}"`).join('')}${an === undefined ? '' : ` aria-pressed="${!!an}"`}>${inh}</button>`;
const FILTER = [['Druckart', [['SLA', DRUCK.SLA], ['FDM', DRUCK.FDM]]], ['Im Ordner enthalten', [['sup', 'Mit Stützen'], ['uns', 'Ohne Stützen'], ['sli', 'Slicer-Projekt']]], ['Stand', [['done', 'Gedruckt'], ['open', 'Noch nicht gedruckt']]]];
const TABS = () => { const o = M.filter((m) => m.c === '?').length; return [['modelle', 'Modelle', M.length - o, 'kacheln'], ['merk', 'Merkliste', M.filter((m) => m.w).length, 'merk'], ['neu', 'Neu', laufend(), 'neu'], ['klaeren', 'Zu klären', o + stoerungen().length, 'frage']]; };
const kopf = (titel) => `<div class="titel"><h1>${titel}</h1>${knopf('einst', svg('rad'), 'eck nurschmal')}</div>`;
const kachel = (m) => `<button class="kachel" data-a="auf" data-i="${m.i}">${bild(m)}${m.k ? '<span class="marke">Gedruckt</span>' : ''}</span><div><h3>${h(m.n)}</h3><small>${h(S.cat ? [m.d, zahl(m.f, 'Datei', 'Dateien')].filter(Boolean).join(' · ') : [ort(m), m.d].filter(Boolean).join(' · '))}</small></div></button>`;
const reihe = (m) => `<button class="reihe" data-a="auf" data-i="${m.i}">${bild(m)}</span><div><h3>${h(m.n)}</h3><small>${h([ort(m), m.by, zahl(m.f, 'Datei', 'Dateien'), m.d].filter(Boolean).join(' · '))}</small></div></button>`;

function seite() {
  return `<nav class="seite" aria-label="Bereiche"><div class="marke">PrintVault</div><div class="block">${TABS().map((t) => knopf('tab', `<span>${t[1]}</span><span>${t[2]}</span>`, 'nav', { t: t[0] }, S.tab === t[0])).join('')}${knopf('einst', '<span>Einstellungen</span>', 'nav', {}, S.tab === 'einst')}</div>
${S.tab === 'modelle' ? FILTER.map(([n, l]) => `<div class="block"><small>${n}</small>${l.map(([k, b]) => knopf('filter', `<i></i>${b}`, 'haken', { k }, S.f[k])).join('')}</div>`).join('') : ''}
<div class="block"><small id="lauf"></small></div></nav>`;
}

function modelleSeite() {
  const an = Object.values(S.f).some(Boolean);
  const cats = [...new Set([...REIHE, ...M.map((m) => m.c)])].filter((c) => c !== '?' && M.some((m) => m.c === c));
  return `<header class="kopf"><div class="zeile"><label class="suche">${svg('such')}<input type="search" id="q" value="${h(S.q)}" placeholder="Modell oder Teil suchen" aria-label="Modell oder Teil suchen" autocomplete="off" enterkeyhint="search"></label>
${knopf('blatt', svg('filter'), 'eck nurschmal' + (an ? ' an' : ''))}${knopf('einst', svg('rad'), 'eck nurschmal')}</div>
<div class="leiste">${['', ...cats].map((c) => knopf('cat', h(c || 'Alle'), 'reiter', { c }, S.cat === c)).join('')}</div></header><main class="roll" id="roll"></main>`;
}
function ergebnis() {
  const r = treffer(), el = $('#roll'); if (!el) return;
  const G = Object.keys(r.gruppen).sort((a, b) => (a === 'Sonstiges') - (b === 'Sonstiges') || r.gruppen[b] - r.gruppen[a]), kurz = breit() ? 6 : 4, je = new Map();
  r.P.forEach(([m]) => je.set(m, (je.get(m) || 0) + 1));
  el.innerHTML = `${S.cat && G.length > 1 ? `<div class="chips">${G.map((g) => knopf('grp', `${h(g)} <span>${r.gruppen[g]}</span>`, 'chip', { g }, S.grp === g)).join('')}</div>` : ''}
${info.gesperrt?.length && !S.q && !S.cat ? `<p class="hinweis">${zahl(info.gesperrt.length, 'Ordner ist', 'Ordner sind')} für PrintVault nicht lesbar.</p>` : ''}
${r.P.length ? `<div class="stand"><span>${zahl(r.P.length, 'Einzelteil', 'Einzelteile')}</span></div><div class="liste">${r.P.slice(0, kurz).map(([m, p]) => `<button class="reihe" data-a="teil-auf" data-i="${m.i}" data-p="${p[0]}"><span class="b">${teilBild(p)}</span><div><h3>${h(p[1])}</h3><small>${h([fig(p), mass(p[5]), m.n].filter(Boolean).join(' · '))}</small></div></button>`).join('')}
${r.P.length > kurz ? [...je].slice(0, 4).map(([m, n]) => knopf('teile', `${n} in „${h(m.n)}“ zeigen`, 'breit', { i: m.i, q: S.q })).join('') : ''}</div>` : ''}
<div class="stand"><span aria-live="polite">${zahl(r.alle.length, 'Modell', 'Modelle')}</span>${r.an.length || S.q ? knopf('leer', 'Filter löschen', 'link') : ''}<select class="sort" id="sort" aria-label="Sortieren">${[['name', 'Nach Name'], ['neu', 'Neueste zuerst'], ['alt', 'Älteste zuerst']].map(([k, b]) => `<option value="${k}"${S.sort === k ? ' selected' : ''}>${b}</option>`).join('')}</select>${knopf('ansicht', svg(S.liste ? 'kacheln' : 'liste'), 'sicht').replace('<button', `<button aria-label="${S.liste ? 'Als Kacheln zeigen' : 'Als Liste zeigen'}"`)}</div>
${!r.alle.length && !r.P.length ? `<div class="inhalt"><h2>${M.length ? 'Nichts gefunden' : 'Noch keine Modelle'}</h2><p>${M.length ? 'Versuch ein kürzeres Wort oder lösche die Filter.' : info.liest ? 'Die Ordner werden gerade zum ersten Mal eingelesen. Das dauert ein paar Minuten.' : 'Im eingebundenen Ordner liegen keine Dateien, oder PrintVault darf ihn nicht lesen.'}</p></div>` : ''}
<div class="${S.liste ? 'liste' : 'kacheln'}">${kacheln(r.alle.slice(0, S.n))}</div>
${r.alle.length > S.n ? `<div class="zeile" style="padding-bottom:28px">${knopf('mehr', 'Mehr anzeigen', 'breit')}</div>` : ''}`;
  bilder(el);
}
const zeichenbar = (p) => ['STL', 'OBJ', '3MF', 'STEP', 'STP', 'CTB', 'GOO'].includes(p[4][0][1]);
const teilBild = (p) => zeichenbar(p) ? img(fb(p[0])) : `<span class="leer">${h(p[4][0][1])}</span>`;

function merkSeite() {
  const L = M.filter((m) => m.w);
  return `<main class="roll" id="roll"><div class="inhalt">${kopf('Als Nächstes drucken')}${L.length ? '' : '<p>Hier landet, was du drucken willst. Öffne ein Modell und tippe auf „Will ich drucken“.</p>'}</div><div class="liste">${L.map(reihe).join('')}</div></main>`;
}
// Vorschläge können in der Adresse stecken: #vorschlag=<base64url von deflate-raw von [[Ordner, Name, Bereich, Art, Begründung]]>
let post = [];
async function postLesen() {
  const k = location.hash.match(/^#vorschlag=([\w-]+)$/)?.[1]; if (!k) return;
  history.replaceState(null, '', location.pathname);
  try {
    const roh = Uint8Array.from(atob(k.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
    const L = JSON.parse(await new Response(new Blob([roh]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text());
    post = L.filter((x) => Array.isArray(x) && x.length === 5 && x.every((t) => typeof t === 'string'));
    Object.assign(S, { tab: 'klaeren', offen: null, teile: null, blatt: false, fach: '' });
    if (M.length) malen();
  } catch { sag('Der Link ist unvollständig'); }
}
addEventListener('hashchange', postLesen);
const istSicher = (m) => m.c === '?' && !m.dp && m.v && !m.vt.startsWith('Unsicher');
// Was noch unsortiert ist, bekommt den ganzen Vorschlag. Schon Einsortiertes bekommt nur den Namen, und die Art nur im selben Bereich.
const nurZeichen = (t) => norm(t).replace(/[^a-z0-9]/g, '');
const offenePost = () => post.map(([o, n, c, g, vt]) => {
  const m = M.find((x) => x.o === o); if (!m) return null;
  const neu = {};
  if (n !== m.n && nurZeichen(m.n) === nurZeichen(o.split('/').pop())) neu.n = n;
  if (m.c === '?') { if (!m.v) Object.assign(neu, { v: [c, g], vt }); } else if (m.c === c && m.g === 'Sonstiges' && g !== 'Sonstiges' && !vt.startsWith('Unsicher')) neu.g = g;
  return Object.keys(neu).length ? [m, neu] : null;
}).filter(Boolean);
const hin = (t) => `<p class="hinweis" style="margin:0">${t}</p>`;
const auftraege = () => info.telegram?.auftraege || [];
const laufend = () => auftraege().filter((a) => !['fertig', 'fehler'].includes(a.zustand)).length + (info.eingang?.laeuft ? 1 : 0);
// Was nicht von selbst weitergeht: [Text, Reiter, Fach in den Einstellungen]
function stoerungen() {
  const t = info.telegram || {}, k = info.ki || {}, n = info.eingang?.fehler?.length, d = auftraege().filter((a) => a.zustand === 'fehler').length, L = [];
  if (n) L.push([`${zahl(n, 'Archiv ließ', 'Archive ließen')} sich nicht entpacken`, 'neu', '']);
  if (d) L.push([`${zahl(d, 'Download', 'Downloads')} aus Telegram fehlgeschlagen`, 'neu', '']);
  if (['code', 'passwort'].includes(t.schritt)) L.push([`Telegram wartet noch auf ${t.schritt === 'code' ? 'den Code' : 'dein Passwort'}`, 'einst', 'telegram']);
  else if (t.an && t.hinweis) L.push([t.hinweis, 'einst', 'telegram']);
  if (k.an && k.hinweis) L.push([k.hinweis, 'einst', 'ki']);
  return L;
}
const NICHT_VERBUNDEN = 'Der Eingang ist noch nicht verbunden. Neue Dateien erscheinen erst nach „Ordner neu einlesen“ in den Einstellungen, Archive werden nicht entpackt.';
function neuSeite() {
  return `<main class="roll" id="roll"><div class="inhalt">${kopf('Neu')}
${info.eingang?.an ? knopf('dazu', 'Dateien hinzufügen', 'breit ak') : hin(NICHT_VERBUNDEN)}
<div id="hoch" aria-live="polite"></div><div id="neulauf" class="stapel">${neuLauf()}</div><div id="neulisten" class="inhalt-teil">${neuListen()}</div></div></main>`;
}
function neuLauf() {
  const E = info.eingang || {}, t = info.telegram || {};
  const wort = (a) => a.grund ? (a.zustand === 'fehler' ? 'Nicht geladen: ' : a.zustand === 'geladen' ? 'Nicht entpackt: ' : 'Unterbrochen, neuer Versuch folgt: ') + a.grund
    : { wartet: 'In der Warteschlange', laedt: `${Math.floor(a.da / (a.von || 1) * 100)} % von ${gr(a.von)}`, ablegen: 'Wird abgelegt', geladen: 'Wird entpackt', fertig: 'Liegt im Eingang' }[a.zustand];
  return `${E.laeuft ? hin(`Wird gerade entpackt: ${h(E.laeuft)}`) : ''}
${E.fehler?.length ? `<h2>Nicht entpackt</h2>${E.fehler.map(([n, g]) => hin(`<b>${h(n)}</b><br>${h(g)}`)).join('')}` : ''}
${t.an && t.schritt === 'an' ? `<div class="titel"><h2>Aus Telegram</h2>${t.link ? `<a class="link" href="${h(t.link)}" target="_blank" rel="noopener noreferrer">Kanal öffnen</a>` : ''}</div>
${t.offline ? hin('Telegram ist gerade nicht erreichbar. PrintVault versucht es weiter.') : ''}
${auftraege().map((a) => `<div class="auftrag"><h3>${h(a.name)}</h3><small>${h(wort(a))}</small>${a.zustand === 'laedt' ? `<progress max="1" value="${a.da / (a.von || 1)}"></progress>` : ''}${a.zustand === 'fehler' ? `<div class="umbruch">${knopf('tg', 'Erneut versuchen', 'link', { was: 'nochmal', nr: a.nr })}${knopf('tg', 'Verwerfen', 'link', { was: 'weg', nr: a.nr })}</div>` : ''}</div>`).join('') || '<p class="mu">Leite einen Beitrag an deinen Kanal „PrintVault“ weiter, dann erscheint er hier.</p>'}` : ''}`;
}
function neuListen() {
  const seit = Date.now() / 1000 - 14 * 86400, A = M.filter((m) => m.a > seit).sort((a, b) => b.a - a.a).slice(0, 8);
  const Z = M.filter((m) => m.ki).sort((a, b) => b.ki - a.ki).slice(0, 8);
  return `${A.length ? `<div><h2>Automatisch einsortiert</h2><small>Stimmt etwas nicht, öffne es und ändere die Einordnung. Daraus lernt PrintVault.</small><div class="liste" style="padding:0">${A.map(reihe).join('')}</div></div>` : ''}
${Z.length ? `<div><h2>Zuletzt benannt</h2><div class="liste" style="padding:0">${Z.map((m) => `<button class="reihe" data-a="auf" data-i="${m.i}">${bild(m)}</span><div><h3>${h(m.n)}</h3><small>${h(original(m))}</small></div></button>`).join('')}</div></div>` : ''}
${M.length ? knopf('neueste', 'Alle Modelle, neueste zuerst', 'breit') : ''}`;
}
// Nur anfassen, was sich geändert hat, sonst flackern die Bilder
const stand = new WeakMap();
function auffrischen(id, text) {
  const e = $(id), a = document.activeElement; if (!e || stand.get(e) === text || (a?.matches('input,select') && e.contains(a))) return;
  stand.set(e, text); e.innerHTML = text; bilder(e);
}
const TEILE = { '#neulauf': () => neuLauf(), '#neulisten': () => neuListen(), '#telegram': () => telegramTeil(), '#ki': () => kiTeil(), '#ordner': () => ordnerTeil(), '#doppelte': () => doppeltTeil(), '#faecher': () => faecher() };
function neuMalen() { auffrischen('#neulauf', neuLauf()); auffrischen('#neulisten', neuListen()); }
// Telegram: Anmeldung und laufende Downloads. Eingaben bleiben in TG.f, damit sie beim Wechsel in die Telegram-App nicht verloren gehen
const TG = { f: {}, warten: false };
const tgFeld = (k, name, art) => `<label class="feld">${name}<input data-tg="${k}" value="${h(TG.f[k] || '')}" autocapitalize="off" autocorrect="off" spellcheck="false" ${art}></label>`;
function telegramTeil() {
  const t = info.telegram || {}; if (!t.an) return hin('Dafür muss zuerst der Eingang verbunden sein.');
  const tat = (was, text, art = 'breit ak') => knopf('tg', TG.warten ? 'Einen Moment …' : text, art, { was });
  const mit = (x) => (t.hinweis ? hin(h(t.hinweis)) : '') + x;
  if (t.schritt === 'code') return mit(`${tgFeld('code', 'Code', 'inputmode="numeric" autocomplete="one-time-code"')}${tat('anmelden', 'Anmelden')}${tat('abbrechen', 'Abbrechen', 'breit rand')}`);
  if (t.schritt === 'passwort') return mit(`${tgFeld('passwort', 'Telegram-Passwort', 'type="password" autocomplete="off"')}${tat('passwort', 'Anmelden')}${tat('abbrechen', 'Abbrechen', 'breit rand')}`);
  if (t.schritt !== 'an') {
    return mit(`<p class="mu">Danach leitest du Beiträge in Telegram an deinen eigenen Kanal „PrintVault“ weiter, und die Dateien landen im Eingang. Den Kanal legt PrintVault selbst an.</p>
<ol class="mu"><li>Öffne <a href="https://my.telegram.org/apps" target="_blank" rel="noopener noreferrer">my.telegram.org</a> und melde dich mit deiner Nummer an. Der Code kommt in die Telegram-App.</li><li>Wähle „API development tools“. Bei „App title“ und „Short name“ genügt „printvault“, bei „Platform“ passt „Other“. Der Rest kann leer bleiben.</li><li>Kopiere „App api_id“ und „App api_hash“ hierher.</li></ol>
${tgFeld('api_id', 'api_id', 'inputmode="numeric" autocomplete="off"')}${tgFeld('api_hash', 'api_hash', 'autocomplete="off"')}${tgFeld('telefon', 'Telefonnummer deines Telegram-Kontos', 'type="tel" autocomplete="tel" placeholder="+49 …"')}
${tat('code', 'Code anfordern')}<small>Die Anmeldung gibt Zugriff auf dein ganzes Telegram-Konto. Sie bleibt auf diesem Server, und PrintVault liest nur den einen Kanal.</small>`);
  }
  return mit(`<p class="mu">${t.offline ? 'Telegram ist gerade nicht erreichbar. PrintVault versucht es weiter.' : 'Verbunden. Was du an deinen Kanal „PrintVault“ weiterleitest, lädt PrintVault herunter. Den Fortschritt siehst du unter „Neu“.'}</p>
${t.link ? `<a class="breit" href="${h(t.link)}" target="_blank" rel="noopener noreferrer">Kanal öffnen</a>` : ''}${t.hinweis ? tat('kanal', 'Kanal neu anlegen') : ''}${knopf('tg-weg', TG.weg ? 'Wirklich trennen' : 'Telegram trennen', 'breit rand')}`);
}
function telegramMalen() { auffrischen('#telegram', telegramTeil()); neuMalen(); }
async function telegramTun(was, d = {}) {
  if (TG.warten) return;
  document.activeElement?.blur?.(); TG.warten = true; telegramMalen();
  try {
    info.telegram = await api(`api/telegram/${was}`, d);
    delete TG.f.code; delete TG.f.passwort;
    if (info.telegram.schritt === 'an') TG.f = {};
  } finally { TG.warten = false; TG.weg = false; telegramMalen(); }
  clearTimeout(takt.u); takt.u = setTimeout(takt, 3000);
}
// Namen und Stichwörter von Claude. Der Schlüssel wird nur hingeschickt und nie wieder angezeigt
const KI = { key: '', warten: false };
const geld = (d) => d < .01 ? 'unter 1 Cent' : d.toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' $';
function kiTeil() {
  const k = info.ki || {}, mit = (x) => (k.hinweis ? hin(h(k.hinweis)) : '') + x;
  const tat = (was, text, art = 'breit ak', d = {}) => knopf('ki', KI.warten ? 'Einen Moment …' : text, art, { was, ...d });
  if (!k.an) {
    return mit(`<p class="mu">Claude schaut sich Vorschaubilder und Dateinamen an und vergibt Namen und Stichwörter. Der Originalname bleibt daneben stehen.</p>
<ol class="mu"><li>Öffne <a href="https://platform.claude.com/settings/keys" target="_blank" rel="noopener noreferrer">platform.claude.com</a> und lade dort unter „Billing“ Guthaben auf. Es ist von deinem Claude-Abo getrennt.</li><li>Lege unter „API keys“ einen Schlüssel an und kopiere ihn hierher.</li></ol>
<label class="feld">API-Schlüssel<input id="kikey" type="password" value="${h(KI.key)}" placeholder="sk-ant-…" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false"></label>
${tat('schluessel', 'Schlüssel prüfen und speichern')}<small>Der Schlüssel bleibt auf diesem Server. An Anthropic gehen nur kleine Vorschaubilder sowie Ordner- und Dateinamen, keine 3D-Dateien und keine eigenen Fotos. Dort können sie bis zu 30 Tage gespeichert bleiben. „Eigene Figuren“ werden ganz ausgelassen.</small>`);
  }
  const preis = k.schaetzung.find(([m]) => m === k.modell)[1], laeuft = k.alle && k.offen > k.pech || k.probe || k.reihe.length;
  return mit(`${laeuft && !k.hinweis ? `<p class="mu">${k.alle ? `Läuft, noch ${zahl(k.offen, 'Modell', 'Modelle')}.` : k.probe ? `Probelauf, noch ${k.probe}.` : 'Läuft.'}</p>` : ''}
${!laeuft && k.offen ? `<p class="mu">${zahl(k.offen, 'Modell hat', 'Modelle haben')} noch keinen Namen von Claude.${k.pech ? ` Bei ${k.pech} hat es nicht geklappt.` : ''}</p>` : ''}
${laeuft ? tat('stopp', 'Anhalten', 'breit rand') : k.offen ? `${k.offen > 10 ? tat('probe', 'Mit 10 Modellen ausprobieren', k.anzahl ? 'breit rand' : 'breit ak') : ''}${tat('alle', `Alle ${k.offen} benennen (geschätzt ${geld(preis)})`, k.anzahl || k.offen <= 10 ? 'breit ak' : 'breit rand')}` : '<p class="mu">Alle Modelle sind benannt.</p>'}
${knopf('ki', '<i></i>Neue Modelle automatisch benennen', 'haken', { was: 'auto' }, k.auto)}
<label class="feld">Genauigkeit<select id="kimodell">${[['claude-opus-5-6', 'Genau (Claude Opus 5.6)'], ['claude-sonnet-5-6', 'Mittel (Claude Sonnet 5.6)'], ['claude-haiku-5-5', 'Günstig (Claude Haiku 5.5)']].map(([m, t]) => `<option value="${m}"${m === k.modell ? ' selected' : ''}>${t}</option>`).join('')}</select></label>
<small>${k.anzahl ? `Bisher ${zahl(k.anzahl, 'Anfrage', 'Anfragen')}, zusammen etwa ${geld(k.kosten)}.` : 'Noch keine Kosten.'}</small>
${knopf('ki-weg', KI.weg ? 'Schlüssel wirklich löschen' : 'Schlüssel löschen', 'breit rand')}`);
}
const original = (m) => m.o.split('/').pop();
function kiMalen() { auffrischen('#ki', kiTeil()); neuMalen(); }
async function kiTun(was, d = {}) {
  if (KI.warten) return;
  document.activeElement?.blur?.(); KI.warten = true; kiMalen();
  try {
    info.ki = await api(`api/ki/${was}`, d);
    if (was === 'schluessel') KI.key = '';
  } finally { KI.warten = false; KI.weg = false; kiMalen(); }
  clearTimeout(takt.u); takt.u = setTimeout(takt, 3000);
}
let hoch = false, wahl;
async function hochladen(D) {
  if (hoch || !D.length) return;
  // Mehrere lose Dateien gehören zusammen in einen Ordner, Archive bleiben für sich
  const lose = D.filter((f) => !/\.(zip|rar|7z|[rz]\d\d|\d{3})$/i.test(f.name)), fehler = [];
  let ordner = '';
  if (lose.length > 1) ordner = lose[0].name.replace(/\.[^.]+$/, '').replace(/[\s_-]*(\d+|[a-z])$/i, '') || 'Neue Dateien';
  hoch = true;
  const alle = D.reduce((s, f) => s + f.size, 0) || 1; let da = 0;
  const zeig = (n, x) => { const e = $('#hoch'); if (e) e.innerHTML = `<p class="hinweis" style="margin:0">${n} von ${D.length} wird übertragen, ${Math.floor((da + x) / alle * 100)} % <progress max="1" value="${(da + x) / alle}"></progress></p>`; };
  const warnen = (e) => e.preventDefault(); addEventListener('beforeunload', warnen);
  for (const [n, f] of D.entries()) {
    zeig(n + 1, 0);
    try {
      await new Promise((ja, nein) => {
        const x = new XMLHttpRequest(); x.open('POST', 'api/hochladen');
        x.setRequestHeader('Content-Type', 'application/octet-stream'); x.setRequestHeader('X-Printvault', '1'); x.setRequestHeader('X-Name', encodeURIComponent(f.name));
        if (ordner && lose.includes(f)) x.setRequestHeader('X-Ordner', encodeURIComponent(ordner));
        x.upload.onprogress = (e) => zeig(n + 1, e.loaded);
        x.onload = () => { if (x.status === 200) return ja(); let t = ''; try { t = JSON.parse(x.responseText).fehler; } catch { /* kein JSON */ } nein(new Error(t || 'Der Server hat abgelehnt')); };
        x.onerror = () => nein(new Error('Verbindung unterbrochen')); x.send(f);
      });
    } catch (e) { fehler.push(`${f.name}: ${e.message}`); }
    da += f.size;
  }
  removeEventListener('beforeunload', warnen); hoch = false;
  const e = $('#hoch'); if (e) e.innerHTML = fehler.length ? fehler.map((t) => `<p class="hinweis warn" style="margin:0">${h(t)}</p>`).join('') : '<p class="hinweis" style="margin:0">Angekommen. In etwa einer Minute ist alles eingelesen.</p>';
  warten = Date.now() + 180000; takt();
}
let warten = 0;
function vergleich(m) {
  const { von, da, neu, wo, orte } = m.dp, alle = da === von;
  const L = wo.map(([i, n]) => [mm(i), n]).filter(([x]) => x);
  return `<div class="vergleich"><h3 class="warn">${alle ? (von === 1 ? 'Die Datei hast du schon' : `Alle ${von} Dateien hast du schon`) : `${da} von ${von} Dateien hast du schon`}</h3>
${L.map(([x, n]) => `<button class="reihe" data-a="auf" data-i="${x.i}">${bild(x)}</span><div><h3>${h(x.n)}</h3><small>${h([x.c === '?' ? 'Auch neu, noch nicht einsortiert' : ort(x), `${n} von ${von} gleich`].join(' · '))}</small></div></button>`).join('')}
${orte > L.length ? `<small>und ${zahl(orte - L.length, 'weiteres Modell', 'weitere Modelle')}</small>` : ''}
${alle ? '' : `<details><summary>${zahl(von - da, 'Datei ist', 'Dateien sind')} neu</summary><small>${neu.map(h).join('<br>')}${von - da > neu.length ? '<br>…' : ''}</small></details>`}
${m.e && info.eingang?.an ? knopf('doppelt', alle ? 'Ist doppelt, zur Seite legen' : 'Trotzdem zur Seite legen', 'breit rand', { i: m.i }) : ''}</div>`;
}
function karte(m) {
  return `<article class="karte"><button class="vorn" data-a="auf" data-i="${m.i}">${bild(m)}</span><div><h3>${h(m.n)}</h3><small>${h(m.vt || zahl(m.f, 'Datei', 'Dateien'))}</small></div></button><div class="in">
${m.dp ? vergleich(m) : ''}
${m.v ? knopf('ort', 'Stimmt: ' + h(m.v.filter((x) => x !== 'Sonstiges').join(' › ')), 'breit hell', { i: m.i, c: m.v[0], g: m.v[1] || 'Sonstiges' }) : ''}
<div class="zwei">${REIHE.filter((c) => c !== m.v?.[0]).map((c) => knopf('ort', c, 'wahl', { i: m.i, c, g: 'Sonstiges' })).join('')}</div></div></article>`;
}
function klaerenSeite() {
  const L = M.filter((m) => m.c === '?'), sicher = L.filter(istSicher), post = offenePost(), X = stoerungen();
  const G = [['Vermutlich doppelt', L.filter((m) => m.dp)], ['Mit Vorschlag', L.filter((m) => !m.dp && m.v)], ['Ohne Vorschlag', L.filter((m) => !m.dp && !m.v)]].filter(([, l]) => l.length);
  return `<main class="roll" id="roll"><div class="inhalt">${kopf('Zu klären')}<p>${L.length ? 'Tippe an, wohin die Modelle gehören. Die Dateien selbst bleiben, wo sie sind.' : X.length || post.length ? 'Alle Modelle sind einsortiert.' : 'Alles erledigt.'}</p>
${X.map(([t, tab, fach]) => knopf('hin', `<span>${h(t)}</span>${svg('weiter')}`, 'zeiger', { t: tab, f: fach })).join('')}
${post.length ? `<article class="karte"><div class="in"><div class="kopfz"><h2>${zahl(post.length, 'Vorschlag', 'Vorschläge')} im Link</h2><small>Trägt bessere Namen und die passende Einordnung ein. Was noch unsortiert ist, bestätigst du danach selbst.</small></div>${knopf('post', 'Vorschläge eintragen', 'breit ak')}</div></article>` : ''}
${G.map(([t, l]) => `<h2>${t} <span>${l.length}</span></h2>${t === 'Mit Vorschlag' && sicher.length > 1 ? knopf('alle-v', `Alle ${sicher.length} ${sicher.length < l.length ? 'sicheren ' : ''}Vorschläge übernehmen`, 'breit ak') : ''}<div class="karten">${l.map(karte).join('')}</div>`).join('')}</div></main>`;
}

// ---------- Einstellungen
const FAECHER = {
  telegram: ['Telegram', () => { const t = info.telegram || {}; return !t.an ? 'Braucht den Eingang' : t.hinweis && t.schritt !== 'passwort' && t.schritt !== 'code' ? 'Braucht deine Hilfe' : { an: 'Verbunden', code: 'Wartet auf den Code', passwort: 'Wartet auf dein Passwort' }[t.schritt] || 'Nicht verbunden'; }, () => `<div id="telegram" class="stapel weit">${telegramTeil()}</div>`],
  ki: ['Namen und Stichwörter', () => { const k = info.ki || {}; return !k.an ? 'Aus' : k.hinweis ? 'Braucht deine Hilfe' : k.auto ? 'Neue Modelle werden automatisch benannt' : 'Nur auf Wunsch'; }, () => `<div id="ki" class="stapel weit">${kiTeil()}</div>`],
  doppelt: ['Doppeltes im Bestand', () => { const b = info.bestand || {}; return b.sucht ? suchText(b.sucht) : !b.fertig ? 'Noch nicht geprüft' : b.offen ? zahl(b.offen, 'Fund', 'Funde') : 'Nichts offen'; }, () => `<div id="doppelte" class="stapel weit">${doppeltTeil()}</div>`],
  ordner: ['Ordner und Eingang', () => info.eingang?.an ? 'Eingang verbunden' : 'Eingang nicht verbunden', () => `<div id="ordner" class="stapel weit">${ordnerTeil()}</div>`],
};
function ordnerTeil() {
  const Z = info.gesperrt || [];
  return `${info.eingang?.an ? '<p class="mu">Der Eingang ist verbunden. Neue Dateien werden von selbst eingelesen, Archive entpackt.</p>' : hin(NICHT_VERBUNDEN)}
<p class="mu">${zahl(M.length, 'Modell', 'Modelle')} aus ${zahl(info.dateien || 0, 'Datei', 'Dateien')}. ${h(laufText())}</p>
${knopf('neu', 'Ordner neu einlesen', 'breit rand')}
${Z.length ? `<h2>Nicht lesbar</h2>${Z.map((p) => `<div class="pfad">${h(p)}</div>`).join('')}` : ''}`;
}
function einstSeite() {
  const f = FAECHER[S.fach];
  if (f) return `<main class="roll" id="roll"><div class="inhalt schmal"><div class="titel links">${knopf('fach-zu', svg('rueck'), 'rund')}<h1>${f[0]}</h1></div>${f[2]()}</div></main>`;
  return `<main class="roll" id="roll"><div class="inhalt schmal"><h1>Einstellungen</h1><div id="faecher">${faecher()}</div></div></main>`;
}
const faecher = () => Object.entries(FAECHER).map(([k, [n, wie]]) => knopf('hin', `<div><h3>${n}</h3><small>${h(wie())}</small></div>${svg('weiter')}`, 'fach', { t: 'einst', f: k })).join('');
// Doppeltes im Bestand: nur zeigen. Die Liste wird erst geholt, wenn jemand sie aufmacht
const DP = { d: null, von: '', holt: false };
const suchText = ([voll, da, alle]) => `${voll ? 'Große Dateien werden ganz verglichen' : 'Dateien werden verglichen'}, ${Math.floor(da / (alle || 1) * 100)} %`;
async function doppeltHolen(k) {
  if (DP.holt) return;
  DP.holt = true;
  try { DP.d = await api('api/doppelte'); DP.von = k; } catch { /* der nächste Takt versucht es wieder */ } finally { DP.holt = false; }
  einstMalen();
}
function doppeltTeil() {
  const b = info.bestand || {}, k = `${geladen} ${b.fertig}`, lauf = b.sucht ? hin(h(suchText(b.sucht))) : '';
  if (!b.fertig) return lauf || '<p class="mu">Der Vergleich beginnt nach dem Einlesen.</p>';
  if (DP.von !== k) doppeltHolen(k);
  if (!DP.d) return lauf + '<p class="mu">Wird geladen …</p>';
  const { ganz, kopien, teile, passt } = DP.d, weg = new Set(passt), da = (x) => mm(x.a ?? x.i) && (!('b' in x) || mm(x.b));
  const zeile = (m, t) => `<button class="reihe" data-a="auf" data-i="${m.i}">${bild(m)}</span><div><h3>${h(m.n)}</h3><small>${h(t)}</small></div></button>`;
  const fuss = (x) => weg.has(x.k) ? knopf('dp', 'Wieder anzeigen', 'breit rand', { k: x.k }) : knopf('dp', 'Soll so bleiben', 'breit rand', { k: x.k, p: 1 });
  const G = (x) => `<article class="karte"><div class="in vergleich">${zeile(mm(x.a), `${ort(mm(x.a))} · ${gr(x.g)}`)}
<small>${x.da === x.von ? (x.von === 1 ? 'Die Datei steckt auch in' : `Alle ${x.von} Dateien stecken auch in`) : `${x.da} von ${x.von} Dateien stecken auch in`}</small>${zeile(mm(x.b), `${ort(mm(x.b))} · ${zahl(mm(x.b).f, 'Datei', 'Dateien')}`)}${fuss(x)}</div></article>`;
  const K = (x) => `<article class="karte"><div class="in vergleich">${zeile(mm(x.i), `${gr(x.g)} mehrfach`)}
<details><summary>${[x.ordner.length ? zahl(x.ordner.length, 'Ordner', 'Ordner') : '', x.n ? zahl(x.n, 'Datei', 'Dateien') : ''].filter(Boolean).join(' und ')} ansehen</summary>
${x.ordner.map(([a, c, n]) => `<p class="pfad"><b>${h(a || 'Oberster Ordner')}</b><br>${zahl(n, 'Datei', 'Dateien')}, alle auch in<br>${h(c || 'Oberster Ordner')}</p>`).join('')}
${x.dateien.map((L) => { const o = L[0].slice(0, L[0].lastIndexOf('/') + 1); return `<p class="pfad">${L.map((r) => `<b>${h(r.slice(o.length))}</b>`).join('<br>')}${o ? `<br>in ${h(o.slice(0, -1))}` : ''}</p>`; }).join('')}${x.n > x.dateien.length ? '<p class="pfad">…</p>' : ''}</details>${fuss(x)}</div></article>`;
  const auf = (L) => L.filter((x) => da(x) && !weg.has(x.k)), g = auf(ganz), i = auf(kopien), zu = [...ganz, ...kopien].filter((x) => da(x) && weg.has(x.k));
  const T3 = teile.map(([ms, n, b]) => [ms.map(mm).filter(Boolean), n, b]).filter(([ms]) => ms.length);
  return `${lauf}<p class="mu">Verglichen wird der Inhalt, nicht der Name. Hier wird nur angezeigt, an deinen Dateien ändert PrintVault nichts.</p>
${g.length || i.length ? '' : hin('Nichts Doppeltes offen.')}
${g.length ? `<h2>Ganze Modelle <span>${g.length}</span></h2>${g.map(G).join('')}` : ''}
${i.length ? `<h2>Kopien im selben Modell <span>${i.length}</span></h2>${i.map(K).join('')}` : ''}
${T3.length ? `<details class="mehr"><summary>Gemeinsame Teile (${T3.reduce((s, x) => s + x[1], 0)})</summary><p class="mu">Gleiche Dateien, die zu mehreren Bausätzen oder Varianten gehören. Das ist meistens Absicht, ohne sie wäre ein Bausatz unvollständig.</p>
${T3.slice(0, 40).map(([ms, n, b]) => `<p class="pfad"><b>${zahl(n, 'Teil', 'Teile')}, ${gr(b)}</b><br>${ms.slice(0, 6).map((m) => h(m.n)).join('<br>')}${ms.length > 6 ? `<br>und ${ms.length - 6} weitere` : ''}</p>`).join('')}</details>` : ''}
${zu.length ? `<details class="mehr"><summary>Soll so bleiben (${zu.length})</summary>${zu.map((x) => 'b' in x ? G(x) : K(x)).join('')}</details>` : ''}`;
}
function einstMalen() { auffrischen('#doppelte', doppeltTeil()); auffrischen('#ordner', ordnerTeil()); auffrischen('#faecher', faecher()); }

function detail() {
  const m = mm(S.offen); if (!m) return '';
  const G = [...new Set([...REIHE.map((c) => c + '/Sonstiges'), ...M.filter((x) => x.c !== '?').map((x) => x.c + '/' + x.g)])].sort((a, b) => a.localeCompare(b, 'de'));
  const B = [...new Set([...m.img, ...m.std, ...(m.cv ? [m.cv] : [])])], w = S.bild, ist = m.cv || (m.eigen ? 0 : m.std.length < 4 ? m.std[0] : 0);
  const eins = m.p === 1 && T[m.i]?.[0], url = (e) => new URL(`laden/${e[0]}/${encodeURIComponent('modell.' + e[1].toLowerCase())}`, location.href).href;
  const bambu = eins && eins[4].find((e) => ['3MF', 'STL', 'STEP'].includes(e[1]));
  return `<section class="detail" aria-label="Modell"><div class="gross">${w ? `<span class="b">${img(fb(w))}` : bild(m)}</span>${knopf('zu', svg('rueck'), 'rund')}</div>
${B.length > 1 ? `<div class="minis">${B.slice(0, 12).map((f) => knopf('bild', `<span class="b">${img(fb(f))}</span>`, '', { f }, f === (w || ist))).join('')}</div>` : ''}
<div class="in"><div class="umbruch">${w && w !== ist ? knopf('cover', 'Als Vorschaubild nehmen', 'chip', { f: w }) : ''}${knopf('foto', 'Eigenes Foto', 'chip')}${m.eigen || m.cv ? knopf('cover', 'Bild zurücksetzen', 'chip', { f: '' }) : ''}</div>
<div class="stapel" style="gap:4px"><h1>${h(m.n)}</h1><div class="mu">${h([m.c === '?' ? 'Noch nicht einsortiert' : m.c, m.g === 'Sonstiges' ? '' : m.g, m.by].filter(Boolean).join(' · '))}</div></div>
<div class="zwei">${knopf('w', 'Will ich drucken', 'breit', {}, m.w)}${knopf('k', 'Gedruckt', 'breit', {}, m.k)}</div>
<div class="stapel">${m.p > 1 ? knopf('teile', `Einzelne Teile auswählen (${m.p})`, 'breit ak', { i: m.i, q: '' }) : ''}
${bambu && breit() && m.d !== 'SLA' ? `<a class="breit ak" href="bambustudio://open?file=${encodeURIComponent(url(bambu))}">In Bambu Studio öffnen</a>` : ''}
${knopf('alles', `Alles laden (${gr(m.b)})`, 'breit rand')}</div>
<div class="stapel"><h2>Dateien</h2><div>${h(m.x.map((x) => `${x[1]} ${x[0] === 'Bilder' && x[1] === 1 ? 'Bild' : x[0]}`).join(' · '))}</div>
<div>${m.s && m.u ? 'Mit und ohne Stützen vorhanden' : m.s ? 'Mit Stützen vorhanden' : m.u ? 'Ohne Stützen' : 'Keine Angabe zu Stützen'}</div>${m.ab ? `<div>Hinzugefügt: ${tag(m.ab)}</div>` : ''}</div>
<div class="stapel"><h2>Originalname</h2><div class="original">${h(original(m))}</div><div class="pfad">${h(m.o)}</div></div>
${[m.g === 'Sonstiges' ? '' : m.g, m.by, ...m.t].some(Boolean) ? `<div class="stapel"><h2>Ähnliches finden</h2><div class="umbruch">${[m.g === 'Sonstiges' ? '' : m.g, m.by, ...m.t].filter(Boolean).map((t) => knopf('stich', h(t), 'chip', { t })).join('')}</div></div>` : ''}
<div class="stapel"><h2>Ändern</h2><label class="feld">Name<input data-f="n" value="${h(m.n)}" maxlength="200"></label>
${m.n !== m.on || info.ki?.an ? `<div class="umbruch">${m.n !== m.on ? knopf('on', 'Originalnamen verwenden', 'chip') : ''}${info.ki?.an ? knopf('ki-eins', info.ki.jetzt === m.i || info.ki.reihe.includes(m.i) ? 'Claude überlegt …' : m.ki ? 'Neu benennen lassen' : 'Von Claude benennen lassen', 'chip') : ''}</div>` : ''}
<label class="feld">Einordnung<select data-f="ort">${m.c === '?' ? '<option value="">Bitte wählen</option>' : ''}${G.map((g) => `<option value="${h(g)}"${g === m.c + '/' + m.g ? ' selected' : ''}>${h(g.replace('/', ' › '))}</option>`).join('')}</select></label>
<label class="feld">Stichwörter, mit Komma getrennt<input data-f="t" value="${h(m.t.join(', '))}" maxlength="500"></label>
<div class="zwei">${['SLA', 'FDM'].map((d) => knopf('d', DRUCK[d], 'wahl', { d }, m.d === d)).join('')}</div></div></div></section>`;
}

// ---------- Teile auswählen
const datei = (p) => { const L = p[4], s = L.filter((e) => e[2] === (S.sup ? 1 : 0)); return (s.length ? s : L)[0]; };
function teileSeite() {
  const m = mm(S.teile); if (!m) return '';
  return `<section class="teile" aria-label="Einzelne Teile auswählen"><header class="kopf"><div class="zeile">${knopf('t-zu', svg('rueck'), 'rund')}<div><h1 style="font-size:22px">${h(m.n)}</h1><div class="mu" id="tz" aria-live="polite"></div></div></div>
<div class="zeile"><label class="suche">${svg('such')}<input type="search" id="tq" value="${h(S.tq)}" placeholder="Teil suchen" aria-label="Teil suchen" autocomplete="off"></label></div><div class="chips" id="tg"></div></header><div class="roll" id="troll"></div><footer class="fuss" id="tf" hidden></footer></section>`;
}
function teileListe() {
  const m = mm(S.teile), L = m && T[m.i]; if (!L || !$('#troll')) return;
  const W = worte(S.tq), q = norm(S.tq).trim(), figs = new Set(L.map((p) => p[3])).size > 1, key = (p) => figs ? p[3] || 'Ohne Zuordnung' : p[2] || 'Teile';
  let V = L.filter((p) => W.every((w) => drin(teilText(p), w) || drin(m.such, w)));
  if (q && V.length === L.length && !L.every((p) => W.every((w) => drin(teilText(p), w)))) V = L;
  const z = new Map(); V.forEach((p) => z.set(key(p), (z.get(key(p)) || 0) + 1));
  if (S.tg && !z.has(S.tg)) S.tg = '';
  if (S.tg) V = V.filter((p) => key(p) === S.tg);
  const zwei = L.some((p) => new Set(p[4].map((e) => e[2])).size > 1), sek = new Map();
  V.forEach((p) => { const g = p[2] || 'Teile'; sek.has(g) ? sek.get(g).push(p) : sek.set(g, [p]); });
  $('#tz').textContent = V.length === L.length ? `${zahl(L.length, 'Teil', 'Teile')}, tippe an, was du brauchst` : `${V.length} von ${L.length} Teilen`;
  $('#tg').innerHTML = z.size > 1 || S.tg ? [...z].map(([g, n]) => knopf('t-grp', `${h(g)} <span>${n}</span>`, 'chip', { g }, S.tg === g)).join('') : '';
  $('#troll').innerHTML = `<div class="innen">${zwei || V.length < L.length ? `<div class="umbruch">${zwei ? knopf('sup', 'Mit Stützen', 'wahl', { s: 1 }, S.sup).replace('class="', 'style="padding:0 14px" class="') + knopf('sup', 'Ohne Stützen', 'wahl', { s: 0 }, !S.sup).replace('class="', 'style="padding:0 14px" class="') : ''}${V.length > 1 && V.length < L.length ? knopf('t-alle', `Alle ${V.length} auswählen`, 'link') : ''}</div>` : ''}
${V.length ? '' : '<p class="mu">Kein passendes Teil. Versuch ein kürzeres Wort.</p>'}
${[...sek].map(([g, P]) => `<section aria-label="${h(g)}"><h2>${h(g)} <span>${P.length}</span></h2><div class="kacheln">${P.map((p) => `<button class="kachel teil" data-a="t" data-p="${p[0]}" aria-pressed="${S.wahl.has(p[0])}"><span class="b">${teilBild(p)}<i>${svg('haken')}</i></span><div><h3>${h(p[1])}</h3><small>${h([figs ? fig(p) : '', mass(p[5]), [...new Set(p[4].map((e) => e[1]))].join(', ')].filter(Boolean).join(' · '))}</small></div></button>`).join('')}</div></section>`).join('')}</div>`;
  $('#troll')._v = V; bilder($('#troll')); teileFuss();
}
function teileFuss() {
  const L = T[S.teile] || [], A = L.filter((p) => S.wahl.has(p[0])), f = $('#tf'); if (!f) return;
  f.hidden = !A.length;
  f.innerHTML = A.length ? knopf('t-leer', 'Leeren', 'breit') + knopf('t-laden', `${zahl(A.length, 'Teil', 'Teile')} laden (${gr(A.reduce((s, p) => s + datei(p)[3], 0))})`, 'breit ak') : '';
}

// ---------- Aufbau
function malen() {
  const roll = $('#roll')?.scrollTop;
  $('#app').innerHTML = `${seite()}<div class="haupt">${S.tab === 'modelle' ? modelleSeite() : S.tab === 'merk' ? merkSeite() : S.tab === 'neu' ? neuSeite() : S.tab === 'einst' ? einstSeite() : klaerenSeite()}
<nav class="unten" aria-label="Bereiche">${TABS().map((t) => knopf('tab', `${svg(t[3])}<span>${t[1]}${t[0] !== 'modelle' && t[2] ? ' ' + t[2] : ''}</span>`, '', { t: t[0] }, S.tab === t[0])).join('')}</nav></div><div id="ueber"></div>`;
  [['.eck[data-a=einst]', 'Einstellungen'], ['.eck[data-a=blatt]', 'Filter öffnen']].forEach(([s, t]) => $(s)?.setAttribute('aria-label', t));
  document.querySelectorAll('.rund').forEach((b) => b.setAttribute('aria-label', 'Zurück'));
  Object.entries(TEILE).forEach(([id, f]) => { const e = $(id); if (e) stand.set(e, f()); });
  if (S.tab === 'modelle') ergebnis(); else bilder($('#roll'));
  const wo = S.tab + S.fach;
  if (roll && malen.wo === wo) $('#roll').scrollTop = roll;
  malen.wo = wo; malen.x = JSON.stringify(stoerungen()); ueber(); lauf();
}
function ueber() {
  const alt = $('.detail')?.scrollTop, warOffen = ueber.offen === S.offen, altT = $('#troll')?.scrollTop, warTeile = ueber.teile === S.teile;
  $('#ueber').innerHTML = detail() + teileSeite() + (S.blatt ? `<div class="blatt"><button class="zu" data-a="blatt-zu" aria-label="Filter schließen"></button><div class="in">${FILTER.map(([n, l]) => `<div class="stapel"><small>${n}</small><div class="umbruch">${l.map(([k, b]) => knopf('filter', b, 'chip', { k }, S.f[k])).join('')}</div></div>`).join('')}${knopf('blatt-zu', zahl(treffer().alle.length, 'Modell', 'Modelle') + ' zeigen', 'breit ak')}</div></div>` : '');
  document.querySelectorAll('.rund').forEach((b) => b.setAttribute('aria-label', 'Zurück'));
  if (alt && warOffen && $('.detail')) $('.detail').scrollTop = alt;
  ueber.offen = S.offen; ueber.teile = S.teile; bilder($('#ueber')); teileListe();
  if (altT && warTeile && $('#troll')) $('#troll').scrollTop = altT;
}
let toastUhr;
function sag(text, zurueck) {
  $('.toast')?.remove(); clearTimeout(toastUhr);
  const d = document.createElement('div'); d.className = 'toast'; d.setAttribute('role', 'status');
  d.innerHTML = `<span>${h(text)}</span><button>${zurueck ? 'Rückgängig' : 'OK'}</button>`;
  d.lastChild.onclick = () => { d.remove(); zurueck?.(); };
  $('#app').append(d); toastUhr = setTimeout(() => d.remove(), 6000);
}
async function setze(i, neu) {
  const j = await api(`api/modell/${i}`, neu);
  M[M.findIndex((m) => m.i === i)] = j; vorbereiten();
}
async function versuch(f) { try { await f(); } catch (e) { sag(e.message === 'Failed to fetch' || e.message === 'Load failed' ? 'PrintVault ist gerade nicht erreichbar' : e.message); } }
async function einsortieren(L, text) {
  const vor = L.map(([i]) => { const m = mm(i); return [i, m.c === '?' ? { c: null, g: null } : { c: m.c, g: m.g }]; });
  for (const [i, c, g] of L) await setze(i, { c, g });
  malen(); sag(text, () => versuch(async () => { for (const [i, z] of vor) await setze(i, z); malen(); }));
}
function holen(url) { const a = Object.assign(document.createElement('a'), { href: url, download: '' }); document.body.append(a); a.click(); a.remove(); }
const zurueckTiefe = () => (S.teile ? 1 : 0) + (S.offen ? 1 : 0) + (S.blatt ? 1 : 0) + (S.fach ? 1 : 0);
// Die Zurück-Taste schließt erst Teileauswahl und Modell
function tiefer() { history.pushState({ t: zurueckTiefe() }, ''); }
addEventListener('popstate', () => { if (S.blatt) S.blatt = false; else if (S.teile) S.teile = null; else if (S.offen) S.offen = null; else if (S.fach) { S.fach = ''; return malen(); } else return; ueber(); });

const TUN = {
  tab: (d) => { Object.assign(S, { tab: d.t, offen: null, teile: null, blatt: false, fach: '' }); malen(); },
  einst: () => TUN.tab({ t: 'einst' }),
  hin: (d) => { TUN.tab({ t: d.t }); if (d.f) { S.fach = d.f; tiefer(); malen(); } }, 'fach-zu': () => history.back(),
  neueste: () => { Object.assign(S, { sort: 'neu', q: '', cat: '', grp: '', f: {}, n: 48 }); try { localStorage.pvSort = 'neu'; } catch { /* egal */ } TUN.tab({ t: 'modelle' }); $('#roll').scrollTop = 0; },
  filter: (d) => { S.f = { ...S.f, [d.k]: !S.f[d.k] }; S.n = 48; malen(); },
  ansicht: () => { S.liste = !S.liste; try { localStorage.pvListe = S.liste ? '1' : '0'; } catch { /* egal */ } malen(); },
  blatt: () => { S.blatt = true; tiefer(); ueber(); }, 'blatt-zu': () => history.back(),
  cat: (d) => { Object.assign(S, { cat: d.c, grp: '', n: 48 }); malen(); $('#roll').scrollTop = 0; },
  grp: (d) => { S.grp = S.grp === d.g ? '' : d.g; S.n = 48; ergebnis(); $('#roll').scrollTop = 0; },
  leer: () => { Object.assign(S, { q: '', f: {}, n: 48 }); malen(); }, mehr: () => { S.n += 48; ergebnis(); },
  auf: (d) => { S.offen = +d.i; S.bild = 0; tiefer(); ueber(); }, zu: () => history.back(), 't-zu': () => history.back(),
  bild: (d) => { S.bild = +d.f; ueber(); },
  cover: (d) => versuch(async () => { const m = mm(S.offen), alt = { cover: m.eigen ? 'eigen' : m.cv || null }; await setze(m.i, { cover: d.f ? +d.f : null }); S.bild = 0; malen(); sag('Vorschaubild geändert', () => versuch(async () => { await setze(m.i, alt); malen(); })); }),
  foto: () => { const e = Object.assign(document.createElement('input'), { type: 'file', accept: 'image/*' }), i = S.offen;
    e.onchange = () => versuch(async () => { const f = e.files[0]; if (!f) return; const j = await api(`api/modell/${i}/foto`, null, { headers: { 'Content-Type': f.type || 'image/jpeg', 'X-Printvault': '1' }, body: f }); M[M.findIndex((m) => m.i === i)] = j; vorbereiten(); S.bild = 0; malen(); sag('Eigenes Foto gesetzt'); }); e.click(); },
  w: () => versuch(async () => { const m = mm(S.offen); await setze(m.i, { w: m.w ? 0 : Date.now() }); malen(); }),
  k: () => versuch(async () => { const m = mm(S.offen); await setze(m.i, m.k ? { k: 0 } : { k: Date.now(), w: 0 }); malen(); }),
  d: (d) => versuch(async () => { await setze(S.offen, { d: d.d }); malen(); }),
  stich: (d) => { Object.assign(S, { q: d.t, cat: '', grp: '', f: {}, tab: 'modelle', offen: null, teile: null, fach: '', n: 48 }); malen(); },
  ort: (d) => versuch(() => einsortieren([[+d.i, d.c, d.g]], `Einsortiert unter ${d.c}`)),
  'alle-v': () => versuch(() => { const L = M.filter(istSicher).map((m) => [m.i, m.v[0], m.v[1] || 'Sonstiges']); return einsortieren(L, `${L.length} Einträge einsortiert`); }),
  dazu: () => { if (hoch) return sag('Es wird noch übertragen'); wahl = Object.assign(document.createElement('input'), { type: 'file', multiple: true }); wahl.onchange = () => hochladen([...wahl.files]); wahl.click(); },
  doppelt: (d) => versuch(async () => {
    const r = await api('api/doppelt', { modell: +d.i }); await nachladen(); malen();
    sag('Liegt jetzt in „_Duplikate“ im Eingang', () => versuch(async () => { await api('api/doppelt', { zurueck: r.name, ziel: r.ziel }); await nachladen(); malen(); }));
  }),
  dp: (d) => versuch(async () => {
    const tun = async (passt) => { info.bestand = await api('api/doppelte', { k: d.k, passt }); DP.d.passt = passt ? [...DP.d.passt, d.k] : DP.d.passt.filter((k) => k !== d.k); einstMalen(); };
    await tun(!!d.p); sag(d.p ? 'Wird nicht mehr als doppelt gezeigt' : 'Wird wieder angezeigt', () => versuch(() => tun(!d.p)));
  }),
  post: () => versuch(async () => {
    const L = offenePost();
    for (const [m, neu] of L) await setze(m.i, neu);
    malen(); sag(`${zahl(L.length, 'Vorschlag', 'Vorschläge')} eingetragen`);
  }),
  teile: (d) => { S.teile = +d.i; S.tq = d.q || ''; S.tg = ''; tiefer(); ueber(); },
  'teil-auf': (d) => { S.teile = +d.i; S.tq = S.q; S.tg = ''; S.wahl.add(+d.p); tiefer(); ueber(); },
  t: (d, el) => { const p = +d.p; S.wahl.has(p) ? S.wahl.delete(p) : S.wahl.add(p); el.setAttribute('aria-pressed', S.wahl.has(p)); teileFuss(); },
  't-grp': (d) => { S.tg = S.tg === d.g ? '' : d.g; teileListe(); $('#troll').scrollTop = 0; },
  't-alle': () => { $('#troll')._v.forEach((p) => S.wahl.add(p[0])); teileListe(); },
  't-leer': () => { const v = new Set(S.wahl); (T[S.teile] || []).forEach((p) => S.wahl.delete(p[0])); teileListe(); sag('Auswahl geleert', () => { S.wahl = v; teileListe(); }); },
  sup: (d) => { S.sup = d.s === '1'; const o = $('#troll').scrollTop; teileListe(); $('#troll').scrollTop = o; },
  't-laden': () => versuch(async () => holen((await api('api/paket', { modell: S.teile, dateien: T[S.teile].filter((p) => S.wahl.has(p[0])).map((p) => datei(p)[0]) })).url)),
  alles: () => versuch(async () => holen((await api('api/paket', { modell: S.offen })).url)),
  'tg-weg': () => { if (TG.weg) return versuch(() => telegramTun('trennen')); TG.weg = true; telegramMalen(); setTimeout(() => { TG.weg = false; telegramMalen(); }, 5000); },
  tg: (d) => versuch(() => telegramTun(d.was, d.nr ? { nr: +d.nr } : { ...TG.f })),
  'ki-weg': () => { if (KI.weg) return versuch(() => kiTun('trennen')); KI.weg = true; kiMalen(); setTimeout(() => { KI.weg = false; kiMalen(); }, 5000); },
  ki: (d) => versuch(() => d.was === 'auto' ? kiTun('einstellen', { auto: !info.ki.auto }) : kiTun(d.was, d.was === 'schluessel' ? { schluessel: KI.key } : {})),
  'ki-eins': () => versuch(async () => { await kiTun('modell', { modell: S.offen }); ueber(); }),
  on: () => versuch(async () => { const m = mm(S.offen), alt = m.n; await setze(m.i, { n: m.on }); malen(); sag('Originalname eingetragen', () => versuch(async () => { await setze(m.i, { n: alt }); malen(); })); }),
  neu: () => versuch(async () => { await api('api/einlesen', {}); sag('Die Ordner werden neu eingelesen'); setTimeout(takt, 1500); }),
};
document.addEventListener('click', (e) => { const b = e.target.closest('[data-a]'); if (b && TUN[b.dataset.a]) TUN[b.dataset.a](b.dataset, b); });
let uhr;
document.addEventListener('input', (e) => {
  if (e.target.dataset.tg) TG.f[e.target.dataset.tg] = e.target.value;
  if (e.target.id === 'kikey') KI.key = e.target.value;
  if (e.target.id === 'q') { S.q = e.target.value; S.n = 48; clearTimeout(uhr); uhr = setTimeout(() => { ergebnis(); $('#roll').scrollTop = 0; }, 120); }
  if (e.target.id === 'tq') { S.tq = e.target.value; S.tg = ''; clearTimeout(uhr); uhr = setTimeout(teileListe, 120); }
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'sort') { S.sort = e.target.value; S.n = 48; try { localStorage.pvSort = S.sort; } catch { /* egal */ } ergebnis(); $('#roll').scrollTop = 0; $('#sort').focus(); return; }
  if (e.target.id === 'kimodell') { versuch(() => kiTun('einstellen', { modell: e.target.value })); return; }
  const f = e.target.dataset?.f, v = e.target.value; if (!f || !S.offen) return;
  versuch(async () => {
    if (f === 'n') await setze(S.offen, { n: v.trim() || null });
    if (f === 't') await setze(S.offen, { t: v.split(',').map((x) => x.trim()).filter(Boolean) });
    if (f === 'ort' && v) { const k = v.indexOf('/'); await setze(S.offen, { c: v.slice(0, k), g: v.slice(k + 1) }); }
    malen(); sag('Gespeichert');
  });
});
// Zurück aus Telegram: gleich nachsehen statt auf den nächsten Takt zu warten
document.addEventListener('visibilitychange', () => { if (!document.hidden && info.telegram?.schritt === 'an') { clearTimeout(takt.u); takt(); } });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && zurueckTiefe()) history.back(); });
let warBreit = breit(); addEventListener('resize', () => { if (breit() !== warBreit) { warBreit = breit(); malen(); } });

function laufText() {
  if (!info.cover) return '';
  const [a, b] = info.cover, [c, d] = info.teile;
  return info.liest ? 'Ordner werden eingelesen …' : a < b ? `Vorschaubilder: ${a} von ${b}` : c < d ? `Bilder der Teile: ${c.toLocaleString('de-DE')} von ${d.toLocaleString('de-DE')}` : info.zuletzt ? 'Eingelesen: ' + new Date(info.zuletzt * 1000).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' }) : '';
}
function lauf() { const e = $('#lauf'); if (e) e.textContent = laufText(); }
async function nachladen() {
  const [b, t] = await Promise.all([api('api/bibliothek'), api('api/teile')]);
  M = b.m; T = t; vorbereiten();
}
async function takt() {
  try {
    const n = await api('api/status'), masse = info.teile && n.teile[0] !== info.teile[0];
    const kAlt = info.ki; info = n;
    // Neue Störungen ändern die Zahl am Reiter. Neu malen nur, wenn gerade niemand etwas offen hat oder tippt
    if (geladen === n.zuletzt + '' && !hoch && !zurueckTiefe() && malen.x !== JSON.stringify(stoerungen()) && !document.activeElement?.matches('input,select')) malen();
    else { telegramMalen(); kiMalen(); einstMalen(); }
    const k = n.zuletzt + '';
    if (k !== geladen) {
      await nachladen(); geladen = k;
      // nichts wegwerfen, was gerade getippt wird
      if (!hoch && !document.activeElement?.matches('input,select')) malen(); else if ($('#roll')) ergebnis();
    } else if (kAlt && (kAlt.anzahl !== n.ki.anzahl || kAlt.jetzt !== n.ki.jetzt || kAlt.reihe?.length !== n.ki.reihe?.length)) {
      // Claude hat etwas benannt. Die Übersicht nur auffrischen, wenn dabei niemandem etwas wegspringt
      M = (await api('api/bibliothek')).m; vorbereiten(); kiMalen();
      if (!document.activeElement?.matches('input,select')) { if (S.offen && !S.teile && !S.blatt) ueber(); if (S.tab === 'modelle' && !$('#roll')?.scrollTop) ergebnis(); }
    } else if (masse && S.teile) { T = await api('api/teile'); }
    lauf();
  } catch (e) { if (!M.length) $('#app').innerHTML = '<p class="laedt">PrintVault ist gerade nicht erreichbar.</p>'; }
  clearTimeout(takt.u); takt.u = setTimeout(takt, info.liest || info.bestand?.sucht || !M.length || info.eingang?.laeuft || Date.now() < warten || (info.ki?.jetzt || info.ki?.probe || info.ki?.reihe?.length) && !info.ki.hinweis || info.telegram?.auftraege?.some((a) => ['laedt', 'ablegen', 'geladen'].includes(a.zustand) && !a.grund) ? 3000 : info.teile?.[0] < info.teile?.[1] ? 15000 : 60000);
}
postLesen().then(takt);

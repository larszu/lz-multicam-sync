/* LZ Multicam Sync – window logic. Talks to Python via window.pywebview.api. */
const $ = (id) => document.getElementById(id);
const nf = (d) => new Intl.NumberFormat('de-DE', { minimumFractionDigits: d, maximumFractionDigits: d });
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
};

const state = { source: null, log: [], output: null, pairs: [0, 0], edges: 0 };
const timeline = new Timeline($('timeline'));
const WEIGHT = { decode: [0, 20], pairs: [20, 75], fine: [75, 96] };
function bar(stage, done, total) {
  const [a, b] = WEIGHT[stage];
  $('prog-bar').style.width = `${a + (b - a) * (total ? done / total : 1)}%`;
}
const api = () => window.pywebview && window.pywebview.api;

function show(view) {
  for (const v of ['empty', 'running', 'result', 'cuts', 'clock']) $('view-' + v).hidden = v !== view;
}

function setTheme(choice) {
  if (choice === 'system') document.documentElement.removeAttribute('data-theme');
  else document.documentElement.setAttribute('data-theme', choice);
  for (const b of document.querySelectorAll('[data-theme-choice]')) {
    b.setAttribute('aria-checked', String(b.dataset.themeChoice === choice));
  }
  store.set('lzsync-theme', choice);
  if (window.Timeline && typeof timeline !== 'undefined') requestAnimationFrame(() => timeline.readColors());
}

function setSource(path) {
  state.source = path || null;
  $('source-label').textContent = path ? path.split(/[\\/]/).pop() : 'Keine Quelle gewählt';
  $('drop-hint').textContent = path || 'FCPXML, EDL oder Medienordner hierher ziehen';
  $('drop').classList.toggle('has', !!path);
  $('run').disabled = !canSync();
  $('cuts').disabled = !/\.(fcpxmld?|edl)$/i.test(path || '');
  $('cuts-project').replaceChildren();
  $('clock').disabled = !canSync();
}
const isEdl = () => /\.edl$/i.test(state.source || '');
const canSync = () => !!state.source && !isEdl();  // an EDL names no media files

async function pick(kind) {
  if (!api()) return;
  const p = kind === 'folder' ? await api().pick_folder() : await api().pick_file();
  if (p) setSource(p);
}

function td(text, cls) {
  const c = document.createElement('td');
  if (cls) c.className = cls;
  c.textContent = text;
  return c;
}

const fmtPpm = (v) => (v == null ? '–' : (v >= 0 ? '+' : '−') + nf(1).format(Math.abs(v)) + ' ppm');
const fmtOff = (v) => (v == null ? '–' : (v >= 0 ? '+' : '−') + nf(3).format(Math.abs(v)) + ' s');
const TC = { 'free-run': 'Free-Run', 'rec-run': 'Rec-Run', none: 'ohne' };

const app = {
  log(line) {
    state.log.push(line);
    const li = document.createElement('li');
    li.textContent = line.trim();
    const ol = $('live-log');
    ol.append(li);
    while (ol.children.length > 6) ol.firstElementChild.remove();  // the timeline stays in view
  },
  dropped(path) { setSource(path); },
  progress({ type, data }) {
    const st = $('tl-stage');
    if (type === 'layout') {
      $('tl-block').hidden = false;
      timeline.layout(data);
      const n = data.clips.length, d = new Set(data.clips.map((c) => c.dev)).size;
      st.textContent = `${n} Clips · ${d} Geräte · nach Timecode geordnet`;
      $('prog-bar').style.width = '2%';
    } else if (type === 'decode') {
      st.textContent = `Audio lesen ${data.done + 1} / ${data.total}`;
      bar('decode', data.done, data.total);
    } else if (type === 'pairs') {
      state.pairs = [data.done, data.total];
      st.textContent = `Abgleich ${nf(0).format(data.done)} / ${nf(0).format(data.total)} Paare · ${state.edges} Treffer`;
      bar('pairs', data.done, data.total);
    } else if (type === 'edge') {
      state.edges += 1;
      timeline.edge(data);
      st.textContent = `Abgleich ${nf(0).format(state.pairs[0])} / ${nf(0).format(state.pairs[1])} Paare · ${state.edges} Treffer`;
    } else if (type === 'fine') {
      st.textContent = `Feinabgleich ${data.done + 1} / ${data.total}`;
      bar('fine', data.done, data.total);
    } else if (type === 'final') {
      timeline.final(data);
      st.textContent = `Gelöst · Referenzuhr ${data.reference}`;
      $('prog-bar').style.width = '100%';
    }
  },
  failed(msg) {
    finish();
    show('result');
    for (const id of ['stats', 'output-row', 'missing']) $(id).hidden = true;
    $('error').hidden = false;
    $('error-text').textContent = msg;
    renderTables({ devices: [], review: [], warnings: [] });
  },
  done(d) {
    finish();
    show('result');
    $('error').hidden = true;
    $('stats').hidden = false;
    $('output-row').hidden = false;
    $('missing').hidden = !d.missing;
    if (d.missing) {
      $('missing-title').textContent = `${d.missing} von ${d.total} Mediendateien nicht gefunden`;
      $('missing-text').textContent = 'Ohne Medien kein Audio-Abgleich. Laufwerk anschließen oder „Pfad ersetzen“ ausfüllen und erneut synchronisieren.';
    }
    $('stat-placed').textContent = `${d.placed} / ${d.total}`;
    $('stat-ref').textContent = d.reference || '–';
    $('stat-review').textContent = String(d.review.length);
    state.output = d.output_xml || d.output;
    $('output-path').textContent = d.output_xml
      ? `${d.output_xml.split(/[\\/]/).pop()} – Resolve, Premiere · ${d.output.split(/[\\/]/).pop()} – Final Cut Pro`
      : d.output;
    renderTables(d);
  },
};
window.app = app;

function renderTables(d) {
  const dev = $('devices');
  dev.replaceChildren();
  for (const r of d.devices) {
    const tr = document.createElement('tr');
    if (r.reference) tr.className = 'ref';
    const name = td(r.name);
    if (r.reference) { const t = document.createElement('span'); t.className = 'tag'; t.textContent = 'Referenz'; name.append(t); }
    if (!r.video) { const t = document.createElement('span'); t.className = 'tag'; t.textContent = 'Audio'; name.append(t); }
    tr.append(name, td(TC[r.tc] || r.tc, 'dim'), td(fmtPpm(r.ppm), 'num'), td(fmtOff(r.tc_offset), 'num'),
      td(r.clips, 'num'), td(r.audio, 'num'), td(r.timecode, 'num'), td(r.chronology, 'num'),
      td(r.unplaced, 'num' + (r.unplaced ? '' : ' dim')));
    dev.append(tr);
  }
  const rv = $('review');
  rv.replaceChildren();
  for (const r of d.review) {
    const tr = document.createElement('tr');
    tr.append(td(`${r.device} / ${r.name}`), td(r.method, 'dim'),
      td(nf(0).format(r.confidence * 100) + ' %', 'num'), td(r.note, 'dim'));
    rv.append(tr);
  }
  $('review-block').hidden = !d.review.length;
  const w = $('warnings');
  w.replaceChildren(...d.warnings.map((t) => Object.assign(document.createElement('li'), { textContent: t })));
  $('warn-block').hidden = !d.warnings.length;
  $('final-log').replaceChildren(...state.log.map((t) => Object.assign(document.createElement('li'), { textContent: t.trim() })));
}

function finish() {
  const b = $('run');
  b.classList.remove('busy');
  b.textContent = 'Synchronisieren';
  b.disabled = $('clock').disabled = !canSync();
  $('cuts').disabled = !/\.(fcpxmld?|edl)$/i.test(state.source || '');
}

async function run() {
  if (!state.source || !api()) return;
  state.log = []; state.edges = 0; state.pairs = [0, 0];
  $('live-log').replaceChildren();
  $('prog-bar').style.width = '0';
  const b = $('run');
  b.classList.add('busy');
  b.textContent = 'Synchronisiert …';
  b.disabled = true;
  $('cuts').disabled = $('clock').disabled = true;
  show('running');
  await api().run({
    source: state.source,
    reference: $('reference').value,
    jammed: $('jammed').value,
    remap: $('remap').value,
    firstChannel: $('first-channel').checked,
    noAudio: $('no-audio').checked,
  });
}

/* finished edit: which camera when, how often, how long */
const clock = (s) => {
  const t = Math.round(s), p = (n) => String(n).padStart(2, '0');
  return `${Math.floor(t / 3600)}:${p(Math.floor(t / 60) % 60)}:${p(t % 60)}`;
};

function strip(cuts, camera, total) {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 1000 10');
  svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('class', 'strip');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `Bildzeiten ${camera}`);
  for (const c of cuts) {
    if (c.camera !== camera) continue;
    const r = document.createElementNS(NS, 'rect');
    r.setAttribute('x', (c.start / total) * 1000);
    r.setAttribute('width', Math.max(1.5, (c.duration / total) * 1000));
    r.setAttribute('height', 10);
    const t = document.createElementNS(NS, 'title');
    t.textContent = `${c.timecode} · ${nf(1).format(c.duration)} s · ${c.clip}`;
    r.append(t);
    svg.append(r);
  }
  return svg;
}

function renderCuts(d) {
  show('cuts');
  $('tl-block').hidden = true;
  $('cuts-error').hidden = !d.error;
  $('cuts-body').hidden = !!d.error;
  $('cuts-fps-field').hidden = !isEdl();
  if (d.error) { $('cuts-error-text').textContent = d.error; return; }
  $('cuts-project-field').hidden = d.projects.length < 2;
  $('cuts-project').replaceChildren(...d.projects.map((n) => new Option(n, n, false, n === d.project)));
  $('cuts-dur').textContent = clock(d.duration);
  $('cuts-n').textContent = nf(0).format(d.blocks);
  $('cuts-avg').textContent = d.average == null ? '–' : `${nf(1).format(d.average)} s`;
  state.cutsOutput = d.output;
  $('cuts-path').textContent = `${d.output.split(/[\\/]/).pop().replace(/\.csv$/, '')} (.csv, .json, .txt)`;
  $('cuts-table').replaceChildren(...d.cameras.map((c) => {
    const tr = document.createElement('tr');
    const name = td(c.camera), when = td('', 'strip-col');
    if (!c.cuts) { const t = document.createElement('span'); t.className = 'tag'; t.textContent = 'nie geschnitten'; name.append(t); }
    when.append(strip(d.cuts, c.camera, d.duration));
    const s = (v) => (v == null ? '–' : `${nf(1).format(v)} s`);
    tr.append(name, when, td(`${nf(1).format(c.share * 100)} %`, 'num'), td(clock(c.seconds), 'num'),
      td(nf(0).format(c.cuts), 'num'), td(s(c.average), 'num'), td(s(c.longest), 'num'), td(c.longest_tc || '–', 'dim nowrap'));
    return tr;
  }));
}

async function cuts() {
  if (!state.source || !api()) return;
  const b = $('cuts');
  b.disabled = true;
  const d = await api().cuts({
    source: state.source, project: $('cuts-project').value, byName: $('cuts-by-name').checked,
    fps: isEdl() ? $('cuts-fps').value : '',
  });
  b.disabled = false;
  renderCuts(d);
}

/* updates: check, download, open – each one a click of its own */
const upd = { info: null, state: '' };
const updText = (t) => { $('upd-text').textContent = t; };
function updStep(label, fn) {
  const b = $('upd-go');
  b.hidden = !label;
  b.textContent = label || '';
  b.onclick = fn || null;
}
app.update = (d) => {
  upd.state = d.state;
  $('upd-prog').hidden = d.state !== 'loading';
  if (d.state === 'loading') {
    $('upd-bar').style.width = `${d.percent}%`;
    updText(`Version ${upd.info.version} wird geladen: ${d.percent} %`);
    updStep('Abbrechen', () => api().update_stop());
  } else if (d.state === 'ready') {
    const mac = upd.info.system === 'darwin';
    updText(mac
      ? 'Geladen und geprüft. Öffne das Image, ziehe die App in den Ordner Programme und starte sie danach neu.'
      : `Geladen und geprüft: ${d.file.split(/[\\/]/).pop()} im Ordner Downloads. Schließe diese Version und starte die neue Datei.`);
    updStep(mac ? 'Image öffnen' : 'Im Explorer zeigen', async () => {
      const r = await api().update_open();
      if (r.error) app.update({ state: 'broken', error: r.error });
    });
  } else {
    updText(d.state === 'stopped' ? 'Download abgebrochen. Die installierte Version bleibt, wie sie ist.' : d.error);
    updStep('Erneut laden', updLoad);
  }
};
async function updLoad() {
  app.update({ state: 'loading', percent: 0 });
  await api().update_download();
}
function updShow(d) {
  upd.info = d;
  $('version').classList.toggle('is-new', d.state === 'available');
  $('version').textContent = d.state === 'available' ? `v${d.installed} · Update` : `v${d.installed}`;
  $('upd-notes').hidden = d.state !== 'available';
  updStep('');
  if (d.state === 'available') {
    const mb = d.package ? ` (${nf(0).format(d.package.size / 1e6)} MB)` : '';
    updText(`Version ${d.version} vom ${new Date(d.published).toLocaleDateString('de-DE')} ist verfügbar, installiert ist ${d.installed}. ${d.reason}`);
    $('upd-notes').textContent = d.notes || 'Zu dieser Version gibt es keine Änderungsliste.';
    if (d.package) updStep(`Herunterladen${mb}`, updLoad);
  } else if (d.state === 'current') updText(`Version ${d.installed} ist aktuell.`);
  else {
    updText(d.state === 'offline' ? 'Keine Verbindung zu GitHub. Die App läuft ohne Einschränkung weiter.' : `Die Prüfung ist fehlgeschlagen: ${d.error}`);
    updStep('Erneut prüfen', updCheck);
  }
}
async function updCheck() {
  if (!api()) return;
  updStep('');
  $('upd-notes').hidden = true;
  updText('Wird geprüft …');
  updShow(await api().update_check());
}
async function updNotices() {
  const box = $('upd-legal');
  if (!box.textContent) {
    box.textContent = await api().notices() || 'Die Lizenztexte liegen nur der fertigen App bei. Diese hier läuft aus dem Quelltext.';
  }
  box.hidden = !box.hidden;
}
function updOpen() {
  $('upd').showModal();
  if (!['loading', 'ready'].includes(upd.state)) { upd.state = ''; updCheck(); }
}

/* clock in the picture: read a filmed timecode, remember it as an anchor */
const clk = { clips: [], anchors: [], box: null, t: 0, wait: 0 };
const clockClip = () => clk.clips[Number($('clock-clip').value)];
function clockError(msg) {
  $('clock-error').hidden = !msg;
  $('clock-error-text').textContent = msg || '';
}
function clockReady() {
  const c = clockClip();
  $('clock-read').disabled = !(clk.reads && clk.box && c && c.found);
  $('clock-add').disabled = !(c && /^\d{2}[:;.]\d{2}[:;.]\d{2}[:;.]\d{2}$/.test($('clock-tc').value.trim()) && $('clock-name').value.trim());
}
function clockList() {
  $('clock-list-block').hidden = !clk.anchors.length;
  $('clock-list').replaceChildren(...clk.anchors.map((a, i) => {
    const tr = document.createElement('tr'), last = td('', 'num'), b = document.createElement('button');
    b.type = 'button'; b.className = 'btn ghost'; b.textContent = 'Entfernen';
    b.setAttribute('aria-label', `Anker ${a.clip} ${a.tc} entfernen`);
    b.addEventListener('click', () => clockSave(clk.anchors.filter((_, j) => j !== i)));
    last.append(b);
    tr.append(td(`${a.device} / ${a.clip}`), td(`${nf(2).format(a.t)} s`, 'num'), td(`${a.tc} · ${a.fps.replace('.', ',')} B/s`), td(a.clock, 'dim'), last);
    return tr;
  }));
}
async function clockSave(list) {
  const r = await api().clock_save(list);
  clockError(r.error);
  if (r.error) return false;
  clk.anchors = r.anchors;
  clockList();
  return true;
}
async function clockStill() {
  const c = clockClip(), n = ++clk.wait;
  if (!c) return;
  $('clock-pos').textContent = `${nf(2).format(clk.t)} s von ${nf(1).format(c.duration)} s`;
  if (!c.found) { clockError('Die Mediendatei ist nicht da. Laufwerk anschließen oder „Pfad ersetzen“ ausfüllen.'); return; }
  await new Promise((r) => setTimeout(r, 120));  // while the slider moves only the last position counts
  if (n !== clk.wait) return;
  const r = await api().clock_still(Number($('clock-clip').value), clk.t);
  if (n !== clk.wait) return;
  clockError(r.error);
  if (r.image) $('clock-img').src = r.image;
}
function clockPick() {
  const c = clockClip();
  clk.t = 0;
  clk.box = null;
  $('clock-box').hidden = true;
  $('clock-tc').value = $('clock-note').textContent = $('clock-fps').value = '';
  if (c) {
    const fps = Number(c.fps) || 25;
    $('clock-t').max = Math.max(0, c.duration - 1 / fps);
    $('clock-t').step = 1 / fps;
    $('clock-t').value = 0;
  }
  clockStill();
  clockReady();
}
async function clockOpen() {
  if (!state.source || !api()) return;
  $('clock').disabled = true;
  const d = await api().clock_open(state.source, $('remap').value);
  $('clock').disabled = false;
  show('clock');
  $('tl-block').hidden = true;
  const none = !d.error && !d.clips.length;
  clockError(d.error || (none ? 'In dieser Quelle ist kein Video.' : ''));
  $('clock-body').hidden = !!d.error || none;
  if (d.error || none) return;
  Object.assign(clk, { clips: d.clips, anchors: d.anchors, reads: d.reads });
  $('clock-clip').replaceChildren(...d.clips.map((c, i) => new Option(`${c.device} / ${c.name}`, i)));
  $('clock-names').replaceChildren(...d.devices.map((n) => new Option(n)));
  clockList();
  clockPick();
  if (!d.reads) $('clock-note').textContent = 'Auf diesem Rechner gibt es keine Texterkennung, bitte abtippen.';
}
async function clockRead() {
  const b = $('clock-read');
  b.disabled = true;
  b.textContent = 'Liest …';
  const r = await api().clock_read(Number($('clock-clip').value), clk.t, clk.box, $('clock-fps').value);
  b.textContent = 'Ablesen';
  clockError(r.error);
  if (!r.error) {
    clk.t = r.t;
    $('clock-t').value = r.t;
    $('clock-tc').value = r.tc;
    $('clock-fps').value = r.fps;
    $('clock-note').textContent = `${r.used} von ${r.seen} Bildern einig${r.fps_sure ? '' : ' · Bildrate bitte prüfen'}`;
    clockStill();
  }
  clockReady();
}
async function clockAdd() {
  const c = clockClip();
  const a = { device: c.device, clip: c.name, t: clk.t, tc: $('clock-tc').value.trim(), fps: $('clock-fps').value || c.fps || '25', clock: $('clock-name').value.trim() };
  if (await clockSave([...clk.anchors, a])) { $('clock-tc').value = $('clock-note').textContent = ''; clockReady(); }
}
{
  const f = $('clock-frame');
  let from = null;
  const at = (e) => {
    const r = $('clock-img').getBoundingClientRect(), lim = (v) => Math.min(1, Math.max(0, v));
    return [lim((e.clientX - r.left) / r.width), lim((e.clientY - r.top) / r.height)];
  };
  f.addEventListener('pointerdown', (e) => { if (!$('clock-img').src) return; from = at(e); f.setPointerCapture(e.pointerId); e.preventDefault(); });
  f.addEventListener('pointermove', (e) => {
    if (!from) return;
    const [x, y] = at(e), b = [Math.min(x, from[0]), Math.min(y, from[1]), Math.abs(x - from[0]), Math.abs(y - from[1])];
    clk.box = b[2] > 0.01 && b[3] > 0.01 ? b : null;
    const el = $('clock-box');
    el.hidden = !clk.box;
    ['left', 'top', 'width', 'height'].forEach((k, i) => { el.style[k] = `${b[i] * 100}%`; });
  });
  f.addEventListener('pointerup', () => { from = null; clockReady(); });
}

/* wiring */
$('version').addEventListener('click', updOpen);
$('upd-close').addEventListener('click', () => $('upd').close());
$('upd-notices').addEventListener('click', () => api() && updNotices());
$('upd-page').addEventListener('click', () => api() && api().open_releases());
$('clock').addEventListener('click', clockOpen);
$('clock-clip').addEventListener('change', clockPick);
$('clock-t').addEventListener('input', () => { clk.t = Number($('clock-t').value); $('clock-tc').value = ''; clockStill(); clockReady(); });
$('clock-read').addEventListener('click', clockRead);
$('clock-add').addEventListener('click', clockAdd);
for (const id of ['clock-tc', 'clock-name']) $(id).addEventListener('input', clockReady);
$('cuts').addEventListener('click', cuts);
$('cuts-reveal').addEventListener('click', () => state.cutsOutput && api() && api().reveal(state.cutsOutput));
for (const id of ['cuts-project', 'cuts-fps', 'cuts-by-name']) $(id).addEventListener('change', cuts);
for (const b of document.querySelectorAll('[data-theme-choice]')) b.addEventListener('click', () => setTheme(b.dataset.themeChoice));
setTheme(store.get('lzsync-theme') || 'system');
$('pick-file').addEventListener('click', () => pick('file'));
$('empty-pick').addEventListener('click', () => pick('file'));
$('pick-folder').addEventListener('click', () => pick('folder'));
$('drop').addEventListener('click', () => pick('file'));
$('drop').addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick('file'); } });
$('run').addEventListener('click', run);
$('reveal').addEventListener('click', () => state.output && api() && api().reveal(state.output));
for (const ev of ['dragenter', 'dragover']) document.addEventListener(ev, (e) => { e.preventDefault(); $('drop').classList.add('over'); });
for (const ev of ['dragleave', 'drop']) document.addEventListener(ev, (e) => { e.preventDefault(); $('drop').classList.remove('over'); });

window.addEventListener('pywebviewready', async () => {
  $('version').textContent = 'v' + (await api().version());
  const d = await api().update_check();  // looks only; a failed look at start stays quiet
  if (d.state === 'available' && !$('upd').open) updShow(d);
});

/* Vorschau ohne Python (Screenshots, Gestaltung): index.html?demo=result */
const DEMO_VERSION = '0.5.1';  /* mit pyproject.toml mitziehen (tests/test_ui_version.py) */
const qp = new URLSearchParams(location.search);
if (qp.get('theme')) setTheme(qp.get('theme'));
function demoOverview() {
  const dev = (name, tc, ppm, off, clips, audio, t, c, u, extra = {}) =>
    ({ name, tc, ppm, tc_offset: off, clips, audio, timecode: t, chronology: c, unplaced: u, video: true, reference: false, ...extra });
  state.log = ['76 Clips, 9 Geräte', '  Audio dekodieren / Hüllkurven …', '  Grobabgleich: 719 Paare', '  263 Audio-Treffer, Feinabgleich …', '  Suchfenster: 2 Clip(s) ohne eigenen Treffer exakt nachgezogen'];
  return ({
    total: 76, placed: 75, reference: 'TENTACLE_1', missing: 0,
    output: '/Volumes/MEDIA/DEMO/Multicam-Dreh - lzsync.fcpxml',
    output_xml: '/Volumes/MEDIA/DEMO/Multicam-Dreh - lzsync.xml',
    devices: [
      dev('A7IV', 'rec-run', 5.0, null, 4, 4, 0, 0, 0),
      dev('FX3_A', 'rec-run', 12.0, null, 16, 16, 0, 0, 0),
      dev('FX3_B', 'rec-run', -9.0, null, 20, 20, 0, 0, 0),
      dev('FX3_C', 'free-run', 20.0, -85.37, 12, 12, 0, 0, 0),
      dev('FX3_D', 'free-run', 25.0, -48900.076, 15, 15, 0, 0, 0),
      dev('INSTA_01', 'free-run', -40.0, 16000.069, 6, 5, 1, 0, 0),
      dev('OTHER', 'rec-run', null, null, 1, 0, 0, 0, 1),
      dev('TENTACLE_1', 'free-run', 0, 0, 1, 1, 0, 0, 0, { video: false, reference: true }),
      dev('TENTACLE_2', 'free-run', 0, -0.017, 1, 1, 0, 0, 0, { video: false }),
    ],
    review: [{ device: 'OTHER', name: 'OTHER_0001.wav', method: 'offen', confidence: 0, note: 'kein Audio-Treffer' }],
    warnings: [],
  });
}
if (qp.get('demo') === '1' || qp.get('demo') === 'result') {
  $('version').textContent = 'v' + DEMO_VERSION;
  setSource('/Volumes/MEDIA/DEMO/Multicam-Dreh.fcpxmld');
  app.done(demoOverview());
}

/* Schnittauswertung ohne Python: index.html?demo=cuts */
if (qp.get('demo') === 'cuts') {
  $('version').textContent = 'v' + DEMO_VERSION;
  setSource('/Volumes/MEDIA/DEMO/Konzert.fcpxml');
  let seed = 11;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const names = ['CAM_A', 'CAM_B', 'CAM_C', 'KRAN'], list = [];
  for (let t = 0, last = ''; t < 600;) {
    const camera = names.filter((n) => n !== last)[Math.floor(rnd() * 3 * rnd())], duration = Math.min(600 - t, 2 + rnd() * 14);
    list.push({ start: t, duration, camera, clip: `${camera}_0001.mov`, timecode: `10:${String(Math.floor(t / 60)).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}:00` });
    last = camera; t += duration;
  }
  const cameras = [...names, 'DROHNE'].map((camera) => {
    const own = list.filter((c) => c.camera === camera), seconds = own.reduce((n, c) => n + c.duration, 0);
    const top = own.reduce((a, c) => (!a || c.duration > a.duration ? c : a), null);
    return { camera, cuts: own.length, seconds, share: seconds / 600, average: own.length ? seconds / own.length : null, longest: top && top.duration, longest_tc: top && top.timecode };
  }).sort((a, b) => b.seconds - a.seconds);
  renderCuts({ duration: 600, blocks: list.length, average: 600 / list.length, cuts: list, cameras, projects: ['Konzert', 'Trailer'], project: 'Konzert', output: '/Volumes/MEDIA/DEMO/Konzert - Schnittfolge.csv' });
}

/* Ablauf ohne Python vorspielen: index.html?demo=sim (Gestaltung, Aufnahmen) */
if (qp.get('demo') === 'sim') {
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const T = 7200, clips = [], islands = [], truth = new Map();
  const devs = [['A7IV', 'rec', 4], ['FX3_A', 'rec', 16], ['FX3_B', 'rec', 20], ['FX3_C', 'free', 12],
    ['FX3_D', 'free', 15], ['INSTA_01', 'free', 6], ['OTHER', 'rec', 1], ['TENTACLE_1', 'free', 1], ['TENTACLE_2', 'free', 1]];
  let k = 0;
  for (const [dev, mode, n] of devs) {
    const video = !dev.startsWith('TENTACLE');
    let t = rnd() * 120;
    const isl = `${dev}#0`;
    if (mode === 'free') islands.push({ id: isl, dev, length: 0 });
    for (let i = 0; i < n; i++) {
      const dur = dev === 'OTHER' ? 120 : n === 1 ? T - t - 30 : Math.min(T - t - 10, 60 + rnd() * (T / n) * 0.9);
      if (dur < 5) break;
      const name = `${dev}_${String(i + 1).padStart(4, '0')}`;
      const id = mode === 'free' ? isl : `${dev}/${name}`;
      if (mode !== 'free') islands.push({ id, dev, length: dur });
      const first = clips.find((c) => c.island === id);
      clips.push({ k: k++, dev, name, dur, island: id, rel: first ? t - truth.get(first.k) : 0, video });
      truth.set(k - 1, t);
      t += dur + 10 + rnd() * 120;
    }
    if (mode === 'free') islands.find((i) => i.id === isl).length = t;
  }
  const start = (id) => Math.min(...clips.filter((c) => c.island === id).map((c) => truth.get(c.k)));
  const anchor = 'TENTACLE_1#0';
  const others = islands.map((i) => i.id)
    .filter((id) => id !== anchor && !id.startsWith('OTHER')).sort(() => rnd() - 0.5);
  const ev = [['layout', { clips, islands, modes: {} }]];
  for (let i = 0; i < islands.length; i++) ev.push(['decode', { done: i, total: islands.length }]);
  const total = 719;
  others.forEach((id, i) => {
    const via = i > 3 && rnd() < 0.4 ? others[Math.floor(rnd() * i)] : anchor;
    ev.push(['pairs', { done: Math.round(((i + 1) / others.length) * total * 0.95), total }]);
    ev.push(['edge', { a: via, b: id, lag: start(id) - start(via), z: 20 }]);
  });
  ev.push(['pairs', { done: total, total }]);
  for (let i = 0; i < 20; i++) ev.push(['fine', { done: i * 13, total: 263 }]);
  ev.push(['final', { reference: 'TENTACLE_1', clips: clips.map((c) => ({
    k: c.k, start: c.dev === 'OTHER' ? null : truth.get(c.k), group: c.dev === 'OTHER' ? 1 : 0,
    method: c.dev === 'OTHER' ? 'unplaced' : c.dur < 20 ? 'chronology' : 'audio' })) }]);
  setSource('/Volumes/MEDIA/DEMO/Multicam-Dreh.fcpxmld');
  $('version').textContent = 'v' + DEMO_VERSION;
  show('running');
  let i = 0;
  const speed = Number(qp.get('speed') || 1);
  const tick = () => {
    if (i >= ev.length) { setTimeout(() => app.done(demoOverview()), 900 / speed); return; }
    const [type, data] = ev[i++];
    app.progress({ type, data });
    if (type === 'edge') app.log(`  Treffer ${data.a} ↔ ${data.b}: ${data.lag >= 0 ? '+' : '−'}${nf(2).format(Math.abs(data.lag))} s`);
    setTimeout(tick, (type === 'layout' ? 1600 : type === 'edge' ? 160 : 40) / speed);
  };
  setTimeout(tick, 300);
}

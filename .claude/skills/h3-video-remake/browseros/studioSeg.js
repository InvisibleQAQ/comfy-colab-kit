async (browser, page, seg, opts) => {
  // Colab only. Fill the Studio form for one segment from <seg>/config.json, check it, submit, and check the queued prompt.
  // seg: 'seg02'. opts: {base: absolute project folder, required: '/Users/<me>/.../outputs/<project>/' on macOS,
  //   'C:\\...\\outputs\\<project>\\' on Windows (a backslash in base selects Windows separators),
  //   port: 18998 (cors_serve.py serving <base>), submit: true}
  // config.json (paths relative to <base>, forward slashes):
  //   {dur, speed: 'standard'|'turbo', res: '480', aspect: '16:9 (Widescreen)', images: [rel], audios: [rel],
  //    anchors: [[seconds, rel]], prompt: rel}
  // Needs the saved helper studioUpload on host 127.0.0.1. No real clicks anywhere.
  // Generalized from kitSeg (Miyazaki remake, 2026-11-22) plus the project-picker guard from setFrames.
  opts = opts || {};
  if (!opts.base) return { ok: false, err: 'opts.base (absolute project folder) is required' };
  const port = opts.port || 18998;
  const sep = opts.base.includes('\\') ? '\\' : '/';
  const base = opts.base.endsWith(sep) ? opts.base : opts.base + sep;
  const p = browser.page(page);
  const colab = (await p.evaluateInPage(() => document.documentElement.dataset.kitStudio !== 'standalone'
    && window.kitStudio?.form.backend === 'colab')).value;
  if (!colab) return { ok: false, err: 'studioSeg requires the Colab workflow. Use Studio or the gate API for MiniMax H3.' };
  const cfg = (await p.evaluateInPage(async (u) => (await fetch(u, { cache: 'no-store' })).json(), 'http://127.0.0.1:' + port + '/' + seg + '/config.json')).value;
  cfg.images = cfg.images || []; cfg.audios = cfg.audios || []; cfg.anchors = cfg.anchors || [];
  cfg.res = String(cfg.res || '480').replace(/p$/i, '');
  if (cfg.res === '720') cfg.res = '480';
  if (!['480', '768'].includes(cfg.res)) return { ok: false, err: 'Colab resolution must be 480P or 768P' };
  const s = await p.readHelper('studioUpload');
  const studioUpload = eval('(' + s.match(/\x60{3}js\n([\s\S]*?)\n\x60{3}/)[1] + ')');
  const win = (rel) => base + (sep === '\\' ? rel.replace(/\//g, '\\') : rel);
  await p.evaluateInPage(async (cfg) => {
    const sleep = (ms) => new Promise(r => setTimeout(r, ms)); const q = s => document.querySelector(s);
    const ks = window.kitStudio;
    if (ks && ks.enterProject && ks.state.view !== 'project') { ks.enterProject(ks.projects.current); await sleep(300); }
    const tab = [...document.querySelectorAll('button.ks-tab')].find(b => b.innerText.trim() === '创作'); if (tab) tab.click(); await sleep(200);
    for (let i = 0; i < 40 && !q('#ks-prompt'); i++) await sleep(100);
    const c = q('.ks-collapse'); if (c && !c.classList.contains('open')) { c.querySelector('.ks-collapse-head').click(); await sleep(300); }
    const m = q('#ks-method'); if (m && m.value !== 'refs') { m.value = 'refs'; m.dispatchEvent(new Event('change', { bubbles: true })); await sleep(300); }
    const clear = async (dd) => { for (let k = 0; k < 20; k++) { const cc = q('[data-drop="' + dd + '"]'); const b = cc && [...cc.querySelectorAll('button')].find(x => /^移除/.test(x.getAttribute('aria-label') || x.title || '')); if (!b) break; b.click(); await sleep(150); } };
    await clear('images'); await clear('videos'); await clear('audios'); await clear('anchors');
    const set = (sel, v, ev) => { const e = q(sel); e.value = v; e.dispatchEvent(new Event(ev, { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); };
    set('#ks-speed', cfg.speed || 'standard', 'change'); await sleep(100);
    set('#ks-dur', String(Math.min(15, cfg.dur)), 'input'); await sleep(100);
    set('#ks-res', cfg.res, 'change'); await sleep(100);
    set('#ks-aspect', cfg.aspect || '16:9 (Widescreen)', 'change'); await sleep(150);
  }, cfg);
  const out = {};
  if (cfg.images.length) { out.img = await studioUpload(browser, page, '.ks-tiles[data-drop="images"] .ks-empty', cfg.images.map(win)); await p.waitForTime(700); }
  if (cfg.audios.length) { out.aud = await studioUpload(browser, page, 'text=+ 添加参考音频', cfg.audios.map(win)); await p.waitForTime(700); }
  if (cfg.anchors.length) { out.anc = await studioUpload(browser, page, 'text=+ 添加锚点（图 / 片段 / 音频）', cfg.anchors.map(a => win(a[1]))); await p.waitForTime(1000); }
  const st = (await p.evaluateInPage(async (a) => {
    const [cfg, port] = a; const sleep = (ms) => new Promise(r => setTimeout(r, ms));
    const minis = [...document.querySelectorAll('.ks-rows[data-drop="anchors"] input.ks-mini')];
    for (let i = 0; i < minis.length; i++) { minis[i].value = String(cfg.anchors[i][0]); minis[i].dispatchEvent(new Event('input', { bubbles: true })); minis[i].dispatchEvent(new Event('change', { bubbles: true })); await sleep(60); }
    const t = await (await fetch('http://127.0.0.1:' + port + '/' + cfg.prompt + '?t=' + Date.now(), { cache: 'no-store' })).text();
    const e = document.querySelector('#ks-prompt'); e.value = t; e.dispatchEvent(new Event('input', { bubbles: true }));
    await sleep(250);
    const f = window.kitStudio.form;
    return { backend: f.backend, speed: f.speed, dur: f.duration, res: f.res, plen: f.prompt.length, flen: t.replace(/\r\n/g, '\n').length,
      imgs: f.images.map(i => i.name), auds: f.audios.map(x => x.name), anchors: f.anchors.map(x => x.time + ':' + x.name), missing: window.kitStudio.state.missing };
  }, [cfg, port])).value;
  const want = { imgs: cfg.images.map(x => x.split('/').pop()), auds: cfg.audios.map(x => x.split('/').pop()), anchors: cfg.anchors.map(a => a[0] + ':' + a[1].split('/').pop()) };
  const ok = st.backend === 'colab' && st.res === cfg.res && JSON.stringify(st.imgs) === JSON.stringify(want.imgs) && JSON.stringify(st.auds) === JSON.stringify(want.auds)
    && JSON.stringify(st.anchors) === JSON.stringify(want.anchors) && st.plen === st.flen && !st.missing;
  if (!ok || opts.submit === false) return { ok, out, st, want };
  const before = (await p.evaluateInPage(async () => { const j = await (await fetch('/queue')).json(); return [...j.queue_running, ...j.queue_pending].map(x => x[1]); })).value;
  await p.evaluateInPage(() => { [...document.querySelectorAll('button.ks-primary')].find(b => b.innerText.includes('生成视频')).click(); });
  for (let i = 0; i < 25; i++) {
    await p.waitForTime(1000);
    const q = (await p.evaluateInPage(async (before) => {
      const j = await (await fetch('/queue')).json();
      const it = [...j.queue_running, ...j.queue_pending].find(x => !before.includes(x[1])); if (!it) return null;
      const P = it[2]; const o = { id: it[1], unet: [], guides: [], light: null, imgs: 0, auds: 0, plen: 0, len: null };
      const val = (v) => Array.isArray(v) ? P[v[0]] : null;
      for (const n of Object.values(P)) { const i2 = n.inputs || {};
        if (n.class_type === 'UNETLoader') o.unet.push(i2.unet_name);
        if (n.class_type === 'ResolutionSelector') o.megapixels = i2.megapixels;
        if (n.class_type === 'MiniMaxH3AddGuide') { const m = val(i2.frame_idx); const pf = m && val(m.inputs['values.a']); o.guides.push(pf ? pf.inputs.value : '?'); }
        if (n.class_type === 'PrimitiveBoolean' && /Lightning/.test((n._meta || {}).title)) o.light = i2.value;
        if (n.class_type === 'MiniMaxH3ReferenceToVideo') { o.imgs = Object.keys(i2).filter(x => /ref_images/.test(x)).length; o.auds = Object.keys(i2).filter(x => /ref_audios/.test(x)).length; const m = val(i2.length); const pf = m && val(m.inputs['values.a']); o.len = pf ? pf.inputs.value : '?'; }
        if (n.class_type === 'PrimitiveStringMultiline') o.plen = i2.value.length; }
      return o;
    }, before)).value;
    if (q) {
      const qok = Number(q.megapixels) === (cfg.res === '768' ? 1.0 : 0.4)
        && q.unet.some(u => /ref2va/.test(u)) && q.imgs === cfg.images.length && q.auds === cfg.audios.length
        && JSON.stringify(q.guides.map(Number)) === JSON.stringify(cfg.anchors.map(a => Number(a[0]))) && q.light === (cfg.speed === 'turbo') && q.plen === st.flen;
      return { ok: true, queued: q, queueOk: qok };
    }
  }
  return { ok: true, err: 'no new prompt in queue after 25 s' };
}

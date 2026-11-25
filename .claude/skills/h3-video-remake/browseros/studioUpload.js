async (browser, page, trigger, files) => {
  // Upload local files through a Studio file button with no real click and no file chooser:
  // an in-page .click() on the button, a one-shot patch that catches the file input it creates,
  // then CDP DOM.setFileInputFiles (fires change). trigger: CSS selector, or 'text=<button text>'.
  // Why: a real click -> chooser pulled the browser over the user's game (2026-11-20). Verified 2026-11-20.
  const p = browser.page(page);
  const armed = (await p.evaluateInPage((t) => {
    const el = t.startsWith('text=') ? [...document.querySelectorAll('button')].find((b) => b.innerText.trim() === t.slice(5)) : document.querySelector(t);
    if (!el) return { err: 'no trigger ' + t };
    document.querySelectorAll('input[data-agent-fi]').forEach((e) => e.removeAttribute('data-agent-fi'));
    const orig = HTMLInputElement.prototype.click; let got = null;
    HTMLInputElement.prototype.click = function () {
      if (this.type === 'file') { got = this; this.setAttribute('data-agent-fi', '1'); if (!this.isConnected) document.body.append(this); return; }
      return orig.call(this);
    };
    try { el.click(); } finally { HTMLInputElement.prototype.click = orig; }
    return got ? { ok: true, multiple: got.multiple } : { err: 'no file input opened by ' + t };
  }, trigger)).value;
  if (!armed.ok) return armed;
  if (files.length > 1 && !armed.multiple) return { err: 'input takes one file' };
  const raw = async (m, params) => { const r = await p.cdp(m, JSON.stringify(params)); return typeof r === 'string' ? JSON.parse(r) : r; };
  const root = (await raw('DOM.getDocument', { depth: 0 })).root.nodeId;
  const { nodeId } = await raw('DOM.querySelector', { nodeId: root, selector: 'input[data-agent-fi]' });
  if (!nodeId) return { err: 'file input vanished' };
  await raw('DOM.setFileInputFiles', { nodeId, files });
  return { ok: true, n: files.length };
}

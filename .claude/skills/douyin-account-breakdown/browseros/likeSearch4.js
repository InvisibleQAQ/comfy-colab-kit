async (browser, pid, kw, min) => {
  // Video search sorted by 最多点赞; returns {kw, n, ms, items: [[likes, title, author, date, id]]} or {kw, captcha: true}.
  // Stop searching on a captcha (about 10-12 searches in 5 min); profile and video pages keep working.
  const t0 = Date.now();
  const p = browser.page(pid);
  await p.cdp('Emulation.setDeviceMetricsOverride', JSON.stringify({width:1500,height:950,deviceScaleFactor:1,mobile:false}));
  await p.goto('https://www.douyin.com/search/' + encodeURIComponent(kw) + '?type=video');
  const isCap = async () => (await p.evaluateInPage(() => [...document.querySelectorAll('[id*="captcha"],[class*="captcha"],iframe[src*="captcha"],iframe[src*="verify"]')].some(e => { const b = e.getBoundingClientRect(); return b.width > 150 && b.height > 150 && getComputedStyle(e).display !== 'none'; }) || /拖拽到这里|请选择所有符合/.test(document.body.innerText))).value;
  const w = await p.waitForSelector('a[href*="/video/"]', {timeout: 7000});
  if (await isCap()) return {kw, captcha: true};
  if (!w.matched) return {kw, err: 'noload'};
  const ok = (await p.evaluateInPage(() => { const e=[...document.querySelectorAll('span,div,p')].filter(e=>e.textContent.trim()==='筛选').pop(); if (!e) return false; for (const t of ['pointerover','pointerenter','mouseover','mouseenter']) e.dispatchEvent(new MouseEvent(t, {bubbles: true})); return true; }, null, {settle: true})).value;
  if (!ok) return {kw, err: 'nofilterbtn'};
  const w2 = await p.waitForText('最多点赞', {timeout: 2500});
  if (!w2.matched) return {kw, err: 'nofilter'};
  await p.evaluateInPage(() => { const e=[...document.querySelectorAll('span,div')].filter(e=>e.textContent.trim()==='最多点赞').pop(); e.click(); }, null, {settle: true});
  if (await isCap()) return {kw, captcha: true};
  for (let i = 0; i < 3 && Date.now() - t0 < 19000; i++) { await p.cdp('Input.dispatchMouseEvent', JSON.stringify({type:'mouseWheel', x:700, y:600, deltaX:0, deltaY:2500})); await p.waitForTime(600); }
  const t = await p.read();
  const toN = s => s.endsWith('万') ? parseFloat(s)*1e4 : parseInt(s);
  const seen = new Set(), items = [];
  for (const m of t.matchAll(/- \[(?:合集)?(\d{1,2}:\d\d)([\d.]+万?)(.*?)\]\((https:\/\/www\.douyin\.com\/video\/(\d+))\)/g)) {
    if (seen.has(m[5])) continue; seen.add(m[5]);
    if (!m[2].endsWith('万') && toN(m[2]) >= 10000) continue;
    const rest = m[3].replace(/\s+/g, ' ');
    const am = rest.match(/@([^@#]{1,24}?)(\d+(?:分钟|小时|天|周|月|年)前|\d{4}年\d{1,2}月\d{1,2}日|\d{1,2}月\d{1,2}日|昨天|刚刚)?$/);
    const title = am ? rest.slice(0, am.index) : rest;
    items.push([m[2], toN(m[2]), title.replace(/#\S+/g,'').trim().slice(0, 50), am ? am[1].trim() : '', am ? (am[2]||'') : '', m[5]]);
  }
  items.sort((a,b) => b[1]-a[1]);
  return {kw, n: items.length, ms: Date.now()-t0, items: items.filter(x => x[1] >= (min||10000)).map(x => [x[0], x[2], x[3], x[4], x[5]])};
}

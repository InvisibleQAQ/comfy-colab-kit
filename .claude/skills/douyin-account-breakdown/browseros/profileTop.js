async (browser, pid, url, wheels, top) => {
  // Read an author's profile grid and return the top works by likes: {url, name, head, n, top: [[likes, id, desc]]}
  const p = browser.page(pid);
  await p.cdp('Emulation.setDeviceMetricsOverride', JSON.stringify({width:1500,height:950,deviceScaleFactor:1,mobile:false}));
  await p.goto(url);
  const w = await p.waitForSelector('a[href*="/video/"]', {timeout: 8000});
  if (!w.matched) return {url, err: 'noload'};
  const head = await p.grep('粉丝|获赞', {over: 'content', limit: 3});
  const t0 = Date.now();
  for (let i = 0; i < (wheels||12) && Date.now() - t0 < 12000; i++) {
    await p.cdp('Input.dispatchMouseEvent', JSON.stringify({type: 'mouseWheel', x: 700, y: 600, deltaX: 0, deltaY: 1500}));
    await p.waitForTime(450);
  }
  const s = await p.snapshot();
  const name = (s.text.match(/heading "([^"]+)" \[level=1\]/) || [])[1] || '';
  const out = [], seen = new Set();
  for (const m of s.text.matchAll(/- link "((?:[^"\\]|\\.)*)" \[ref=e\d+\] \[url="https:\/\/www\.douyin\.com\/(video|note)\/(\d+)"\]/g)) {
    if (seen.has(m[3])) continue; seen.add(m[3]);
    let txt = m[1];
    const ci = txt.indexOf('：'); const au = ci > 0 && ci < 30 ? txt.slice(0, ci) : '';
    const body = ci > 0 && ci < 30 ? txt.slice(ci + 1) : txt;
    let desc = body, mid = '';
    for (let n = Math.floor(body.length/2); n > 0; n--) { if (body.slice(0,n) === body.slice(-n) && body.length - 2*n < 60) { desc = body.slice(0,n); mid = body.slice(n, body.length-n).trim(); break; } }
    const lm = mid.match(/(\d+(?:\.\d+)?万|\d+)\s*$/);
    const likes = lm ? (lm[1].endsWith('万') ? parseFloat(lm[1])*1e4 : parseFloat(lm[1])) : null;
    out.push({id: m[3], au, likes, pin: /置顶/.test(mid), d: desc.replace(/\s+/g,' ').slice(0, 70)});
  }
  const own = out.filter(x => x.likes != null);
  own.sort((a,b) => b.likes - a.likes);
  return {url, name, head, n: out.length, top: own.slice(0, top||10).map(x => [x.likes >= 1e4 ? (x.likes/1e4).toFixed(1)+'万' : x.likes, x.id, (x.pin?'[顶]':'') + x.d])};
}

async (browser, page, times) => {
  // Draw the playing video's frames at the given seconds into a full-window grid canvas (take a screenshot after).
  const p = browser.page(page);
  return (await p.evaluateInPage(async (times) => {
    const v = [...document.querySelectorAll('video')].find(x => x.videoWidth > 0);
    if (!v) return {err: 'novideo'};
    v.muted = true; v.pause();
    const W = window.innerWidth, H = window.innerHeight;
    const portrait = v.videoHeight > v.videoWidth;
    const cols = portrait ? 4 : 2, rows = Math.ceil(times.length / cols);
    let cw = Math.floor(W / cols), ch = Math.floor(cw * v.videoHeight / v.videoWidth);
    if (ch * rows > H) { ch = Math.floor(H / rows); cw = Math.floor(ch * v.videoWidth / v.videoHeight); }
    let c = document.getElementById('__grid'); if (c) c.remove();
    c = document.createElement('canvas'); c.id = '__grid';
    c.width = W; c.height = H;
    Object.assign(c.style, {position: 'fixed', left: '0px', top: '0px', width: W + 'px', height: H + 'px', zIndex: 2147483647, background: '#000'});
    document.body.appendChild(c);
    const g = c.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
    const seek = (t) => new Promise(res => { const to = setTimeout(() => res(false), 5000); v.addEventListener('seeked', () => { clearTimeout(to); res(true); }, {once: true}); v.currentTime = t; });
    const log = [];
    for (let i = 0; i < times.length; i++) {
      const ok = await seek(times[i]);
      await new Promise(r => setTimeout(r, 120));
      const x = (i % cols) * cw, y = Math.floor(i / cols) * ch;
      g.drawImage(v, x, y, cw - 2, ch - 2);
      g.fillStyle = 'rgba(0,0,0,0.75)'; g.fillRect(x, y, 56, 22);
      g.fillStyle = '#ff0'; g.font = 'bold 16px sans-serif'; g.fillText(times[i].toFixed(1) + 's', x + 4, y + 16);
      log.push(ok ? 1 : 0);
    }
    return {portrait, cw, ch, W, H, log, dur: v.duration};
  }, times)).value;
}

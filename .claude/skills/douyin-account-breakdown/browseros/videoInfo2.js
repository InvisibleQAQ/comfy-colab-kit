async (browser, pid, vid) => {
  // One video page: {vid, ai, decl, au: {name, fans, likes, url}, title}. ai = the author declared AI or the title names an AI tool.
  const p = browser.page(pid);
  await p.cdp('Emulation.setDeviceMetricsOverride', JSON.stringify({width:1500,height:950,deviceScaleFactor:1,mobile:false}));
  await p.goto('https://www.douyin.com/video/' + vid);
  await p.waitForText('粉丝', {timeout: 7000});
  const t = await p.read();
  const au = [...t.matchAll(/\[([^\]]{1,30})\]\((https:\/\/www\.douyin\.com\/user\/MS4[^)\s]+)\)\s*\n*\s*粉丝([\d.]+万?)获赞([\d.]+万?)/g)].map(m=>({name:m[1], fans:m[3], likes:m[4], url:m[2].split('?')[0]}))[0] || null;
  const decl = ((await p.grep('作者声明', {over: 'content', limit: 2})).match(/作者声明[：:]\s*([^\n]{0,30})/) || [])[1] || '';
  const title = ((t.match(/^# (.+)$/m)||[])[1] || '').replace(/\[([^\]]*)\]\([^)]*\)/g,'$1');
  const ai = /AI/i.test(decl) || /AI生成|即梦|可灵|seedance|LibTV|AIGC|ai创作|AI动画|AI短剧|ai动画|海螺|vidu/i.test(title);
  return {vid, ai, decl, au, title: title.slice(0,100)};
}

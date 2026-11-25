# 抖音的 BrowserOS 助手

BrowserOS neo 把助手存在浏览器自己的配置里，不在仓库里，换电脑后要重新存一遍。这里存的是 2026-11-23 导出的最新版，host 是 `douyin.com`。

| 文件 | 存成的助手名 | 调用 | 返回 |
| :-- | :-- | :-- | :-- |
| `profileTop.js` | `profileTop` | `(browser, pid, 主页URL, 滚动次数=12, 前N=10)` | 作者名、页头粉丝和获赞、按点赞排的前 N 条作品 |
| `videoInfo2.js` | `videoInfo2` | `(browser, pid, 视频ID)` | 作者（名字、粉丝、获赞、主页）、作者声明、标题、是否 AI |
| `likeSearch4.js` | `likeSearch4` | `(browser, pid, 关键词, 最低点赞=10000)` | 按「最多点赞」排的视频搜索结果；遇到验证码返回 `captcha: true` |
| `frameGrid.js` | `frameGrid` | `(browser, pid, [秒数...])` | 在视频页上把这些时间点的画面画成一张满窗口的网格，之后用 screenshot 工具截图 |

用之前知道这几件事（2026-11-23 实测）：

- BrowserOS 的窗口太窄，搜索页的「筛选」会被挤到屏幕外。这几个助手都先用 CDP `Emulation.setDeviceMetricsOverride` 把视口设成 1500×950。
- 5 分钟内搜十来次就会弹图片验证码。不要去解，停止搜索；主页、视频页和 `?type=user` 搜索不受影响。
- 视频搜索就算选了「最多点赞」，结果也多是最近一周的。找老的爆款，先从一个视频页找到作者，再用 `profileTop` 读主页网格。

## 装到新电脑的 BrowserOS

在 `mcp__browseros-neo__run` 里执行。运行环境读不了本地文件，所以先用 Read 读出 `.js` 文件，把全文以 JSON 字符串的形式贴进代码：

```js
const p = await browser.open('https://www.douyin.com/robots.txt');   // 任何 host 为 douyin.com 的页面都行
await p.saveHelper('profileTop', "<profileTop.js 全文>");
// videoInfo2、likeSearch4、frameGrid 同样各存一次
const names = (await p.listHelpers()).helpers.map(h => h.name);
await p.close();
return names;
```

调用时先读出来：

```js
const s = await page.readHelper('profileTop');
const profileTop = eval('(' + s.match(/\x60{3}js\n([\s\S]*?)\n\x60{3}/)[1] + ')');
return await profileTop(browser, pageId, 'https://www.douyin.com/user/MS4...', 12, 10);
```

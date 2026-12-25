# Studio 的 BrowserOS 助手

默认打开[工作室](http://127.0.0.1:8080/_gate/studio)，通过网关 API 用 MiniMax H3 生成视频，原生 480P。用 `studioUpload` 上传素材，按 [SKILL.md 第 7 步](../SKILL.md#7-在-studio-里生成)核对并提交，保存任务 ID。程序调用见[网关接口](../../../../docs/AGENT_SKILL.md#minimax-h3-video)。

BrowserOS neo 把助手存在浏览器自己的配置里，不在仓库里，换电脑或换浏览器配置后就没有了。这里存的是源码，host 都是 `127.0.0.1`。

| 文件 | 存成的助手名 | 作用 |
| :-- | :-- | :-- |
| `studioUpload.js` | `studioUpload` | 不用真实点击、不弹文件选择框，把本地文件传进 Studio 的某个上传按钮。用法见 SKILL.md 第 7 步 |
| `studioSeg.js` | `studioSeg` | 仅限 Colab 工作流。按 `<seg>/config.json` 填好一段的表单（模式、时长、清晰度、画幅、参考图、参考音频、锚点、提示词），核对表单，提交，再核对排队的 prompt |

为什么不用真实点击：浏览器和用户共用一台电脑，「真实点击 → 文件选择框」会把浏览器拉到最前面，把用户正在玩的游戏切出去（2026-11-20）。

## 装到新电脑的 BrowserOS

在 `mcp__browseros-neo__run` 里执行。运行环境读不了本地文件，所以先用 Read 读出 `.js` 文件，把全文以 JSON 字符串的形式贴进代码。`studioSeg` 依赖 `studioUpload`，两个都要存：

```js
const p = await browser.open('http://127.0.0.1:8080/_gate/status');   // 任何 host 为 127.0.0.1 的页面都行
await p.saveHelper('studioUpload', "<studioUpload.js 全文>");
await p.saveHelper('studioSeg', "<studioSeg.js 全文>");
const names = (await p.listHelpers()).helpers.map(h => h.name);
await p.close();
return names;
```

## 仅在用户指定 Colab 时使用 studioSeg

1. 在项目目录（`outputs/<项目>/`）起一个本地文件服务，让 Studio 页面能读到提示词和配置：

   ```bash
   cd outputs/<项目> && python ../../.claude/skills/h3-video-remake/scripts/cors_serve.py 18998
   ```

2. 每段写一个 `segNN/config.json`，路径都相对项目目录、用正斜杠。省略 `res` 或沿用旧值 `720` 时，助手都会选择 480P。用户指定 768P 时填 `"768"`。

   ```json
   {"dur": 12.6, "speed": "standard", "res": "480", "aspect": "16:9 (Widescreen)",
    "images": ["refs/char_a.png"], "audios": ["refs/voice_a.wav"],
    "anchors": [[0, "seg01/refs/anchor_00.000.png"], [2.85, "seg01/refs/anchor_02.850.png"]],
    "prompt": "seg01/prompt_v1.txt"}
   ```

3. 在 Studio 标签页（`127.0.0.1:18188`，已进入项目并手动选中「Colab · 工作流」）上调用：

   ```js
   const s = await page.readHelper('studioSeg');
   const studioSeg = eval('(' + s.match(/\x60{3}js\n([\s\S]*?)\n\x60{3}/)[1] + ')');
   return await studioSeg(browser, pageId, 'seg01', {base: '/Users/<me>/.../outputs/<项目>/', port: 18998});
   // Windows 上 base 写成 'C:\\...\\outputs\\<项目>\\'，带反斜杠就按 Windows 路径拼
   ```

   返回 `ok: false` 时表单和配置对不上，不会提交；`queueOk: false` 时排队的 prompt 不对（清晰度、模型、参考数量、锚点秒数、闪电开关或提示词长度），立刻 `/interrupt`。先传 `submit: false` 只填表、不提交，看一遍再交。

`studioSeg` 是复刻宫崎英高短片时的 `kitSeg`（2026-11-22 用过）改的：项目目录改成必填参数，加了 `setFrames` 里进入项目的那段判断（2026-11-20 验证过）。改过以后还没在 G4 上跑过。

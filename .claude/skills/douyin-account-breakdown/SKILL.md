---
name: douyin-account-breakdown
description: 拆解一个抖音账号为什么能做成：用 BrowserOS neo 读主页作品网格、合集和样本视频页，按对照组选样本，下载后用 GPU 做代理文件，让 Gemini 或 Qwen 逐条看片，用浏览器联系表核对画面和字幕，最后写一份带证据等级的报告（视频好在哪里、账号为什么起量、哪些做法可以借鉴）。用户说「分析这个抖音号」「这个账号为什么火」「拆解某某的视频」「全方位赏析这个博主」时使用。不负责按大圆镜的路子做自己的片子（见 dayuanjing-kepu-video 技能），也不负责逐段复刻视频（见 h3-video-remake 技能）。
---

# 抖音账号成功拆解

本手册把「这个账号为什么能做成」拆成两个问题，分开回答：

- **视频好在哪里**：逐拍精读几条代表作，每个判断落到一句旁白或一个画面。
- **账号为什么起量**：用全部作品的点赞、发布时间、题材和合集数据找出起量的时间点，再看那段时间同时发生了什么。

产出是一份 Markdown 报告，加上可复查的数据文件、模型看片记录和联系表截图。

2026-11-19 用本手册拆解过「大圆镜科普」：195 条作品、16 个合集、11 条样本。报告和数据在本地的 `00_da_yuan_jing_learning/`，没有进仓库。从那份报告里提炼出的做片经验，见 `dayuanjing-kepu-video` 技能。

## 前置条件

- BrowserOS neo 可用，并且已登录抖音（验证时是登录状态，未登录能看到多少没有试过）。
- 找对标作品和作者时可以用存好的抖音助手 `profileTop`（主页按点赞排序）、`videoInfo2`（作者和 AI 声明）、`likeSearch4`（按点赞搜索，遇验证码即停）、`frameGrid`（视频页联系表）。源码、用法和装到新电脑的方法见 `browseros/README.md`。
- 仓库根目录的 `.env` 配好以下变量。只引用变量名，不打印、不提交变量值：
  - 看片首选：`GEMINI_BASE_URL`、`GEMINI_API_KEY`、`GEMINI_MODEL`、`GEMINI_PROTOCOL`
  - 备选：`BAI_LIAN_BASE_URL`、`BAI_LIAN_API_KEY`、`BAI_LIAN_MODEL`（能接收视频的 omni 模型，例如 `qwen3.5-omni-plus`）
  - `GEMINI_MODEL` 是 qwen3.7-plus 时（2026-11-19 实测）：`watch.py gemini` 只能走 chat 分支的 `video_url`；`GEMINI_PROTOCOL=OPENAI_RESPONSE` 会返回 400。它不接收音频，视频里的音轨会被丢掉，旁白和台词要用 omni 模型听。6.5 分钟、12 MB 的代理文件约 55 秒、约 13.4 万个视频 token。
  - `GEMINI_MODEL` 是 qwen3.8-max-0902 时 (2026-12-10 实测): 同样是 `OPENAI_RESPONSE` 返回 400 ("Input file must be a valid PDF"). 不改 `.env`, 在命令前加 `WATCH_GEMINI_PROTOCOL=chat` 走 chat 分支即可. 3.5 到 9 分钟的代理文件每条 6 到 8 分钟出结果; 能读出烧录字幕, 但听不到声音, 配音和 BGM 用 `watch.py qwen` (omni) 另外听.
  - Vertex AI (2026-12-19 起 `.env` 的默认): `GEMINI_PROTOCOL=VERTEX` / `BAI_LIAN_PROTOCOL=VERTEX` 让 `watch.py gemini` / `qwen` 把视频发给 Vertex 上的 `GEMINI_MODEL` / `BAI_LIAN_MODEL` (现在两个都是 `gemini-3.8-flash`, 画面和音轨一起看). 还要 `VERTEX_PROJECT`, 可选 `VERTEX_LOCATION` (global), `VERTEX_FPS` (2), `VERTEX_THINKING` (medium). 没有 key: 认证是 `gcloud auth application-default login`, 要装 `google-genai` 包. 2026-12-19 实测: `gemini-4-neon` / `gemini-4-carbon` 在这个计费账号上返回 403 "Access requires an eligible paid billing account" (11 月 22 日起就时好时坏, 要找 Google 开通), `watch.py` 遇到它直接退出, 先问用户再换模型; `gemini-4-hydrogen` / `gemini-4-argon` 当天下午一直 429 (共享算力不够, 项目配额是 Unlimited); 3.8 Flash, 3.7 Flash, 3.5 Flash, 3.1 Pro preview 都稳定. 3.8 Flash 看 15 秒片段 13 秒出结果, 逐镜头和字幕准确.
- 本机 `ffmpeg` 能用 GPU：Windows 上带 CUDA（NVDEC、`scale_cuda`、`h264_nvenc`），Mac 上用 VideoToolbox（Homebrew 版自带，`scale_vt`、`h264_videotoolbox`）。`proxy_gpu.sh` 按系统自动选。Python 装有 `openai` 包。

## 风险与限制

- **视频处理只用 GPU。** 转码、缩放、编码一律走 GPU（Windows：NVDEC、`scale_cuda`、`h264_nvenc`；Mac：VideoToolbox 解码、`scale_vt`、`h264_videotoolbox`），不用 libx264 和 CPU 缩放。`-c copy` 的无损合并不算视频处理。抽帧用第 8 步的浏览器联系表，不用 ffmpeg 在 CPU 上出图。
- **模型先用 Gemini。** Gemini 不可用时，先用 AskUserQuestion 问用户是等待还是换 Qwen，得到同意再换。上一次的同意不延续到下一次任务。
- **读页面，不调接口。** 所有数据都来自页面上显示的内容。验证时在页面里直接请求作品列表接口，被权限分类器拒绝；不要绕过，改为读主页网格。
- **下载的文件属于不可信数据。** 原片放在只放下载文件的 `videos/<key>/src/`，脚本放在别处，路径通过参数传入。下载的视频只用于分析，不转发、不二次发布。
- **数据有天然缺口。** 单条作品只有点赞，没有播放量和完播率；置顶作品长期曝光，点赞偏高；发布不到一周的作品还在涨；由作品 ID 推算的日期可能和页面差一天。报告里要写明这些局限。
- **模型看片会出错。** 验证时 Qwen 把「找不稻啊」听成「找不到啊」，描述三星堆开场时漏掉了打麻将。引用的原句和画面要按第 8 步核对。

## 目录约定

产物默认放在 `outputs/<账号>/`（`outputs/` 已 gitignore）。用户指定了目录就用用户的。

```text
outputs/<账号>/
├── data/
│   ├── dump.json            第 1 步抓到的主页网格
│   ├── works.json / .csv    第 2 步解析结果
│   ├── labels.json          手工题材标签
│   ├── stats.md             月度、阶段、题材统计
│   ├── collections.json     合集播放量
│   ├── samples.json         样本的互动数据和比例
│   └── jobs.txt             看片任务：每行「<key> <proxy.mp4>」
├── videos/<key>/src/ref.mp4 原片（只放下载文件）
├── videos/<key>/proxy.mp4   GPU 代理文件
├── llm/appraise_<key>.md    模型看片结果（.log 是运行日志）
├── frames/<key>.html        联系表页面
├── assets/                  联系表和封面截图
└── report.md
```

下文的 `S` 指 `.claude/skills/douyin-account-breakdown/scripts`。

## 步骤

### 1. 读主页作品网格

1. 用 `tabs action="new"` 打开账号主页 `https://www.douyin.com/user/<sec_uid>`，记下页头的粉丝数、获赞数、作品数、简介和认证主体。
2. 网格是懒加载的。`page.scroll` 和按 End 键都不会触发加载，要用 CDP 发滚轮事件。每次 `run` 不超过 30 秒，重复执行，直到页面出现「没有更多」或作品数不再增加：

   ```js
   const p = browser.page(<pageId>);
   const t0 = Date.now();
   for (let i = 0; i < 30 && Date.now() - t0 < 20000; i++) {
     await p.cdp('Input.dispatchMouseEvent', JSON.stringify({type: 'mouseWheel', x: 500, y: 600, deltaX: 0, deltaY: 1500}));
     await p.waitForTime(500);
   }
   const s = await p.snapshot();
   return {n: new Set(s.text.match(/douyin\.com\/(video|note)\/\d+/g) || []).size, end: /没有更多/.test(s.text)};
   ```

3. 加载完后，用下面的脚本取出每张卡片的链接文字，`maxChars` 设为 300000。把返回的 JSON 存成 `data/dump.json`：

   ```js
   const p = browser.page(<pageId>);
   const s = await p.snapshot();
   const out = [], seen = new Set();
   for (const m of s.text.matchAll(/- link "((?:[^"\\]|\\.)*)" \[ref=e\d+\] \[url="https:\/\/www\.douyin\.com\/(video|note)\/(\d+)"\]/g)) {
     if (seen.has(m[3])) continue;
     seen.add(m[3]);
     out.push({id: m[3], kind: m[2], text: m[1]});
   }
   return {n: out.length, items: out};
   ```

4. 滚回顶部，再按三个深度滚动，用 screenshot 工具截下网格，存为 `assets/covers_*.jpg`。封面模板的变化常常和起量时间重合。`run` 里的 `page.screenshot` 只返回元数据，截图要用单独的 screenshot 工具。

### 2. 解析和统计

1. 解析：

   ```bash
   python S/parse_works.py data/dump.json data --author <账号名>
   ```

   把输出的点赞合计和页头的获赞数对比。验证时两者是 3277.9 万和 3343.8 万，差距在 2% 左右。差距明显更大时，先检查网格有没有加载完。

2. 打开 `data/works.csv` 逐条阅读，手工给每条作品打一个题材代码，写进 `data/labels.json`（格式见 `templates/labels_example.json`）。验证时用了 12 个代码。用模型自动分类的做法没有验证过。
3. 先不分阶段跑一次，看月度表：

   ```bash
   python S/works_stats.py data/works.json --labels data/labels.json
   ```

4. 在月度表里找点赞中位数跳变的月份，划出阶段（起步、第一波、平台期、第二波之类），再带上阶段重跑，结果写进 `data/stats.md`：

   ```bash
   python S/works_stats.py data/works.json --labels data/labels.json \
     --era "起步:2024-10-01:2025-06-30" --era "第二波:2026-07-01:2026-12-31" --out data/stats.md
   ```

5. 重点看题材表里「同一题材在不同阶段」的中位数。验证时生命科学、历史悬案、医学三个题材，第二波的中位数是平台期的 3 到 6 倍，说明起量不只是因为换了题材。作品数只有一两条的格子不要拿来比。

### 3. 读合集

在主页点「合集」标签（从 `snapshot({mode: 'interactive'})` 里找 `tab "合集"` 的 ref，再 `page.click`），读出每个合集的名称、集数和播放量，手工整理进 `data/collections.json`。单条作品没有播放量，合集播放量是唯一的播放数据。

### 4. 按对照组选样本

样本按对照组选，不要只挑爆款。每组控制一两个变量，只让结果不同：

| 对照方式 | 验证时的例子 |
| :--- | :--- |
| 同一周、同一题材方向，一高一低 | 怪诞虫 56.5 万 / 胰岛素 12.1 万 |
| 同一合集、同一包装，一高一低 | 玩梗 31.3 万 / 年薪 50 万 13.1 万 |
| 同一题材、同一开头手法，一高一低 | 麻醉 76.4 万 / 淋病 1.0 万 |
| 同一套包装，突破作和稳定水平作 | 三星堆、水稻 / 茶叶、小麦 |
| 每一波起量的代表作 | 端粒与凋亡 142.0 万 |

8 到 12 条为宜。在样本表里标出置顶作品和发布不到一周的作品。

### 5. 读样本视频页

每次 `run` 并行打开不超过 5 个视频页，等 `video` 元素出现，再用 `page.read()` 读取：

- **互动数据**：在「举报发布时间：」前面，点赞、评论、收藏、转发四个数字连在一起，例如 `56.5万19873.2万4.2万` 是点赞 56.5 万、评论 1987、收藏 3.2 万、转发 4.2 万。按「万」和位数手工切分，有歧义时截图核对。
- **热评**：「全部评论」之后到「[广告投放]」之前的文字。
- **章节要点**：页面上「章节要点」一段，列出了章节、人名和年份，第 8 步用来核对模型听到的专有名词。
- **音视频地址**：抖音用 DASH，视频和音频是两个地址。`read` 读不到，要在页面里取资源列表，再去掉 `range` 参数：

  ```js
  const r = await p.evaluateInPage(() => [...new Set(performance.getEntriesByType('resource')
    .map(e => e.name).filter(n => /douyinvod/.test(n)).map(n => n.replace(/[?&]range=[^&]*/, '')))]);
  ```

  地址里含 `media-video-` 的是视频（验证时是 `media-video-hvc1`），含 `media-audio-` 的是音频。

把每条样本的互动数据算成「收藏 / 赞」「转发 / 赞」「评论 / 赞」，写进 `data/samples.json`。验证时，点赞最高的 4 条里有 3 条转发 / 赞在 0.17 以上，茶叶、小麦只有 0.04 到 0.05。

### 6. 下载并做代理文件

```bash
bash S/dl.sh videos/<key>/src '<视频地址>' '<音频地址>'
bash S/proxy_gpu.sh videos/<key>/src/ref.mp4 videos/<key>/proxy.mp4
```

地址读到后尽快下载。下载失败时，重新打开视频页读取新地址。`proxy_gpu.sh` 输出长边 768、12 fps、约 190 kbps 的代理文件，7 分钟的视频约 10 MB，可以直接内嵌在请求里发给模型。

### 7. 模型看片

1. 复制 `prompts/appraise.txt`，把 `{ACCOUNT}` 和 `{DURATION}` 换成账号名和样本的大致时长，存为 `llm/prompt.txt`。不要把点赞数写进提示词，让模型盲看。
2. 先用一条样本试 Gemini：

   ```bash
   python S/watch.py gemini llm/prompt.txt llm/appraise_<key>.md videos/<key>/proxy.mp4
   ```

   脚本输出「is down on the gateway」时，说明网关没有这个模型的渠道。按「风险与限制」先问用户，同意后再把下面命令里的 `gemini` 换成 `qwen`。

3. 批量看片，默认 3 条并行，已有结果的会跳过：

   ```bash
   bash S/watch_all.sh gemini llm/prompt.txt data/jobs.txt llm
   ```

4. 并排读各条的同一节，例如开头和结尾：

   ```bash
   python S/sections.py 2,10 llm/appraise_*.md
   ```

模型的评价只是素材，不是结论。验证时用旧版提示词让模型给 11 条样本打分，总分都在 79 到 87 之间，开头一项全是 9 分，分不出爆款和普通作品。所以新版提示词不再打分，改为列出强项和弱项。

### 8. 人工核对画面和原句

1. 生成联系表页面：

   ```bash
   # 总览：代理文件，6 列，每 15 到 30 秒一格
   python S/sheet_html.py frames/<key>.html videos/<key>/proxy.mp4 0 20 40 60 …
   # 核对原句：原片，2 列，取转写里的时间点前后各 1 秒
   python S/sheet_html.py --cols=2 frames/<key>_big.html videos/<key>/src/ref.mp4 126 127 128
   ```

2. 在 BrowserOS 里用 `run` 打开：先 `browser.open('about:blank')`，再 `page.goto('file:///<绝对路径>')`。`navigate` 工具不接受 `file:` 地址。等两三秒让每格停稳，再用 screenshot 工具截图，存为 `assets/frames_<key>.jpg`。
3. 报告里引用的每一句原话，至少满足一条：在原片截图的字幕上对过；和另一个模型的转写一致；或者在报告里注明「来自模型转写」。
4. 人名和年份和第 5 步的「章节要点」核对。

联系表由浏览器解码。2026-11-19 在 `chrome://media-internals` 里核对过：一张 12 格、6 列的 H.264 代理文件联系表，一张 4 格、2 列的 HEVC 原片联系表，以及两张 2 格的测试页，每一格都由 `D3D11VideoDecoder` 解码，`kIsPlatformVideoDecoder` 为 `true`，即硬件解码。核对方法：先打开 `chrome://media-internals`，再加载联系表页面，逐个点开 `file://` 播放器看这两个属性。先开联系表、后开 media-internals 时，列表里只出现一部分播放器。换了机器、浏览器，或者格数明显更多时，按同样的方法重新核对。

### 9. 写报告

按 `templates/report_skeleton.md` 的结构写，用 tech-doc-style-chinese 的写法。要点：

- 每个结论标证据等级：【实测】来自页面数据，【观看】来自模型看片或人工看帧，【推断】是解释，可能有别的解释。
- 第一部分「视频好在哪里」放在最前面。挑 3 条最好的样本逐拍精读，表格列为「时间 | 画面 | 旁白或台词 | 这一拍在做什么」，再把各条反复出现的做法归成技法目录，最后放一个反例。
- 第二部分「账号为什么起量」。几个因素在时间上重合时，写明分不开各自的贡献，不要挑一个当原因。
- 小样本里的相关性要写「有反例」并列出反例。
- 第三部分写可借鉴的做法，按制作顺序排列；机构背景、平台资源这类学不来的部分单独说明。
- 写完后逐条核对：每个数字能在 `data/` 里找到出处，每句引文都按第 8 步核对过。

## 踩过的坑

| 现象 | 原因 | 处理 |
| :--- | :--- | :--- |
| 某条作品的点赞是「2025」 | 简介里的数字被当成了点赞 | 卡片文字是「简介 + 中间段 + 简介」，只从中间段取点赞（`parse_works.py` 已处理） |
| 网格滚动后不加载 | 懒加载只响应真实的滚轮事件 | 用 CDP `Input.dispatchMouseEvent` 发 `mouseWheel` |
| 下载的视频没有声音 | 抖音的音视频是两个 DASH 地址 | 两个都下载，用 `-c copy` 合并（`dl.sh`） |
| 横屏视频被压扁 | Windows 上 ffprobe 的输出带回车，宽高比较失败 | `proxy_gpu.sh` 已用 `tr -d '\r\n'` 处理，并按长边缩放保持宽高比 |
| 第一批代理文件用了 libx264 | 默认写成了 CPU 编码 | 用户明确禁止 CPU 处理视频，全部改用 NVDEC + `scale_cuda` + NVENC 重做 |
| Gemini 返回 503「No available channel」 | 网关下线了该模型的渠道，重试无效 | `watch.py` 直接退出；问用户后再换 Qwen |
| QSV 抽帧失败 | 本机没有 Intel 显卡 | 用浏览器联系表抽帧 |
| 在页面里请求作品接口被拒绝 | 权限分类器拦截 | 不绕过，读主页网格 |
| 模型把人名、台词听错 | 语音识别误差 | 按第 8 步对字幕和「章节要点」 |
| 模型打分分不出爆款 | 工艺是门槛，爆不爆取决于选题和传播 | 提示词不再打分；爆款原因从对照组和互动数据里找 |

## 验证状态

- 2026-11-19 拆解大圆镜科普时，以上步骤都实际跑过。
- 脚本搬进本技能后重新跑过：`parse_works.py` 和 `works_stats.py` 在当时的主页数据上复现了报告里的月度、阶段和题材表（只有一处并列名次顺序不同）；`proxy_gpu.sh` 改成按长边缩放后，在竖屏和 4:3 横屏原片上各试了 2 秒；`watch_all.sh` 和 `watch.py qwen` 在 2 秒片段上跑通；`sheet_html.py` 生成的页面在 BrowserOS 里确认是硬件解码；`sections.py` 在旧的看片结果上跑通。
- `watch_all.sh` 另外验证了两个边界情况：任务文件最后一行没有换行时不会漏掉；所有任务都已有结果时不启动任何任务。
- 没有重新跑过的：`watch.py gemini` 的成功路径（当天网关仍然 503，只验证了快速退出）；`dl.sh`（只加了建目录和删临时文件两行）；新版 `appraise.txt`。新版提示词和验证时的版本相比，去掉了打分，第 6 节改成不打分的情绪描述，第 3、7、11、13 节加了几问（统摄比喻、比喻和画面的对照、观众会不会在评论区讲自己、台词注明说话人），并要求听不清的专有名词标「(?)」。这一版还没有在真实视频上跑过。

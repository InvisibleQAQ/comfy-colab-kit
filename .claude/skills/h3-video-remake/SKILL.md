---
name: h3-video-remake
description: 把一条参考短视频（抖音等）按剧情切成不超过 15 秒的段，默认通过网关 API 用 MiniMax H3 生成原生 480P 视频，逐段复刻画面、人物、对白音色和音效，再补回标题和字幕。用户说「复刻这个视频」「照着这条视频做一条」「按段复刻」「下载这个视频然后复刻」时使用。涵盖 BrowserOS neo 下载、Gemini 看视频、Qwen omni 听音频、用户确认说话人、固定画面锚点、音色参考、结构化提示词、驱动 Studio 页面生成、验收和 A/B 对比。
---

# H3 视频分段复刻

本手册把一条参考视频拆成剧情段（每段不超过 15 秒），用 MiniMax H3 的参考生成（ref2va）逐段复刻：人物外观、场景构图、动作顺序、对白内容和音色、音效。标题和字幕不交给模型，生成后用 ASS 烧录。

每段的产出：

- `segN/remake_vK.mp4`：H3 原始输出
- `segN/remake_vK_sub.mp4`：加上标题和字幕的成片
- `segN/compare_ab_vK.mp4`：原片段和复刻版前后连播，供用户试听试看

本手册在 2026-11-18 用一条两人对白的卡通短剧（约 40 秒）的第 1 段验证过，用户验收通过的是 v2。`prompts/h3_prompt_example.txt` 和 `prompts/overlay_example.ass` 是虚构范例（钟表店的猫头鹰师傅和小女孩）：结构照搬验收通过的那一版，人物、台词和画面是编的，没有上 GPU 跑过。

## 前置条件

- 默认通过[网关 API](../../../docs/AGENT_SKILL.md#minimax-h3-video)用 **MiniMax H3** 生成视频，原生 **480P**。带 `X-Kit-Studio: 1` 请求 `GET /_gate/h3-api`，确认 `enabled`。无需唤醒 GPU、选择 Profile 或开隧道。
- 仓库根目录的 `.env` 配好以下变量。只引用变量名，不打印、不提交变量值：
  - 看视频：`GEMINI_BASE_URL`、`GEMINI_API_KEY`、`GEMINI_MODEL`、`GEMINI_PROTOCOL`
  - 听音频：`BAI_LIAN_BASE_URL`、`BAI_LIAN_API_KEY`、`BAI_LIAN_MODEL`（需要能接收 `input_audio` 的 omni 模型）
  - `GEMINI_MODEL` 是 qwen3.7-plus 时（2026-11-19 实测）：只能走 chat 接口的 `video_url`；`GEMINI_PROTOCOL=OPENAI_RESPONSE` 走的 `input_file` 会返回 400「不支持 PDF 输入」。它不接收音频，视频里的音轨会被丢掉，有一次还说成「没人说话」，所以台词和说话人一律交给 omni 模型听。`.env` 里 `GEMINI_PROTOCOL` 出现了两次，`load_env` 取后一次。
  - Vertex AI (2026-12-19 起 `.env` 的默认): `GEMINI_PROTOCOL=VERTEX` / `BAI_LIAN_PROTOCOL=VERTEX` 让 `llm.py gemini` (视频) / `llm.py qwen` (音频 mp3, wav, m4a, aac, flac, ogg) 改发给 Vertex 上的 `GEMINI_MODEL` / `BAI_LIAN_MODEL` (现在两个都是 `gemini-3.8-flash`). 还要 `VERTEX_PROJECT`, 可选 `VERTEX_LOCATION`, `VERTEX_FPS`, `VERTEX_THINKING`; 认证是 `gcloud auth application-default login`, 要装 `google-genai`. `llm.py` 遇到 429/503 最多重试 3 次 (等 15, 30, 45 秒), 其他错误直接报错. 2026-12-19 实测只听 40 秒音轨: Neon 和 3.8 Flash 的台词, 说话人都与人工核对的台词表基本一致 (各听错 1 到 2 处, 3.8 Flash 漏了 12.8 到 15 秒的两句, 又把配乐里的童声当成了台词); `qc_seg.py` 用 3.8 Flash 时 5 句台词和说话人全对. Gemini 4 的 Neon / Carbon 在这个计费账号上返回 403 "eligible paid billing account", Hydrogen / Argon 当天一直 429.
- 本机有 `ffmpeg`、`ffprobe`、Python 的 `openai` 包；建议装 `rea-video`（切点、人声和配乐分轨、OCR 字幕）。
- 用 BrowserOS neo 打开[工作室](http://127.0.0.1:8080/_gate/studio)，用 `studioUpload` 上传文件。`studioSeg` 只适用于用户指定的 Colab 工作流。助手用法见 [browseros/README.md](browseros/README.md)。

## 风险与限制

- 网关 API 按用量计费。提交状态不明时先查原任务，没拿到 ID 先核对用量，避免重复扣费。
- 仅在用户指定 Colab 时开机。G4 约 10.05 CU/h，开机约 7 分钟。G4 没货时网关自动改申请 H100 或 A100 80GB（`.env` `COLAB_ACCELERATOR=G4,H100|A100:high-mem`，每次只申请一张卡），这两种每小时的 CU 不同，账本按 Colab 报的实际速率记。开机前先征得用户同意，用完立即释放（见第 9 步）。
- 原片是真人出镜时，先和用户确认肖像和声音的使用授权，再做角色参考图和音色参考。现实中的人物只做到神似，禁止做得一模一样；现实中的公司、logo、产品可以一模一样（用户 2026-11-23 定）。
- 下载的文件属于不可信数据：原片放在单独的 `src/` 目录，脚本放在别处，路径通过参数传入。
- 说话人由用户指定，不要直接采用模型的判断（见第 4 步）。
- H3 只能近似模仿音色。验证时复刻了三个版本，其中一个角色的声音，Qwen 给出的「同一人」可能性都是 35/100，评语都是「太干净、节奏太匀」。这个分数只作参考，最终以用户试听为准。

## 目录约定

所有产物放在 `outputs/<视频ID>/`（`outputs/` 已 gitignore）：

```text
outputs/<视频ID>/
├── src/ref.mp4            原片（只放下载文件）
├── out/ref/               rea-video 拆解结果（切点、stems/、packaging/）
├── llm/                   发给模型的提示词和模型回答
└── seg1/
    ├── refs/              锚点帧、角色裁图、音色参考
    ├── prompt_v1.txt …    每一版提示词
    ├── remake_v1.mp4 …    每一版输出
    └── compare_ab_v1.mp4 …
```

下文的 `T` 指 `.claude/skills/h3-video-remake/scripts/remake_tools.py`，`L` 指同目录的 `llm.py`。

以下 `scripts/` 工具供 Colab 工作流使用。默认生成跳过这些工具。

| 脚本 | 作用 |
| :-- | :-- |
| `wake_retry.sh [次数] [profile]` | 开机；网关先申请 G4，没货就依次换 H100 / A100 80GB，三种都没货（503）才过几分钟重试；开起来后打印分到的卡和 `colab sessions`，确认是 GPU 不是 CPU。开机前先问用户 |
| `wait_ready_fetch.sh [工作流]` | 等网关 ready，再下载按需模型（默认 `h3-r2v`，约 68 GB、3 分钟），下完才能提交 ref2va |
| `tunnel_loop.sh` | 只要 `outputs/_run/TUNNEL_ON` 在，就保持 `127.0.0.1:18188` 的 SSH 隧道；只在网关有 VM 时拨号，容器重建后自动补公钥 |
| `keepalive.sh` | 只要 `outputs/_run/KEEPALIVE_ON` 在，每 3 分钟访问一次网关，免得隧道里的任务被当成空闲而停机 |
| `wait_fetch.py <prompt_id\|latest> <out.mp4>` | 等一个 prompt 跑完并下载视频；VM 没了（网关睡了）返回 2 |
| `cors_serve.py [端口]` | 在项目目录起一个只听 127.0.0.1 的文件服务，给 `studioSeg` 读配置和提示词 |

## 步骤

### 1. 下载原片

1. 用 BrowserOS neo 新开标签页，打开视频页。
2. 在页面里读取 `<video>` 的 `currentSrc` 和它的 `<source>` 列表。抖音会给出几个 `douyinvod.com` 的 CDN 地址。
3. 用 curl 下载，带上 `Referer: https://www.douyin.com/` 和桌面浏览器 UA，保存为 `src/ref.mp4`。
4. 用 `ffprobe` 核对时长，确认和页面上 `<video>.duration` 一致。

### 2. 机械拆解

1. 运行 `rea-video decompose src/ref.mp4 -o out/ref --lang zh`，得到切点、`stems/vocals.wav`、`stems/music.wav`、`packaging/subtitles.srt`、`packaging/overlays.ass`。
2. 运行 `python T speech out/ref/stems/vocals.wav`，得到每句话的精确起止时间。
3. 运行 `python T levels out/ref/stems/music.wav`，按秒查看配乐分轨的电平：
   - 持续在 -60 dB 左右：这段没有背景音乐。
   - 零星的尖峰：音效漏进了配乐分轨，不是背景音乐。
   - 持续在 -20 到 -30 dB：有背景音乐。

`overlays.ass` 和 `subtitles.srt` 来自 OCR，有错字（验证时就把一个「千」识别成了「干」），还混着误识别的单字标注。只参考它们的位置和时间，文字以人工核对为准。

### 3. 让模型理解内容

1. 填好 `prompts/gemini_analyze.txt` 里的 `{DURATION}` 和 `{CUTS}`（第 2 步的切点），运行 `python L gemini src/ref.mp4 llm/gemini_prompt.txt llm/gemini_out.txt`。返回画风、角色、场景、逐镜头动作、对白、声音和剧情分段。
2. 把音轨转成 16 kHz 单声道 mp3（约 300 KB），填好 `prompts/qwen_transcribe.txt`，运行 `python L qwen llm/ref_audio.mp3 llm/qwen_prompt.txt llm/qwen_out.txt`。返回说话人特征、带时间的逐句转写、背景音乐和音效。
3. 交叉核对两份结果。两个模型说法不一致时，以第 2 步的测量为准。验证时遇到的分歧和处理：
   - 背景音乐的起点：配乐分轨电平显示 10.5 秒前没有背景音乐。
   - Gemini 合并了几个镜头：时间一律采用切点检测和人声区间。
4. 采用 Gemini 给出的剧情分段，前提是每段都不超过 15 秒且落在切点上；否则手动调整。

### 4. 请用户确认说话人

1. 从画面里列出所有角色，每个角色用一句话描述外观，例如「猫头鹰师傅：圆眼镜、深绿围裙」。
2. 用 AskUserQuestion 逐句询问说话人，选项是角色。每次最多 4 个问题。模型的猜测只写在问题文字里作为提示。
3. 准备拿来做音色参考的台词，同样请用户确认说话人。

### 5. 准备每段的素材

以段 N（原片 `a` 到 `b` 秒）为例。

1. 生成联系表：`rea-video tiles src/ref.mp4 --start a --end b --every 0.1` 到 `0.5`。逐格查看台词之间的空档，小动作往往表现为道具状态的变化。验证时 v1 就漏掉过一个这样的动作：两句台词之间一个道具的状态变了，说明角色在这里做了一个动作。
2. 选干净的参考帧，避开字幕、标题和贴纸。网关 API 把它们当作普通参考图，按上传顺序编号，在提示词里写明切点与对应画面。只有 Colab 的「固定画面」才按时间钉住锚点。选取以下位置的画面。
   - 段首：0 秒，作为首帧。标题常从 0.1 秒开始逐字弹出，所以要取最开头那一帧。
   - 每个硬切之后：例如切点在 4.333 秒，就取 4.4 秒的画面。
   - 每个关键动作的结束状态，也就是道具状态刚变完的那一帧（范例里是 4.4、6.0、8.3 秒）。
3. 遇到小贴纸，先找出它的边界框（例如统计接近纯白的连通区域），再用 `python T frame src/ref.mp4 0.034 seg1/refs/anchor_00.0s.png --delogo x:y:w:h` 抹掉。
4. 从干净帧里裁出每个角色的半身图，作为角色参考图。不要用带修补痕迹的帧。同一角色在所有段里用同一张图。
5. 为每个说话人拼一段音色参考，长度 3 到 12 秒，所有参考音频合计不超过 15 秒（MiniMax 的官方限制，本地节点不拦）：`python T voice <素材> seg1/refs/voice_<角色>.wav 0.0-1.38 2.12-3.12 …`。
   - 优先从没有背景音乐的时段截取原片混音。
   - 不要用分轨分离出来、底下原本有配乐的人声。v1 就是这样做的，结果音色被磨平，听起来不像。

### 6. 写结构化提示词

提示词的写法和检查统一按 `.claude/skills/h3-prompt/` 执行，本步不再重复规则。复刻场景的取值：

- 模式：ref2va，用 `templates/ref2va.txt`。
- 有参考图和独立音色时，`summary` 用 `[reference generation + audio reference]`。默认去掉模板里的 `pinned`。只有 Colab 确实上传了时间锚点才加 `keyframe completion` 和对应的 `--anchors` 秒数。
- 嗓音描述：采用第 8 步对比结果里的 `how_to_describe_original_in_english`（第一版先用第 3 步 Qwen 给的说话人特征）。
- 台词：把第 4 步用户确认的转写写进 `segN/lines.txt`，一行一句。
- 写完后运行检查，0 个 ERROR 才进入第 7 步：

  ```bash
  python .claude/skills/h3-prompt/scripts/h3_prompt_lint.py segN/prompt_vK.txt --mode ref2va \
    --images <参考图数> --duration <提交的整数秒数> \
    --lines segN/lines.txt --audio-files <按上传顺序列出音色参考>
  ```

`prompts/h3_prompt_example.txt` 是虚构范例，没有上 GPU 跑过。它照搬了 seg1 v2 验收版的结构，也故意保留了那一版的三处不规范（检查脚本报 3 个 WARN），新写的提示词不要照抄这三处，详见 h3-prompt 技能的「已知问题」。

### 7. 在 Studio 里生成

#### 默认用 MiniMax H3 生成视频

1. 在[工作室](http://127.0.0.1:8080/_gate/studio)为本片选择或新建项目。在「创作」核对 `backend=api` 和 `cloudRes=480P`，尤其是复用旧草稿时。仅在用户指定时改成 768P 或 2K。段长向上取整到 4–15 秒，过短的镜头在拼接时裁去多余时长。
2. 用 `studioUpload` 按提示词顺序上传素材。参考模式最多 9 张图、3 段视频、3 段独立音频，声音需配图或视频。需要首帧或首尾帧时单独用「首帧和尾帧」，画幅自适应，不能同时提交其他参考。网关 API 不支持时间锚点、种子、步数或闪电开关。
3. 核对素材、提示词、画幅和时长后只提交这一段，保存任务 ID。在生成记录中等待并下载原始 MP4，转第 8 步。程序调用按[网关接口说明](../../../docs/AGENT_SKILL.md#minimax-h3-video)提交、查进度和下载。每段验收后才交下一段。

#### 仅当用户指定 Colab 时执行以下步骤

每次唤醒先征得同意。使用 `minimax-h3-video-full`，标准 20 步，关闭闪电，默认 480P（明确要求时改 768P）。参考模式加入时间锚点后，Studio 自动使用「参考 + 固定画面」。

开机后的顺序（用户同意计费以后）：

```bash
bash .claude/skills/h3-video-remake/scripts/wake_retry.sh            # 开机，确认 Hardware 是 G4 / H100 / A100
mkdir -p outputs/_run && touch outputs/_run/TUNNEL_ON outputs/_run/KEEPALIVE_ON
bash .claude/skills/h3-video-remake/scripts/tunnel_loop.sh > outputs/_run/tunnel.log 2>&1 &
bash .claude/skills/h3-video-remake/scripts/keepalive.sh > /dev/null 2>&1 &
bash .claude/skills/h3-video-remake/scripts/wait_ready_fetch.sh h3-r2v   # 第一次跑 ref2va 前下载按需模型
```

`wait_ready_fetch.sh` 结束（`models.fetching` 为空）后再提交。

用 BrowserOS neo 打开隧道中的 Studio，进入项目后手动选择「Colab · 工作流」，核对 `backend=colab`。

0. 每次打开 Studio 都先停在「选择项目」页。一条片子用一个项目，按片子命名（例如「GTA 历史」）。已有项目点 `[data-project="<id>"]`（id 在 `window.kitStudio.projects.list` 里）；没有就点 `#ks-project-new`，给 `#ks-project-name` 赋值后点 `#ks-project-ok`。进入项目后才有 `#ks-prompt`。同时做两条片子时，各用各的项目，GPU 会按提交顺序排队，排队位置看「GPU 队列」面板（`#ks-queue`）。同一个项目里仍然一段生成完、检查完再提交下一段。
1. 上传文件时不要用真实点击，也不要弹文件选择框。浏览器和用户共用一台电脑，「真实点击 → 文件选择框 → `page.upload`」这一套会把浏览器拉到最前面，把正在打的游戏切出去（2026-11-20）。改用 BrowserOS 里存好的 `studioUpload` 助手（host 127.0.0.1，源码 `browseros/studioUpload.js`）。整段表单可以交给 `studioSeg`（`browseros/studioSeg.js`）：按 `segNN/config.json` 填表、核对、提交、核对队列，用法见 `browseros/README.md`。单独上传时：

   ```js
   const s = await page.readHelper('studioUpload');
   const studioUpload = eval('(' + s.match(/\x60{3}js\n([\s\S]*?)\n\x60{3}/)[1] + ')');
   await studioUpload(browser, pageId, '[data-drop="firstFrame"] .ks-empty', ['C:\\...\\s03.png']);
   ```

   第三个参数是触发上传的元素：首帧和尾帧分别是 `[data-drop="firstFrame"] .ks-empty`、`[data-drop="lastFrame"] .ks-empty`，参考图是 `.ks-tiles[data-drop="images"] .ks-empty`。按钮按文字匹配，写成 `text=+ 添加参考视频`、`text=+ 添加参考音频`、`text=+ 添加锚点（图 / 片段 / 音频）`。

   原理：在页面里对按钮调用 `.click()`，同时临时拦下 Studio 生成的 `<input type=file>`，不让它弹选择框；然后通过 CDP 的 `DOM.setFileInputFiles` 填入本地路径，并触发 `change` 事件。一次传多个文件时，顺序保持不变。`setFrames`、`pbzSetFrames` 两个助手已经改成这种做法。
2. 其他按钮和标签页也用页面内的 `.click()`。页面顶部的吸顶标题会挡住真实点击。生成过程中不要刷新或关闭 ComfyUI 的标签页：这时会弹出「离开此页？」确认框，它也可能把浏览器拉到最前面。标签页留到最后，交给用户自己关。
3. 锚点时间：Studio 会给新锚点自动排时间（本次时长为 5 秒时排成 0 / 1.5 / 3 秒）。逐个设置 `input.ks-mini` 的值，并派发 `input` 事件。先把时长改好，再改锚点时间，因为锚点时间的上限是时长。
4. 提示词：设置 `#ks-prompt` 的值，派发 `input` 事件，然后核对 `window.kitStudio.form.prompt.length`。
5. 替换参考音频时，先删掉全部音频，再按说话人顺序重新上传。只删一个再补传，新文件会排到末尾，编号随之错位。

点击「生成视频」后，立即读取 `GET 127.0.0.1:18188/queue`，核对排队的 prompt：

- `UNETLoader` 加载的是 `minimax_h3_ref2va_*`
- `ref_images.*` 和 `ref_audios.*` 的数量和顺序正确
- 每个锚点对应一个 `MiniMaxH3AddGuide`，秒数正确
- Lightning 的 `PrimitiveBoolean` 符合预期
- 提示词长度和本地文件一致

有任何一项不对，立即调用 `/interrupt` 中止，修正后重新提交。

### 8. 验收

1. 默认从工作室或 `GET /_gate/h3-api/videos/{id}/content` 下载原始 MP4 到 `segN/`。仅 Colab 从 `/view?filename=<文件名>&subfolder=video&type=output` 下载输出，存到 `segN/`，或者用 `python .claude/skills/h3-video-remake/scripts/wait_fetch.py latest segN/remake_vK.mp4` 等它跑完再下载。VM 释放后，这些文件就没有了。
2. 在切点、动作结束和其他关键时刻抽帧，与原片参考帧对比。
3. 运行 `prompts/qwen_check.txt`，核对台词内容、顺序、说话人，以及和原片时间点的偏差。
4. 对比声音：把原片某个角色的几句台词、1.5 秒静音、复刻版的同几句拼成一个音频，运行 `prompts/qwen_compare_voice.txt`。
5. 加标题和字幕：
   1. 以 `prompts/overlay_example.ass` 为模板写本段的 ASS。
   2. 运行 `python T speech segN/remake_vK.mp4`，按复刻版的实际说话时间重排字幕。字幕出现的时机参考原片：验证时最后一句字幕在原片里比说话早约 0.3 秒上屏。
   3. 运行 `python T burn segN/remake_vK.mp4 segN/overlay_vK.ass segN/remake_vK_sub.mp4`。
   4. 保留原生 480P 或用户指定的 768P、2K，不放大。Colab 默认 480P，保留原始尺寸，不裁边。字幕尺寸见 `ai-biopic-drama` 技能 `references/production.md` 第 8 步。
6. 运行 `python T ab <原片段.mp4> segN/remake_vK_sub.mp4 segN/compare_ab_vK.mp4`，交给用户试看试听。

用户反馈不满意时，每次重跑只改一个变量（参考音频、提示词或参考帧）。

### 9. 收尾

1. 确认文件都已下载到本地，记录任务 ID 与验收状态。走网关 API 时到此结束，保留现有 Colab 会话。
2. 仅当本次使用了 Colab 时执行第 2–4 项。先停隧道和保活：`rm outputs/_run/TUNNEL_ON outputs/_run/KEEPALIVE_ON`，再结束隧道的 ssh 进程。顺序不能反：VM 已经释放而隧道循环还在拨号，`colab ssh -s comfy` 会自动建一台叫 comfy 的 CPU 机器。
3. 调用 `POST localhost:8080/_gate/stop`，等 `/_gate/status` 的 `state` 变为 `sleeping`，再用 `docker exec comfy-gate-local colab sessions` 确认服务端也没有会话了。
4. 告诉用户当天已用的 CU（`/_gate/status` 的 `cu.today`）。

## Colab 实测数据

2026-11-18 在 G4（RTX PRO 6000 Blackwell，95 GiB）、满血 bf16、864×480 下测得：

| 任务 | 总用时 |
| :--- | :--- |
| 文生 5 秒，闪电，开机后第一条（含约 5 分钟模型加载） | 348 秒 |
| 文生 5 秒，闪电，模型已加载 | 26–28 秒 |
| 文生 15 秒，闪电 | 118 秒 |
| 文生 720P 5 秒 / 15 秒，闪电 | 79 秒 / 432 秒 |
| ref2va 10 秒，闪电，首次加载 ref2va | 237 秒 |
| ref2va 10 秒，闪电，已加载 | 45 秒 |
| ref2va 10 秒，标准（20 步），已加载 | 182 秒 |

## 踩过的坑

| 现象 | 原因 | 处理 |
| :--- | :--- | :--- |
| 角色声音不像原片 | 音色参考取自底下有配乐的分离人声，音色被磨平 | 改用没有配乐时段的原片混音，并在提示词里写清嗓音特点 |
| 台词之间的小动作没生成 | 提示词没写，也没有锚点 | 逐格看联系表，把动作写进提示词，并在动作结束状态加锚点 |
| 一句台词提前了 2 秒 | ref2va 的 4 步 Lightning LoRA | 定稿用「标准」 |
| 字幕文字有错字 | `rea-video` 的字幕来自 OCR | 字幕文字以人工核对的转写为准 |
| Gemini 的镜头时间偏移 | Gemini 合并了相邻镜头 | 时间以切点检测和人声区间为准 |

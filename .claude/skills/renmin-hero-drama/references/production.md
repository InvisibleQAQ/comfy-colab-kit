# 制作细节

每节对应 `SKILL.md` 工作流表的同号步骤。证据等级：
- 【实测】本仓库测过
- 【观看】来自爆款拆解（`viral_breakdown.md`）
- 【推断】解释
- 【未测】还没在成片里验证

卜怕苦（苦力怕当爆破工程师）2026-12-08 做过一版 82 秒的蒙太奇（v3），用 AutoDL 托管 H3 生成并拼接成片。本技能的生产经验大多来自这一版。它的叙事形式恰好是反例。

## 1. 选 IP

- **新。**【实测 + 推断】同一套路，12 月后发的大多只有几百到几千赞。先在抖音搜「人民的 + IP 名」，已经有人做过就换。
- **观众有记忆。** 童年游戏、经典电影、怪物、反派都行。反派和怪物的反差最大（贞子、威震天）。
- **原作有一个害人的标志能力。** 后面要把它拆成 4–10 件民生用途。拆不出 4 件，就换 IP。
- **原作有能本土化的名台词或标志道具。** 例如「I can do this all day」、盾牌、锤子、「嘶——」。没有就自己定一个口头禅。
- **外形照原作，不改脸。**【观看】机器人保留面甲，贞子保留遮脸长发。真人演的超级英雄，按用户规则只做神似：发型、服装、道具到位，脸不照搬演员。
- **非人形角色保持原作身体。** 苦力怕没有手臂、有四条短腿，参考图要正、侧、背三视图（`ref_creeper_gear` 的做法）。
- 中国化只加在身上的东西：安全帽、反光背心、大红花、披风绣字。

## 2. 设定表

动笔写文稿前先填这张表（模板在 `templates/script_template.md`）：

| 项 | 写什么 | 爆款例子 |
| :-- | :-- | :-- |
| 原名 / 中文名 | 原名谐音或拆字，加年代名 | Sir→史 + 爱民；臣服→服务→雷学锋；苦力怕→卜怕苦（不怕苦） |
| 年代、地点 | 建国初期到八十年代的北方农村、工厂、军营最常见；当代也行（变形机器人） | 东北屯子、陕北窑洞、工厂、军营 |
| 怎么来的 | 一个奇观或危机：冰里捞人、坠落、井边、逃来 | 队长冰封、雷神坠落、贞子井边 |
| 收留他的人 | 大娘 / 老妇（有母亲线）或组织（领导、班长） | 大娘、老妇、班长、厂长 |
| 赐名戏 | 谁问名、怎么听岔、按什么赐名 | 村长按「不要命地救娃」赐「爱民」 |
| 好事清单 | 4–10 件，每件一个不同用途，从小到大 | 吹雪、陪练、送物资、演练 |
| 回扣梗 | 1–2 个，埋在起或承，收在转或合，共 2–3 次 | 锅盖盾、「all day」 |
| 高潮 | 一场灾害，有人遇险，群众合力；放在 65–88% | 凌汛、坠井、泥石流 |
| 归属句 | 主角最后一句：身份 + 烟火气，最好已经带方言 | 「往后村里的事也算我一个」「俺不是神 俺叫雷学锋」 |
| 系列 | 片尾卡「超级人民 · 第 N 期」或预告新角色 | 队长、万磁侠、变形机器人 |

谐音梗只在字幕上成立（例如「爆过你 / 抱过你」）。H3 念出来的是同一个音，字幕必须写对的那个字。【实测】qc 听写把「爆」听成「抱」、「卜工」听成「主公」，画面字幕写对了，梗照样成立。

## 3. 文稿

- 格式见 `templates/script_template.md`：设定行加一张逐镜头表，列为「时间 | 段 | 幕 | 画面 | 花字 | 台词 | 标记」。
- 跑 `python scripts/story_check.py <文稿>`，WARN 清零（规则和阈值见脚本开头和 `viral_breakdown.md` 第 2 节）。
- 别人对主角的称呼和中文名不同（「卜工」「爱民」）时，在设定行加 `- 称呼：卜怕苦、卜工`。否则脚本按中文名和三字名的后两字（「怕苦」）去找，可能命中「不兴怕苦」这种无关的句子。
- 台词要求：
  - 短，一句一个意思，按每秒 6 字估时长。数字写读法。
  - 村民用方言词（俺、咋、整、贼、中、嘞），主角前期带外国腔或机器感，后期学会一两个方言词。
  - 笑点放在情境错位上（本能对过日子），不写段子。
- 好事逐件写清：原作能力 →「这回拿来干什么」→ 谁受益、谁说了什么。同一个「到场、出招、欢呼」不要连用三次。
- 每段 ≤15 s，段界落在切点上，一句台词不跨段。

## 4. 人物和首帧

- 每个反复出现的人物一张参考图，全片共用：主角、大娘、村长、孩子。用 GPT-image 画（`gpt-image-2-skill`，`.env` 的 `GPT_IMAGE_*`）。
- 每段的第一镜画一张首帧，作为该段最后一张参考图传入，写成 `<Picture N> is the first frame of [Shot 1]`。
- 非人形主角的首帧里，身体姿势要照参考图：站立，没有手。

## 5. 提示词

- 按 `h3-prompt` 写 ref2va 六节，lint 0 ERROR。
- **非人形角色不写需要手的动作。**【实测】
  - 两段长了手臂，定义里都写了「four short square legs with no arms」：
    - a1 动作写了「presses against it」，苦力怕长出两只方块手臂去推石头；
    - a4 写了「climbs the steep muddy slope」，爬坡的镜头里也长了手臂。
  - a2、a3、a5、a6 的提示词里没有这类动词，都没有长手。
  - 换成身体能做的动作：走到跟前、停在旁边、歪头、「嘶——」、全身闪白、站稳。爬坡改成「walks up the slope on its four short legs」（未测）。
- 定义里把外形写全（方块身体、四条短腿、像素脸印在立方体正面），`retention_analysis` 写 `fully_preserved`。
- 道具每次出现都写状态。【实测】隧道段苦力怕的安全帽在 1:08–1:10 不见了。闪电苦力怕段背心变成粉色：写闪电时同时写「the orange vest stays orange under the blue arcs」【未测】。

## 6. 生成

- 默认在[工作室](http://127.0.0.1:8080/_gate/studio)通过网关 API 用 **MiniMax H3** 生成原生 **480P**。每段 4–15 整秒。只有用户要求时才选 768P 或 2K。保存任务 ID，提交结果不明时先[查原任务](../../../../docs/AGENT_SKILL.md#minimax-h3-video)，没拿到 ID 先核对用量。
- 仅在用户指定 Colab 时，每次唤醒前先问用户。选 `minimax-h3-video-full` 和「Colab · 工作流」，标准 20 步，关闭闪电，默认 480P。开机、隧道和保活见 `h3-video-remake` 和 `docs/STUDIO.md`。
- **用户另行同意后可改用 AutoDL 托管工作流 `minimax_h3_zm_u24`。**【实测】
  - 按秒付费（768p 白天 ¥0.05/s），用前问用户。
  - 令牌放在 `.env` 的 `AUTODL_TOKEN`，不打印。
  - 命令：`python -I scripts/autodl.py run <段>/config.json <段>/src/<段>_v1.mp4`。
  - 没有锚点：首帧作为最后一张参考图传入。
  - 一段 12–15 s 跑 5–11 分钟；输出 1344×768、24 fps。
  - 下载约 70 KB/s，`autodl.py` 支持断点续传；链接 24 h 过期。
- 一律一段生成、检查完再交下一段，不批量排队。

## 7. 逐段检查

1. `python -I ../ai-biopic-drama/scripts/qc_seg.py <段目录> <输出>`：读 `config.json` 的 `dur` 和 `lines.txt`，听写台词、出联系表。
   - 同音字的误听不算错（「爆」和「抱」、「卜工」和「主公」）。
   - 少了、多了、说话人错了才重做。
2. **H3 会自己在画面底部烧字幕。**【实测】
   - 6 段里 a4、a6 有，都是台词段。提示词里都写了「No subtitles or on-screen text appear.」，没有拦住。
   - 台词越多越容易出现，所以故事片要每段查。
   - 用 `python -I scripts/burn_scan.py <输出>` 找时间段和框，在全尺寸帧上核对后处理。`prep_clip.sh` 的固定裁切仅适用于 AutoDL 素材，我们的白字台词盖在上面。
   - 抹掉的位置在正常播放时看不太出来，放大看有一点横向涂抹。
3. 看联系表：
   - 主角外形是否走样：长手、长脸、颜色变了。
   - 道具是否连贯。
   - 有没有多出来的人或字。

## 8. 包装和拼接

1. 保留网关原始 MP4。默认按首段原生尺寸拼接，片尾卡也用同一尺寸。仅 AutoDL 旧流程使用 `bash scripts/prep_clip.sh <输出> _prep/<段>.mp4 [x:y:w:h:t0:t1]`：把 1344×768 裁成 1344×756（16:9），可选抹字。GPU 编码（Mac 用 VideoToolbox，Windows 用 NVENC，`KIT_VIDEO_BACKEND` 可强制），裁切和抹字在 CPU。Colab 默认 480P，横屏 16:9 保留 864×480，直接拼接，不裁边。
2. 每段写 `subs.json`，时间是段内时钟：
   - `yellow`：花字。普通文本是左上场景字，`[T]` 是开场大标题，`[R]` 是红色竖排安全提示，`[E]` 是片尾卡。
   - `white`：底部台词。时间取 qc 听写的实际说话时间，前提早 0.08 s、后延 0.15 s。
3. 片尾卡：4 s 黑场加静音轨（`ffmpeg -f lavfi color=black … anullsrc …`，用 `h264_videotoolbox`）。`[E]` 写名字和「超级人民 · 第 N 期」，白字写「本故事纯属虚构，人物情节与现实无关」。
4. `film.json` 列出各段和片尾卡，运行：
   `python scripts/assemble_viral.py film.json final/<片名>.mp4`
   - 内部调 `ai-biopic-drama/scripts/assemble_film.py`：
     - 叠字用 PIL 画好的透明 PNG；
     - 音频响度归一到 −14 LUFS。
5. 验收：
   - 用 `ffprobe` 核对成片尺寸和时长。
   - 按时间点抽 9–12 帧拼成联系表，核对每条花字和台词的位置。
   - 红色竖排字在成片尺寸下能读。

## 9. 配乐

- 【实测】5 条同类爆款都用《八千里路明月照（氛围版）》（泽国同学）。
- 发抖音时在「选择音乐」里加，不烧进成片，版权由抖音曲库处理（用户 2026-12-08 定）。
- 音量建议：原声 100%，配乐 30–40%，台词要听清。【未测】这是推断，没有对比过。
- 发别的平台要烧进成片时，先问用户音乐来源和授权，再用 `ai-biopic-drama/scripts/mix_music.py`（台词处自动压低配乐）。

## 10. 标题、简介、封面

- 标题照样本的格式：
  - 「人民的 XX（中文名）」
  - 「我是人民的 XX」
  - 「当 XX 来到了东北（中文名）」
  - 「了不起的 XX · 第 N 集」

  点名 IP，加一个反差或身份。
- 简介和封面没有拆解过。【未测】先用 IP 正脸配中国元素（大红花、安全帽）加中文名做封面，封面每个字放大核对。

## 11. 发布前

- 运行 `yuwen-publish-precheck` 自查文稿、标题、简介、花字。
- 不烧 AI 标识，在平台勾选 AI 生成声明。几条爆款烧了 AI 声明条，我们不照搬（用户规则）。
- 片尾保留「本故事纯属虚构，人物情节与现实无关」。

## 12. 对照爆款验收

成片做完，在发布前用看爆款时同一份提示词盲看一遍：

```bash
bash .claude/skills/douyin-account-breakdown/scripts/proxy_gpu.sh final/<片名>.mp4 cmp/proxy.mp4
sed 's/{DURATION}/<秒数> 秒/' .claude/skills/renmin-hero-drama/templates/appraise_prompt.txt > cmp/prompt.txt
python -I .claude/skills/renmin-hero-drama/scripts/watch_chat.py gemini cmp/prompt.txt cmp/appraise.md cmp/proxy.mp4
python -I .claude/skills/douyin-account-breakdown/scripts/watch.py qwen .claude/skills/renmin-hero-drama/templates/omni_prompt.txt cmp/omni.md cmp/proxy.mp4
```

- `watch_chat.py` 把 `GEMINI_PROTOCOL` 改成 chat。`.env` 里设的 `OPENAI_RESPONSE` 会让网关返回 400「Input file must be a valid PDF」。【实测】`GEMINI_PROTOCOL=VERTEX` 时它原样放行, 两条命令都走 Vertex (见 douyin-account-breakdown 技能的 `.env` 说明)。
- 读第 2、7、8、12 节，和 `viral_breakdown.md` 第 2 节的节拍表逐项对照。
- omni 对配乐的描述不可信，忽略。

## 自检清单

- [ ] IP 新，抖音上还没有人做过「人民的 XX」。
- [ ] 设定表填满：赐名戏、4–10 件不同的好事、回扣梗、高潮灾害和遇险、归属句、期数。
- [ ] `story_check.py` 0 WARN。
- [ ] 主角外形照原作；非人形角色的提示词里没有需要手的动作。
- [ ] 每段 qc：台词全、没有烧进去的字幕（`burn_scan.py`）、外形和道具连贯。
- [ ] 成片保留原生分辨率、−14 LUFS，花字和台词位置核对过，没有 AI 标识。
- [ ] 对照爆款盲看一遍，弱项看过。
- [ ] 文稿、标题、简介过了 `yuwen-publish-precheck`；配乐发布时在抖音加。

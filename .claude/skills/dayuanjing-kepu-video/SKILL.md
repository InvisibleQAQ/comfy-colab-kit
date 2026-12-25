---
name: dayuanjing-kepu-video
description: 学大圆镜科普的讲法做原创 AI 科普视频。用户要复刻大圆镜风格、做科普短片、设计科普分镜、改科普脚本、逐镜检查、搭跨集角色库，或只做选题、旁白、声音、标题、封面、简介时使用。把抽象原理变成观众能判断的动作，安排证据与首尾回扣。账号数据分析、逐段复刻原片、单独检查 H3 提示词、开关机和单纯发布审核另走相应技能。
---

# 大圆镜风格的原创科普片

先读仓库 [AGENTS.md 的 Making videos](../../../AGENTS.md#-making-videos)。沿用用户已定的题目、时长、受众和素材。只做本次要求的阶段。作品放在 `outputs/<片名>/`。

## 判断任务

- **问怎么拍、要选题或诊断旧稿**。用[案例索引](references/examples.md)选一组对照。给出一个具体的镜头改法及其理由。审稿按时间码列出误读、修改前后和复查办法。只问方法就不启动制作。
- **从想法到分镜**。按[编导手册](references/writing.md)填[制作方案](templates/plan.md)的相关部分。需要成品示范时看[车轮样片脚本](references/wheel.md)。
- **普通话主旁白**。用户已选 Azure Speech 云健 `zh-CN-YunjianNeural`。默认不加风格标签，语速、音高均保持原值。角色对白和访谈单独安排。调整节奏或核对选声依据时看[听觉剪辑](references/visuals.md#4-听觉剪辑)。
- **画面、声音、封面或实际制作**。读[视听设计](references/visuals.md)。生成、拼接、验收、交接另读[制作流程](references/production.md)。默认通过[网关 API](../../../docs/AGENT_SKILL.md#minimax-h3-video)用 MiniMax H3 生成原生 480P。只有用户指定 Colab 时才使用工作流，每次唤醒前单独征得同意。
- 主页研究交给 [douyin-account-breakdown](../douyin-account-breakdown/SKILL.md)，逐段照原片做交给 [h3-video-remake](../h3-video-remake/SKILL.md)，单独写查提示词交给 [h3-prompt](../h3-prompt/SKILL.md)。只做发布审核用用户级 `yuwen-publish-precheck`。

## 一条片子的交付顺序

1. **先写两镜**。前三秒点出主体与异常。结尾让同一个物件、声音或动作再出现一次，观众这回看懂了什么？讲清主题本身，避免片外说教。
2. **先查证，再编故事**。`facts.md` 逐项列事实、数字、出处和限制。每章写出观众原先的猜测、能改变判断的证据、下一问。给全片选一个比喻，写清它在哪一步失效。
3. **交可拍稿**。`script.md` 只放带时间的口播，另交分镜表，把每句对应到画面、说话人、声音、事实编号与切点。每个生成段不超过 15 秒。运行下方检查，逐项处理提示，另做静音与闭眼复查。
4. **按需做成片**。先试最难解释的一镜，逐段验收。保留角色参考、提示词版本、失败原因和片尾来源。交付时列实际完成项、待核项和文件位置。验收后才更新长期经验。

从仓库根目录运行，替换稿件路径。

```bash
python3 .claude/skills/dayuanjing-kepu-video/scripts/script_check.py outputs/片名/script.md
```

脚本只能提示结构问题。维护本技能时运行 [evals 中的路由与交付检查](evals/README.md)。

# 触发评测

用 yao-meta-skill 的 `scripts/trigger_eval.py` 检查 `SKILL.md` 的 `description` 会不会被该触发的说法命中、会不会被近邻请求（复刻、科普、只改提示词、账号分析、开关机、发布审核）误触发。

- `trigger_cases.json`：`should_trigger`（应触发）、`should_not_trigger`（不应触发）、`near_neighbor`（近邻，按不应触发计）。
- `semantic_config.json`：本技能的概念短语和权重。中文按子串匹配。
- `baseline_description.txt`：优化前的描述，用来对比。

在 yao-meta-skill 目录下运行（`<skill>` 换成本技能目录）：

```bash
python scripts/trigger_eval.py --description-file <skill>/SKILL.md \
  --baseline-description-file <skill>/evals/baseline_description.txt \
  --cases <skill>/evals/trigger_cases.json --semantic-config <skill>/evals/semantic_config.json
```

改描述时，先加用例再改描述；精确率和召回率都要保持 1.0。这套评测只看概念短语有没有覆盖，不能代替实际触发观察。

2026-12-08 写这套用例时，本机没有 yao-meta-skill，评测还没跑过。

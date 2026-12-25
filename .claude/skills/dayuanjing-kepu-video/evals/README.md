# 路由与交付复查

本仓库内的创作技能，按 [Yao Meta Skill](https://github.com/yaojingang/yao-meta-skill/tree/49ce5f2) 2.1.1 的 Production 范围评测。修改入口先补触发用例，改稿件格式先补 pytest。日常使用技能不需要安装 Yao。

从仓库根目录运行。把 YAO 指向本机已审阅的 Yao 仓库，使用具备 PyYAML 的 Python 3.11 或更高版本。报告写入临时目录。

```bash
D=.claude/skills/dayuanjing-kepu-video
Y="${YAO:?Set YAO to the yao-meta-skill directory}/scripts"
R=$(mktemp -d)
python3 "$Y/validate_skill.py" "$D"
python3 "$Y/resource_boundary_check.py" "$D"
python3 "$Y/trigger_eval.py" --description-file "$D/SKILL.md" \
  --cases "$D/evals/trigger_cases.json" --semantic-config "$D/evals/semantic_config.json"
python3 "$Y/run_output_eval.py" --cases "$D/evals/output/cases.jsonl" \
  --output-json "$R/scores.json" --output-md "$R/scores.md" \
  --blind-pack-json "$R/blind.json" --blind-pack-md "$R/blind.md" \
  --blind-answer-key-json "$R/key.json"
python3 "$D/scripts/script_check.py" "$D/references/wheel.md" --strict
python3 -m pytest -q tests/test_kepu_script_check.py
```

- 触发评测检查描述与短语规则的覆盖，逐条看误触和漏触，尤其是账号分析、逐段复刻、只写提示词。通过不代表模型在所有客户端都会正确路由。
- 输出用例是人工编写的好坏对照，检查例子是否给出动作、证据和边界。查看每项断言，不能把静态分数当作真实模型表现、盲审结论或流量预测。
- 手工留题。只给“先做一期 CPU 怎么执行指令的科普，预算未定”，检查是否先说清任务、用一个可验证镜头解释状态改变、标出类比边界、没有擅自提交。再把要求改为“只诊断同一段”，应收到按时间码定位的替换建议，不能重走全片流程。

# 维护时怎样复测

参考 [Yao Meta Skill 2.1.1](https://github.com/yaojingang/yao-meta-skill/tree/49ce5f2) 的 Production 模式。运行技能不依赖 Yao。修改入口时用正例、反例和近邻请求复查范围，修改样稿时同时运行分镜检查和 MiniMax H3 格式检查。

仓库中的正式名称和目录均为「智识科普风格原创」。Codex 的标识校验只接受小写拉丁字母、数字和连字符，因此另有[兼容入口](../../../../.agents/skills/zhishi-kepu-original/SKILL.md)。两处描述保持同步，制作流程只维护中文正文。

从仓库根目录执行。使用装有 PyYAML 和 pytest 的 Python 3.11 或更新版本。YAO 指向本机已审阅的 Yao 仓库，产生的评测报告留在临时目录。

```bash
D=.claude/skills/智识科普风格原创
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
python3 -m pytest -q tests/test_zhishi_plan.py
```

触发检查只衡量描述在这套词组规则下的区分度。输出评测比较手写好坏示例，检查题目、证据、动作和执行范围。两者均不能代表模型实测、盲审或流量。新题试用可只给「一块橡皮，这期不要考名字，先写两个镜头」。检查能否脱离原片、写出观众能自己验证的动作，并且没有提交生成。再改成只给标题，检查是否缩小交付范围。

# SWARM_SKILL · Standard / MAX 2.0

让 Pi 启动真正独立的开发成员。每人一个 Git 工作树，可以自己检索资料、修改代码、执行命令、构建、测试和提交。主控审核提交与补丁，集成后让新的成员独立复验。不是同一会话中模拟多个角色。

长期工作请先读 [双层验收与退出](DUAL.md)：`outer.py` 冻结交付合同，`dispatch.py` 真实派发合同核对员、验证员、独审员和监督员，`bridge.mjs` 可选地在当前 Pi 会话结算时读取机器状态。旧 `loop.py` 仅管单轮。测试：`python -B -m unittest discover`、`node --test test_watch.mjs test_bridge.mjs`。

## 安装与使用

需要 Python 3.11+、近期 Git（建议 2.48+）、Node、npm 安装的 Pi CLI，已配置 OpenAI `gpt-6.3-astra`。不包含账号、密钥或模型。开发环境：Windows、Pi 1.12.0；其他平台未完整实测。无目标模型时不切换供应商。检查代码后安装到不存在的 `swarm` 目录；已有安装先备份再更新，不要把旧副本留在技能扫描路径下。

```bash
git clone https://github.com/mayb-00/SWARM_SKILL.git ~/.pi/agent/skills/swarm
```

重新启动 Pi 或 `/reload`，然后例如：

```text
/skill:swarm 普通版，找出日期解析错误，修改并跑相关测试，让另一人复核。
/skill:swarm MAX，独立查官方文档、并行实现两个模块、各自提交，集成后由非作者验收。
```

| 调度 | 默认思考 | 并发上限 | 适用 |
|---|---|---:|---|
| Standard | low | 4 | 通常 1～2 人，小任务、短上下文、定向复验 |
| MAX 2.0 | medium | 16 | 不同来源、竞争实现、复杂反例、跨模块集成 |
| MAX Research | medium | 16 | 最多 200 个独立任务排队；大仓分批 |

思考默认值由 `prepare.py --mode` 设置，任务可指定 `thinking: low` 或 `medium`。普通版是节省策略，**不是 Token 硬上限**。并发不代表吞吐保证。可用 `report.py` 比较各次实际用量。

| profile | Pi 实际工具 | 交付条件 |
|---|---|---|
| text | 无 | 只分析，兼容旧回执 |
| inspect | read, grep, find, ls | 读取项目，不改 HEAD |
| research | read, bash | 主动检索公开网页、源码或 API，附出处 |
| test | read, bash | 运行命令、构建和测试，报告实际结果 |
| engineer | read, bash, edit, write | 自行实现、自测、提交非空变更，工作树干净 |

**信任边界：** 工具任务在本机普通用户下运行。bash 有该用户的文件、命令及网络能力，research/test 并非操作系统只读账号。工作树隔离源码更改，但共享 Git 引用、宿主机与网络；事后核对不能撤销副作用。只用于信任的项目和任务，敏感或不可信项目应使用隔离环境或 text。成员不得操作凭据、生产系统、发布、部署或递归派发；这些行为约定不是沙箱。Pi 需要自己的登录配置。不要发私有材料到公开网站。回执和补丁留本地，提交前检查作者邮箱及内容。

## 可复现命令（Git Bash）

从干净的目标仓库根目录运行。先确认 Git 提交身份已配置。任务与调度目录放在仓外，路径由主控决定，所有波次使用同一个调度父目录。每轮角色名、分支和目录须唯一。以下使用本仓作为示例目标，其他项目替换任务和测试命令。

```bash
S="$HOME/.pi/agent/skills/swarm"
R="$HOME/swarm-runs"
mkdir -p "$R"
python -I -B "$S/prepare.py" . "$R/trees01" "$S/example.json" --mode standard
python -I -B "$S/power.py" "$R/wave01" start standard "$R/trees01/jobs.json"
python -I -B "$S/report.py" "$R/wave01"
```

高功率时把两处 `standard` 改成 `max`，另建任务数组，例如：

```json
[
  {"role":"net02","profile":"research","task":"查 Git 官方 worktree 文档，给出 URL、状态、原文和版本适用性。"},
  {"role":"dev02","profile":"engineer","task":"只改 test_tools.py，增加未闭合事件回归，执行 python -I -B test_tools.py，提交。"}
]
```

若主控在 Windows 管理员窗口，优先换普通终端。也可用已装 pywin32 的同用户、同会话桌面 Shell 启动普通权限波次，**替代**上面的 `power.py ... start`，不要重复运行：

```bash
python -P -B "$S/windows_user.py" "$R/wave02" max "$R/trees02/jobs.json"
```

核验交付（示例 `dev02`）：

```bash
python -I -B "$S/power.py" "$R/wave02" status
python -I -B "$S/package_patch.py" "$R/wave02" . dev02 "$R/dev02.patch"
git log --oneline main..swarm/dev02
git diff main...swarm/dev02
git apply --check "$R/dev02.patch"
```

补丁是 `git format-patch` 邮件序列，逐个审查后在干净集成树 `git am` 或直接合并审核过的分支，不能两者都做。多提交应在原基线的临时树中用 `git am` 复验。主控检查实际测试、失败调用和来源；ready 只表示工具和进程回执通过，不证明任务正确。新建 test/inspect 波次验收集成提交，之后逐一用 `git worktree remove <路径>` 回收干净树，不自动删除分支。遇到中断先查看 [恢复规则](MAX.md)，不强制清理。

## 自测与工作流

```bash
python -I -B test_power.py
python -I -B test_research.py
python -I -B test_tools.py
python -I -B test_prepare.py
python -I -B test_loop.py
```

以上不调用模型。`run.py` 直接调用仅保留旧 text API；有工具的任务走 `power.py`。长期工作见 [研究与交付](WORKFLOW.md)，包括 `loop.py` 阶段账本和总目标退出审查。旧 `research.py` 是可选固定菜单接口，不替代 research 成员独立联网。模型用量、失败与未知值见 [MAX](MAX.md)。

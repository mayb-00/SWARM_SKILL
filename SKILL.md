---
name: swarm
description: 用户要求 swarm、蜂群、多 Agent 并行开发或 MAX 时，实际启动独立 Pi 进程，联网研究、分支开发、自测、提交、集成和非作者审查。默认 Standard 低开销，明确高功率则 MAX。
---

# Swarm · Standard / MAX 2.0

不要扮演成员。主控核对本轮用户原话、交付物、可证伪验收、已有工作区和授权。保留用户确定的产品边界；不要把分析当成交付。中文沟通，成员仅 openai/gpt-6.3-astra，禁止 Gemini 和递归派生。不可用则说明，不换供应商。

- **Standard** 默认 1～2 人、低思考、最少必要材料和短答。只分析用 text；要读仓库用 inspect。编程仍给 engineer，不能用建议冒充代码。复杂机制、架构或独立验收显式 medium。普通版最多 4 并发。
- **MAX** 用户说 MAX、高功率或延续高功率时读同目录 `MAX.md`。用不同假设、来源、实现和反例并行，默认 medium，简单任务 low。不是把同一问题复制十份。
- 持续研发、检索、复杂任务和恢复必须先读同目录 `WORKFLOW.md`；遵守其中长期外循环、证据、停止和退出条件。新问题优先。普通一次性任务也要实测和全新非作者验收。

## 持续任务强制入口

先读 `DUAL.md`。长期目标必须使用 `outer.py` 冻结原文、源摘录与正反验收，任一单轮 `done` 或口头结论都无权结束总任务。合同核对、独立复核、退出反证使用不同真实成员。按 `dispatch.py --follow` 接续核验。工程开发仍独立分支，换候选修订必须重新冻结；无安全授权先做可行项，明确暂停或等确认时停。Pi 桥须显式启用，不能代替主控在回合内持续执行。不要把测试通道当成操作授权。

## 执行

使用本技能的绝对目录 S。Python 3.11+、Git、Node、npm 版 Pi。先核 `git status -sb`、HEAD、worktree 和在途进程。仅在受信任项目和普通用户下运行工具成员；bash 能访问该用户的文件与网络，工作树不是沙箱。禁止实机并发、发布、代签、操作凭据和处理无关数据。需要从管理员会话调度时见 README 的普通权限入口。旧账本先 status，已领取任务不重派。

1. 在仓外建本机任务数组 `[ {"role":"unique-id","profile":"engineer","task":"范围、交付、测试和反例"} ]`。开发 engineer 直接读写、命令、编译、自测并 commit；检索 research 自行用 bash 联网取公开原文；验证 test 自行运行测试；只读 inspect；无工具 text。按需分工，不自动回退。
2. `python -I -B S/prepare.py REPO NEW_DIR TASKS.json --mode standard`，随后 `python -I -B S/power.py WAVE start standard NEW_DIR/jobs.json`。高功率两处改 max。WAVE 是同一调度父目录下的新目录，外层超时覆盖排队。主控同步做不同工作。
3. `python -I -B S/report.py WAVE`，逐份核 raw、失败、来源和测试结果。`python -I -B S/package_patch.py WAVE REPO ROLE OUT.patch`。逐个审查完整提交范围、独立复测、在集成分支合并，不自动应用输出。真实桌面、合并、发布由主控负责。
4. 集成提交后，新角色新树用 test/inspect 独立验收；有问题则修复复验。只回收已核实干净的自建树。向用户说明实际成员数、可核对成果、未解决问题及证据路径。具体命令及异常处理见 `README.md`。

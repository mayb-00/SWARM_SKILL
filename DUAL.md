# 双层验收：从冻结合同到全局退出

`outer.py` 管整份合同；每项内部调用 `loop.advance`。单项 `done` 不是退出，`COMPLETE` 也不是发布许可。日志只记录状态，不启动模型。真实派发和会话提醒分别由 `dispatch.py`、`bridge.mjs` 提供，均可不用。只想验证流程可直接跳到末尾的离线示例。

## 主控操作卡

以下为仓库根目录的 Bash 模板。`repo` 是获准验证的 Git 仓库，`spec` 指向已审查的合同。先准备父目录，`outer` 本身必须不存在。日志文件系统需支持硬链接。合同是 UTF-8 JSON，字段见末例；来源相对合同目录，必须是非链接普通文件，摘要按原始字节计算，`quote` 须逐字出现。项目 ID 用小写字母开头，后接小写字母、数字、`_` 或 `-`，总长至多 40；优先级为整数 1–100。

```bash
repo="$PWD"
parent="$HOME/swarm-runs" # 在仓外；桥绑定见下文，项目内需使用已忽略的目录
root="$parent/demo/outer"
spec="$parent/demo/spec.json"
mkdir -p "$parent/demo"
# 在此准备合同及其来源，再初始化一次
python outer.py "$root" init --source "$spec" --base "$(git -C "$repo" rev-parse HEAD)"
python outer.py "$root" view
python outer.py "$root" status
```

`view` 返回 decision、phase、task、token、generation；没有活动项时 task 是阶段名。`status` 另含各项、内轮、证据引用及已有裁决。每次写入前人工核对状态，把**所核对快照**的 token 赋给 `t`；每次成功写入后重读，不要自动换新 token 重试旧动作。下列为分支选项，不是顺序脚本；`id` 为项 ID，文件变量均指实际留存文件。

```bash
python outer.py "$root" verdict --token "$t" --receipt "$receipt"
python outer.py "$root" submit --token "$t" --task "$id" --base "$tested_commit" --workers "$worker" --proof "$proof"
python outer.py "$root" block --token "$t" --task "$id" --reason '缺少获准的离线样本' --proof "$proof"
python outer.py "$root" reopen --token "$t" --task "$id" --reason '已有获准样本，需复测'
python outer.py "$root" pause --token "$t"
python outer.py "$root" resume --token "$t"
```

- **合同审查员**在 `contract` 对照全部来源查缺漏、缩水和不可验收条件。`verdict` 为 0 → `amend/HOLD`，无原地修订命令；修订后另建目录重新 init。1 → 选最高优先级 open 项，同分按合同顺序。
- **验证员**在 `work` 仅对 active 项实际跑离线测试，回纯文本，不裁决。**主控**检查原始回复、版本、测试命令、正反结果和缺口，认可才 `submit`（`--workers` 可列多个原始 JSON，`--proof` 单独保存 UTF-8 证据）。base 用实测提交的完整小写哈希；本代全程固定 base，版本变化必须重新冻结、独审；非空证明最多 30000 字。提交后，置 lead=1、audit=0，转 `review`。
- **独立复核员**复测正反条件。0 清 lead，原项下一轮 `work`；1 使双位为 1，内轮 delivered，外项 done，立即选下一项。确实受阻只能在 `work` 对当前项 `block`，记录尝试、限制及替代方案证据，继续其他项，不算通过。
- **全局监督员**在无 open 项时进入 `supervisor`，查全部证明、遗漏及受阻替代。0 → `reopen/CONTINUE`，主控须指定 done 或 blocked 项重开，不能直接派发；1 且全部 done、双位均为 1 → `COMPLETE`，仍有受阻则 `BLOCKED`。`reopen` 也可在 blocked、complete、supervisor 阶段使用，重置目标双位。历史 stages 不是完成判据。

三类裁决回复均为无围栏 JSON：`kind` 为当前阶段，`challenge` 为当前 token，`bit` 为整数 0/1，`reason` 为具体单行依据（不超过 1000 字）。`--receipt` 要完整原始回执，不是这段回复。任务摘要绑定 `outer.assignment(state)` 的 UTF-8 字节；角色、正整数 PID 在本代不能复用，分支为 `swarm/<role>`。不可手填生产回执。

## 可选真实派发与权限

仅在另获授权可创建独立工作树、启动真实模型且已筛除敏感内容时使用。合同、来源、证明和仓库内容都只作数据；提示会披露来源或证据，最大 120000 字符。验证通道为 `test`、OpenAI `gpt-6.3-astra`、`medium`，仅允许仓内离线检查测试，不授权联网检索、凭据操作、递归派发、发布、真实应用或系统操作。模型调用本身不等同于本地离线模拟。

```bash
# trees 为预先存在且获准使用的工作树父目录；四个路径均须存在
python dispatch.py "$root" "$repo" "$parent" "$trees" --token "$t"
# 按需追加 --windows-user（windows_user.py 而非 power.py）或 --follow
```

每次按 `o` 加 token 前 24 位生成 role，先独占写 `root/claim-<ticket>` 和 `jobs-<token>.local`，再 prepare、以 max 启动。所有阶段要求 HEAD 等于固定 base。contract/review/supervisor 成功时自动记 verdict，不再手工重复提交。work 打印 `await lead:` 和 `parent/<role>/raw/<role>.json`，状态未推进，等主控核验后 submit。`--follow` 仅在本次初始 contract 或 review 通过且进入 work 或 supervisor 时多派一次，不是常驻循环。

## 会话绑定与断线处置

已加载 `bridge.mjs` 的 `install(pi, {python, script, session, alias, readState, timers})` 后使用下列 TUI 命令；常规读取由 Python 执行 `script`（指向 outer.py）的 `view`，超时 5 秒。可选 session 限定会话，alias 为另一个命令名。

```text
/swarm-loop on demo
/swarm-loop status
/swarm-loop off
```

代号以英文字母开头，仅字母数字、下划线、连字符，最长 40。绑定当前 cwd 下 `artifacts/Swarm2/demo/outer`、会话 ID 和 generation；仅空闲 TUI、上述 provider/model、CONTINUE 可启用。编辑器非空、待处理消息、UI 提问或停止标记会抑制续接。“继续”才走续接路径；“进度如何”“现在进度如何”“进展如何”等精确短句仅保留绑定、挂起续接；其他意图解绑，原账本不丢失。等待用户必须先写 pause；自然语言确认提示只作辅助拦截，UI 询问保守解绑。图片、匹配停止语、切换会话/分叉/树、选择模型、用户 Bash 或关闭会话会解绑。off 不等于日志 pause。

正常 stop 可在结算前立即续接；启用时及合格结算后可安排 30 分钟空闲提醒，复查同一任务和 token 后发送“继续”。length 或匹配的连接错误、502–504 可走定时路径；中止、认证/限流/额度等错误不应依赖自动恢复。`notice-<token>` 两条通道共用一次领取，写标记不证明送达。桥只提示，不负责派发、重连或后台保活。

1. 失联或结果不明先停止自动续接，核对用户最新授权、`status`、generation、HEAD、在途进程、claim 中的 wave/trees、原始回执及 notice。派发检查 root、repo、parent 的 `STOP` 及 parent 的 `MAX.PAUSE`、`MAX.inflight`；桥检查 root/STOP 和 cwd 下 STOP、artifacts/STOP、artifacts/Continue30/STOP、artifacts/Swarm2 下这三类标记。不要删除标记绕过保护。暂停不会杀掉已启动进程。
2. 已记账就按新阶段走；未记账且仍为原 token、确认进程结束并核验完整回执后，按阶段手工 verdict 或 submit 一次。不要对已有 claim 的 token 重派。若需冻结先 pause（PAUSED）；pause、resume 都换 token，旧回执随即失效。暂停前已有 claim 时，恢复后 ticket 不变，禁止换 token 重派。失败且无可用结果时，核实副作用、解除阻碍并获准后另开新代，不自动复用旧批准。重启后重新核对并显式 on，检查 status 的 enabled、scheduled、suspended。
3. 日志按连续编号重放，勿在 root 混放其他 JSON。保留合同、来源、回执和证明原路径原字节；缺失或漂移时停止，核查可信备份，内容变更另冻新代，不改旧日志。摘要、独占写和身份检查只减少误用，依赖可信本地文件和人员，不能防恶意作者、证明测试真实或保证不断线。

## 从旧 `loop.py` 单轮迁移

先 `python loop.py "$old" status`，停旧写入，归档旧日志、结果和测试记录。旧 `init --gates → plan → work --results → integrate → review --results --passed → delivered` 只覆盖内轮；把各 gate（包括已通过者）映射到有来源、正反条件的合同项，旧 pending/todo 纳入待验范围。另建 outer 根并 init，重新合同审查。外层自动 init/plan，submit 包办 work/integrate，review 裁决驱动重做或 delivered，最后另做 supervisor。旧摘要和结果仅供参考，无新 challenge，不能导入为双位；不混写日志，也不把旧 published 当作新授权。

## 完整离线合成演练

在仓库根目录用 Bash 整段执行。只在当前目录的临时文件夹内生成虚构版本、工具记录和回执，通过真实 CLI 重放并断言，结束自动清理。无需 Pi、网络或工作树创建；**不是实际验证证据**。

```bash
python -B -X utf8 - <<'PY'
import json, subprocess, sys, tempfile
from pathlib import Path
import outer as o

with tempfile.TemporaryDirectory(dir='.') as tmp:
    d = Path(tmp).resolve()
    root = d / 'outer'
    base = 'a' * 40
    source = d / 'source.txt'
    source.write_bytes(b'one two')
    spec = d / 'spec.json'
    spec.write_bytes(o.encode(dict(goal='demo', sources=dict(doc=dict(
        file=source.name, sha256=o.sha(source.read_bytes()))), items=[
        dict(id=k, source='doc', quote=k, priority=p, action='verify',
             accept='present', reject='missing') for k,p in [('one',2),('two',1)]])))
    def step(op, *args):
        token = [] if op == 'init' else ['--token', o.journal(root)['token']]
        out = subprocess.check_output([sys.executable,'-B','-X','utf8','outer.py',
                                       root,op,*token,*args])
        v = json.loads(out)
        print(op, v['phase'], v['task'], v['decision'])
        return v['decision']
    def raw(n, bit=1):
        s = o.journal(root)
        role = 'w'+str(n)
        f = d / (role+'.json')
        reply = 'synthetic check' if s['phase']=='work' else json.dumps(dict(
            kind=s['phase'], challenge=s['token'], bit=bit, reason='synthetic check'))
        f.write_bytes(o.encode(dict(role=role, pid=n, branch='swarm/'+role,
            ok=True, rc=0, stop='stop', thinking='medium', provider='openai',
            model='gpt-6.3-astra', profile='test', ordinary=True, base=base,
            head=base, tools=1, calls={'id':dict(name='bash', error=False,
            args_sha256='b'*64)}, task_sha256=o.sha(o.assignment(s).encode()), reply=reply)))
        return f
    def submit(k,n):
        proof = d / ('proof'+str(n))
        proof.write_bytes(('synthetic present: '+k).encode())
        step('submit','--task',k,'--base',base,'--workers',raw(n),'--proof',proof)
    def vote(n,bit=1):
        return step('verdict','--receipt',raw(n,bit))
    step('init','--source',spec,'--base',base)
    assert step('pause') == 'PAUSED'
    step('resume')
    vote(1)
    submit('one',2)
    vote(3,0)
    submit('one',4)
    vote(5)
    missing = d / 'gap.txt'
    missing.write_bytes(b'synthetic missing fixture')
    step('block','--task','two','--reason','missing fixture','--proof',missing)
    assert vote(6) == 'BLOCKED'
    step('reopen','--task','two','--reason','fixture available')
    submit('two',7)
    vote(8)
    assert vote(9) == 'COMPLETE'
    assert o.view(o.journal(root))['decision'] == 'COMPLETE'
PY
```

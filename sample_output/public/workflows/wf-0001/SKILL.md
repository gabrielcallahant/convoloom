---
name: wf-0001
description: Draft workflow distilled from 6 sessions (UNCONFIRMED thresholds)
status: draft
---

## 适用场景
反复出现的任务簇：Create a file hello.py that prints 'Hello from Codex', then run it and tell me t
关键词（本地统计）：hello.py, that, prints, 'hello, from, then, run, the

## 输入
（需用户审核后补全；下列为证据指向的用户消息主题）

## 步骤
（每步均可追溯到证据；无证据的步骤不会自动编造）
- from codex:01a1827d-1bc8-76b0-b72a-979fe124f844 #6: Create a file hello.py that prints 'Hello from Codex', then run it and tell me the output.
- from codex:01a1827d-8240-72b2-a049-c10d1b3f37f0 #6: Create a file hello.py that prints 'Hello from Codex', then run it and tell me the output.
- from codex:01a1829f-393e-7b22-96ab-d090a4c5de0e #6: reply with just: ok
- from opencode:ses_e7d734f38ffeDvBog4pRCoxylT #1: "In the current directory (/workspace/opencode-test), create hello.py that prints 'Hello from OpenCode', then run it wit
- from opencode:ses_e7d737ebbffeA5ZER2sVppefK1 #1: "Create a file hello.py that prints 'Hello from OpenCode', then run it and tell me the output."
- from opencode:ses_e7d74f404ffe1lQPa06MSnhzTz #1: "Create a file hello.py that prints 'Hello from OpenCode', then run it."

## 检查点（如何确认做对了）
- 对照证据会话是否完成同类目标
- 本地 outcome 信号分：0.15

## 常见错误
- 勿把 near_duplicate 会话当成多次真实执行（已在评分前去重）

## 证据
- codex:01a1827d-1bc8-76b0-b72a-979fe124f844 消息 #6–#6 (sha256 36da95b6b75b…)
- codex:01a1827d-8240-72b2-a049-c10d1b3f37f0 消息 #6–#6 (sha256 e9cacef740c5…)
- codex:01a1829f-393e-7b22-96ab-d090a4c5de0e 消息 #6–#6 (sha256 0ce5b2dfa67a…)
- opencode:ses_e7d734f38ffeDvBog4pRCoxylT 消息 #1–#1 (sha256 3def7e396d88…)
- opencode:ses_e7d737ebbffeA5ZER2sVppefK1 消息 #1–#1 (sha256 6d26c97d9d12…)
- opencode:ses_e7d74f404ffe1lQPa06MSnhzTz 消息 #1–#1 (sha256 5eb4bef0532e…)

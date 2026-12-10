# ConvoLoom（对话织机）

> **未确认**：项目名是否采用 ConvoLoom；「对话神经网络」在本仓库中按**对话关系图**理解（节点=会话，边=关系），不是机器学习神经网络。

本地优先、**默认 0 次 LLM 调用**的只读工具：发现本机 AI 会话 → 统一索引 → 建关系图 → 筛可复用工作流草稿 → 垃圾对话 dry-run 报告。

设计真源保留在并列目录 convo-graph-design/DESIGN.md（本仓库不覆盖该目录）。

## 已实现（v0，已跑通测试 + 本机只读扫描）

- 发现：Codex ~/.codex/sessions、OpenCode opencode.db；其它工具目录不存在则标 not_found，不编造。
- 适配器只读解析；SQLite mode=ro + BEGIN DEFERRED 快照；排除 auth.json / credential / account / secrets / cookie / .env；OpenCode 永不查询 credential/account 表。
- SQLite 索引 + 按源指纹增量跳过未变内容。
- 关系图边：same_project / shared_files / repeated_task / continuation / near_duplicate；导出 graph.json + graph.graphml。
- 复用：重复任务簇 → workflows/wf-****/SKILL.md + evidence.json（证据指针）；用户报告不含对话全文。
- 垃圾检查：empty/duplicate/abandoned/test/error_loop；保护规则优先；仅 dry-run；不移动/不删除；不改 SQLite 源库；无永久删除实现。
- 多 worker：按工具/目录分片，分片结果分写再合并；worker 不调用 LLM。
- 标题：跳过 Codex 以 user 角色写入的 `<environment_context>` 等系统注入块，改用第一条真正的用户任务文本；没有用户任务文本时用项目文件夹名，否则留空。复用草稿的“适用场景”和步骤摘录同样跳过注入块。旧索引里已存的注入块标题会在下次扫描时按新规则重算。

## 未实现 / 仍是设计

- Claude Code / Cursor / Gemini 等完整解析（仅探测 stub）
- Codex *.jsonl.zst 归档
- 隔离区 quarantine / restore / purge
- 可选 LLM 精修（v0 固定关闭）
- 本地交互式网页产品（site/ 是展示用静态页，其中界面图均为设计示意，不是运行截图）

## 怎么跑

```bash
# 在仓库根目录运行
python3 -m unittest tests.test_convoloom -v
python3 -m convoloom discover --home "$HOME"
python3 -m convoloom scan --out ./convoloom-out --home "$HOME" --workers 2
```

输出目录含：summary.json、REPORT.md、graph.json、junk_dry_run.json、reuse_candidates.json、workflows/、index.sqlite。

所有数值阈值见 convoloom/config.py，并在输出中标明 UNCONFIRMED。

## 依赖

Python 3.10+ 标准库即可。

## 许可证

MIT（选用许可证未确认，暂以 MIT 便于发布审阅）。

## 隐私

- 不上传对话；默认不联网调用模型。
- 源文件只读；扫描前后可对源文件做 sha256 对比。
- 对外报告与 zip 样例输出已脱敏：不含对话全文。

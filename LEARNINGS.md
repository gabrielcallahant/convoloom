# 对标学习与落地改进（2026-12-10）

星数通过 GitHub API（本机 urllib）实时核对。设计文档第 14 节（同日 07:17–07:18 AST）与本次复核几乎一致（±数星）。

| 项目 | Stars（本次） | 设计稿当日 | 值得借鉴 | 本仓库实际改进点 |
|---|---:|---:|---|---|
| [ccusage/ccusage](https://github.com/ccusage/ccusage) | 19816 | 19,815 | 多工具本地数据发现、适配器化 | 发现层 + 适配器注册表；未做费用统计（非目标） |
| [junhoyeo/tokscale](https://github.com/junhoyeo/tokscale) | 5989 | 5,987 | 路径清单；OpenCode SQLite 只读快照；Codex session_meta；同内容副本计一次 | mode=ro + BEGIN DEFERRED；Codex 取 id/cwd；content_sha256 近重边；含 opencode-stable.db / archived_sessions |
| [winfunc/opcode](https://github.com/winfunc/opcode) | 22496 | 22,495 | 会话浏览 UX | v0 导出 JSON/GraphML + 设计示意页 |
| [Nwflower/dsh-chat-import](https://github.com/Nwflower/dsh-chat-import) | 341 | 341 | 多工具导入统一模型 | 统一 Session/Message |
| [thomas-pedersen/cursor-chat-browser](https://github.com/thomas-pedersen/cursor-chat-browser) | 517 | 517 | Cursor 路径 | stub 探测，未找到则 not_found |
| [Piebald-AI/splitrail](https://github.com/Piebald-AI/splitrail) | 235 | 235 | 用量追踪 | 非目标，未纳入 |
| [wesm/archived-agent-session-viewer](https://github.com/wesm/archived-agent-session-viewer) | 88 | 88 | 会话回顾（已归档） | 报告结构参考 |
| [prime-radiant-inc/claude-session-viewer](https://github.com/prime-radiant-inc/claude-session-viewer) | 44 | 44 | Codex+Claude 浏览 | Codex response_item 解析 |
| [gephi/gephi](https://github.com/gephi/gephi) | 6728 | 6,728 | GraphML | export_graphml |
| [open-webui/open-webui](https://github.com/open-webui/open-webui) | 160720 | 160,710 | 界面美观度参考 | 展示页沿用设计示意 |
| [github/spec-kit](https://github.com/github/spec-kit) | 154914 | 154,897 | 工作流模板化 | SKILL.md 草稿结构 |
| [khoj-ai/khoj](https://github.com/khoj-ai/khoj) | 38411 | 38,410 | 本地知识库 | 刻意默认 0 LLM |

## 源码级借鉴（tokscale）

只读阅读了 tokscale 的 sessions/utils.rs、opencode_schema.rs、codex.rs 与 README 路径表（未复制其代码）：

1. 只读 SQLite + deferred 快照 → adapters/opencode.py
2. 禁止碰 credential 类表 → OPENCODE_FORBIDDEN_TABLES
3. Codex session_id/cwd 来自 session_meta → adapters/codex.py
4. 副本按内容去重 → content_sha256 / near_duplicate + 复用前折叠

未借鉴：token 计费账本、zst 归档解析、前端用量面板。

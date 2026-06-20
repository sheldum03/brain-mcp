# 工作流运行指南

## 启动前必读

每次运行前，请按顺序执行以下检查：

### 1. 环境验证
```bash
python -c "from client import brain_client; from app import mcp; print('OK')"
```

### 2. 确认运行参数
运行前必须明确以下设置（未指定则使用默认值）：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| Region | USA | 市场区域 |
| Delay | 1 | 数据延迟 |
| Universe | TOP3000 | 股票池 |
| Dataset | — | 目标数据集（可选） |

### 3. 完整工作流（7 阶段）

详细 SOP 见 `new-cli.md`，简要流程如下：

| Phase | 内容 | 核心工具 |
|-------|------|----------|
| **Phase 1** | 平台认证 → 参数验证 | `authenticate`, `get_platform_setting_options` |
| **Phase 2** | 论坛/论文研究 → 输出量化模板 | `search_forum_posts`, `read_forum_post`, `WebFetch`, `get_operators` |
| **Phase 3** | 数据集/算子探索 → 模板填充 → 构建 8 变体 | `get_datasets`, `get_datafields`, `get_operators` |
| **Phase 4** | 批量模拟提交与监控（含 15min 僵尸熔断） | `create_multiSim`, `check_multisimulation_status`, `get_multisimulation_result` |
| **Phase 5** | 失败诊断 → 参数优化 → 迭代重跑 | `lookINTO_SimError_message`, `search_forum_posts`, `read_specific_documentation` |
| **Phase 6** | 提交前全面检查（Sharpe > 1.58, Fitness > 1.0, PC/SC < 0.7） | `get_submission_check`, `check_correlation` |
| **Phase 7** | 生成研究报告 → `AIResearchReports/` | 文件写入 |

### 4. 核心约束

- **Rule of 8**：每次 `create_multiSim` 必须提交 8 个表达式
- **算子验证**：所有表达式必须使用 WorldQuant BRAIN 合法算子，严禁捏造
- **模板先行**：Phase 2 必须先输出量化模板，Phase 3 基于模板构建，禁止裸信号探测
- **闭环运行**：Alpha 未通过所有测试前不停止、不询问用户
- **僵尸熔断**：模拟超过 15 分钟未完成 → 重新认证 → 仍卡住则放弃，重新提交
- **时间窗口**：仅限 5, 22, 66, 120, 252, 504
- **visualization=false**：加速回测

### 5. 关键参考文件

| 文件 | 用途 |
|------|------|
| `new-cli.md` | 完整 SOP 手册 |
| `Templates/模板库.md` | 16 个基础 Alpha 模板仅供参考 |
| `@ImproveMethods/Alpha优化方法.md` | 性能诊断与优化指南 |
| `https://platform.worldquantbrain.com/learn/operators` | 官方算子文档 |

### 6. 项目架构

```
<project>/
├── __init__.py          ← root package init (re-exports brain_client, config)
├── app.py               ← FastMCP instance
├── config.py            ← config read/write
├── error_handler.py     ← unified error handling
├── forum_functions.py   ← Playwright forum scraper (async)
├── server.py            ← entry point
├── tools_auth.py        ← MCP auth tools
├── tools_simulation.py  ← MCP simulation tools
├── tools_alpha.py       ← MCP alpha tools
├── tools_data.py        ← MCP data tools
├── tools_user.py        ← MCP user tools
├── tools_forum.py       ← MCP forum tools
├── tools_advanced.py    ← MCP advanced tools
├── requirements.txt     ← dependencies
├── client/              ← domain-split BrainApiClient (12 files)
│   ├── __init__.py      ← package entry, re-exports
│   ├── core.py          ← composition + singleton
│   ├── models.py        ← Pydantic models
│   ├── auth.py          ← authenticate, biometric, is/ensure auth
│   ├── simulation.py    ← create_simulation
│   ├── data.py          ← datasets, datafields, operators
│   ├── alpha.py         ← alpha CRUD
│   ├── correlation.py   ← correlation checks
│   ├── user.py          ← user operations
│   ├── platform.py      ← platform settings
│   ├── analytics.py     ← pyramid, leaderboard
│   ├── content.py       ← docs, events
│   ├── messages.py      ← message handling
│   └── forum.py         ← forum integration
├── Templates/           ← Alpha template library
└── @ImproveMethods/     ← optimization guides
```

### 7. 输出要求

- 所有输出使用中文
- 每批次回测后必须输出：结果表现 + 分析 + ID + 下批次优化计划

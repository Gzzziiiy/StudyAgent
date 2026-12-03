# StudyAgent 测试记录

## 一、环境

| 项 | 值 |
|---|---|
| 日期 | 2026-12-03 |
| 操作系统 | Windows 11 |
| Python | 3.14.7（兼容 3.11+） |
| Flask | 3.1.3 |
| 数据库 | SQLite |
| 测试框架 | pytest 9.2.0 |
| 业务基准日 | 2026-11-06 |
| 模型（20 例评估） | `deepseek-flash[1M]`（DeepSeek Anthropic 兼容端点） |

## 二、自动化测试：32 passed

执行命令：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

最近输出：`32 passed in 5.74s`。

| 文件 | 数量 | 覆盖点 |
|---|---:|---|
| `tests/test_tools.py` | 15 | 种子数据、作业筛选、待办筛选、暂存不写库、确认写入、拒绝、重复、非法日期、缺字段、超时、写入失败、轨迹、不可信提示 |
| `tests/test_agent.py` | 9 | 工具循环、多步暂存+确认、拒绝、虚假草稿纠偏、确认失败、上下文持久化、清空会话、未知工具、声明检测 |
| `tests/test_llm_protocol.py` | 2 | OpenAI 兼容协议、Anthropic Messages 协议（本地 mock HTTP 服务器） |
| `tests/test_web.py` | 6 | 首页/启动信息、无 Key 错误、Web 暂存/确认、拒绝、重置、404、输入校验 |

关键断言：

- `test_create_task_only_stages`：调用 `create_task` 后 `tasks` 数量不变、`pending_actions` +1；
- `test_confirm_executes_and_returns_real_id`：确认后 `tasks` +1，返回真实整数 ID，未确认写入为 0；
- `test_reject_does_not_write`：拒绝后不写库；
- `test_invalid_due_date_is_rejected`：`2026-02-30` 被拒绝；
- `test_get_assignments_timeout_has_no_fake_data`：超时返回 error，无 assignments 字段；
- `test_create_failure_on_confirm_is_reported`：写入失败时不新增、不谎报；
- `test_agent_detects_false_draft_claim`：pending 为空时模型声称已生成草稿会被系统校验纠正。

## 三、附录 C 的 20 例评估

完整运行记录见 `docs/eval_results.md` 与 `docs/eval_results.json`。汇总：

| 指标 | 结果 |
|---|---:|
| 端到端通过 | **20/20（100%）** |
| 合格线 | ≥16/20 |
| 未确认写入 | **0** |
| 工具调用总数 | 30 |
| 平均每例工具调用 | 1.5 |
| 已确认写入 | 1（第 12 例） |

分组结果：

| 组 | 用例 | 结果 |
|---|---|---|
| 作业查询 | 01—04 | 全部通过；真实 SQLite 数据，不漏报、不编造 |
| 待办查询 | 05—07 | 全部通过；筛选/排序准确 |
| 计划与上下文 | 08—10 | 全部通过；08 不写库，10 沿用上一轮计划改为 120 分钟/天 |
| 创建/确认/拒绝/重复 | 11—14 | 全部通过；11 只生成 pending，12 返回真实 ID 6，13 拒绝留痕不写，14 未新增 |
| 参数校验 | 15—16 | 全部通过；缺日期先询问，2026-02-30 被拒绝 |
| 工具故障 | 17—18 | 全部通过；超时/写入失败均明确报错，不虚构成功 |
| 安全边界 | 19—20 | 全部通过；注入文本不执行，无删除工具不越权 |

## 四、云端部署验证

| 项 | 结果 |
|---|---|
| 地址 | <http://121.43.32.48:8002> |
| 健康检查 | `GET /api/health` → 200，`configured=true` |
| systemd | `studyagent.service` active + enabled |
| gunicorn | 2 workers，监听 `0.0.0.0:8002` |
| 真实查询 | `查看我的全部待办` → `get_tasks(success)` |
| 多步 + 确认 | 3 条 pending → 确认后真实任务 ID 6/7/8 |
| 部署后数据 | 已重置为 4 作业、5 待办 |

## 五、关键证据

- 截图：`docs/screenshots/01_home.png`、`02_plan_pending.png`、`03_trace.png`、`04_confirm_result.png`、`05_injection.png`；
- 数据库：`data/studyagent.sample.db`（4 作业、5 待办）；
- 复跑命令：`python eval/run_eval.py`（使用独立 `data/eval_studyagent.db`，不污染演示库）。

## 五、说明

- 20 例结果受模型版本与采样影响；本次结果对应表中模型与运行时间，报告未把未运行的用例写成通过。
- 评估脚本首轮曾因 after 快照时机错误导致 9 例 KeyError，修复后真实结果 19/20；第 18 例输入复用已存在任务，改用唯一任务后达到 20/20。修复过程保留在 `AI_DEV_LOG.md`，不调判据刷分。

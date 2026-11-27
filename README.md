# S3-MATCH-009 · 供需有效期、到期提醒与续期

会员空间平台「供需、匹配与商机」模块的独立工单交付：每日有效期定时任务（数据库租约单实例）、
到期提醒（员工站内通知 / 会员小程序订阅消息接口桩）、过期自动关闭、90 天未更新 stale 标记，
以及续期接口 `POST /api/sd/items/{id}/renew`。

技术栈：Python 3.12 / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16。全部数据为虚构测试数据。

## 功能与规则

### 每日定时任务 `app/tasks/validity_job.py`

入口 `scripts/run_daily_job.py`（供 cron / 调度器调用，建议每日 02:00）。执行顺序：

1. **数据库租约（单实例保证）**：`job_lease` 表单条原子 UPSERT，仅当现有租约过期（默认 TTL 30 分钟）
   才可抢占；抢不到直接跳过本次运行。运行结束释放租约；实例崩溃时租约到期自然失效。
2. **过期关闭**：`published` 且 `valid_until < now` → `status=closed`、`close_reason=expired`。
3. **到期提醒**：`published` 且 `now < valid_until <= now + 7天` 且本周期未提醒：
   - 员工发布（`publisher_type=employee`）→ 写站内通知（`notification.channel=in_app`）；
   - 会员发布（`publisher_type=member`）→ 经小程序订阅消息接口桩送达（`channel=miniapp_subscription`），
     桩回执落库 `external_id / sent_at`。
   - **同一条目同一有效期周期只提醒一次**：应用层 `expiry_reminded_at` 标记 +
     数据库 partial unique index `(item_id, expiry_cycle)` 双重兜底，任务重跑 / 并发也不会重复。
4. **stale 标记**：`published` 且 `updated_at <= now - 90天` 且未标记 → `stale=true`，供匹配降低曝光。
5. 运行流水写 `job_run`（提醒 / 关闭 / stale 计数）。

### 续期接口

`POST /api/sd/items/{item_id}/renew`，请求体：

```json
{ "days": 30, "operator_id": "<uuid>", "operator_type": "employee | member" }
```

- `days` 仅允许 **30 / 60 / 90**，其余值 422；
- 权限：**发布人**（id 与身份类型都匹配）或**负责员工**（`owner_employee_id`），否则 403；
- 最多续期 **3 次**，第 4 次返回 **422**（`code=renew_limit_reached`），数据库 CHECK 兜底；
- 成功后 `valid_until` 自当前有效期末尾**顺延 days 天**、清除 `stale`、`renew_count+1`，
  并写续期流水 `sd_item_renewal`（前后有效期、操作者留痕）；
- 条目不存在 / 已软删除 404；非 `published` 条目 422（`code=not_published`）。

## 实现假设（工单未明说，按此实现并在测试中固化，可随买方口径调整）

1. **提醒按有效期周期去重**：续期成功后清空 `expiry_reminded_at`，新有效期再次进入 7 天窗口时
   可再提醒一次；同一周期内绝不重复。（若买方要求「条目终身只提醒一次」，去掉续期时的清空即可。）
2. **仅 published 条目可续期**：draft / closed（含已过期自动关闭）返回 422；过期重新上架属另一工单流程。
3. **`updated_at` 只反映业务更新**：任务的维护性写入（提醒标记 / stale / 自动关闭）不推进 `updated_at`，
   否则「90 天未更新」会被任务自身重置；续期视为业务更新，推进 `updated_at`。
4. **操作者身份由请求体显式携带**：真实平台由网关鉴权注入（见下方对接点），本单独立交付不实现登录态。
5. 过期判定为 `valid_until < now`（严格小于）；提醒窗口为 `(now, now+7天]`（恰好提前 7 天当天即提醒）。

## 对接点（依赖工单用桩先行）

| 依赖 | 本单实现 | 真实对接 |
| --- | --- | --- |
| 通知中心（小程序订阅消息） | `app/clients/miniapp_notify.py` 的 `StubMiniappNotifier`，不外发请求，返回桩回执 | 实现 `MiniappNotifier` 协议替换注入即可，调用方落库逻辑不变 |
| 网关鉴权 | 请求体显式 `operator_id / operator_type` | 从鉴权中间件取身份后传入 `renew_item` |
| S2-INFRA 调度 | `scripts/run_daily_job.py` 供 cron 调用 | 平台调度器按日触发；多实例部署由数据库租约保证单实例生效 |

## 运行

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 可选：本地起一个 PostgreSQL 16（端口 55409）
docker compose -f docker-compose.test.yml up -d

export DATABASE_URL='postgresql+psycopg://clawhunt:clawhunt@127.0.0.1:55409/clawhunt_2000_test'
.venv/bin/alembic upgrade head

# 每日任务（cron 入口）
.venv/bin/python scripts/run_daily_job.py

# 续期接口（create_app 为工厂函数）
.venv/bin/uvicorn --factory app.api:create_app
```

## 测试（冻结时间）

**前置：测试不会自动建库，目标库须先 `createdb`，且库名必须含 `test`**（fixture 会重建
public schema，对非 test 库硬拦截）。用 docker-compose 起库时库已自动创建；自建库时：

```bash
createdb -h 127.0.0.1 -p 55409 clawhunt_2000_test
```

```bash
export TEST_DATABASE_URL='postgresql+psycopg://clawhunt:clawhunt@127.0.0.1:55409/clawhunt_2000_test'
scripts/test.sh            # 等价于 .venv/bin/python -m pytest
```

时间冻结：业务时间全部经 `app/clock.py` 注入（`FrozenClock`），任务与接口测试用固定时刻驱动，
不依赖真实墙钟，也不受数据库 `now()` 影响。

验收标准对应测试：

| 验收标准 | 测试 |
| --- | --- |
| 1. 到期前 7 天提醒一次且不重复 | `tests/test_validity_job.py::test_remind_at_7_day_boundary_once_and_no_repeat`、`test_member_item_reminded_via_stub` |
| 2. 到期次日 closed 且 close_reason=expired | `tests/test_validity_job.py::test_expired_item_closed_next_day` |
| 3. 第 4 次续期 422 | `tests/test_renew_api.py::test_fourth_renewal_returns_422` |
| 4. 续期顺延且 stale 清除 | `tests/test_renew_api.py::test_publisher_renew_extends_and_clears_stale` |

另有租约互斥 / 过期抢占 / 释放、stale 边界、约束兜底、迁移往返与零漂移、测试库守卫等测试。
结果见 `evidence/`（55 passed；迁移 downgrade→upgrade→check 零漂移；ruff 通过）。

```bash
# 迁移往返校验（一次性临时库，不触碰测试库）
DATABASE_URL=... scripts/migration-check.sh
```

## 表结构

- 业务表 `sd_item` / `sd_item_renewal` / `notification` 统一含
  `id(UUID) / org_id / site_id / created_at / created_by / updated_at / deleted_at(软删除)`；
- 基础设施表 `job_lease`（租约）/ `job_run`（运行流水）不带业务公共列；
- 迁移：`migrations/versions/0001_sd_validity.py`（单 revision，可逆）。

## 模板来源声明

`app/db.py`、`app/models/common.py`、`migrations/env.py`、`migrations/script.py.mako`、
`alembic.ini`、`tests/conftest.py`、`tests/test_db_guard.py` 的骨架显式复制自本工作区
tasks/2010-S3-MATCH-013 交付模板并按本单调整，无跨任务运行时依赖。
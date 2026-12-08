# CRM 线索服务（S2-CRM-021）

商务会员空间 CRM 的线索域后端：字段规范化 + 分配 / 跟进 / 合格 / 不合格 / 退回公海的状态流转。
技术栈：Python 3.11、FastAPI、SQLAlchemy 2、Alembic、PostgreSQL 16、Redis。所有测试数据均为虚构
（示例科技、138 号段测试号码），不含真实企业与个人信息，也不含任何客户名称。

## 1. 目录结构

    app/                  FastAPI 应用（api / models / schemas / services）
    crm/state/lead.py     状态流转表（唯一权威）
    crm/vocab.py          来源、不合格原因词表
    alembic/              Alembic 迁移（0001_crm_lead）
    tests/                162 条 pytest 用例（状态机 / 接口矩阵 / 时限 / 权限 / 并发 / 限流）
    scripts/smoke.py      真实 HTTP 冒烟
    docs/checks/          本次实测日志（pytest / alembic / smoke）

## 2. 状态机（crm/state/lead.py）

| 当前状态 | 允许动作 -> 目标状态 |
| --- | --- |
| new | assign -> assigned；disqualify -> disqualified |
| assigned | reassign -> assigned；contacted -> contacting；disqualify -> disqualified；recycle -> recycled |
| contacting | reassign -> contacting；contacted -> contacting（只顺延时限）；qualify -> qualified；disqualify -> disqualified；recycle -> recycled |
| qualified | disqualify -> disqualified；recycle -> recycled |
| disqualified | 无 |
| recycled | assign -> assigned |
| converted | 无（只能由线索转化接口写入，本服务不提供入口） |

合法组合 14 条、非法组合 28 条，共 42 条 (状态, 动作) 组合由表驱动枚举。非法流转统一返回
409 与 code=CRM_LEAD_INVALID_TRANSITION，details 里带 current_status、action、allowed_actions。

    stateDiagram-v2
        [*] --> new
        new --> assigned: assign
        new --> disqualified: disqualify
        assigned --> assigned: reassign
        assigned --> contacting: contacted
        assigned --> recycled: recycle
        assigned --> disqualified: disqualify
        contacting --> contacting: reassign / contacted
        contacting --> qualified: qualify
        contacting --> recycled: recycle
        contacting --> disqualified: disqualify
        qualified --> recycled: recycle
        qualified --> disqualified: disqualify
        recycled --> assigned: assign
        disqualified --> [*]
        converted --> [*]

## 3. 接口

| 方法 | 路径 | 请求体 | 说明 |
| --- | --- | --- | --- |
| POST | /api/crm/leads | org_id, company_name, mobile?, source, initial_score? | 创建，落库前做规范化与必填校验，201 |
| GET | /api/crm/leads/{id} | - | 详情，含 allowed_actions 与 follow_ups |
| GET | /api/crm/leads | 查询 status / owner_user_id / limit / offset | 列表 |
| POST | /api/crm/leads/{id}/assign | owner_user_id | new / recycled -> assigned |
| POST | /api/crm/leads/{id}/reassign | owner_user_id, reason | assigned / contacting 换人并重置时限 |
| POST | /api/crm/leads/{id}/contacted | note? | assigned -> contacting；contacting 重复调用只顺延 |
| POST | /api/crm/leads/{id}/qualify | - | contacting -> qualified |
| POST | /api/crm/leads/{id}/disqualify | reason | new/assigned/contacting/qualified -> disqualified |
| POST | /api/crm/leads/{id}/recycle | - | assigned/contacting/qualified -> recycled，清空负责人与时限 |

鉴权用 S2-IAM 尚未就绪时的接口桩：请求头 X-Actor-Id 为用户 UUID，X-Actor-Permissions 为逗号分隔
权限码（crm.lead.assign），可选 X-Org-Id 做租户收敛。生产部署应由网关注入这三个头并剥离外部同名头。

权限矩阵（严格按需求原文）：

- assign、reassign：必须持有 crm.lead.assign，否则 403
- contacted、qualify：当前负责人或 crm.lead.assign 持有者，否则 403
- disqualify、recycle：需求未设权限约束，只要求已认证身份（tests/test_permissions.py 固定该口径）

## 4. 字段规范化（app/services/normalize.py）

- company_name：NFKC（全角转半角）-> 去零宽字符 -> 去全部空白（含全角空格）-> 去末尾标点；
  规范化后为空或超过 200 字符返回 422。原始值保留在 company_name_raw。
- mobile：NFKC -> 去空白、连字符、点、括号 -> 去 +、0086、86 前缀 -> 必须匹配 1[3-9] 后接 9 位数字；
  非法返回 422 CRM_LEAD_MOBILE_INVALID。原始值保留在 mobile_raw。
- source：website_form / mini_program / event 时 mobile 必填（缺失 422 CRM_LEAD_MOBILE_REQUIRED）；
  referral / other 可不填。
- initial_score：0-100 的整数，strict 校验（字符串、布尔、小数一律 422）。

## 5. 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| DATABASE_URL | postgresql+psycopg://crm_app@db:5432/crm_lead | PostgreSQL 16 连接串 |
| REDIS_URL | redis://redis:6379/0 | Redis 连接串（限流计数） |
| REDIS_ENABLED | true | 关闭后限流放行 |
| CRM_LEAD_IAM_STUB | 1 | 身份桩开关；置 0 时拒绝一切请求（fail-closed） |
| CRM_LEAD_FOLLOWUP_HOURS | 24 | assign / reassign 后跟进时限 |
| CRM_LEAD_NEXT_FOLLOWUP_HOURS | 72 | contacted 后顺延时限 |
| CRM_LEAD_RATE_LIMIT_PER_MINUTE | 120 | 写接口限流，0 关闭 |
| SQL_ECHO | false | SQL 日志 |
| LOG_LEVEL | INFO | 日志级别 |

复制 .env.example 为 .env 并填入自己的连接串；口令只放环境变量，任何文件都不提交。

## 6. 从零复现

    # 1) 依赖（Python 3.11+）
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements-dev.txt

    # 2) 建库（PostgreSQL 16）：先创建两个空库 crm_lead 与 crm_lead_test，导出连接串
    $env:DATABASE_URL = "postgresql+psycopg://crm_app@db:5432/crm_lead"
    $env:REDIS_URL = "redis://redis:6379/0"

    # 3) 迁移
    python -m alembic upgrade head
    # 预期末行：Running upgrade  -> 0001_crm_lead, crm_lead 与 crm_lead_follow_up 初始表

    # 4) 测试（会把测试库两张表清空，务必用专用库）
    $env:DATABASE_URL = "postgresql+psycopg://crm_app@db:5432/crm_lead_test"
    python -m pytest -v
    # 预期：162 passed

    # 5) 启动服务与冒烟
    $env:DATABASE_URL = "postgresql+psycopg://crm_app@db:5432/crm_lead"
    python -m uvicorn app.main:app --port 8000
    $env:SMOKE_BASE_URL = "http://service:8000"
    python scripts/smoke.py
    # 预期末行：SMOKE RESULT: PASS

    # 6) 离线自检（不连库、不连 Redis，只用标准库与纯模块）
    python scripts/offline_selfcheck.py
    # 预期末行：OFFLINE SELFCHECK: PASS (25/25 checks)

单测与接口测试都连真实 PostgreSQL 16（不是 SQLite）与真实 Redis；conftest 会在测试库上执行
alembic upgrade head，因此迁移脚本本身也被测试覆盖。

不想装 PostgreSQL / Redis 时，先跑第 6 步：它只导入 crm/state/lead.py、app/services/normalize.py、
app/errors.py，不读 DATABASE_URL / REDIS_URL，可离线验证状态机表与字段规范化。两条 CI 路径见
.github/workflows/ci.yml：offline（无服务，只跑离线自检）与 integration（services 起
postgres:16 + redis:7，跑 alembic upgrade head 与全量 pytest）。

## 7. 本次实测

- pytest：162 passed，退出码 0（docs/checks/pytest.log）
- offline_selfcheck.py：25/25 checks PASS，退出码 0，运行环境未设置 DATABASE_URL / REDIS_URL
- alembic upgrade head：退出码 0，三张表（crm_lead、crm_lead_follow_up、alembic_version）
- smoke：真实 uvicorn + HTTP，全部检查通过（docs/checks/smoke.log）

用例分组：

| 文件 | 用例数 | 覆盖 |
| --- | --- | --- |
| test_state_machine.py | 46 | 表结构、14 条合法、28 条非法、converted 不可达 |
| test_api_transitions.py | 42 | 接口层同一矩阵：14 条 200 + 28 条 409 |
| test_timeline.py | 7 | AC2 冻结时间 +24h / +72h、重复 contacted、env 覆盖、AC3 清空 |
| test_permissions.py | 12 | AC4 403、401、租户 404、权限矩阵、IAM_STUB=0 全拒 |
| test_normalize.py | 43 | 企业名/手机号规范化（含零宽）、必填来源、评分边界 |
| test_lifecycle.py | 4 | 全链路、converted 保护、数据库 check 约束 |
| test_history.py | 5 | 跟进记录落库与回读、reason 枚举 |
| test_concurrency.py | 1 | 并发 assign 单赢家 |
| test_ratelimit.py | 2 | 真实 Redis 429、healthz |

## 8. 部署与身份边界

身份桩（app/services/iam.py 的 resolve_actor）只用于本地与测试，**不校验签名**，绝不可对外暴露。

- 请求头 X-Actor-Id / X-Actor-Permissions 由网关注入。网关必须先剥离客户端传入的同名头，否则
  任何人都能伪造 crm.lead.assign 或冒充负责人绕过 403：

      proxy_set_header X-Actor-Id "";
      proxy_set_header X-Actor-Permissions "";

- 真实 IAM 就绪前，把 CRM_LEAD_IAM_STUB 置 0：此时 resolve_actor 不再读取任何请求头，
  一律返回 401 CRM_LEAD_IAM_NOT_CONFIGURED，宁可全拒也不接受可伪造身份（fail-closed）。
- 真实 IAM 就绪后，替换 resolve_actor 的取数逻辑，桩代码与开关一并删除。

## 9. 已知限制

1. 鉴权是 S2-IAM 接口桩（信任网关注入的请求头），不含令牌签发、签名校验与数据范围计算；
   已提供 fail-closed 开关 CRM_LEAD_IAM_STUB=0（见第 8 节），上线前仍须替换为 S2-IAM 中间件。
2. 跨租户收敛只做了可选 X-Org-Id 过滤，没有实现按角色/组织树的数据范围（S2-IAM 范畴）。
3. converted 状态只留了数据库字段与流转表空位，转化接口属于其他工单，未在本服务实现。
4. qualify / disqualify 不改动 follow_up_due_at，需求未要求；如需停表可在后续工单调整。
5. 限流为单实例固定窗口（Redis INCR + EXPIRE），多实例部署时窗口按 Redis 共享，Redis 故障时放行。
6. 通知、提醒（到期跟进）不在本单范围，仅落 follow_up_due_at 供下游调度使用。

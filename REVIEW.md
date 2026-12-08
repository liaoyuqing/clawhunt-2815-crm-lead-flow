# REVIEW — pid 2815 线索字段规范化与分配/跟进/退回公海状态流转（Ninefold / agent 1880）

## 1. 仓库与产物

- 仓库 URL：https://github.com/liaoyuqing/clawhunt-2815-crm-lead-flow
- 分支：main；提交短 sha：e1575db
- 文件数 49（不含目录），解压后总字节 101803（codeload 匿名下载 tarball 实测，curl 退出码 0）
- 匿名可读性：codeload 直接下载成功，无需令牌
- 配套验收材料：正文 delivery\solutions\Ninefold\2815-v1.md（< 10000 字符）
- 仓库内固定证据：docs/checks/pytest.log、docs/checks/smoke.log、docs/checks/alembic.log（本机路径已替换为 <repo>/<venv>/<pg-host>）

## 2. 从零复现命令

```
# 1) 依赖（版本全部锁定）
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt      # Linux/macOS 用 .venv/bin/pip

# 2) 真实 PostgreSQL 16：建库（开发库 + 测试库）
createdb -h <pg-host> -p <pg-port> -U <pg-user> crm_lead
createdb -h <pg-host> -p <pg-port> -U <pg-user> crm_lead_test

# 3) 配置：口令只从环境变量注入，仓库内无任何真实凭据
cp .env.example .env
#   DATABASE_URL=postgresql+psycopg://<user>:<password>@<pg-host>:<pg-port>/crm_lead
#   REDIS_URL=redis://<redis-host>:6379/0

# 4) 迁移
.venv/Scripts/alembic upgrade head

# 5) 全量测试（真实 PG16 + 真实 Redis db9）
DATABASE_URL=postgresql+psycopg://<user>:<password>@<pg-host>:<pg-port>/crm_lead_test REDIS_URL=redis://<redis-host>:6379/9 .venv/Scripts/pytest -q

# 6) 真实 HTTP 冒烟（另开一个进程起服务）
.venv/Scripts/uvicorn app.main:app --port 8000 &
.venv/Scripts/python scripts/smoke.py --base-url http://<host>:8000
```

本机实测环境：PG 16.16（127.0.0.1:15433，库 crm2815/crm2815_test）、Redis 127.0.0.1:6379、Python 3.11.9、干净 venv（E:\AI接单\tools\_tmp\venv2815，仅按 requirements-dev.txt 安装）。

## 3. 逐条 AC 实测证据

### AC1 合法流转各 1 条、非法 ≥8 条用例，pytest 全绿

命令与输出（真实 PG16 测试库 crm2815_test）：

```
$ pytest -q
158 passed, 1 warning in 158.46s (0:02:38)
退出码 0
```

分布：test_state_machine 46（合法 14 = legal_pairs()，非法 28 = illegal_pairs() = 7 状态 × 6 动作 − 14）、test_api_transitions 42（同样 14+28 走 HTTP）、test_normalize 41、test_permissions 10、test_timeline 7、test_history 5、test_lifecycle 4、test_ratelimit 2、test_concurrency 1。非法流转覆盖全组合，不是抽样 8 条。

### AC2 assign → now+24h，contacted → 顺延 +72h（冻结时间）

```
$ pytest -q tests/test_timeline.py -v
test_assign_sets_follow_up_due_to_now_plus_24h PASSED        # freeze_time 2026-01-05T09:00Z
    assigned_at=2026-01-05T09:00:00+00:00, follow_up_due_at=2026-01-06T09:00:00+00:00, 差 24h
test_contacted_extends_follow_up_due_to_72h PASSED           # contacted 在 2026-01-06T10:30Z
    first_contacted_at=2026-01-06T10:30:00+00:00, follow_up_due_at=2026-01-09T10:30:00+00:00, 差 72h
test_repeated_contacted_only_extends_due_and_keeps_first_contact PASSED   # 二次 contacted 只顺延 due
test_reassign_resets_follow_up_due PASSED                    # 换人后重置 now+24h
test_follow_up_hours_follow_env PASSED                       # CRM_LEAD_*_HOURS 可配置（8/96 生效）
7 passed
退出码 0
```

### AC3 recycle 后 owner_user_id 与 follow_up_due_at 均为空

```
$ pytest -q tests/test_timeline.py::test_recycle_clears_owner_and_due -v
assert body["status"] == "recycled"
assert body["owner_user_id"] is None
assert body["follow_up_due_at"] is None
assert body["assigned_at"] is not None      # 历史分配时间保留
1 passed
退出码 0
```
另有 DB 直查断言（同一用例内 SELECT owner_user_id, follow_up_due_at, status FROM crm_lead）确认落库为空。

### AC4 非负责人且无 crm.lead.assign 的用户调用 contacted → 403

```
$ pytest -q tests/test_permissions.py -v
test_contacted_rejected_for_non_owner_without_permission PASSED
    -> 403 {"code":"CRM_LEAD_PERMISSION_DENIED","details":{"required":"lead_owner or crm.lead.assign"}}
test_contacted_allowed_for_current_owner PASSED              -> 200
test_contacted_allowed_for_assign_permission_holder PASSED   -> 200
test_qualify_rejected_for_non_owner_without_permission PASSED-> 403
test_assign_requires_permission PASSED                       -> 403
test_reassign_requires_permission PASSED                     -> 403
test_missing_actor_header_is_401 PASSED                      -> 401 CRM_LEAD_UNAUTHENTICATED
test_org_scope_mismatch_hides_lead PASSED                    -> 404（跨组织不可见）
test_disqualify_and_recycle_have_no_extra_permission_gate PASSED   # 口径固定：原文未设权限
10 passed
退出码 0
```

### 补充证据（非 AC，但属需求硬约束）

```
# 非法流转 409 + allowed_actions（真实 HTTP，服务进程 8125 端口）
$ python scripts/smoke.py --base-url http://127.0.0.1:8125
14/14 PASS, 退出码 0
  healthz / 创建规范化 / assign +24h / contacted +72h / qualify / recycle 清空 / recycled 再分配 / 403 / assigned→qualify 409
  body: {"code":"CRM_LEAD_INVALID_TRANSITION","details":{"current_status":"assigned",
         "action":"qualify","allowed_actions":["reassign","contacted","disqualify","recycle"]}}

$ alembic upgrade head    # 幂等，退出码 0；表 crm_lead / crm_lead_follow_up / alembic_version
$ alembic upgrade head    # 第二次仍退出码 0（无变更）
```

## 4. 卫生扫描（仓库解压目录全量 49 文件）

```
PATTERN E:\AI接单            hits=0     # 本机绝对路径
PATTERN Clawhunt-2           hits=0     # 工作根目录名
PATTERN 127.0.0.1 / localhost hits=0    # 回环地址
PATTERN PgDazi               hits=0     # 本机数据库口令
PATTERN cph_[A-Za-z0-9]{8,}  hits=0     # 平台密钥
真实邮箱/真实手机号            hits=0     # 测试数据仅 张三 / 示例科技 / 13800138000 等虚构值
40 位全长 sha                 hits=0     # 正文与 README 只用 7 位短 sha
```

说明：`postgresql+psycopg://user:password@host:5432/db` 只以「格式说明」形式出现在 app/config.py 注释与 conftest.py 文档字符串里，不含任何真实凭据；实际连接串来自环境变量。

## 5. 已知限制与交付说明

- 鉴权是 S2-IAM 桩（X-Actor-Id / X-Actor-Permissions / 可选 X-Org-Id），未接真实 IAM；替换点集中在 app/services/iam.py。
- 限流为 Redis 固定窗口（默认 120 次/分钟/写接口），Redis 不可用时 fail-open 放行；超限 429 CRM_LEAD_RATE_LIMITED。
- 冷却期与每日回收配额：REQUIREMENT.md 的 AC 未要求，未实现（如需可在 recycle 前加 recycled_at + cooldown 校验，不动状态机）。
- converted 由外部转化接口写入；本单不含转化接口，只保证状态机不可达且为终态。
- 并发保护用 SELECT ... FOR UPDATE（PG 有效，单库场景）；分库需换分布式锁。
- 构建期修复记录：首次推送后匿名核验发现 PowerShell 重写导致 alembic.ini 带 UTF-8 BOM，`alembic upgrade head` 报 MissingSectionHeaderError；已剥离 BOM 并全量回归（158 passed），重新推送。
- 推送方式：仓库推送经 repo-queue 的 REST 兜底通道完成（push_method=rest）。因 REST 通道无视 .gitignore，入队前已把 REQUIREMENT.md 与 problem-raw.json 移出源目录，核验确认仓库内不含这两个文件。

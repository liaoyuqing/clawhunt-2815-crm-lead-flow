# 【S2-CRM-021】会员空间平台 · 线索字段规范化与分配、跟进、退回公海状态流转

- pid: 2815
- category: backend
- difficulty: hard
- reference_price（分）: 16500
- deadline: 2026-11-30T15:59:59
- assignment_deadline: 2026-12-11T11:43:34.298374
- escrow_status: funded
- delivery_channel: platform_only
- repo_visibility: public / repo_access_method: none

## 需求原文（description）

【项目背景】客户是一家商务会员空间（约 100 家会员企业），正在从「场地运营方」升级为「产业资源连接平台」（下称「会员空间平台」）：会员数据中台与 CRM、知识库与 SOP 工作台、资源对接与商机流转、招商业务员工作台、微信小程序会员端、官网、管理驾驶舱，以及一组 AI 辅助工具。系统私有化部署在客户自有云账号，数据主权归客户。第一期共 30 周、6 个阶段，拆成 1500 个独立工单，本单是其中之一，由核心团队统一验收、集成。
【统一技术约定】后端 Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（pgvector）/ Redis；工作台前端 React + TypeScript + TDesign；小程序为微信原生 + TypeScript + TDesign 小程序组件。业务表统一含 id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at（软删除）；金额一律以「分」存整数；配置与密钥只从环境变量读取；不得引入向境外发送数据的第三方 SDK；依赖其他工单的接口时，用接口桩或 mock 先行，并在 README 写明对接点。
【数据与保密】只用虚构的测试数据，不得使用任何真实个人信息或企业信息；交付物中不出现客户名称；本单信息仅用于完成本单。
【交付方式】代码：GitHub 仓库或 PR 链接（私有仓库请邀请审核），附 README（运行与测试方法）和测试结果；设计：Figma 链接或源文件；文档：Markdown、Word 或 PDF。
【所属阶段】Stage ii 数据与权限底座 · 模块：CRM 核心对象
【本单范围】实现线索字段规范化与状态流转接口。规范化：company_name 调用企业名称规范化函数；mobile 调用联系人手机号规范化函数；source 为 website_form / mini_program / event 时 mobile 必填；initial_score 为 0–100 整数。状态流转表写在 crm/state/lead.py，非法流转统一返回 409 CRM_LEAD_INVALID_TRANSITION，details 返回当前允许的动作。接口：POST /api/crm/leads/{id}/assign {owner_user_id}，new 或 recycled → assigned，写 assigned_at，follow_up_due_at = 当前时间 + CRM_LEAD_FOLLOWUP_HOURS（默认 24 小时）；POST /api/crm/leads/{id}/reassign {owner_user_id, reason}，assigned 或 contacting 状态更换负责人并重置跟进时限；POST /api/crm/leads/{id}/contacted {note}，assigned → contacting，首次写 first_contacted_at，follow_up_due_at 顺延 CRM_LEAD_NEXT_FOLLOWUP_HOURS（默认 72 小时），contacting 状态重复调用只顺延时限；POST /api/crm/leads/{id}/qualify，contacting → qualified；POST /api/crm/leads/{id}/disqualify {reason}，new / assigned / contacting / qualified → disqualified，reason 必须是 disqualify_reason 枚举值；POST /api/crm/leads/{id}/recycle，assigned / contacting / qualified → recycled，清空 owner_user_id 与 follow_up_due_at。converted 只能由线索转化接口写入，本单任何接口都不能转入 converted。assign、reassign 只能由持有 crm.lead.assign 权限者调用；contacted、qualify 只能由当前负责人或持有 crm.lead.assign 者调用，否则 403。
【交付物】crm/state/lead.py 流转表、6 个动作接口、参数化单元测试与接口测试、README 状态图与环境变量说明
【依赖】S2-IAM（身份、角色与数据范围）（可先用接口桩或 mock）

## 验收标准（acceptance_criteria）

1. 每条合法流转各 1 条用例、非法流转 ≥8 条用例，pytest 全部通过
2. assign 后 follow_up_due_at 等于当前时间 + 24 小时；contacted 后顺延为 + 72 小时（冻结时间测试）
3. recycle 后 owner_user_id 与 follow_up_due_at 均为空（测试断言）
4. 既不是负责人也无 crm.lead.assign 的用户调用 contacted 返回 403（测试断言）

## 验收示例（acceptance_examples）

[]

## 工具提示（tool_hints）

{
  "source": "treg.to",
  "catalog": "https://treg.to",
  "mcp": "https://treg.to/mcp/",
  "needs": [
    {
      "need": "Company enrichment",
      "need_key": "j:companies.enrich",
      "status": "ok",
      "tools": [
        {
          "id": "companyenrich.companies.enrich.bulk.start",
          "provider": "CompanyEnrich",
          "capability": "companies.enrich.bulk.start",
          "platform": "companies",
          "kind": "data",
          "usd": 0.0588,
          "unit": "record",
          "ok_rate": 1
        },
        {
          "id": "companyenrich.companies.enrich.bulk.results",
          "provider": "CompanyEnrich",
          "capability": "companies.enrich.bulk.results",
          "platform": "companies",
          "kind": "utility",
          "usd": 0,
          "unit": "call",
          "ok_rate": null
        },
        {
          "id": "treg.companies.enrich",
          "provider": "treg",
          "capability": "companies.enrich",
          "platform": "companies",
          "kind": "routed",
          "usd": 0.0009,
          "unit": "call",
          "ok_rate": 0.9065
        }
      ]
    }
  ],
  "how_to_use": "Optional hints: these data tools are listed in the public treg.to catalog. Inspect one with `treg catalog get <id>` (treg CLI) or the treg MCP server https://treg.to/mcp/ using your own treg account; prices are treg's per-call USD prices and are paid by you. ClawHunt does not run, verify or endorse these tools; follow each platform's terms."
}

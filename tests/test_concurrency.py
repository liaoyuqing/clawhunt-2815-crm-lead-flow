"""并发：同一线索的两次 assign 只能有一个成功（行锁 + 流转表）。"""

from __future__ import annotations

import threading

from app.db import SessionLocal
from app.errors import CrmError
from app.services import lead_flow
from crm.state.lead import LeadAction, LeadStatus
from tests.support import SECOND_OWNER_ID, admin_actor, make_lead


def test_concurrent_assign_has_single_winner() -> None:
    lead_id = make_lead(LeadStatus.NEW)
    barrier = threading.Barrier(2, timeout=20)
    outcomes: list[str] = []
    guard = threading.Lock()

    def worker(owner_id) -> None:
        session = SessionLocal()
        try:
            barrier.wait()
            lead = lead_flow.get_lead(session, lead_id, for_update=True)
            try:
                lead_flow.apply_action(
                    session,
                    lead,
                    LeadAction.ASSIGN,
                    admin_actor(),
                    owner_user_id=owner_id,
                )
                with guard:
                    outcomes.append("ok")
            except CrmError as exc:
                session.rollback()
                with guard:
                    outcomes.append(exc.code)
        finally:
            session.close()

    threads = [
        threading.Thread(target=worker, args=(SECOND_OWNER_ID,)),
        threading.Thread(
            target=worker, args=("a0000000-0000-4000-8000-000000000002",)
        ),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(outcomes) == ["CRM_LEAD_INVALID_TRANSITION", "ok"]

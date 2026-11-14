"""Adaptive awareness scheduling (scope 8.13): difficulty adapts, templates rotate, due exercises launch, rounds roll over."""
import asyncio
from datetime import datetime, timedelta

from api.services import awareness_content as content
from api.services.awareness_scheduler import next_difficulty, pick_next_template, run_due


def test_difficulty_adapts_to_the_last_click_rate():
    assert next_difficulty(1, 0.05) == 2          # almost nobody clicked -> harder
    assert next_difficulty(3, 0.05) == 3          # already the hardest
    assert next_difficulty(2, 0.40) == 1          # many clicked -> easier first
    assert next_difficulty(2, 0.20) == 2
    assert next_difficulty(2, None) == 2


def test_next_template_avoids_the_last_three_rounds():
    history = ["it_password_expiry", "parcel_delivery", "shared_document"]
    t = pick_next_template(history, last_difficulty=2, last_click_rate=0.20)
    assert t["key"] not in history and t["difficulty"] == 2
    hard = pick_next_template(["it_password_expiry"], last_difficulty=2, last_click_rate=0.0)
    assert hard["difficulty"] == 3


def _db():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from api.database.db import Base
    import api.database.models  # noqa: F401  (registers the tables)
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def setup():
        async with eng.begin() as c:
            await c.run_sync(Base.metadata.create_all)
    asyncio.run(setup())
    return eng, async_sessionmaker(eng, expire_on_commit=False)


def test_due_exercise_launches_and_recurring_round_rolls_over_harder():
    from sqlalchemy.future import select
    from api.database.models import Organization, SimulationCampaign, SimulationTarget, User
    eng, Session = _db()

    async def go():
        now = datetime.utcnow()
        async with Session() as db:
            db.add(Organization(id="o1", name="Acme", plan="standard", timezone="UTC"))
            users = [User(email=f"e{i}@acme.test", password_hash="x", full_name=f"E {i}", role="employee", organization_id="o1",
                          account_status="approved", is_active=True) for i in range(4)]
            db.add_all(users)
            await db.flush()
            db.add(SimulationCampaign(campaign_id="SIM-DUE", organization_id="o1", name="Due", template_key="parcel_delivery",
                                      audience={"type": "all"}, status="scheduled", scheduled_at=now - timedelta(minutes=1)))
            db.add(SimulationCampaign(campaign_id="SIM-REC", organization_id="o1", name="Monthly", template_key="it_password_expiry",
                                      audience={"type": "all"}, status="active", recurrence="monthly",
                                      launched_at=now - timedelta(days=31)))
            for u in users:
                db.add(SimulationTarget(campaign_id="SIM-REC", organization_id="o1", user_id=u.id, token=f"tok{u.id}xxxxxxxxxxxxxxxxxxxx"))
            await db.commit()
            res = await run_due(db, now=now)
            assert res["launched"] == ["SIM-DUE"]
            assert len(res["rolled_over"]) == 1 and res["rolled_over"][0]["difficulty"] == 2   # nobody clicked -> harder
            camps = {c.campaign_id: c for c in (await db.execute(select(SimulationCampaign))).scalars().all()}
            assert camps["SIM-DUE"].status == "active" and camps["SIM-REC"].status == "closed"
            child = next(c for c in camps.values() if c.parent_campaign_id == "SIM-REC")
            assert child.status == "scheduled" and child.recurrence == "monthly" and child.template_key != "it_password_expiry"
            n = len((await db.execute(select(SimulationTarget).where(SimulationTarget.campaign_id == child.campaign_id))).scalars().all())
            assert n == 4
            again = await run_due(db, now=now)          # the child is due now -> launched; nothing rolls over twice
            assert child.campaign_id in again["launched"] and again["rolled_over"] == []
        await eng.dispose()
    asyncio.run(go())

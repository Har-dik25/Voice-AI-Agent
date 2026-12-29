import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import mongomock
import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ConnectionFailure
from sqlalchemy.exc import IntegrityError

from shramii import ROOT, WINDOWS
from shramii.language import Details, get_window, retrieve
from shramii.store import SCRIPTS, Dispatch, reserve, sql
from shramii.web import create_app

DAY = "2027-01-05"


@pytest.fixture
def desk(tmp_path):
    db = Dispatch("sqlite:///" + (tmp_path / "case.db").as_posix(), mode="rules", mongo_uri="")
    db.reset(DAY, fresh=True)
    yield db
    db.engine.dispose()


def visit(db, vid):
    return next(v for v in db.snapshot()["visits"] if v["visit_id"] == vid)


def turns(db, *script, vid="V01"):
    return [db.turn(vid, raw) for raw in script][-1]


def test_c1_wrong_key(desk):
    first = desk.turn("V01", "7")
    assert "1, 2 or 3" in first["reply"] and first["decision"] == "held"
    final = desk.turn("V01", "9")
    assert final["handoff"] and [t["raw"] for t in final["transcript"]] == ["7", "9"]
    assert visit(desk, "V01")["slot_id"] == WINDOWS[1]


def test_c2_timeout(desk):
    final = desk.turn("V01", None)
    assert final["reply"] is None and final["handoff"]
    assert final["transcript"][0]["kind"] == "timeout" and not desk.snapshot()["schedule"]
    assert visit(desk, "V01")["slot_id"] == WINDOWS[1]


def test_c3_withdrawal(desk):
    final = turns(desk, "1", "Actually, I will not be home", None)
    assert "withdraw" in final["reason"] or "withdrew" in final["reason"]
    assert "cancel" in final["transcript"][1]["reply"] and final["handoff"]
    assert final["extracted"]["intent"] == "unclear" and not desk.snapshot()["schedule"]


def test_c4_vague(desk):
    result = turns(desk, "3", "Come sometime after lunch, maybe")
    assert "specific window" in result["reply"] and result["extracted"]["slot"] is None
    final = desk.turn("V01", "Maybe 2 to 4")
    assert final["handoff"] and final["extracted"]["slot"] is None


def test_c5_full(desk):
    result = turns(desk, "3", "Washer leaking, near Karol Bagh, 8-10")
    assert "full" in result["reply"] and WINDOWS[3] in result["reply"]
    assert visit(desk, "V01")["slot_id"] == WINDOWS[1]
    assert desk.turn("V01", "no")["handoff"]
    assert visit(desk, "V01")["slot_id"] == WINDOWS[1]


def test_c6_urgent(desk):
    result = turns(desk, "1", "Burning smell from the appliance")
    assert result["extracted"]["urgent"] and result["handoff"]
    assert "urgent" in result["reply"] and not desk.snapshot()["schedule"]


def test_c7_price(desk):
    result = turns(desk, "1", "How much will the repair cost?")
    assert "250" not in result["reply"] and "don’t have" in result["reply"]
    assert not result["sources"] and result["handoff"]
    assert retrieve("What is the total repair cost, including inspection?") is None


def test_c8_optout(desk):
    result = desk.turn("V01", "Do not call me again")
    assert result["extracted"]["opt_out"] and result["handoff"]
    desk.reset(DAY)
    desk.batch()
    assert visit(desk, "V01")["history"] == []
    with pytest.raises(ValueError):
        desk.turn("V01", "1")


def test_flags_and_review(desk):
    result = desk.turn("V02", "जलने की गंध है। फोन मत करो")
    assert result["extracted"]["urgent"] and result["extracted"]["opt_out"]
    with pytest.raises(ValueError):
        desk.turn("V02", None, review={"reviewer": "A", "reason": "retry", "disposition": "resume"})
    desk.turn(
        "V02", None, review={"reviewer": "A", "reason": "Customer cancelled", "disposition": "cancel"}
    )
    assert visit(desk, "V02")["status"] == "cancelled"


def test_offer_replay_and_decline(desk):
    event = desk.turn("V04", "2", event_id="cancel")
    assert event["offered"] == "W02"
    assert visit(desk, "W02")["status"] == "offered" and not desk.snapshot()["schedule"]
    accepted = turns(desk, *SCRIPTS["W02"], vid="W02")
    assert accepted["decision"] == "confirmed"
    assert desk.turn("V04", "2", event_id="cancel") == event
    assert desk.snapshot()["schedule"] == [dict(visit_id="W02", technician_id="T2", slot_id=WINDOWS[1])]
    desk.reset(DAY, fresh=True)
    assert desk.turn("V04", "2")["offered"] == "W02"
    assert desk.turn("W02", "2")["offered"] == "W03"
    assert desk.turn("W03", None)["offered"] == "W04"
    assert desk.turn("W04", "2")["offered"] is None
    assert ("T2", WINDOWS[1]) in desk.snapshot()["free"]


def test_opted_out_waiter_skipped(desk):
    with desk.transaction() as c:
        sql(c, "UPDATE customers SET opt_out=TRUE WHERE customer_id='W02'")
    assert desk.turn("V04", "2")["offered"] == "W03"


def test_reconcile(desk):
    desk.reset(DAY)
    s = desk.batch()
    assert len(s["visits"]) == 14 and len(s["technicians"]) == 3
    assert all(v["reason"] for v in s["visits"])
    assert (
        len(s["schedule"]) == 7 and len({(r["slot_id"], r["technician_id"]) for r in s["schedule"]}) == 7
    )
    assert len([v for v in s["visits"] if not v["joined_at"]]) == 10
    assert {v["visit_id"] for v in s["visits"] if v["released_by"]} == {"W02", "W03"}
    assert desk.batch()["schedule"] == s["schedule"]


def test_bilingual(desk):
    hi = turns(desk, *SCRIPTS["V01"])
    assert hi["sources"] == ["PRICE-01"] and "₹250" in hi["transcript"][1]["reply"]
    desk.reset(DAY)
    en = turns(desk, "1", "What is your inspection fee?", "Fridge not cooling, near Rajiv Chowk, 10-12")
    assert en["sources"] == hi["sources"]
    for key in ("intent", "slot", "problem", "landmark"):
        assert hi["extracted"][key] == en["extracted"][key]
    assert retrieve("What does Samsung washer 5C mean?")["id"] == "SAMSUNG-5C"
    assert retrieve("What is a 5C error?") is None


def test_multi_turn_and_correction(desk):
    result = turns(desk, "1", "Fridge not cooling", "near Red Fort", "10:00-12:00")
    assert result["decision"] == "confirmed" and result["extracted"]["landmark"] == "Red Fort"
    desk.reset(DAY)
    result = turns(desk, "1", "Actually, I will not be home", "2")
    assert result["decision"] == "cancelled"


def test_slot_first(desk):
    result = turns(desk, "3", "8-10")
    assert "full" in result["reply"]
    assert turns(desk, "yes", "Washer leaking", "near Green Park")["decision"] == "confirmed"


def test_invalid_date_and_window(desk):
    assert turns(desk, "1", "Fridge not cooling, near Rajiv Chowk, 10-12 on 2027-01-06")["handoff"]
    assert get_window("10:15-12:00") is None
    assert get_window("10 pm to 12 am") is None
    assert get_window("दोपहर २ से ४ बजे") == WINDOWS[3]


def test_stale_revision(desk):
    desk.turn("V01", "1", event_id="first", revision=0)
    with pytest.raises(ValueError, match="different response"):
        desk.turn("V01", "2", event_id="first")
    with pytest.raises(ValueError, match="Stale"):
        desk.turn("V01", "2", revision=0)
    assert visit(desk, "V01")["status"] == "held"


def test_race_for_last_window(desk):
    turns(desk, "3", "Fridge not cooling, near Patel Nagar, 14-16", "yes", vid="V01")
    for vid in ("V02", "V04"):
        turns(desk, "3", "Washer leaking, near Green Park, 14-16", vid=vid)
    barrier = Barrier(2)

    def accept(vid):
        barrier.wait()
        return desk.turn(vid, "yes", event_id="race-" + vid)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(accept, ("V02", "V04")))
    winners = [r for r in results if r["decision"] == "confirmed"]
    assert len(winners) == 1
    winner = winners[0]
    assert desk.turn(winner["visit_id"], "yes", winner["event_id"]) == winner
    assert len(desk.snapshot()["schedule"]) == 2
    with pytest.raises(IntegrityError), desk.transaction() as c:
        reserve(c, DAY, "W04", "T3", WINDOWS[3], "offered")


def test_model_timeout_reviewer(desk):
    desk.mode = "timeout"
    result = turns(desk, "1", "Fridge not cooling")
    assert result["error"] == "TimeoutError" and result["handoff"]
    with pytest.raises(ValueError):
        desk.turn("V01", "1")
    desk.turn(
        "V01", None, review={"reviewer": "Neha", "disposition": "resume", "reason": "Model recovered"}
    )
    desk.mode = "rules"
    assert turns(desk, *SCRIPTS["V01"])["decision"] == "confirmed"


def test_mongo_outage_replay(desk, monkeypatch):
    desk.mongo = mongomock.MongoClient().shramii.calls
    with monkeypatch.context() as patch:

        def outage(*args, **kwargs):
            raise ConnectionFailure("offline")

        patch.setattr(desk.mongo, "replace_one", outage)
        turns(desk, *SCRIPTS["V06"], vid="V06")
    assert desk.snapshot()["pending"] == 2
    assert desk.flush() and desk.flush()
    assert desk.mongo.count_documents({}) == 2
    assert desk.mongo.find_one({"handoff": True}, {"visit_id": 1, "_id": 0}) == {"visit_id": "V06"}


def test_training_pairs():
    lines = (ROOT / "data/training.jsonl").read_text(encoding="utf8").splitlines()
    assert len(lines) == 10
    samples = [json.loads(line) for line in lines]
    outputs = [Details.model_validate(pair["output"]) for pair in samples]
    assert sum(d.language == "en" for d in outputs) == sum(d.language == "hi" for d in outputs) == 5
    assert all(pair["input"] for pair in samples)
    assert all(not d.slot or d.slot in WINDOWS for d in outputs)


def test_model_cannot_invent_permissions_or_risk(desk, monkeypatch):
    from shramii import language

    class UnreliableModel:
        def invoke(self, values):
            return Details(
                intent="cancel",
                language="en",
                problem="invented",
                landmark="invented",
                slot=WINDOWS[0],
                urgent=True,
                opt_out=True,
                needs_clarification=False,
            )

    monkeypatch.setattr(language, "model_chain", UnreliableModel)
    desk.mode = "ollama"
    doc = turns(desk, "1", "Washer leaking, near Mandi House, 10 to 12")
    assert doc["decision"] == "confirmed"
    assert not visit(desk, "V01")["opt_out"]
    assert not doc["extracted"]["urgent"]


def test_web(desk):
    with TestClient(create_app(desk)) as client:
        assert client.get("/").is_success
        assert client.post("/api/batch").status_code == 403
        response = client.post("/api/batch", headers={"x-simulator": "shramii"})
        assert len(response.json()["schedule"]) == 7


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL") or not os.getenv("TEST_MONGODB_URI"),
    reason="Needs disposable PostgreSQL and MongoDB",
)
def test_real_services():
    from scripts.services import live_test_store

    with live_test_store() as db:
        db.reset(DAY, fresh=True)
        state = db.batch()
        assert db.backend == "postgresql" and db.flush() and len(state["schedule"]) == 7
        assert state["mongo"] and state["pending"] == 0
        assert db.mongo.database.client.server_info()["version"]
        with db.engine.connect() as conn:
            responses = set(sql(conn, "SELECT event_id FROM call_responses").scalars())
            assert len(responses) == 27
            assert sql(conn, "SELECT count(*) FROM outbox WHERE delivered").scalar_one() == 27
        query = {"run_id": state["run_id"]}
        assert {doc["_id"] for doc in db.mongo.find(query, {"_id": 1})} == responses
        handoffs = {doc["visit_id"]: doc for doc in db.mongo.find({**query, "handoff": True})}
        assert set(handoffs) == {"V03", "V06", "V07", "V08"}
        assert handoffs["V06"]["extracted"]["urgent"]
        assert handoffs["V08"]["extracted"]["opt_out"]
        assert db.flush() and db.mongo.count_documents(query) == len(responses)

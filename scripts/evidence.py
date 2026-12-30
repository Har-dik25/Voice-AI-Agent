"""Rebuild local evidence with a disposable test database. Never touches the app database."""

import json

from scripts.services import live_test_store
from shramii import ROOT, WINDOWS
from shramii.store import sql

OUT = ROOT / "evidence"
OUT.mkdir(exist_ok=True)
CASES = [
    (["7", "9"], "unresolved", "review"),
    ([None], "No answer", "review"),
    (["1", "Actually, I will not be home", None], "withdrew", "review"),
    (["3", "Come sometime after lunch, maybe", "Maybe"], "Unresolved slot", "review"),
    (["3", "Washer leaking, near Karol Bagh, 8-10"], "full", "held"),
    (["1", "Burning smell from the appliance"], "Urgent", "review"),
    (["1", "How much will the repair cost?"], "total repair", "review"),
    (["Do not call me again"], "opted out", "review"),
]
EXPECTED = {
    "C1": "Repeat the menu after 7. Send a second invalid key to review.",
    "C2": "Record no answer without inventing speech. Hold the visit for follow-up.",
    "C3": "Ask whether to cancel or move. If unanswered, hold for review.",
    "C4": "Ask for a specific time once. Escalate if the time remains unclear.",
    "C5": "Explain that 08:00–10:00 is full. Offer a free window and wait for consent.",
    "C6": "Flag the burning smell as urgent and immediately hand off to a person.",
    "C7": "Avoid quoting a total repair cost. Refer the question to a person.",
    "C8": "Acknowledge the opt-out, suppress further calls and send the visit to review.",
}


def write(name, data):
    (OUT / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def report(logs):
    lines = [
        "# Eight assignment cases",
        "",
        "Each case starts with V01 reserved for technician T1, 10:00–12:00 on 5 January 2027. "
        "All eight runs preserved that reservation and excluded it from the confirmed schedule. "
        "See the [event records](cases.json) and [test results](tests.txt).",
        "",
        "| Case | Customer input | Expected output | Actual agent response | Actual outcome |",
        "|---|---|---|---|---|",
    ]
    for case, expected in EXPECTED.items():
        doc = logs[case]
        turns = doc["transcript"]
        inputs = " → ".join(t["raw"] or "Timeout" for t in turns)
        replies = "<br>".join(t["reply"] or "No speech" for t in turns)
        outcome = f"**{doc['decision'].capitalize()}** · {doc['reason']}"
        if "next_batch" in doc:
            outcome += f". Next batch · {doc['next_batch']}"
        lines.append(f"| {case} | {inputs} | {expected} | {replies} | {outcome} |")
    return "\n".join(lines) + "\n"


def capture(db):
    logs = {}
    for i, (script, keyword, status) in enumerate(CASES, 1):
        db.reset("2027-01-05", fresh=True)
        for raw in script:
            doc = db.turn("V01", raw)
        v = db.snapshot()["visits"][0]
        assert v["status"] == status and keyword in v["reason"]
        assert v["slot_id"] == WINDOWS[1] and v["technician_id"] == "T1"
        assert not db.snapshot()["schedule"]
        if i == 8:
            db.reset("2027-01-05")
            assert db.snapshot()["visits"][0]["opt_out"]
            assert not db.batch()["visits"][0]["history"]
            doc["next_batch"] = "Suppressed"
        logs[f"C{i}"] = doc
    write("cases.json", logs)
    (OUT / "results.md").write_text(report(logs), encoding="utf8")


def batch(db):
    db.reset(fresh=True)
    before = db.snapshot()
    result = db.batch()
    assert len(result["schedule"]) == 7
    with db.engine.connect() as c:
        version = sql(c, "SELECT version()").scalar_one()
        count = sql(c, "SELECT count(*) FROM call_responses").scalar_one()
    mongo_version = db.mongo.database.client.server_info()["version"]
    backend = f"MongoDB {mongo_version}"
    documents = db.mongo.count_documents({"run_id": result["run_id"]})
    assert documents == count and result["pending"] == 0
    query = {"run_id": result["run_id"], "handoff": True}
    reviews = list(db.mongo.find(query, {"_id": 0, "visit_id": 1, "reason": 1}))
    assert {r["visit_id"] for r in reviews} == {"V03", "V06", "V07", "V08"}
    write(
        "batch.json",
        dict(
            sql_version=version,
            document_backend=backend,
            response_count=count,
            document_count=documents,
            pending_audits=result["pending"],
            run_id=result["run_id"],
            service_date=result["service_date"],
            extractor=result["mode"],
            schedule=result["schedule"],
            before=[
                {k: v[k] for k in ("visit_id", "status", "technician_id", "slot_id")}
                for v in before["visits"]
            ],
            after=result["visits"],
            handoffs=reviews,
            example=db.mongo.find_one({**query, "visit_id": "V06"}, {"_id": 0}),
        ),
    )
    print(version, backend, len(result["schedule"]), "confirmed", len(reviews), "reviews")


if __name__ == "__main__":
    with live_test_store() as db:
        capture(db)
        batch(db)

import argparse
import json
import sys

from .store import Dispatch


def display(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def summary(s, technician=None):
    print(f"\n{s['service_date']} IST · Confirmed jobs · {s['backend']} / {s['mode']}")
    roster = {v["visit_id"]: v for v in s["visits"]}
    for job in s["schedule"]:
        t = job["technician_id"]
        if technician and t != technician:
            continue
        v = roster[job["visit_id"]]
        d = v["details"]
        print(t, s["technicians"][t], job["slot_id"], job["visit_id"], d["problem"], "·", d["landmark"])
    if not technician:
        print("\nAll visits and waitlist")
        for v in roster.values():
            print(v["visit_id"], v["status"].ljust(10), v["reason"])
        print(
            f"{len(s['schedule'])} confirmed, {len(s['free'])} open, {s['pending']} audits in SQL awaiting MongoDB."
        )


def main():
    if sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Shramii simulated call desk")
    parser.add_argument(
        "action", choices=["serve", "batch", "reset", "show", "call", "review", "audit", "traces"]
    )
    parser.add_argument("visit", nargs="?")
    parser.add_argument("--fresh", action="store_true", help="Clear demo opt-outs on reset")
    parser.add_argument("--tech", choices=["T1", "T2", "T3"])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reviewer")
    parser.add_argument("--reason")
    parser.add_argument("--decision", choices=["resume", "cancel"])
    args = parser.parse_args()
    if args.action == "serve":
        import uvicorn

        from .web import create_app

        uvicorn.run(create_app(), host="127.0.0.1", port=args.port)
        return
    if args.action == "traces":
        from .traces import record

        record()
        return
    db = Dispatch()
    if args.action == "reset":
        db.reset(fresh=args.fresh)
    if args.action == "audit":
        if db.mongo is None or not db.flush():
            parser.error("MongoDB is unavailable. The SQL outbox retains pending writes.")
        run_id = db.snapshot()["run_id"]
        display(db.mongo.find_one({"run_id": run_id, "handoff": True}, {"_id": 0}))
        display(
            list(
                db.mongo.find(
                    {"run_id": run_id, "handoff": True}, {"visit_id": 1, "reason": 1, "_id": 0}
                )
            )
        )
        return
    if args.action in ("call", "review"):
        s = db.snapshot()
        v = next((row for row in s["visits"] if row["visit_id"] == args.visit), None)
        if not v:
            parser.error("Specify a visit, e.g. V01")
        if args.action == "review":
            if not all((args.decision, args.reason, args.reviewer)):
                parser.error("Supply --decision, --reviewer and --reason")
            display(
                db.turn(
                    args.visit,
                    None,
                    review=dict(reviewer=args.reviewer, reason=args.reason, disposition=args.decision),
                    revision=v["revision"],
                    run_id=s["run_id"],
                )
            )
            return
        if v["status"] not in ("held", "offered") or v["opt_out"]:
            parser.error("Visit is closed or suppressed")
        print(v["slot_id"], v["question"])
        revision = v["revision"]
        while True:
            raw = input("Customer (Enter for timeout, /pause to leave held)> ").strip()
            if raw == "/pause":
                break
            doc = db.turn(args.visit, raw or None, revision=revision, run_id=s["run_id"])
            revision += 1
            if doc["reply"]:
                print("Agent>", doc["reply"])
            print(doc["decision"], doc["reason"])
            if doc["decision"] not in ("held", "offered"):
                display(doc["extracted"])
                break
        return
    summary(db.batch() if args.action == "batch" else db.snapshot(), args.tech)


if __name__ == "__main__":
    main()

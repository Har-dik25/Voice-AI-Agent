"""Fixed-window ledger. A single writer per demo run makes waitlist ordering deterministic."""

import json
import os
from contextlib import contextmanager
from uuid import uuid4

from pymongo import MongoClient
from pymongo.errors import PyMongoError
from sqlalchemy import create_engine, event, inspect, text

from . import ROOT, WINDOWS, tomorrow
from .graph import GRAPH, initial

FIXTURE = json.loads((ROOT / "data/dispatch.json").read_text(encoding="utf8"))
SCRIPTS = {row[0]: row[-1] for row in FIXTURE["visits"] + FIXTURE["waiting"]}
CONFIRMED = """SELECT technician_id, slot_id, visit_id FROM schedule
WHERE service_date = :tomorrow AND status = 'confirmed'
ORDER BY technician_id, slot_id"""
FIELDS = tuple(initial())


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def sql(c, query, **params):
    return c.execute(text(query), params)


def rows(c, query, **params):
    return [dict(row) for row in sql(c, query, **params).mappings()]


def one(c, query, **params):
    return dict(sql(c, query, **params).mappings().one())


def ledger(c):
    return one(c, "SELECT * FROM dispatch WHERE singleton=1")


def lookup(c, vid):
    return one(
        c,
        """SELECT v.*, c.name,c.opt_out,s.technician_id,s.slot_id
        FROM visits v JOIN customers c USING(customer_id)
        LEFT JOIN schedule s USING(visit_id) WHERE v.visit_id=:vid""",
        vid=vid,
    )


def free(c):
    occupied = {(r.technician_id, r.slot_id) for r in sql(c, "SELECT * FROM schedule")}
    return [(t, w) for w in WINDOWS for t in FIXTURE["technicians"] if (t, w) not in occupied]


def reserve(c, day, vid, tech, window, status):
    sql(
        c,
        """INSERT INTO schedule(service_date, technician_id, slot_id, visit_id, status)
              VALUES(:day,:tech,:window,:vid,:status)""",
        day=day,
        tech=tech,
        window=window,
        vid=vid,
        status=status,
    )


def backfill(c, day, released, origin):
    for row in rows(
        c,
        """SELECT w.* FROM waiting_list w JOIN visits v USING(visit_id)
            JOIN customers c USING(customer_id)
            WHERE v.status='waiting' AND NOT c.opt_out ORDER BY joined_at,w.visit_id""",
    ):
        if released["slot_id"] not in json.loads(row["windows"]):
            continue
        vid = row["visit_id"]
        reserve(c, day, vid, released["technician_id"], released["slot_id"], "offered")
        sql(
            c,
            """UPDATE visits SET released_by=:origin, status='offered', reason=:reason
                  WHERE visit_id=:vid""",
            origin=origin,
            vid=vid,
            reason=f"First compatible opening released by {origin}",
        )
        return vid
    return None


class Dispatch:
    def __init__(self, url=None, mode=None, mongo_uri=None, mongo_database=None):
        self.mode = mode or os.getenv("EXTRACTOR", "rules")
        if self.mode not in ("rules", "ollama", "timeout"):
            raise ValueError("Unknown extractor")
        url = url or os.getenv("DATABASE_URL") or "sqlite:///dispatch.db"
        self.engine = create_engine(url, pool_pre_ping=True)
        self.backend = self.engine.dialect.name
        if self.backend == "sqlite":

            @event.listens_for(self.engine, "connect")
            def enable_fk(conn, _):
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA busy_timeout=120000")

        if mongo_uri is None:
            mongo_uri = os.getenv("MONGODB_URI")
        self.mongo = None
        if mongo_uri:
            client = MongoClient(mongo_uri, serverSelectionTimeoutMS=8000, connectTimeoutMS=5000)
            self.mongo = client[mongo_database or os.getenv("MONGODB_DATABASE", "shramii")].calls
        with self.engine.begin() as c:
            existing = set(inspect(c).get_table_names())
            owned = {
                "visits",
                "customers",
                "technicians",
                "schedule",
                "waiting_list",
                "call_responses",
                "outbox",
                "reviews",
            }
            if "dispatch" not in existing and existing & owned:
                raise ValueError("Use an empty, dedicated Shramii database. Existing tables detected.")
            for statement in (ROOT / "schema.sql").read_text().split(";"):
                if statement.strip():
                    sql(c, statement)
            exists = sql(c, "SELECT count(*) FROM dispatch").scalar()
        if not exists:
            self.reset()

    @contextmanager
    def transaction(self):
        with self.engine.begin() as c:
            if self.backend == "sqlite":
                sql(c, "BEGIN IMMEDIATE")
            else:
                sql(c, "SELECT singleton FROM dispatch FOR UPDATE")
            yield c

    def reset(self, day=None, fresh=False):
        """Only reset the simulator tables. Suppressions survive a new batch by default."""
        day = day or tomorrow()
        with self.transaction() as c:
            blocked = (
                set()
                if fresh
                else set(sql(c, "SELECT customer_id FROM customers WHERE opt_out").scalars())
            )
            for table in (
                "reviews",
                "call_responses",
                "schedule",
                "waiting_list",
                "visits",
                "customers",
                "technicians",
                "dispatch",
            ):
                sql(c, f"DELETE FROM {table}")
            sql(c, "INSERT INTO dispatch VALUES(1,:run,:day)", run=uuid4().hex, day=day)
            for tid, name in FIXTURE["technicians"].items():
                sql(c, "INSERT INTO technicians VALUES(:tid,:name)", tid=tid, name=name)
            for vid, name, device, tech, slot, _ in FIXTURE["visits"] + FIXTURE["waiting"]:
                cid = "C" + vid[1:] if vid.startswith("V") else vid
                waiting = vid.startswith("W")
                opted = cid in blocked
                status = "waiting" if waiting else "held"
                state = initial()
                if opted and not waiting:
                    status, state["stage"] = "review", "review"
                    state["details"]["opt_out"] = True
                reason = (
                    "Suppressed by prior opt-out"
                    if opted
                    else ("Awaiting an opening" if waiting else "Awaiting call")
                )
                sql(c, "INSERT INTO customers VALUES(:id,:name,:flag)", id=cid, name=name, flag=opted)
                sql(
                    c,
                    """INSERT INTO visits(visit_id,customer_id,appliance,original_tech,original_slot,status,reason,state)
                    VALUES(:v,:cid,:a,:t,:s,:status,:reason,:state)""",
                    v=vid,
                    cid=cid,
                    a=device,
                    t=None if waiting else tech,
                    s=None if waiting else WINDOWS[slot],
                    status=status,
                    reason=reason,
                    state=encode(state),
                )
                if waiting:
                    sql(
                        c,
                        "INSERT INTO waiting_list VALUES(:v,:joined,:windows)",
                        v=vid,
                        joined=tech,
                        windows=encode([WINDOWS[i] for i in slot]),
                    )
                else:
                    reserve(c, day, vid, tech, WINDOWS[slot], "held")

    def turn(self, vid, raw, event_id=None, revision=None, review=None, run_id=None):
        eid = event_id or uuid4().hex
        with self.transaction() as c:
            run = ledger(c)
            if run_id and run_id != run["run_id"]:
                raise ValueError("A new batch has started")
            previous = sql(c, "SELECT document FROM outbox WHERE event_id=:e", e=eid).scalar()
            if previous:
                doc = json.loads(previous)
                if (
                    doc["visit_id"] != vid
                    or doc["run_id"] != run["run_id"]
                    or doc["transcript"][-1]["raw"] != raw
                    or doc["reviewer"] != review
                ):
                    raise ValueError("Event already used for a different response")
                return doc
            if vid not in SCRIPTS:
                raise ValueError("Unknown visit")
            v = lookup(c, vid)
            if revision is not None and revision != v["revision"]:
                raise ValueError("Stale call revision. Refresh and try again")
            if review:
                if v["status"] != "review" or not all(
                    str(review.get(k, "")).strip() for k in ("reviewer", "reason", "disposition")
                ):
                    raise ValueError("Review needs an open case, reviewer, decision and reason")
                if review["disposition"] not in ("cancel", "resume") or (
                    v["opt_out"] and review["disposition"] == "resume"
                ):
                    raise ValueError("This disposition is unavailable")
                raw = None
            elif v["opt_out"] or v["status"] not in ("held", "offered"):
                raise ValueError("Call closed or suppressed")
            kind = "review" if review else ("timeout" if not raw else "key" if raw.isdigit() else "text")
            seq = v["revision"] + 1
            sql(
                c,
                """INSERT INTO call_responses(event_id,run_id,visit_id,seq,kind,raw)
                      VALUES(:e,:r,:v,:seq,:k,:raw)""",
                e=eid,
                r=run["run_id"],
                v=vid,
                seq=seq,
                k=kind,
                raw=raw,
            )
            history = rows(
                c,
                """SELECT event_id,seq,kind,raw,reply,decision,reason
                      FROM call_responses WHERE visit_id=:v ORDER BY seq""",
                v=vid,
            )
            prior = {k: v[k] for k in ("technician_id", "slot_id")}
            options = free(c)
            state = json.loads(v["state"])
            if review:
                sql(c, "INSERT INTO reviews VALUES(:e,:reviewer,:disposition,:reason)", e=eid, **review)
                cancel = review["disposition"] == "cancel"
                result = {
                    **initial(),
                    "stage": "done" if cancel else "menu",
                    "action": "cancelled" if cancel else "hold",
                    "reply": None,
                    "reason": f"Reviewer {review['reviewer']}: {review['reason']}",
                }
                if cancel:
                    result["details"] = state["details"]
            else:
                payload = dict(
                    **state,
                    run_id=run["run_id"],
                    call_id=run["run_id"] + "-" + vid,
                    visit_id=vid,
                    customer_id=v["customer_id"],
                    event_id=eid,
                    day=run["service_date"],
                    prior=prior,
                    history=history[:-1],
                    available=sorted({w for _, w in options}),
                    waiting=bool(v["released_by"]),
                    opted_out=v["opt_out"],
                    raw=raw.strip() if raw else None,
                    mode=self.mode,
                )
                result = GRAPH.invoke(payload)
            if result["details"]["opt_out"]:
                sql(c, "UPDATE customers SET opt_out=TRUE WHERE customer_id=:cid", cid=v["customer_id"])
            status = result["action"]
            offered = None
            if status == "hold":
                status = "offered" if v["released_by"] else "held"
            if status in ("cancelled", "expired"):
                if v["released_by"] and status == "cancelled":
                    status = "declined"
                    result["reason"] = "Waitlist offer declined"
                sql(c, "DELETE FROM schedule WHERE visit_id=:v", v=vid)
                offered = backfill(c, run["service_date"], prior, v["released_by"] or vid)
            elif status == "confirmed":
                target = result["details"]["slot"]
                if target != prior["slot_id"]:
                    new_tech = next(t for t, w in options if w == target)
                    sql(c, "DELETE FROM schedule WHERE visit_id=:v", v=vid)
                    reserve(c, run["service_date"], vid, new_tech, target, status)
                    offered = backfill(c, run["service_date"], prior, vid)
                else:
                    sql(c, "UPDATE schedule SET status='confirmed' WHERE visit_id=:v", v=vid)
                    if v["released_by"]:
                        result["reason"] = (
                            f"{vid} accepted the first compatible opening released by {v['released_by']}"
                        )
            elif status == "review":
                sql(c, "UPDATE schedule SET status='held' WHERE visit_id=:v", v=vid)
            elif status == "offered":
                sql(c, "UPDATE schedule SET status='offered' WHERE visit_id=:v", v=vid)
            if offered:
                result["reason"] += f". Offered to {offered}"
            reason, reply = result["reason"], result["reply"]
            sql(
                c,
                """UPDATE visits SET status=:status,state=:data,reason=:reason,revision=:seq WHERE visit_id=:vid""",
                vid=vid,
                status=status,
                data=encode({k: result[k] for k in FIELDS}),
                reason=reason,
                seq=seq,
            )
            sql(
                c,
                "UPDATE call_responses SET reply=:reply,decision=:status,reason=:reason WHERE event_id=:e",
                e=eid,
                reply=reply,
                status=status,
                reason=reason,
            )
            history[-1].update(reply=reply, decision=status, reason=reason)
            doc = dict(
                event_id=eid,
                run_id=run["run_id"],
                visit_id=vid,
                call_id=run["run_id"] + "-" + vid,
                transcript=history,
                extracted=result["details"],
                sources=result["sources"],
                decision=status,
                reason=reason,
                handoff=status == "review",
                reply=reply,
                prior=prior,
                offered=offered,
                error=result.get("error"),
                reviewer=review,
            )
            sql(c, "INSERT INTO outbox(event_id, document) VALUES(:e,:doc)", e=eid, doc=encode(doc))
        if self.mongo is not None:
            self.flush()
        return doc

    def flush(self):
        if self.mongo is None:
            return False
        try:
            with self.engine.begin() as c:
                for eid, data in sql(
                    c, "SELECT event_id,document FROM outbox WHERE NOT delivered"
                ).all():
                    self.mongo.replace_one({"_id": eid}, json.loads(data), upsert=True)
                    sql(c, "UPDATE outbox SET delivered=TRUE WHERE event_id=:e", e=eid)
            return True
        except PyMongoError:
            return False

    def snapshot(self):
        with self.engine.begin() as c:
            run = ledger(c)
            visits = rows(
                c,
                """SELECT v.*,c.name,c.opt_out,s.technician_id,s.slot_id,w.joined_at,w.windows
               FROM visits v JOIN customers c USING(customer_id)
               LEFT JOIN schedule s USING(visit_id) LEFT JOIN waiting_list w USING(visit_id)
               ORDER BY v.visit_id""",
            )
            for row in visits:
                row.update(json.loads(row.pop("state")))
                if row["windows"]:
                    row["windows"] = json.loads(row["windows"])
                row["history"] = rows(
                    c,
                    """SELECT event_id,seq,kind,raw,reply,decision,reason FROM call_responses
                                           WHERE visit_id=:v ORDER BY seq""",
                    v=row["visit_id"],
                )
            pending = sql(c, "SELECT count(*) FROM outbox WHERE NOT delivered").scalar()
            return dict(
                **run,
                visits=visits,
                technicians=FIXTURE["technicians"],
                windows=WINDOWS,
                schedule=rows(c, CONFIRMED, tomorrow=run["service_date"]),
                free=free(c),
                backend=self.backend,
                mongo=self.mongo is not None,
                pending=pending,
                mode=self.mode,
            )

    def batch(self):
        """Only initiate untouched cases. Never inject scripted turns into a manual call."""
        start = self.snapshot()
        for group in ("held", "offered"):
            while True:
                eligible = [
                    r
                    for r in self.snapshot()["visits"]
                    if r["status"] == group and not r["revision"] and not r["opt_out"]
                ]
                if not eligible:
                    break
                vid = eligible[0]["visit_id"]
                for seq, raw in enumerate(SCRIPTS[vid]):
                    doc = self.turn(vid, raw, revision=seq, run_id=start["run_id"])
                    if doc["decision"] not in ("held", "offered"):
                        break
                if doc["decision"] in ("held", "offered"):
                    self.turn(vid, None, run_id=start["run_id"], revision=seq + 1)
        return self.snapshot()

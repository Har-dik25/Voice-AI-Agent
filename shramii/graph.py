"""One graph invocation per persisted event. The SQL visit row checkpoints the conversation."""

import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import MENU, WINDOWS
from .language import (
    CANCEL,
    MOVE,
    NO,
    OPTOUT,
    PRICE,
    QUESTION,
    TOTAL,
    URGENT,
    VAGUE,
    WITHDRAW,
    Details,
    extract,
    get_window,
    has,
    language,
    retrieve,
)


class State(TypedDict, total=False):
    run_id: str
    call_id: str
    visit_id: str
    customer_id: str
    event_id: str
    history: list
    raw: str | None
    day: str
    prior: dict
    available: list[str]
    waiting: bool
    opted_out: bool
    mode: str
    stage: str
    details: dict
    sources: list[str]
    asked: list[str]
    alternative: str | None
    question: str
    reply: str | None
    action: str
    reason: str
    route: str
    review: bool
    error: str | None


def initial():
    return dict(
        stage="menu",
        question=MENU,
        asked=[],
        sources=[],
        alternative=None,
        details=Details(
            intent="unclear",
            language="en",
            landmark=None,
            problem=None,
            slot=None,
            urgent=False,
            opt_out=False,
            needs_clarification=True,
        ).model_dump(),
    )


def say(s, en, hi):
    return hi if s["details"]["language"] != "en" else en


def hold(stage, question, reason, **changes):
    return dict(stage=stage, action="hold", reply=question, question=question, reason=reason, **changes)


def escalate(reason, reply=None):
    return dict(stage="review", action="review", reason=reason, reply=reply, route="handoff")


def closed(action, reason, reply):
    return dict(stage="done", action=action, reason=reason, reply=reply, route="finish")


def permission(s):
    if s["opted_out"]:
        return escalate("Contact suppressed by prior opt-out")
    return {"route": "calling"}


def calling(s):
    raw = s["raw"]
    if not raw:
        if s["waiting"]:
            return closed("expired", "Offer expired without acceptance", None)
        reason = (
            "Held because customer withdrew availability"
            if s["stage"] == "conflict"
            else "No answer, original reservation held"
        )
        return escalate(reason)
    d = s["details"].copy()
    d["language"] = language(raw, d["language"])
    s = {**s, "details": d}
    d["urgent"] |= has(URGENT, raw)
    d["opt_out"] |= has(OPTOUT, raw)
    if d["urgent"]:
        d["problem"] = raw
    if d["urgent"] or d["opt_out"]:
        return {"route": "decision", "details": d}
    if (has(QUESTION, raw) or has(PRICE, raw)) and not (get_window(raw) and not has(PRICE, raw)):
        return {"route": "faq", "details": d}
    if has(WITHDRAW, raw) or has(r"do(?:n't| not) (?:confirm|cancel)|cancel or|रद्द मत", raw):
        d.update(intent="unclear", needs_clarification=True, slot=None)
        if s["stage"] == "conflict":
            return {**escalate("Conflicting availability"), "details": d}
        return {
            **hold(
                "conflict",
                say(
                    s,
                    "Would you like to cancel (2) or reschedule (3)?",
                    "रद्द करने के लिए 2 या समय बदलने के लिए 3 दबाएँ।",
                ),
                "Held because customer withdrew availability",
            ),
            "details": d,
            "route": "decision",
        }
    if raw == "2" or (has(CANCEL, raw) and not has(VAGUE, raw)):
        d.update(intent="cancel", needs_clarification=False)
        return {"details": d, "route": "decision"}
    if s["stage"] in ("alternative", "consent") and has(NO, raw) and not get_window(raw):
        return escalate(
            "Alternative declined, original reservation held",
            say(s, "I’ll ask a dispatcher to help.", "हमारी टीम आपकी मदद करेगी।"),
        )
    if s["stage"] in ("alternative", "consent") and re.fullmatch(
        r"(?:yes(?: please)?|ok(?:ay)?|sure|confirm|accept|that works|हाँ|हां|ठीक है|जी)[.!। ]*", raw, re.I
    ):
        d.update(slot=s["alternative"])
        d["needs_clarification"] = not (d["problem"] and d["landmark"])
        return {"details": d, "stage": "accepted", "route": "decision"}
    if raw in ("1", "3") or (s["stage"] == "conflict" and has(MOVE, raw)):
        d.update(intent="confirm" if raw == "1" else "reschedule", needs_clarification=True, slot=None)
        question = (
            say(
                s,
                "Thanks. What problem are you facing with the appliance?",
                "धन्यवाद। उपकरण में क्या समस्या है?",
            )
            if raw == "1"
            else say(s, "What time would work better for you?", "आपके लिए कौन सा समय ठीक रहेगा?")
        )
        return {
            **hold("details", question, "Awaiting details and explicit agreement"),
            "details": d,
            "route": "finish",
            "asked": [],
        }
    if s["stage"] in ("menu", "conflict") or raw.isdigit():
        if "key" in s["asked"] or s["stage"] == "conflict":
            return escalate(
                "Menu choice unresolved after retry",
                say(s, "I’ll ask a team member to help.", "हमारी टीम मदद करेगी।"),
            )
        return {
            **hold(
                s["stage"],
                say(s, "Please press 1, 2 or 3. " + MENU, "कृपया 1, 2 या 3 दबाएँ।"),
                "Invalid key, retry offered",
            ),
            "asked": s["asked"] + ["key"],
            "route": "finish",
        }
    return {"route": "detail", "details": d}


def faq(s):
    hit = retrieve(s["raw"])
    if hit:
        answer = say(s, hit["en"], hit["hi"])
        question = s["question"]
        if s["details"]["language"] != "en":
            if s["stage"] == "menu":
                question = "पुष्टि के लिए 1, रद्द करने के लिए 2 या समय बदलने के लिए 3 दबाएँ।"
            elif s["stage"] == "details":
                field = (
                    s["asked"][-1]
                    if s["asked"]
                    else ("problem" if s["details"]["intent"] == "confirm" else "slot")
                )
                question = {
                    "problem": "उपकरण में क्या समस्या है?",
                    "landmark": "पास में कौन सा स्थान है?",
                    "slot": "आपके लिए कौन सा समय ठीक रहेगा?",
                }.get(field, question)
        return dict(
            route="finish",
            action="hold",
            reply=f"{answer} {question}",
            reason=f"Answered from {hit['id']}, waiting for {s['stage']}",
            sources=s["sources"] + [hit["id"]],
        )
    if has(PRICE, s["raw"]) and has(TOTAL, s["raw"]):
        return escalate(
            "No source for total repair cost",
            say(
                s,
                "I don’t have the total repair cost. I’ll ask a team member to help.",
                "मुझे मरम्मत का कुल खर्च नहीं पता। मैं टीम से मदद माँगूँगा।",
            ),
        )
    return escalate(
        "Question outside the knowledge base",
        say(
            s,
            "I don’t have that information. I’ll ask a team member to help.",
            "यह जानकारी मेरे पास नहीं है। मैं टीम से मदद माँगूँगा।",
        ),
    )


def detail(s):
    raw = s["raw"]
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", raw)
    if any(date != s["day"] for date in dates) or has(
        r"day after tomorrow|next week|today|tonight|परसों|आज|अगले|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d+/\d+",
        raw,
    ):
        return escalate(
            "Requested date needs dispatcher verification",
            say(s, "A dispatcher will check that date.", "टीम उस तारीख की जाँच करेगी।"),
        )
    for date in dates:
        raw = raw.replace(date, "")
    intent = "reschedule" if has(MOVE, raw) else s["details"]["intent"]
    try:
        details = extract(raw, s["details"], intent, s["asked"][-1] if s["asked"] else "", s["mode"])
    except (
        Exception
    ) as exc:  # Provider failures must leave an auditable hold, even for unknown SDK errors.
        return {
            **escalate(
                "Detail extraction failed twice",
                say(s, "I’ll ask a team member to help.", "टीम मदद करेगी।"),
            ),
            "error": type(exc).__name__,
        }
    return {"details": details, "route": "decision"}


def decision(s):
    d = s["details"]
    if d["urgent"] or d["opt_out"]:
        reasons, replies = [], []
        if d["urgent"]:
            reasons.append("Urgent appliance safety report")
            replies.append(
                say(s, "I’m escalating this for urgent human review.", "मैं तुरंत टीम को सूचित कर रहा हूँ।")
            )
        if d["opt_out"]:
            reasons.append("Customer opted out of calls")
            replies.append(say(s, "We won’t call you again.", "हम आपको दोबारा कॉल नहीं करेंगे।"))
        return escalate(". ".join(reasons), " ".join(replies))
    if d["intent"] == "cancel":
        return closed(
            "cancelled",
            "Customer cancelled, slot released",
            say(
                s,
                "Your visit is cancelled. Thank you for letting us know.",
                "आपकी विज़िट रद्द हो गई है। धन्यवाद।",
            ),
        )
    if s["stage"] == "conflict":
        return {"route": "finish"}
    slot = d["slot"]
    if slot and slot != s["prior"]["slot_id"] and slot not in s["available"] and not s["waiting"]:
        if not s["available"] or s["stage"] == "alternative":
            return escalate(
                "Requested slot full, original reservation held",
                say(
                    s, "That slot is full. A dispatcher will help.", "यह समय उपलब्ध नहीं है। टीम मदद करेगी।"
                ),
            )
        alt = s["available"][0]
        return {
            **hold(
                "alternative",
                say(
                    s,
                    f"{slot} is full. Would you accept {alt}?",
                    f"{slot} उपलब्ध नहीं है। क्या {alt} ठीक है?",
                ),
                "Requested window full, awaiting acceptance",
                alternative=alt,
            ),
            "route": "finish",
        }
    choices = ", ".join(sorted(set(s["available"] + [s["prior"]["slot_id"]])))
    if not slot and (has(VAGUE, s["raw"]) or has(r"\d|lunch|morning|बजे|दोपहर", s["raw"])):
        missing = "slot"
    else:
        missing = next((key for key in ("problem", "landmark", "slot") if not d[key]), None)
    if missing:
        if missing in s["asked"]:
            return escalate(
                f"Unresolved {missing} after clarification",
                say(s, "I’ll ask a dispatcher to help.", "हमारी टीम मदद करेगी।"),
            )
        prompts = {
            "problem": ("What is wrong with the appliance?", "उपकरण में क्या समस्या है?"),
            "landmark": ("What landmark is nearby?", "पास में कौन सा स्थान है?"),
            "slot": (
                f"Please choose a specific window from {choices}.",
                f"कृपया इनमें से समय चुनें। {choices}",
            ),
        }
        return {
            **hold("details", say(s, *prompts[missing]), f"Missing or unclear {missing}"),
            "asked": s["asked"] + (["accepted"] if s["stage"] == "accepted" else []) + [missing],
            "route": "finish",
        }
    if d["intent"] == "unclear" or d["needs_clarification"] or slot not in WINDOWS:
        return escalate("Consent or time is unclear")
    if slot != s["prior"]["slot_id"]:
        if s["waiting"]:
            return escalate("Requested time differs from the waitlist offer")
        if s["stage"] != "accepted" and not (s["alternative"] == slot and "accepted" in s["asked"]):
            return {
                **hold(
                    "consent",
                    say(s, f"May I move your visit to {slot}?", f"क्या आपकी विज़िट {slot} पर बदल दूँ?"),
                    "Awaiting explicit move consent",
                    alternative=slot,
                ),
                "route": "finish",
            }
    return closed(
        "confirmed",
        "Confirmed with complete details"
        if slot == s["prior"]["slot_id"]
        else "Customer accepted a new window",
        say(s, f"Your visit is confirmed for {slot}.", f"आपकी विज़िट {slot} के लिए पक्की है।"),
    )


def handoff(s):
    return {"review": True, "stage": "review", "action": "review"}


def build():
    g = StateGraph(State)
    for node in (permission, calling, detail, faq, decision, handoff):
        g.add_node(node.__name__, node)
    g.add_edge(START, "permission")
    for source, targets in {
        "permission": ["calling", "handoff"],
        "calling": ["decision", "faq", "detail", "handoff", "finish"],
        "faq": ["finish", "handoff"],
        "detail": ["decision", "handoff"],
        "decision": ["finish", "handoff"],
    }.items():
        g.add_conditional_edges(
            source, lambda s: s["route"], {name: END if name == "finish" else name for name in targets}
        )
    g.add_edge("handoff", END)
    return g.compile(name="Shramii repair visit")


GRAPH = build()

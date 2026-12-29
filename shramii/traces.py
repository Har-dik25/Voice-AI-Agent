"""Local-only LangSmith RunTree evidence. Never call the hosted trace API."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from langchain_core.runnables import RunnableLambda
from langchain_core.tracers.base import BaseTracer
from langsmith import tracing_context

from . import ROOT
from .store import SCRIPTS, Dispatch


def serialize(run):
    return dict(
        id=str(run.id),
        name=run.name,
        type=run.run_type,
        started=run.start_time.isoformat(),
        ended=run.end_time.isoformat() if run.end_time else None,
        inputs=run.inputs,
        outputs=run.outputs,
        error=run.error.split("Traceback")[0] if run.error else None,
        children=[serialize(child) for child in run.child_runs],
    )


class LocalTrace(BaseTracer):
    def _persist_run(self, run):
        self.result = serialize(run)


def record(directory=ROOT / "evidence"):
    directory.mkdir(exist_ok=True)
    with TemporaryDirectory() as temp, tracing_context(enabled=False):
        db = Dispatch(f"sqlite:///{Path(temp).as_posix()}/traces.db", mongo_uri="", mode="rules")
        for label, mode in [("success", os.getenv("EXTRACTOR", "rules")), ("failed", "timeout")]:
            db.reset(fresh=True)
            db.mode = mode
            tracer = LocalTrace()

            def scenario(script):
                for raw in script:
                    event = db.turn("V01", raw)
                    if event["error"]:
                        # The safe handoff has committed. Surface the failed extraction to the trace.
                        raise TimeoutError(
                            "Extraction failed after two attempts. V01 was held for review."
                        )
                return event

            try:
                event = RunnableLambda(scenario).invoke(
                    SCRIPTS["V01"], {"callbacks": [tracer], "run_name": f"Shramii / {label}"}
                )
                assert label == "success" and event["decision"] == "confirmed"
            except TimeoutError:
                if label != "failed":
                    raise
                held = db.snapshot()["visits"][0]
                assert held["status"] == "review"
                db.turn(
                    "V01",
                    None,
                    review={
                        "reviewer": "QA",
                        "reason": "Model restored, retry the call",
                        "disposition": "resume",
                    },
                )
                db.mode = "rules"
                for raw in SCRIPTS["V01"]:
                    recovered = db.turn("V01", raw)
                assert recovered["decision"] == "confirmed"
                tracer.result["recovery"] = recovered
            output = directory / f"trace-{label}.json"
            output.write_text(
                json.dumps(tracer.result, default=str, ensure_ascii=False, indent=2), encoding="utf8"
            )
            print(output.name, mode, tracer.result["id"])
        db.engine.dispose()

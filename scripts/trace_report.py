"""Make a standalone, offline viewer from the two captured LangSmith RunTree exports."""

import json
from datetime import datetime
from html import escape

from shramii import ROOT

OUT = ROOT / "evidence"


def inspect_run(run, depth=0):
    seconds = (
        datetime.fromisoformat(run["ended"]) - datetime.fromisoformat(run["started"])
    ).total_seconds()
    error = run.get("error")
    inner = "".join(inspect_run(child, depth + 1) for child in run["children"])
    payload = json.dumps(
        {"inputs": run["inputs"], "outputs": run["outputs"]}, ensure_ascii=False, indent=2
    )
    return f"""<details {"open" if depth < 2 else ""}>
      <summary><b>{escape(run["name"])}</b> <small>{seconds:.3f} s</small>
        <span class="{"bad" if error else ""}">{"Failed" if error else "OK"}</span></summary>
      {f"<p>{escape(error)}</p>" if error else ""}
      <details><summary>Input and output</summary><pre>{escape(payload)}</pre></details>
      {inner}</details>"""


def build():
    sections = []
    for label, title in (("success", "Hindi confirmation"), ("failed", "Timeout and recovery")):
        data = json.loads((OUT / f"trace-{label}.json").read_text(encoding="utf8"))
        result = data.get("recovery", data["outputs"])
        rows = "".join(
            f"<tr><td>{turn['seq']}</td><td>{escape(turn['raw'] or turn['kind'])}</td>"
            f"<td>{escape(turn['decision'])}</td><td>{escape(turn['reason'])}</td></tr>"
            for turn in result["transcript"]
        )
        sections.append(f"""<article id="{label}"><h2>{title}</h2>
        <p>Run {data["id"]} · <a href="trace-{label}.json">Open JSON</a></p>
        <table><thead><tr><th>Turn</th><th>Customer or event</th><th>Status</th><th>Reason</th></tr></thead>
        <tbody>{rows}</tbody></table>
        <h3>Recorded graph</h3>{inspect_run(data)}</article>""")
    html = """<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Shramii | Local traces</title><style>
    body{font:16px/1.5 'Segoe UI',sans-serif;color:#173a32;background:#f5f6f3;max-width:1080px;margin:40px auto;padding:0 3%}
    h1,h2{letter-spacing:-.6px;margin:6px 0}article{margin-top:24px;border:1px solid #dfe6df;padding:24px;border-radius:14px;background:white;overflow:auto}
    a,small{color:#126655}table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:10px;border-bottom:1px solid #e2e9e6}
    details{margin:7px 0 7px 12px;padding-left:12px;border-left:2px solid #dbe9e0}summary{cursor:pointer}
    span{float:right;color:#126655}.bad{color:#b33c24}pre{font-size:13px;white-space:pre-wrap;overflow-wrap:anywhere;padding:16px;background:#f4f7f5}
    </style></head><body><b>SHRAMII &nbsp; / &nbsp; LOCAL EVIDENCE</b><h1>Two simulated calls</h1>
    <p>These LangSmith RunTree captures stay on this computer. Expand a graph step to inspect its inputs and outputs.
    The failed run ends at handoff. Its table also shows the reviewer’s decision and a later successful retry using rules.</p>
    <a href="#success">Hindi confirmation</a> &nbsp; · &nbsp; <a href="#failed">Timeout and recovery</a>"""
    page = html + "".join(sections) + "</body></html>"
    (OUT / "traces.html").write_text(
        "\n".join(line.rstrip() for line in page.splitlines()), encoding="utf8"
    )


if __name__ == "__main__":
    build()

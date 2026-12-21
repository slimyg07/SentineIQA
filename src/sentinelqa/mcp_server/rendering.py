"""Markdown and HTML renderers for the QA report dict.

Every value that originates from test output is escaped: HTML via html.escape, Markdown by flattening
and neutralising table/inline syntax. The HTML contains no scripts and no external resources.
"""
from __future__ import annotations

import html
from typing import Any


def _md(value: object, limit: int = 300) -> str:
    text = " ".join(str(value).split())
    text = text.replace("|", "\\|").replace("`", "'").replace("<", "&lt;").replace(">", "&gt;")
    return text if len(text) <= limit else text[: limit - 3] + "..."


def render_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        f"# SentinelQA report: {_md(report['run_id'])}",
        "",
        f"**Verdict: {report['verdict']}**  (generated {report['generated_at']})",
        "",
        "| Total | Passed | Failed | Errors | Skipped | Duration (s) |",
        "|---|---|---|---|---|---|",
        f"| {s['total']} | {s['passed']} | {s['failed']} | {s['errors']} | {s['skipped']} | {s['duration_s']} |",
        "",
    ]
    if report["category_breakdown"]:
        lines += ["## Failure categories", ""]
        lines += [f"- {cat}: {n}" for cat, n in report["category_breakdown"].items()]
        lines.append("")
    if report["failures"]:
        lines += ["## Failures", ""]
        for f in report["failures"]:
            lines.append(f"### {_md(f['test_id'])}")
            lines.append(f"- Category: **{f['failure_category']}** (decided by {f.get('category_origin', 'rules')})")
            lines.append(f"- Message: {_md(f.get('message_preview', ''))}")
            if f.get("duplicate_of"):
                lines.append(f"- Same failure as `{_md(f['duplicate_of'])}`")
            facts = f.get("observed_facts") or []
            if facts:
                lines.append("- Observed facts:")
                lines += [f"  - [{_md(x['source'])}] {_md(x['text'])}" for x in facts]
            h = f.get("hypothesis")
            if h:
                lines.append(f"- Hypothesis ({_md(h['generated_by'])}, confidence {h['confidence']}): "
                             f"{_md(h['likely_root_cause'], 600)}")
                lines += [f"  - Action: {_md(a)}" for a in h["recommended_actions"]]
                lines.append(f"  - _{_md(h['notice'])}_")
            lines.append("")
        if report.get("failures_omitted"):
            lines += [f"_{report['failures_omitted']} further failure(s) omitted._", ""]
    if report["recommendations"]:
        lines += ["## Suggested next steps (generic, by category)", ""]
        lines += [f"- {_md(r)}" for r in report["recommendations"]]
        lines.append("")
    lines.append(f"> {report['content_notice']}")
    return "\n".join(lines) + "\n"


_CSS = (
    ":root{color-scheme:light dark;--bg:#fff;--fg:#1b1f23;--mut:#586069;--line:#d0d7de;--bad:#cf222e;--ok:#1a7f37}"
    "@media(prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--mut:#8b949e;--line:#30363d;--bad:#ff7b72;--ok:#3fb950}}"
    "body{font:15px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;background:var(--bg);color:var(--fg)}"
    "table{border-collapse:collapse}td,th{border:1px solid var(--line);padding:.3rem .7rem;text-align:left}"
    "details{border:1px solid var(--line);border-radius:6px;margin:.5rem 0;padding:.4rem .8rem}"
    ".FAIL{color:var(--bad)}.PASS{color:var(--ok)}.mut{color:var(--mut)}code{overflow-wrap:anywhere}"
)


def render_html(report: dict[str, Any]) -> str:
    e = html.escape
    s = report["summary"]
    parts = [
        "<!doctype html><html lang=en><head><meta charset=utf-8>",
        '<meta name=viewport content="width=device-width,initial-scale=1">',
        f"<title>SentinelQA report: {e(report['run_id'])}</title><style>{_CSS}</style></head><body>",
        f"<h1>SentinelQA report: {e(report['run_id'])}</h1>",
        f"<p>Verdict: <strong class={e(report['verdict'])}>{e(report['verdict'])}</strong> "
        f"<span class=mut>generated {e(report['generated_at'])}</span></p>",
        "<table><tr><th>Total</th><th>Passed</th><th>Failed</th><th>Errors</th><th>Skipped</th><th>Duration (s)</th></tr>"
        f"<tr><td>{s['total']}</td><td>{s['passed']}</td><td>{s['failed']}</td><td>{s['errors']}</td>"
        f"<td>{s['skipped']}</td><td>{s['duration_s']}</td></tr></table>",
    ]
    if report["category_breakdown"]:
        items = "".join(f"<li>{e(c)}: {n}</li>" for c, n in report["category_breakdown"].items())
        parts.append(f"<h2>Failure categories</h2><ul>{items}</ul>")
    if report["failures"]:
        parts.append("<h2>Failures</h2>")
        for f in report["failures"]:
            body = [f"<p>Category: <strong>{e(f['failure_category'])}</strong> "
                    f"<span class=mut>(decided by {e(str(f.get('category_origin', 'rules')))})</span></p>",
                    f"<p>Message: <code>{e(f.get('message_preview', ''))}</code></p>"]
            if f.get("duplicate_of"):
                body.append(f"<p class=mut>Same failure as <code>{e(f['duplicate_of'])}</code></p>")
            facts = f.get("observed_facts") or []
            if facts:
                body.append("<h4>Observed facts</h4><ul>" + "".join(
                    f"<li>[{e(x['source'])}] <code>{e(x['text'])}</code></li>" for x in facts) + "</ul>")
            h = f.get("hypothesis")
            if h:
                acts = "".join(f"<li>{e(a)}</li>" for a in h["recommended_actions"])
                body.append(f"<h4>Hypothesis <span class=mut>({e(h['generated_by'])}, confidence {h['confidence']})"
                            f"</span></h4><p>{e(h['likely_root_cause'])}</p><ul>{acts}</ul>"
                            f"<p class=mut><em>{e(h['notice'])}</em></p>")
            parts.append(f"<details><summary><code>{e(f['test_id'])}</code> &mdash; {e(f['failure_category'])}"
                         f"</summary>{''.join(body)}</details>")
        if report.get("failures_omitted"):
            parts.append(f"<p class=mut>{report['failures_omitted']} further failure(s) omitted.</p>")
    if report["recommendations"]:
        parts.append("<h2>Suggested next steps (generic, by category)</h2><ul>" + "".join(
            f"<li>{e(r)}</li>" for r in report["recommendations"]) + "</ul>")
    parts.append(f"<p class=mut>{e(report['content_notice'])}</p></body></html>")
    return "".join(parts)

"""
orchestrator/ai.py  —  Claude API integration
Handles: diagnosis, fix suggestions, cross-stack correlation
"""
from __future__ import annotations
import os, json, logging, time
from typing import Any
from core.config_store import get_anthropic_key

log = logging.getLogger(__name__)

# ── Mock fixes per scenario (used when no API key) ───────────────────────────
MOCK_FIXES: dict[str, list[dict]] = {
    "default": [
        {"label": "Investigate entity logs",       "action_type": "read",  "command": "logs",   "requires_approval": False},
        {"label": "Restart affected service",       "action_type": "write", "command": "restart","requires_approval": True},
        {"label": "Escalate to on-call engineer",   "action_type": "notify","command": "notify", "requires_approval": False},
    ],
    "CrashLoopBackOff": [
        {"label": "View crash logs (previous)",     "action_type": "read",  "command": "kubectl logs --previous", "requires_approval": False},
        {"label": "Delete pod — will reschedule",   "action_type": "write", "command": "kubectl delete pod",      "requires_approval": True},
        {"label": "Describe pod for event history", "action_type": "read",  "command": "kubectl describe pod",    "requires_approval": False},
    ],
    "ImagePullBackOff": [
        {"label": "Check image name spelling",      "action_type": "read",  "command": "kubectl describe pod",    "requires_approval": False},
        {"label": "Pull image manually to test",    "action_type": "read",  "command": "docker pull",             "requires_approval": False},
        {"label": "Edit pod image name",            "action_type": "write", "command": "kubectl edit pod",        "requires_approval": True},
    ],
    "OOMKilled": [
        {"label": "View memory usage trend",        "action_type": "read",  "command": "kubectl top pod",         "requires_approval": False},
        {"label": "Raise memory limit to 256Mi",    "action_type": "write", "command": "kubectl patch pod",       "requires_approval": True},
        {"label": "Delete pod — OOM state cleared", "action_type": "write", "command": "kubectl delete pod",      "requires_approval": True},
    ],
    "packet_loss": [
        {"label": "Check transceiver Rx/Tx power",  "action_type": "read",  "command": "show interface detail",   "requires_approval": False},
        {"label": "Reroute traffic via backup port","action_type": "write", "command": "sonic-cli reroute",       "requires_approval": True},
        {"label": "Replace SFP transceiver",        "action_type": "notify","command": "ticket",                  "requires_approval": False},
    ],
    "bgp_peer_down": [
        {"label": "Check BGP peer reachability",    "action_type": "read",  "command": "ping peer",               "requires_approval": False},
        {"label": "Clear BGP session",              "action_type": "write", "command": "clear ip bgp",            "requires_approval": True},
        {"label": "Check interface MTU mismatch",   "action_type": "read",  "command": "show interface",          "requires_approval": False},
    ],
}

def _pick_mock_fixes(entity: str, metric: str, tags: list[str]) -> list[dict]:
    """Pick the most relevant mock fix set based on entity/metric/tags."""
    text = f"{entity} {metric} {' '.join(tags)}".lower()
    for key in MOCK_FIXES:
        if key.lower() in text:
            return MOCK_FIXES[key]
    return MOCK_FIXES["default"]

def _mock_diagnosis(entity: str, metric: str, value: float, tags: list[str], raw: dict) -> str:
    reason = raw.get("reason") or raw.get("msg") or metric
    return (
        f"[MOCK — set ANTHROPIC_API_KEY for real AI diagnosis]\n\n"
        f"Entity '{entity}' is reporting {metric}={value}. "
        f"Reason: {reason}. "
        f"This pattern typically indicates a resource or configuration issue. "
        f"Inspect recent logs and check related infrastructure components for correlated events."
    )

# ── Real Claude diagnosis ─────────────────────────────────────────────────────
def diagnose(
    entity:    str,
    metric:    str,
    value:     float,
    tags:      list[str],
    raw:       dict,
    context_events: list[dict] | None = None,
) -> tuple[str, list[dict], bool]:
    """
    Returns (diagnosis_text, fixes_list, ai_used).
    Falls back to mock if no API key or call fails.
    """
    api_key = get_anthropic_key()
    if not api_key:
        return (
            _mock_diagnosis(entity, metric, value, tags, raw),
            _pick_mock_fixes(entity, metric, tags),
            False,
        )

    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)

        context_str = ""
        if context_events:
            lines = []
            for e in context_events[-8:]:
                lines.append(f"  [{e['severity'].upper()}] {e['entity']}  {e['metric']}={e['value']}  tags={e['tags'][:3]}")
            context_str = "\n".join(lines)

        prompt = f"""You are InfraMind, an AI infrastructure assistant. Analyse this issue and respond ONLY with valid JSON.

Issue:
  entity:  {entity}
  metric:  {metric}
  value:   {value}
  tags:    {tags}
  raw:     {json.dumps(raw, default=str)[:400]}

Recent correlated events:
{context_str or '  (none)'}

Respond with this exact JSON structure (no markdown, no code blocks):
{{
  "diagnosis": "2-3 sentence root cause explanation",
  "fixes": [
    {{"label": "Human-readable action", "action_type": "read|write|notify", "command": "technical command or tool", "requires_approval": true|false}},
    {{"label": "...", "action_type": "...", "command": "...", "requires_approval": false}}
  ]
}}

Rules:
- diagnosis: plain English, specific, actionable
- fixes: 2-3 items max, most impactful first
- requires_approval: true for any write/modify/delete/restart operation
- requires_approval: false for read-only diagnostics"""

        msg = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}],
        )
        text = msg.content[0].text.strip()

        # strip markdown fences if present
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]

        parsed = json.loads(text)
        return (parsed["diagnosis"], parsed.get("fixes", []), True)

    except Exception as e:
        log.warning(f"Claude API call failed: {e} — using mock")
        return (
            _mock_diagnosis(entity, metric, value, tags, raw),
            _pick_mock_fixes(entity, metric, tags),
            False,
        )

def ask_issue(
    question: str,
    entity: str,
    metric: str,
    value: float,
    tags: list[str],
    raw: dict,
    diagnosis: str = "",
    history: list[dict] | None = None,
) -> tuple[str, bool]:
    """Follow-up Q&A about a specific issue. Returns (answer, ai_used)."""
    api_key = get_anthropic_key()
    if not api_key:
        return (
            f"[MOCK] You asked: \"{question}\"\n\n"
            f"To get real AI answers, configure your Anthropic API key in global settings.",
            False,
        )
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)

        hist_lines = ""
        if history:
            hist_lines = "\n".join(
                f"  {m['role']}: {m['content']}" for m in history[-6:]
            )

        prompt = f"""You are InfraMind, an AI infrastructure assistant.
The user is asking a follow-up question about this issue:

Issue:
  entity:    {entity}
  metric:    {metric}
  value:     {value}
  tags:      {tags}
  raw:       {json.dumps(raw, default=str)[:400]}

Prior diagnosis:
  {diagnosis or '(none)'}

{"Conversation so far:" + chr(10) + hist_lines if hist_lines else ""}

User question: {question}

Answer concisely in plain text (2-4 sentences). Be specific and actionable."""

        msg = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        return (msg.content[0].text.strip(), True)
    except Exception as e:
        log.warning(f"ask_issue failed: {e}")
        return (f"AI request failed: {e}", False)


def ask_stack(
    question: str,
    stack_id: str,
    metrics: dict,
    issues_summary: list[dict],
    history: list[dict] | None = None,
) -> tuple[str, bool]:
    """Stack-level Q&A. Returns (answer, ai_used)."""
    api_key = get_anthropic_key()
    if not api_key:
        return (
            f"[MOCK] You asked: \"{question}\"\n\n"
            f"To get real AI answers, configure your Anthropic API key in global settings.",
            False,
        )
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)

        issues_text = "\n".join(
            f"  [{i.get('severity','?').upper()}] {i.get('entity','')} "
            f"{i.get('metric','')}={i.get('value','')}"
            for i in issues_summary[:10]
        ) or "  (no active issues)"

        hist_lines = ""
        if history:
            hist_lines = "\n".join(
                f"  {m['role']}: {m['content']}" for m in history[-6:]
            )

        prompt = f"""You are InfraMind, an AI infrastructure assistant.
The user is asking about the {stack_id.upper()} stack.

Current metrics:
  {json.dumps(metrics, default=str)[:500]}

Active issues:
{issues_text}

{"Conversation so far:" + chr(10) + hist_lines if hist_lines else ""}

User question: {question}

Answer concisely in plain text (2-4 sentences). Be specific and actionable."""

        msg = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        return (msg.content[0].text.strip(), True)
    except Exception as e:
        log.warning(f"ask_stack failed: {e}")
        return (f"AI request failed: {e}", False)


def correlate(events: list[dict]) -> str:
    """Cross-stack correlation — given N events, find the root cause chain."""
    api_key = get_anthropic_key()
    if not api_key or len(events) < 2:
        return ""
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        lines  = [f"  [{e['severity'].upper()}] {e['source_agent']} · {e['entity']} · {e['metric']}={e['value']}" for e in events[-12:]]
        prompt = (
            "You are InfraMind. These events occurred across multiple infrastructure stacks within the last 5 minutes.\n"
            "Identify if there is a causal chain and state the single root cause in 1-2 sentences.\n\n"
            "Events:\n" + "\n".join(lines) +
            "\n\nRoot cause (plain text, max 2 sentences):"
        )
        msg = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=150,
            messages=[{"role": "user", "content": prompt}],
        )
        return msg.content[0].text.strip()
    except Exception as e:
        log.warning(f"Correlate failed: {e}")
        return ""

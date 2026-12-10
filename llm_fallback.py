"""Optional fallback: ask an LLM to compile ONE rule text when the hand parser fails.
Enabled only if ANTHROPIC_API_KEY is set. Uses stdlib only. Hard 5s timeout (8s request limit)."""
import json
import os
import re
import urllib.request

from engine import FEATURES, BUILTINS

MODEL = os.environ.get("NW_LLM_MODEL", "claude-sonnet-5-5")

SYSTEM = """You compile a bank fraud rule spoken in English into JSON. Output ONLY JSON:
{"when": COND, "then": {"decision": "APPROVE|HOLD|DECLINE", "reason": "ACCOUNT_TAKEOVER|MULE_ACTIVITY|SOCIAL_ENGINEERING_SCAM|CARD_TESTING|DORMANT_REACTIVATION|NONE", "freeze": bool (DECLINE only)}, "stop": bool}
COND = {"fact":K,"op":O,"value":V} | {"all":[COND]} | {"any":[COND]} | {"not":COND}
ops: eq neq gt gte lt lte in not_in contains_any is_missing. Types are strict (the number 1 != true != "1").
"X or more"/"at least X"=gte, "X or less"/"no more than X"=lte, "more than"=gt, "less than"=lt.
"is one of"=in, "is none of"=not_in (lists, even of one element), "is not equal to"=neq, "it is not the case that"=not.
Facts: event.<field path> (e.g. event.amount, event.rail, event.memo, event.customer.segment, event.merchant.country);
built-ins: """ + ", ".join(sorted(BUILTINS)) + """;
features (exact keywords): """ + ", ".join(sorted(FEATURES)) + """.
"outgoing payments" = transfers, MFS cash-outs, card payments, bill payments -> f.out_count_{N}m (N=10,15,20,25,30), f.out_cnt_60m, f.out_sum_{N}m (15,30,60,90).
Failed logins in N minutes -> f.failed_logins_{N}m (20,30,45,60) or f.failed_25m. Minutes since SIM swap -> f.mins_since_sim_swap.
"it's a transfer to a payee never paid before" -> counterparty.is_new eq true.
If the text uses something not in this list (e.g. a risk score, an undefined window), use fact "unknown.x" (it reads as missing).
Rail/segment/age_band/entry_mode enums are uppercase values ("60+" for aged 60 or more). Quoted strings keep case exactly.
"""


def llm_compile(text: str) -> dict:
    body = json.dumps({"model": MODEL, "max_tokens": 1000, "system": SYSTEM,
                       "messages": [{"role": "user", "content": text}]}).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"content-type": "application/json", "anthropic-version": "2023-06-01",
                 "x-api-key": os.environ["ANTHROPIC_API_KEY"]})
    with urllib.request.urlopen(req, timeout=5) as r:
        out = json.load(r)
    txt = "".join(b.get("text", "") for b in out["content"])
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip()).strip()
    data = json.loads(txt)
    _check(data["when"])
    t = data["then"]
    assert t["decision"] in ("APPROVE", "HOLD", "DECLINE")
    t.setdefault("freeze", False)
    if t["decision"] != "DECLINE":
        t.pop("freeze", None)
    assert isinstance(data["stop"], bool)
    return {"when": data["when"], "then": t, "stop": data["stop"]}


def _check(c):
    if "all" in c or "any" in c:
        for x in c.get("all", c.get("any")):
            _check(x)
    elif "not" in c:
        _check(c["not"])
    else:
        assert isinstance(c["fact"], str) and c["op"] in (
            "eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing")

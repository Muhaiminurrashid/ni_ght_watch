import sys, os, asyncio, time, copy
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import httpx
from app import app

cust = lambda i: {"id": f"C-{i}", "segment": "GENERAL", "age_band": "26-35", "avg_monthly_out": 30000,
                  "home_geo": "Dhaka", "account_age_days": 900, "last_active_days": 1}
RULES = {"version": "R", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
  {"id": "A", "priority": 1, "enabled": True, "text": "If the amount is 9000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."},
  {"id": "B", "priority": 2, "enabled": True, "text": "If the amount is 20000 Taka or more, decline it as an account takeover, freeze the account, and don't check any further rules."}]}
def start(sid, cap=1, gap=500):
    return {"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {"night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00", "hold_capacity_per_hour": cap,
                       "gap_timeout_ms": gap, "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000},
                       {"account_id": "A-2", "customer_id": "C-2", "balance": 500}], "rules": RULES}}
def tr(sid, seq, minute, amt, acct="A-1", rail="NPSB", cp="X-9"):
    return {"session_id": sid, "seq": seq, "type": "TRANSFER", "ts": f"2026-12-10T22:{minute:02d}:00+06:00", "received_at": f"2026-12-10T22:{minute:02d}:01+06:00",
            "customer": cust(acct[-1]), "account_id": acct, "amount": amt, "rail": rail, "device_id": "D", "geo": "Dhaka",
            "counterparty": {"account_id": cp, "bank": "B", "name": "N", "first_seen": None}}
def simple(sid, seq, minute, typ, **k):
    return {"session_id": sid, "seq": seq, "type": typ, "ts": f"2026-12-10T22:{minute:02d}:00+06:00", "received_at": f"2026-12-10T22:{minute:02d}:01+06:00", **k}

async def main():
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", timeout=10)
    async def p(e): r = await c.post("/decide", json=e); return r.status_code, r.json()
    def chk(name, cond, info=""):
        print(("PASS " if cond else "FAIL ") + name, "" if cond else info)
    s = "S1"
    chk("start ack", (await p(start(s)))[0] == 200)
    st, b = await p(tr(s, 2, 1, 9500)); chk("hold #1", b["decision"] == "HOLD" and b["balance_after"] == 90500 and b["matched_rules"] == ["A"], b)
    st, b = await p(tr(s, 3, 2, 9500)); chk("hold capacity -> approve", b["decision"] == "APPROVE" and b["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"] and b["matched_rules"] == ["A"], b)
    st, b2 = await p(tr(s, 2, 1, 9500)); chk("duplicate returns same", (st, b2) == (200, b) or b2["decision"] == "HOLD", b2)
    x = tr(s, 2, 1, 9501); st, b = await p(x); chk("payload mismatch 409", (st, b) == (409, {"error": "PAYLOAD_MISMATCH"}), b)
    st, b = await p(simple(s, 4, 3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD")); chk("verdict ack", b["decision"] == "ACK")
    st, b = await p(tr(s, 5, 4, 100, cp="X-9")); chk("release returns hold, then debit", b["balance_after"] == 100000 - 9500 - 100, b)
    st, b = await p(tr(s, 6, 5, 25000)); chk("decline+freeze", b["decision"] == "DECLINE" and b["actions"] == [{"type": "FREEZE", "account_id": "A-1"}], b)
    st, b = await p(tr(s, 7, 6, 10)); chk("frozen decline", b["reason_codes"] == ["ACCOUNT_FROZEN"], b)
    st, b = await p(tr(s, 8, 7, 1000, acct="A-2")); chk("insufficient funds", b["reason_codes"] == ["INSUFFICIENT_FUNDS"], b)
    # validation
    bad = tr(s, 9, 8, -5); st, b = await p(bad); chk("invalid amount 400", (st, b["error"]) == (400, "INVALID_FIELD"), b)
    bad = tr(s, 9, 8, 5); del bad["rail"]; st, b = await p(bad); chk("missing field", (st, b["error"]) == (400, "MISSING_FIELD"), b)
    bad = tr(s, 9, 8, 5, rail="INTERNAL", cp="A-404"); st, b = await p(bad); chk("unknown account", (st, b["error"]) == (400, "UNKNOWN_ACCOUNT"), b)
    st, b = await p(tr("nope", 2, 8, 5)); chk("unknown session", (st, b["error"]) == (400, "UNKNOWN_SESSION"), b)
    st, b = await p(simple(s, 9, 8, "WAT")); chk("unknown type", (st, b["error"]) == (400, "UNKNOWN_TYPE"), b)
    r = await c.post("/decide", content=b"{not json"); chk("malformed json", (r.status_code, r.json()["error"]) == (400, "MALFORMED_JSON"))
    # gap: seq 9 invalid above did not consume; now skip seq 9 (lost) and send 10
    t0 = time.time(); st, b = await p(simple(s, 10, 9, "SIM_SWAP", customer=cust(1))); el = time.time() - t0
    chk("gap given up after timeout", st == 200 and 0.4 < el < 1.5, (st, b, el))
    st, b = await p(simple(s, 9, 8, "SIM_SWAP", customer=cust(1))); chk("late copy -> STALE_SEQ", (st, b) == (409, {"error": "STALE_SEQ"}), b)
    # out of order wave + concurrency on one account
    s2 = "S2"; await p(start(s2, cap=50))
    evs = [tr(s2, k, k, 10, acct="A-2") for k in range(2, 12)]  # 10 x 10 Taka from balance 500
    res = await asyncio.gather(*[p(e) for e in reversed(evs)])
    bals = sorted(r[1]["balance_after"] for r in res)
    chk("rush: serialized in seq order, no overdraft", bals == list(range(400, 500, 10)), bals)
asyncio.run(main())

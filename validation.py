"""Request validation -> (status, error_code) or None.  Order: presence, then type/value."""
import re
from datetime import datetime

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

TYPES = {
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "BENEFICIARY_ADD": ["customer", "beneficiary"],
    "BILL_PAY": ["customer", "account_id", "amount", "biller_category"],
    "CARD_TXN": ["customer", "account_id", "amount", "card_id", "merchant", "entry_mode"],
    "DEVICE_CHANGE": ["customer", "old_device_id", "new_device_id"],
    "LOGIN": ["customer", "device_id", "geo", "success"],
    "MFS_CASHOUT": ["customer", "account_id", "amount", "agent_id", "geo"],
    "PASSWORD_RESET": ["customer", "device_id", "method"],
    "REMITTANCE_IN": ["customer", "account_id", "amount", "source_country"],
    "RULES_UPDATE": ["rules"],
    "SALARY_CREDIT": ["customer", "account_id", "amount", "source"],
    "SESSION_END": [],
    "SESSION_START": ["config"],
    "SIM_SWAP": ["customer"],
    "TRANSFER": ["customer", "account_id", "amount", "rail", "device_id", "geo", "counterparty"],
}
STR_FIELDS = {"account_id", "device_id", "geo", "agent_id", "card_id", "biller_category", "source",
              "source_country", "old_device_id", "new_device_id", "method"}
CUSTOMER = {"id": str, "segment": str, "age_band": str, "account_age_days": int,
            "last_active_days": int, "avg_monthly_out": int, "home_geo": str}
SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
BLOCKS = {
    "counterparty": ["account_id", "bank", "name", "first_seen"],
    "beneficiary": ["account_id", "bank", "name"],
    "merchant": ["id", "category", "country"],
}
MISSING, INVALID = (400, "MISSING_FIELD"), (400, "INVALID_FIELD")


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def valid_ts(v):
    if not isinstance(v, str) or not TS_RE.match(v):
        return False
    try:
        datetime.fromisoformat(v)
        return True
    except ValueError:
        return False


def validate_static(ev):
    """Everything checkable without session state."""
    for f in ("session_id", "seq", "type", "ts", "received_at"):
        if ev.get(f) is None:
            return MISSING
    if not isinstance(ev["type"], str):
        return INVALID
    typ = ev["type"]
    if typ not in TYPES:
        return 400, "UNKNOWN_TYPE"
    if not isinstance(ev["session_id"], str) or not ev["session_id"]:
        return INVALID
    if not _int(ev["seq"]) or ev["seq"] < 1:
        return INVALID
    if not valid_ts(ev["ts"]) or not valid_ts(ev["received_at"]):
        return INVALID
    for f in TYPES[typ]:
        if ev.get(f) is None:
            return MISSING
    # nested blocks presence
    if "customer" in TYPES[typ]:
        c = ev["customer"]
        if not isinstance(c, dict):
            return INVALID
        if any(c.get(k) is None for k in CUSTOMER):
            return MISSING
    for b, keys in BLOCKS.items():
        if b in TYPES[typ]:
            blk = ev[b]
            if not isinstance(blk, dict):
                return INVALID
            for k in keys:
                if k == "first_seen":
                    if k not in blk:
                        return MISSING
                elif blk.get(k) is None:
                    return MISSING
    # types / values
    if "customer" in TYPES[typ]:
        c = ev["customer"]
        for k, ty in CUSTOMER.items():
            ok = _int(c[k]) if ty is int else isinstance(c[k], str)
            if not ok:
                return INVALID
        if c["segment"] not in SEGMENTS or c["age_band"] not in BANDS:
            return INVALID
    for f in STR_FIELDS & set(TYPES[typ]):
        if not isinstance(ev[f], str):
            return INVALID
    for b, keys in BLOCKS.items():
        if b in TYPES[typ]:
            for k in keys:
                v = ev[b].get(k)
                if k == "first_seen":
                    if v is not None and (not isinstance(v, str) or not DATE_RE.match(v)):
                        return INVALID
                elif not isinstance(v, str):
                    return INVALID
    if "amount" in TYPES[typ] and (not _int(ev["amount"]) or ev["amount"] <= 0):
        return INVALID
    if typ == "TRANSFER" and ev["rail"] not in RAILS:
        return INVALID
    if typ == "CARD_TXN" and ev["entry_mode"] not in ("ONLINE", "POS"):
        return INVALID
    if typ == "LOGIN" and not isinstance(ev["success"], bool):
        return INVALID
    if typ == "ANALYST_VERDICT":
        if not _int(ev["ref_seq"]) or ev["ref_seq"] < 1 or ev["verdict"] not in ("FRAUD", "LEGIT"):
            return INVALID
    if ev.get("memo") is not None and not isinstance(ev["memo"], str):
        return INVALID
    if typ == "SESSION_START":
        return validate_config(ev["config"])
    if typ == "RULES_UPDATE":
        return validate_ruleset(ev["rules"])
    return None


def validate_ruleset(rs):
    if not isinstance(rs, dict):
        return INVALID
    for k in ("version", "default", "rules"):
        if rs.get(k) is None:
            return MISSING
    d = rs["default"]
    if not isinstance(d, dict) or not isinstance(rs["rules"], list):
        return INVALID
    if d.get("decision") is None or d.get("reason") is None:
        return MISSING
    return None


def validate_config(cfg):
    if not isinstance(cfg, dict):
        return INVALID
    for k in ("night_start", "night_end", "hold_capacity_per_hour", "gap_timeout_ms", "accounts", "rules"):
        if cfg.get(k) is None:
            return MISSING
    if not valid_ts(cfg["night_start"]) or not valid_ts(cfg["night_end"]):
        return INVALID
    if not _int(cfg["hold_capacity_per_hour"]) or cfg["hold_capacity_per_hour"] < 0:
        return INVALID
    if not _int(cfg["gap_timeout_ms"]) or cfg["gap_timeout_ms"] <= 0:
        return INVALID
    if not isinstance(cfg["accounts"], list):
        return INVALID
    for a in cfg["accounts"]:
        if not isinstance(a, dict):
            return INVALID
        if any(a.get(k) is None for k in ("account_id", "customer_id", "balance")):
            return MISSING
        if not isinstance(a["account_id"], str) or not _int(a["balance"]):
            return INVALID
    return validate_ruleset(cfg["rules"])


def validate_accounts(ev, sess):
    """UNKNOWN_ACCOUNT checks, needs the session's accounts."""
    if "account_id" in TYPES[ev["type"]] and ev["account_id"] not in sess.balance:
        return 400, "UNKNOWN_ACCOUNT"
    if ev["type"] == "TRANSFER" and ev["rail"] == "INTERNAL" and \
            ev["counterparty"]["account_id"] not in sess.balance:
        return 400, "UNKNOWN_ACCOUNT"
    return None

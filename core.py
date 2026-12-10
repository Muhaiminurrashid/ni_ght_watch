"""Orchestration: validation -> dedupe -> put in order (gap timeout) -> process -> store."""
import asyncio
import json
import logging

from engine import Session, MONEY_TYPES
from rules_compiler import compile_ruleset, CompileError
from validation import validate_static, validate_accounts

log = logging.getLogger("nightwatch")
SESSIONS: dict[str, Session] = {}


def err(status, code):
    return status, {"error": code}


def canon(ev) -> str:
    return json.dumps(ev, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


async def _compile(rules_json):
    """Compile in a worker thread (an LLM fallback may block). Returns compiled or None."""
    try:
        return await asyncio.to_thread(compile_ruleset, rules_json)
    except CompileError as e:
        log.warning("compile failed: %s", e)
        return None
    except Exception:  # never crash the request
        log.exception("compile crashed")
        return None


async def handle(ev: dict):
    bad = validate_static(ev)
    if bad:
        return err(*bad)
    sid, seq, typ = ev["session_id"], ev["seq"], ev["type"]
    sess = SESSIONS.get(sid)

    if typ == "SESSION_START":
        if sess is None:
            sess = Session(sid, ev["config"])
            SESSIONS[sid] = sess
    elif sess is None:
        return err(400, "UNKNOWN_SESSION")
    else:
        bad = validate_accounts(ev, sess)
        if bad:
            return err(*bad)

    c = canon(ev)
    # ---- idempotency
    if seq in sess.stored:
        c0, status, body = sess.stored[seq]
        return err(409, "PAYLOAD_MISMATCH") if c0 != c else (status, body)
    if seq in sess.inflight:
        c0, fut = sess.inflight[seq]
        if c0 != c:
            return err(409, "PAYLOAD_MISMATCH")
        return await asyncio.shield(fut)
    if seq < sess.next_seq:
        return err(409, "STALE_SEQ")

    fut = asyncio.get_running_loop().create_future()
    sess.inflight[seq] = (c, fut)
    try:
        compiled = None
        if typ == "SESSION_START":
            compiled = await _compile(ev["config"]["rules"])
        elif typ == "RULES_UPDATE":
            compiled = await _compile(ev["rules"])

        in_turn = await _wait_turn(sess, seq)
        if not in_turn:
            result = err(409, "STALE_SEQ")
        else:
            try:
                status, body = sess.process(ev, compiled)
            except Exception:  # keep the night moving no matter what
                log.exception("process crashed seq=%s", seq)
                status, body = 200, {"decision": "ACK", "reason_codes": ["NONE"],
                                     "matched_rules": [], "actions": []}
            sess.stored[seq] = (c, status, body)
            result = (status, body)
            async with sess.cond:
                sess.next_seq = seq + 1
                sess.cond.notify_all()
        fut.set_result(result)
        return result
    except BaseException as e:
        if not fut.done():
            fut.set_exception(e) if not isinstance(e, asyncio.CancelledError) else fut.cancel()
        raise
    finally:
        sess.inflight.pop(seq, None)


async def _wait_turn(sess: Session, seq: int) -> bool:
    """Block until it's seq's turn. A missing earlier slot is given up after gap_timeout."""
    loop = asyncio.get_running_loop()
    async with sess.cond:
        sess.waiting.add(seq)
        try:
            deadline = loop.time() + sess.gap
            while sess.next_seq != seq:
                if sess.next_seq > seq:
                    return False
                remaining = deadline - loop.time()
                if remaining <= 0:
                    target = min(sess.waiting)
                    if target > sess.next_seq:
                        sess.next_seq = target          # give up the missing slots
                        sess.cond.notify_all()
                    deadline = loop.time() + sess.gap
                    continue
                try:
                    await asyncio.wait_for(sess.cond.wait(), remaining)
                except asyncio.TimeoutError:
                    pass
            return True
        finally:
            sess.waiting.discard(seq)

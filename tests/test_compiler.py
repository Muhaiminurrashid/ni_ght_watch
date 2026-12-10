import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rules_compiler import compile_text

# (text, expected when, expected then, expected stop)
CASES = [
 ("If it is not the case that the customer is elderly, and the amount is more than 5000 Taka, decline it with no fraud reason and keep checking the rest.",
  {"all":[{"not":{"fact":"event.customer.segment","op":"eq","value":"ELDERLY"}},{"fact":"event.amount","op":"gt","value":5000}]},
  {"decision":"DECLINE","reason":"NONE","freeze":False}, False),
 ("Hold it for the analysts as card testing, and keep checking the rest, if the card has made 3 or more earlier card payments in the 5 minutes before this one.",
  {"fact":"f.card_cnt_5m","op":"gte","value":3},
  {"decision":"HOLD","reason":"CARD_TESTING"}, False),
 ("When the transfer was sent by RTGS and the memo contains any of these, ignoring case: \"loan\", \"Zakat\", approve it with no fraud reason and don't check any further rules.",
  {"all":[{"fact":"event.rail","op":"eq","value":"RTGS"},{"fact":"event.memo","op":"contains_any","value":["loan","Zakat"]}]},
  {"decision":"APPROVE","reason":"NONE"}, True),
 ("If both the merchant country is none of these: \"BD\" and the entry mode is online, hold it as card testing, and keep checking the rest.",
  {"all":[{"fact":"event.merchant.country","op":"not_in","value":["BD"]},{"fact":"event.entry_mode","op":"eq","value":"ONLINE"}]},
  {"decision":"HOLD","reason":"CARD_TESTING"}, False),
 ("Decline it as mule activity, freeze the account, and don't check any further rules, when any one of these is true: the hour is 2 or less, the payee is something other than \"X-1\" ... ",
  {"any":[{"fact":"txn.hour","op":"lte","value":2},{"fact":"event.counterparty.account_id","op":"neq","value":"X-1"}]},
  {"decision":"DECLINE","reason":"MULE_ACTIVITY","freeze":True}, True),
 ("If aged 60 or more and the customer was last active 365 days ago or more, decline it as a dormant reactivation, and keep checking the rest.",
  {"all":[{"fact":"event.customer.age_band","op":"eq","value":"60+"},{"fact":"event.customer.last_active_days","op":"gte","value":365}]},
  {"decision":"DECLINE","reason":"DORMANT_REACTIVATION","freeze":False}, False),
 ("Decline it as a social engineering scam and don't check any further rules if the risk score is 80 or more.",
  {"fact":"unknown.fact","op":"gte","value":80},
  {"decision":"DECLINE","reason":"SOCIAL_ENGINEERING_SCAM","freeze":False}, True),
 ("Hold it as mule activity and keep checking the rest if the number of different accounts that sent to the same payee in the 30 minutes before this one, counting this one, is at least 3.",
  {"fact":"f.cp_senders_30m","op":"gte","value":3},
  {"decision":"HOLD","reason":"MULE_ACTIVITY"}, False),
 ("If the amount is equal to the number 1, approve it with no fraud reason and keep checking the rest.",
  {"fact":"event.amount","op":"eq","value":1},
  {"decision":"APPROVE","reason":"NONE"}, False),
 ("If the payee has been confirmed as a fraudster, decline it as mule activity, freeze the account, and don't check any further rules.",
  {"fact":"counterparty.confirmed_fraud","op":"eq","value":True},
  {"decision":"DECLINE","reason":"MULE_ACTIVITY","freeze":True}, True),
]


def main():
    bad = 0
    for text, want_when, want_then, want_stop in CASES:
        try:
            got = compile_text(text)
        except Exception as e:
            print("ERR ", e, "\n    ", text[:90]); bad += 1; continue
        errs = []
        if got["when"] != want_when:
            errs.append(f"when {json.dumps(got['when'])} != {json.dumps(want_when)}")
        if got["then"] != want_then:
            errs.append(f"then {got['then']} != {want_then}")
        if got["stop"] != want_stop:
            errs.append(f"stop {got['stop']} != {want_stop}")
        print(("OK  " if not errs else "DIFF"), json.dumps(got["when"]), got["then"], got["stop"],
              "" if not errs else " | ".join(errs))
        bad += bool(errs)
    print("problems:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rules_compiler import compile_text

CASES = [
 ("If it is not the case that the customer is elderly, and the amount is more than 5000 Taka, decline it with no fraud reason and keep checking the rest.",
  {"all":[{"not":{"fact":"event.customer.segment","op":"eq","value":"ELDERLY"}},{"fact":"event.amount","op":"gt","value":5000}]}),
 ("Hold it for the analysts as card testing, and keep checking the rest, if the card has made 3 or more earlier card payments in the 5 minutes before this one.",
  {"fact":"f.card_cnt_5m","op":"gte","value":3}),
 ("When the transfer was sent by RTGS and the memo contains any of these, ignoring case: \"loan\", \"Zakat\", approve it with no fraud reason and don't check any further rules.",
  None),
 ("If both the merchant country is none of these: \"BD\" and the entry mode is online, hold it as card testing, and keep checking the rest.",
  {"all":[{"fact":"event.merchant.country","op":"not_in","value":["BD"]},{"fact":"event.entry_mode","op":"eq","value":"ONLINE"}]}),
 ("Decline it as mule activity, freeze the account, and don't check any further rules, when any one of these is true: the hour is 2 or less, the payee is something other than \"X-1\" ... ",
  None),
 ("If aged 60 or more and the customer was last active 365 days ago or more, decline it as a dormant reactivation, and keep checking the rest.",
  {"all":[{"fact":"event.customer.age_band","op":"eq","value":"60+"},{"fact":"event.customer.last_active_days","op":"gte","value":365}]}),
 ("Decline it as a social engineering scam and don't check any further rules if the risk score is 80 or more.",
  {"fact":"unknown.fact","op":"gte","value":80}),
 ("Hold it as mule activity and keep checking the rest if the number of different accounts that sent to the same payee in the 30 minutes before this one, counting this one, is at least 3.",
  {"fact":"f.cp_senders_30m","op":"gte","value":3}),
 ("If the amount is equal to the number 1, approve it with no fraud reason and keep checking the rest.",
  {"fact":"event.amount","op":"eq","value":1}),
 ("If the payee has been confirmed as a fraudster, decline it as mule activity, freeze the account, and don't check any further rules.",
  {"fact":"counterparty.confirmed_fraud","op":"eq","value":True}),
]
bad = 0
for text, want in CASES:
    try:
        got = compile_text(text)
    except Exception as e:
        print("ERR ", e, "\n    ", text[:90]); bad += 1; continue
    ok = want is None or got["when"] == want
    print("OK  " if ok else "DIFF", json.dumps(got["when"]), got["then"], got["stop"])
    if not ok: print("   want", json.dumps(want)); bad += 1
print("problems:", bad)

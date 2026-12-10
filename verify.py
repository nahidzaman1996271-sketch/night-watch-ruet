
"""Replay Night 0 or run synthetic API cases against a local or deployed service."""

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from app import NightWatchServer


@contextmanager
def local_server():
    with NightWatchServer(("127.0.0.1", 0)) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


def request(base, path="/decide", body=None):
    payload = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
    call = Request(base + path, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urlopen(call, timeout=8) as response:
            return response.status, json.load(response)
    except HTTPError as response:
        return response.code, json.load(response)


def assert_delivery(base, row):
    actual_status, actual_body = request(base, body=row["event"])
    expected = dict(row["body"])
    expected.pop("explanation", None)
    if "explanation" in row["body"]:
        assert isinstance(actual_body.pop("explanation", None), str)
    if not expected.get("facts") and actual_body.get("facts") == {}:
        actual_body.pop("facts")
        expected.pop("facts", None)
    assert (actual_status, actual_body) == (row["status"], expected), (
        row["event"]["seq"], (actual_status, actual_body), (row["status"], expected)
    )


def replay(base, filename, suffix=""):
    with open(filename, encoding="utf-8") as fixture:
        data = json.load(fixture)
    deliveries = data["deliveries"]
    for item in deliveries:
        item["event"]["session_id"] += suffix
    index = 0
    with ThreadPoolExecutor(max_workers=32) as executor:
        while index < len(deliveries):
            row = deliveries[index]
            if row["wave"] == "seq":
                assert_delivery(base, row)
                index += 1
                continue
            pending = {}
            wave = row["wave"], row.get("block")
            while index < len(deliveries):
                row = deliveries[index]
                if wave != (row["wave"], row.get("block")):
                    break
                pending[row["event"]["seq"]] = row
                index += 1
            block = wave[1] or 0
            order = data["waves"][block].get("order", list(pending))
            futures = []
            for seq in order:
                futures.append(executor.submit(assert_delivery, base, pending[seq]))
                time.sleep(0.045)
            for future in futures:
                future.result()
    print(f"Night {data['night']}: {len(deliveries)}/{len(deliveries)} HTTP responses match.")


def synthetic(base, suffix=""):
    assert request(base, "/health") == (200, {"status": "ok"})
    assert request(base, body=b"[]") == (400, {"error": "MALFORMED_JSON"})
    assert request(base, body=b"{") == (400, {"error": "MALFORMED_JSON"})
    origin = datetime.fromisoformat("2026-12-10T22:30:00+06:00")
    customer = {
        "id": "C-1", "segment": "GENERAL", "age_band": "26-35", "avg_monthly_out": 100,
        "account_age_days": 10, "last_active_days": 1, "home_geo": "Dhaka",
    }
    opening = [
        {"account_id": "A-1", "customer_id": "C-1", "balance": 1000},
        {"account_id": "A-2", "customer_id": "C-2", "balance": 100},
    ]

    def event(seq, kind, session="verification", **fields):
        stamp = (origin + timedelta(seconds=seq)).isoformat()
        return {"session_id": session + suffix, "seq": seq, "ts": stamp, "received_at": stamp,
                "type": kind, **fields}

    def rule(text, rid="hold", priority=10, enabled=True):
        return {"id": rid, "priority": priority, "enabled": enabled, "text": text}

    def rules(*items):
        return {"version": "check", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": items}

    def start(ruleset, session="verification"):
        return event(1, "SESSION_START", session, config={
            "night_start": origin.isoformat(), "night_end": (origin + timedelta(hours=5)).isoformat(),
            "hold_capacity_per_hour": 1, "gap_timeout_ms": 1500, "accounts": opening,
            "rules": ruleset,
        })

    def transfer(seq, amount, rail="INTERNAL", **fields):
        return event(seq, "TRANSFER", customer=customer, account_id="A-1", amount=amount, rail=rail,
                     device_id="D-1", geo="Dhaka",
                     counterparty={"account_id": "A-2", "bank": "Byte City", "name": "Test", "first_seen": None},
                     **fields)

    def check(event, decision, reasons=None, balance=None):
        status, result = request(base, body=event)
        assert status == 200 and result["decision"] == decision, (event["seq"], status, result)
        if reasons is not None:
            assert result["reason_codes"] == reasons, result
        if balance is not None:
            assert result["balance_after"] == balance, result
        return result

    hold = rule("If the amount is at least 100 Taka, then hold it for the analysts as mule activity, and keep checking the rest.")
    freeze = rule(
        'If all of these: the amount is 50 Taka or more, the memo contains any of these, '
        'ignoring case: "ঝুঁকি", "Été", and the payment was sent by INTERNAL, then decline '
        "it as an account takeover, freeze the account, and don't check any further rules.",
        "freeze", 1,
    )
    assert request(base, body=event(2, "SESSION_END", "absent")) == (400, {"error": "UNKNOWN_SESSION"})
    check(start(rules(hold)), "ACK")
    assert request(base, body=transfer(2, 0)) == (400, {"error": "INVALID_FIELD"})
    unknown = transfer(2, 100)
    unknown["account_id"] = "A-404"
    assert request(base, body=unknown) == (400, {"error": "UNKNOWN_ACCOUNT"})
    held = transfer(2, 200)
    original = check(held, "HOLD", ["MULE_ACTIVITY"], 800)
    check(event(3, "ANALYST_VERDICT", verdict="LEGIT", ref_seq=2), "ACK")
    assert check(held, "HOLD") == original
    assert request(base, body=transfer(2, 201)) == (409, {"error": "PAYLOAD_MISMATCH"})
    check(transfer(4, 300), "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], 500)
    check(event(5, "BILL_PAY", account_id="A-2", amount=1, biller_category="GAS",
                customer=dict(customer, id="C-2")), "APPROVE", ["NONE"], 599)
    check(event(6, "RULES_UPDATE", rules=rules(hold, freeze)), "ACK")
    result = check(transfer(7, 101, memo="e\u0301TE\u0301"), "DECLINE", ["ACCOUNT_TAKEOVER"], 500)
    assert result["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
    assert result["matched_rules"] == ["freeze"], result
    check(transfer(8, 51), "DECLINE", ["ACCOUNT_FROZEN"], 500)
    check(event(9, "SALARY_CREDIT", customer=customer, account_id="A-1", amount=200, source="Employer"),
          "APPROVE", ["NONE"], 700)
    missing = event(10, "LOGIN", customer=customer, device_id="D-1", success=False, geo="Dhaka")
    with ThreadPoolExecutor() as executor:
        begin = time.monotonic()
        waiting = executor.submit(check, event(11, "SESSION_END"), "ACK")
        check(start(rules(), "isolated"), "ACK")
        waiting.result()
        assert 1.4 <= time.monotonic() - begin < 8
    assert request(base, body=missing) == (409, {"error": "STALE_SEQ"})
    assert check(event(2, "BILL_PAY", "isolated", account_id="A-1", amount=1,
                       biller_category="GAS", customer=customer), "APPROVE")["balance_after"] == 999

    check(start(rules(), "burst"), "ACK")
    with ThreadPoolExecutor(max_workers=30) as executor:
        futures = [
            executor.submit(request, base, "/decide", event(
                seq, "BILL_PAY", "burst", account_id="A-1", amount=90,
                biller_category="GAS", customer=customer,
            ))
            for seq in reversed(range(2, 32))
        ]
        answers = [future.result() for future in reversed(futures)]
    for index, (status, outcome) in enumerate(answers, 1):
        assert status == 200
        expected_balance = 1000 - 90 * min(index, 11)
        assert outcome["balance_after"] == expected_balance, outcome
        assert outcome["decision"] == ("APPROVE" if index <= 11 else "DECLINE"), outcome
    print("Synthetic HTTP checks passed, including 30 concurrent debits, gaps, duplicates, and isolation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", help="Path to Night_Watch_Night_0.json")
    parser.add_argument("--url", help="Deployed base URL, or omit to start a local test API")
    args = parser.parse_args()
    if args.url:
        endpoint = args.url.rstrip("/")
        run_marker = "-verify-" + uuid4().hex[:12]
        synthetic(endpoint, run_marker)
        if args.fixture:
            replay(endpoint, args.fixture, run_marker)
    else:
        with local_server() as endpoint:
            synthetic(endpoint)
            if args.fixture:
                replay(endpoint, args.fixture)


import heapq
import json
import threading
import time
from collections import Counter
from dataclasses import dataclass

from facts import ECHO_FACTS, History, event_time
from rules import CompilationError, compile_rules, evaluate
from schema import EventError, IN, MONEY, known_fields, validate


def error(status, code):
    return status, {"error": code}


def response(decision="ACK", reasons=None, matched=None, actions=None):
    return {
        "decision": decision,
        "reason_codes": reasons or ["NONE"],
        "matched_rules": matched or [],
        "actions": actions or [],
    }


def money_response(decision, balance, reasons=None, matched=None, actions=None, facts=None):
    result = response(decision, reasons, matched, actions)
    result["balance_after"] = balance
    if facts is not None:
        result["facts"] = facts
    basis = ", ".join(result["reason_codes"])
    if matched:
        basis += " from " + ", ".join(matched)
    result["explanation"] = f"{decision}: {basis}."
    return 200, result


@dataclass
class Delivery:
    event: dict
    fingerprint: str
    result: tuple | None = None


class Session:
    def __init__(self, config):
        self.condition = threading.Condition()
        self.balances = {a["account_id"]: a["balance"] for a in config["accounts"]}
        self.capacity = config["hold_capacity_per_hour"]
        self.gap_timeout = config["gap_timeout_ms"] / 1000
        self.next_seq = 1
        self.deliveries = {}
        self.pending = []
        self.gap_deadline = None
        self.history = History()
        self.frozen = set()
        self.fraud_payees = set()
        self.hold_counts = Counter()
        self.holds = {}
        self.default = config["rules"]["default"]
        self.rules = ()
        self.rule_facts = frozenset()
        self.ended = False

    def snapshot(self):
        return {
            "balances": self.balances, "capacity": self.capacity,
            "gap_timeout": self.gap_timeout, "events": self.history.events,
            "frozen": sorted(self.frozen), "fraud_payees": sorted(self.fraud_payees),
            "hold_counts": dict(self.hold_counts), "holds": list(self.holds.values()),
            "default": self.default, "rules": self.rules,
            "rule_facts": sorted(self.rule_facts), "ended": self.ended,
        }

    @classmethod
    def restore(cls, data):
        state = cls({
            "accounts": [], "hold_capacity_per_hour": data["capacity"],
            "gap_timeout_ms": int(data["gap_timeout"] * 1000),
            "rules": {"default": data["default"]},
        })
        state.balances = data["balances"]
        state.frozen = set(data["frozen"])
        state.fraud_payees = set(data["fraud_payees"])
        state.hold_counts = Counter(data["hold_counts"])
        state.holds = {event["seq"]: event for event in data["holds"]}
        state.rules = data["rules"]
        state.rule_facts = frozenset(data["rule_facts"])
        state.ended = data["ended"]
        for event in data["events"]:
            state.history.add(event, event_time(event))
        return state

    def accept(self, event, fingerprint):
        seq = event["seq"]
        with self.condition:
            if self.gap_deadline is not None and time.monotonic() >= self.gap_deadline:
                self.advance()
            delivery = self.deliveries.get(seq)
            if delivery is not None:
                if fingerprint != delivery.fingerprint:
                    return error(409, "PAYLOAD_MISMATCH")
            else:
                if seq < self.next_seq or self.ended:
                    return error(409, "STALE_SEQ")
                if event["type"] in MONEY:
                    account = event["account_id"]
                    recipient = internal_recipient(event)
                    if account not in self.balances or (recipient is not None and recipient not in self.balances):
                        return error(400, "UNKNOWN_ACCOUNT")
                delivery = Delivery(event, fingerprint)
                self.deliveries[seq] = delivery
                heapq.heappush(self.pending, seq)
                self.condition.notify_all()

            while delivery.result is None:
                self.advance()
                if delivery.result is None:
                    remaining = max(0, self.gap_deadline - time.monotonic())
                    self.condition.wait(remaining)
            return delivery.result

    def advance(self):
        while self.pending:
            seq = self.pending[0]
            if self.ended:
                heapq.heappop(self.pending)
                self.deliveries[seq].result = error(409, "STALE_SEQ")
                self.condition.notify_all()
                continue
            if seq != self.next_seq:
                now = time.monotonic()
                if self.gap_deadline is None:
                    self.gap_deadline = now + self.gap_timeout
                if now < self.gap_deadline:
                    return
            heapq.heappop(self.pending)
            self.gap_deadline = None
            delivery = self.deliveries[seq]
            delivery.result = self.process(delivery.event)
            self.next_seq = seq + 1
            self.condition.notify_all()

    def process(self, event):
        kind = event["type"]
        timestamp = event_time(event)
        if kind in ("SESSION_START", "RULES_UPDATE"):
            source = event["config"]["rules"] if kind == "SESSION_START" else event["rules"]
            try:
                rules, facts = compile_rules(source)
            except CompilationError:
                return error(422, "COMPILATION_FAILED")
            self.rules, self.rule_facts, self.default = rules, facts, source["default"]
        if kind == "ANALYST_VERDICT":
            self.apply_verdict(event)
        if kind == "SESSION_END":
            self.ended = True
        result = self.money(event, timestamp) if kind in MONEY else (200, response())
        self.history.add(event, timestamp)
        return result

    def money(self, event, timestamp):
        account, amount = event["account_id"], event["amount"]
        balance = self.balances[account]
        if event["type"] in IN:
            self.balances[account] += amount
            return money_response("APPROVE", balance + amount)
        if account in self.frozen:
            return money_response("DECLINE", balance, ["ACCOUNT_FROZEN"])
        if balance < amount:
            return money_response("DECLINE", balance, ["INSUFFICIENT_FUNDS"])

        facts = {
            name: self.history.compute(name, event, timestamp, balance, self.fraud_payees)
            for name in self.rule_facts
        }
        decision, reasons, matched, freeze = evaluate(self.rules, self.default, facts)
        actions = []
        hour = timestamp.replace(minute=0, second=0).isoformat()
        if decision == "HOLD" and self.hold_counts[hour] >= self.capacity:
            decision = "APPROVE"
            reasons = ["HOLD_CAPACITY_EXCEEDED"]
        if decision == "DECLINE" and freeze:
            self.frozen.add(account)
            actions.append({"type": "FREEZE", "account_id": account})
        if decision in ("APPROVE", "HOLD"):
            self.balances[account] -= amount
        if decision == "HOLD":
            self.hold_counts[hour] += 1
            self.holds[event["seq"]] = event
        if decision == "APPROVE":
            self.credit_recipient(event)
        return money_response(decision, self.balances[account], reasons, matched, actions,
                              {key: facts[key] for key in sorted(facts) if key in ECHO_FACTS})

    def credit_recipient(self, event):
        recipient = internal_recipient(event)
        if recipient is not None:
            self.balances[recipient] += event["amount"]

    def apply_verdict(self, event):
        seq = event["ref_seq"]
        if seq >= event["seq"]:
            return
        earlier = self.history.transfers.get(seq)
        fraud = event["verdict"] == "FRAUD"
        if fraud and earlier is not None:
            self.fraud_payees.add(earlier["counterparty"]["account_id"])
        reserved = self.holds.pop(seq, None)
        if reserved is not None:
            if fraud:
                self.balances[reserved["account_id"]] += reserved["amount"]
            else:
                self.credit_recipient(reserved)


def internal_recipient(event):
    if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL":
        return event["counterparty"]["account_id"]
    return None


class Engine:
    def __init__(self):
        self.sessions = {}
        self.lock = threading.Lock()

    def decide(self, event):
        if not isinstance(event, dict):
            return error(400, "MALFORMED_JSON")
        try:
            validate(event)
        except EventError as exc:
            return error(400, str(exc))
        fingerprint = json.dumps(event, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        key = event["session_id"]
        with self.lock:
            session = self.sessions.get(key)
            if session is None:
                if event["type"] != "SESSION_START":
                    return error(400, "UNKNOWN_SESSION")
                session = Session(event["config"])
                self.sessions[key] = session
        return session.accept(known_fields(event), fingerprint)

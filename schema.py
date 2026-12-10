
import re
from datetime import date, datetime

OUT = frozenset(("BILL_PAY", "CARD_TXN", "MFS_CASHOUT", "TRANSFER"))
IN = frozenset(("REMITTANCE_IN", "SALARY_CREDIT"))
MONEY = OUT | IN
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

CUSTOMER = {
    "id": str, "segment": ("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
    "age_band": ("18-25", "26-35", "36-45", "46-59", "60+"),
    "avg_monthly_out": "nonnegative", "account_age_days": "nonnegative",
    "last_active_days": "nonnegative", "home_geo": str,
}
PAYEE = {"account_id": str, "bank": str, "name": str}
MONEY_FIELDS = {"account_id": str, "amount": "positive"}
RULESET = {
    "version": str, "default": {"decision": str, "reason": str},
    "rules": [{"id": str, "priority": int, "enabled": bool, "text": str}],
}
CONFIG = {
    "night_start": "timestamp", "night_end": "timestamp",
    "hold_capacity_per_hour": "nonnegative", "gap_timeout_ms": "positive",
    "accounts": [{"account_id": str, "customer_id": str, "balance": "nonnegative"}],
    "rules": RULESET,
}
FIELDS = {
    "SESSION_START": {"config": CONFIG},
    "SESSION_END": {},
    "RULES_UPDATE": {"rules": RULESET},
    "ANALYST_VERDICT": {"ref_seq": "positive", "verdict": ("FRAUD", "LEGIT")},
    "LOGIN": {"device_id": str, "geo": str, "success": bool},
    "SIM_SWAP": {},
    "PASSWORD_RESET": {"device_id": str, "method": str},
    "DEVICE_CHANGE": {"old_device_id": str, "new_device_id": str},
    "BENEFICIARY_ADD": {"beneficiary": PAYEE},
    "TRANSFER": {
        "rail": ("NPSB", "BEFTN", "RTGS", "INTERNAL"), "device_id": str, "geo": str,
        "counterparty": {**PAYEE, "first_seen": "nullable_date"},
    },
    "MFS_CASHOUT": {"agent_id": str, "geo": str},
    "CARD_TXN": {
        "card_id": str, "merchant": {"id": str, "category": str, "country": str},
        "entry_mode": ("ONLINE", "POS"),
    },
    "BILL_PAY": {"biller_category": str},
    "SALARY_CREDIT": {"source": str},
    "REMITTANCE_IN": {"source_country": str},
}
NON_CUSTOMER = frozenset(("SESSION_START", "SESSION_END", "RULES_UPDATE", "ANALYST_VERDICT"))

class EventError(ValueError):
    pass


def invalid():
    raise EventError("INVALID_FIELD")


def check(value, shape):
    if value is None:
        if shape == "nullable_date":
            return
        raise EventError("MISSING_FIELD")
    if isinstance(shape, dict):
        if not isinstance(value, dict):
            invalid()
        for key, field in shape.items():
            if key not in value:
                raise EventError("MISSING_FIELD")
            check(value[key], field)
    elif isinstance(shape, list):
        if not isinstance(value, list):
            invalid()
        for item in value:
            check(item, shape[0])
    elif isinstance(shape, tuple):
        if value not in shape:
            invalid()
    elif shape == "timestamp":
        if not isinstance(value, str) or not TIMESTAMP.fullmatch(value):
            invalid()
        try:
            datetime.fromisoformat(value)
        except ValueError:
            invalid()
    elif shape == "nullable_date":
        if not isinstance(value, str) or not DATE.fullmatch(value):
            invalid()
        try:
            date.fromisoformat(value)
        except ValueError:
            invalid()
    elif shape in ("positive", "nonnegative"):
        minimum = int(shape == "positive")
        if type(value) is not int or value < minimum:
            invalid()
    elif type(value) is not shape:
        invalid()


def validate(event):
    check(event, {
        "session_id": str, "seq": "positive", "type": str,
        "ts": "timestamp", "received_at": "timestamp",
    })
    kind = event["type"]
    if kind not in FIELDS:
        raise EventError("UNKNOWN_TYPE")
    if event["received_at"] < event["ts"]:
        invalid()
    if (kind == "SESSION_START") != (event["seq"] == 1):
        invalid()
    fields = dict(FIELDS[kind])
    if kind not in NON_CUSTOMER:
        fields["customer"] = CUSTOMER
    if kind in MONEY:
        fields.update(MONEY_FIELDS)
    check(event, fields)
    if kind in ("MFS_CASHOUT", "TRANSFER") and event.get("memo") is not None:
        check(event["memo"], str)
    if kind == "SESSION_START":
        config = event["config"]
        if config["night_start"] >= config["night_end"]:
            invalid()
        if len({a["account_id"] for a in config["accounts"]}) != len(config["accounts"]):
            invalid()


def path_value(data, path):
    for key in path.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def known_fields(event):
    fields = {"session_id", "seq", "type", "ts", "received_at"} | FIELDS[event["type"]].keys()
    if event["type"] not in NON_CUSTOMER:
        fields.add("customer")
    if event["type"] in MONEY:
        fields.update(MONEY_FIELDS)
    if event["type"] in ("MFS_CASHOUT", "TRANSFER"):
        fields.add("memo")
    return {key: value for key, value in event.items() if key in fields}

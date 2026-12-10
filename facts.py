
from collections import defaultdict
from datetime import date, datetime

from schema import OUT, path_value

TRANSFER = frozenset(("TRANSFER",))
LOGIN = frozenset(("LOGIN",))
CARD = frozenset(("CARD_TXN",))
CASH = frozenset(("MFS_CASHOUT",))
RESET = frozenset(("PASSWORD_RESET",))
DEVICE_CHANGE = frozenset(("DEVICE_CHANGE",))
ACCOUNT = "account_id"
CUSTOMER = "customer.id"
CARD_ID = "card_id"
DEVICE = "device_id"
PAYEE = "counterparty.account_id"
AMOUNT = "amount"

BUILT_INS = frozenset((
    "account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new", "counterparty.first_seen_days",
    "counterparty.confirmed_fraud", "counterparty.mins_since_beneficiary_add",
))
EVENT_FIELDS = frozenset((
    "type", "amount", "account_id", "customer.id", "customer.segment", "customer.age_band",
    "customer.account_age_days", "customer.last_active_days", "customer.avg_monthly_out",
    "customer.home_geo", "geo", "device_id", "rail", "memo", "counterparty.account_id",
    "counterparty.bank", "counterparty.name", "counterparty.first_seen", "agent_id",
    "card_id", "merchant.id", "merchant.category", "merchant.country", "entry_mode",
    "biller_category", "source", "source_country", "success", "old_device_id",
    "new_device_id", "method", "beneficiary.account_id", "beneficiary.bank",
    "beneficiary.name", "ref_seq", "verdict",
))


def feature(operation, key, kinds, minutes=None, value=None, include=False, where=None):
    return operation, key, kinds, minutes, value, include, where


FAIL = ("success", "eq", False)
FEATURES = {
    "f.agents_90m": feature("distinct", ACCOUNT, CASH, 90, "agent_id", True),
    "f.bills_20m": feature("count", ACCOUNT, {"BILL_PAY"}, 20),
    "f.card_30m": feature("count", CARD_ID, CARD, 30),
    "f.card_cnt_5m": feature("count", CARD_ID, CARD, 5),
    "f.card_count_10m": feature("count", CARD_ID, CARD, 10),
    "f.card_max_120m": feature("max", CARD_ID, CARD, 120, AMOUNT, True),
    "f.card_max_30m": feature("max", CARD_ID, CARD, 30, AMOUNT),
    "f.card_txn_15m": feature("count", CARD_ID, CARD, 15),
    "f.cash_count_60m": feature("count", CUSTOMER, CASH, 60),
    "f.cash_max_45m": feature("max", ACCOUNT, CASH, 45, AMOUNT),
    "f.cashouts_10m": feature("count", ACCOUNT, CASH, 10),
    "f.cp_senders_30m": feature("distinct", PAYEE, TRANSFER, 30, ACCOUNT, True),
    "f.cust_amt_60m": feature("sum", CUSTOMER, TRANSFER | LOGIN, 60, AMOUNT),
    "f.dev_big_60m": feature("count", DEVICE, TRANSFER | CASH, 60, where=(AMOUNT, "gte", 10000)),
    "f.dev_fail_30m": feature("count", DEVICE, LOGIN, 30, where=FAIL),
    "f.dev_people_60m": feature("distinct", DEVICE, LOGIN | TRANSFER, 60, CUSTOMER),
    "f.devices_60m": feature("distinct", CUSTOMER, LOGIN, 60, DEVICE),
    "f.failed_25m": feature("count", CUSTOMER, LOGIN, 25, where=FAIL),
    "f.last_memo": feature("last", ACCOUNT, TRANSFER, value="memo"),
    "f.last_out_memo": feature("last", ACCOUNT, TRANSFER | CASH, value="memo"),
    "f.last_reset_method": feature("last", CUSTOMER, RESET, value="method"),
    "f.mins_since_device_change": feature("since", CUSTOMER, DEVICE_CHANGE),
    "f.mins_since_fail": feature("since", CUSTOMER, LOGIN, where=FAIL),
    "f.mins_since_login": feature("since", CUSTOMER, LOGIN, where=("success", "eq", True)),
    "f.mins_since_out": feature("since", ACCOUNT, OUT),
    "f.mins_since_reset": feature("since", CUSTOMER, RESET),
    "f.mins_since_sim_swap": feature("since", CUSTOMER, {"SIM_SWAP"}),
    "f.new_device": feature("last", CUSTOMER, DEVICE_CHANGE, value="new_device_id"),
    "f.out_cnt_60m": feature("count", ACCOUNT, OUT, 60),
    "f.out_new_sum_90m": feature("sum", ACCOUNT, TRANSFER, 90, AMOUNT, where=("counterparty.first_seen", "eq", None)),
    "f.out_sum_30m_inc": feature("sum", ACCOUNT, OUT, 30, AMOUNT, True),
    "f.payers_60m": feature("distinct", PAYEE, TRANSFER, 60, ACCOUNT),
    "f.senders_15m": feature("distinct", PAYEE, TRANSFER, 15, ACCOUNT, True),
    "f.senders_to_cp_60m": feature("distinct", PAYEE, TRANSFER, 60, ACCOUNT, True),
    "f.small_card_10m": feature("count", CARD_ID, CARD, 10, where=(AMOUNT, "lte", 100)),
    "f.tr_max_60m": feature("max", ACCOUNT, TRANSFER, 60, AMOUNT),
}
for window in (20, 30, 45, 60):
    FEATURES[f"f.failed_logins_{window}m"] = feature("count", CUSTOMER, LOGIN, window, where=FAIL)
for window in (10, 15, 20, 25, 30):
    FEATURES[f"f.out_count_{window}m"] = feature("count", ACCOUNT, OUT, window)
for window in (15, 30, 60, 90):
    FEATURES[f"f.out_sum_{window}m"] = feature("sum", ACCOUNT, OUT, window, AMOUNT)

ECHO_FACTS = BUILT_INS | FEATURES.keys()


def minutes_between(later, earlier):
    return int((later - earlier).total_seconds() // 60)


def accepts(event, kinds, where):
    if event["type"] not in kinds:
        return False
    if where is None:
        return True
    field, operator, target = where
    value = path_value(event, field)
    if operator == "eq":
        return type(value) is type(target) and value == target
    if type(value) is not int:
        return False
    return value >= target if operator == "gte" else value <= target


class History:
    def __init__(self):
        self.events = []
        self.transfers = {}
        self.records = defaultdict(list)
        self.beneficiaries = {}

    def add(self, event, timestamp):
        self.events.append(event)
        if event['type'] == 'TRANSFER':
            self.transfers[event['seq']] = event
        for key in (ACCOUNT, CUSTOMER, CARD_ID, DEVICE, PAYEE):
            value = path_value(event, key)
            if value is not None:
                self.records[key, value].append((timestamp, event))
        if event["type"] == "BENEFICIARY_ADD":
            self.beneficiaries[event["customer"]["id"], event["beneficiary"]["account_id"]] = timestamp

    def compute(self, name, event, timestamp, balance, fraud_payees):
        if name.startswith("event."):
            field = name[6:]
            return path_value(event, field) if field in EVENT_FIELDS else None
        if name == "account.balance":
            return balance
        if name == "txn.hour":
            return timestamp.hour
        if name == "txn.geo_is_home":
            return event["geo"] == event["customer"]["home_geo"] if "geo" in event else None
        if name == "txn.amount_pct_of_monthly_avg":
            return event["amount"] * 100 // max(1, event["customer"]["avg_monthly_out"])
        if name.startswith("counterparty."):
            if event["type"] != "TRANSFER":
                return None
            payee = event["counterparty"]
            if name == "counterparty.is_new":
                return payee["first_seen"] is None
            if name == "counterparty.first_seen_days":
                seen = payee["first_seen"]
                return (timestamp.date() - date.fromisoformat(seen)).days if seen is not None else None
            if name == "counterparty.confirmed_fraud":
                return payee["account_id"] in fraud_payees
            if name == "counterparty.mins_since_beneficiary_add":
                added = self.beneficiaries.get((event["customer"]["id"], payee["account_id"]))
                return minutes_between(timestamp, added) if added is not None else None
        if name in FEATURES:
            return self.compute_feature(FEATURES[name], event, timestamp)
        return None

    def compute_feature(self, definition, event, timestamp):
        operation, key, kinds, window, field, include, where = definition
        key_value = path_value(event, key)
        if key_value is None:
            return None
        values = []
        count = 0
        if include and accepts(event, kinds, where):
            count = 1
            values.append(path_value(event, field))
        for prior_time, prior in reversed(self.records.get((key, key_value), ())):
            seconds = (timestamp - prior_time).total_seconds()
            if window is not None and seconds > window * 60:
                break
            if seconds < 0 or not accepts(prior, kinds, where):
                continue
            if operation == "since":
                return minutes_between(timestamp, prior_time)
            if operation == "last":
                return path_value(prior, field)
            count += 1
            if field:
                value = path_value(prior, field)
                if value is not None:
                    values.append(value)
        if operation == "count":
            return count
        if operation == "distinct":
            return len({(type(value), value) for value in values if value is not None})
        if operation == "sum":
            return sum(values)
        if operation == "max":
            return max(values, default=None)
        return None


def event_time(event):
    return datetime.fromisoformat(event["ts"])

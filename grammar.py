
import re

from facts import FEATURES

OPS = {
    "is not equal to": "neq", "is something other than": "neq",
    "is equal to": "eq", "equals": "eq", "equal to": "eq",
    "at least": "gte", "no more than": "lte", "at most": "lte",
    "more than": "gt", "less than": "lt",
    "or more": "gte", "or less": "lte",
}
NUMBER = r"-?\d+(?![\w])"
BOUND = rf"({NUMBER})\s*(?:taka\s*|full\s*minutes?\s*|minutes?\s*|days?\s*|per\s*cent\s*|percent\s*|%\s*|payments?\s*|times?\s*)?(?:ago\s+)?(or more|or less)\b"
BEFORE_NUMBER = "|".join(re.escape(x) for x in OPS if not x.startswith("or "))
WINDOW = re.compile(r"\b(?:last|past|previous|preceding|(?:the\s+)?prior)\s+(\d+)\s*(?:full\s+)?minutes?\b|"
                    r"\b(\d+)\s*(?:full\s+)?minutes?\s+(?:before|leading up to)\b")
TYPE_WORDS = {
    r"\bmfs\s+cash[ -]?outs?\b": "MFS_CASHOUT",
    r"\bcard\s+(?:payments?|transactions?|purchases?)\b": "CARD_TXN",
    r"\bbill\s+payments?\b": "BILL_PAY",
    r"\btransfers?\b": "TRANSFER",
    r"\b(?:incoming\s+)?remittances?\b": "REMITTANCE_IN",
    r"\bsalary\s+credits?\b": "SALARY_CREDIT",
    r"\bsim\s+swaps?\b": "SIM_SWAP", r"\bdevice\s+changes?\b": "DEVICE_CHANGE",
    r"\bpassword\s+resets?\b": "PASSWORD_RESET", r"\blogins?\b": "LOGIN",
    r"\bbeneficiary\s+adds?\b": "BENEFICIARY_ADD",
    r"\banalyst\s+verdicts?\b": "ANALYST_VERDICT",
}
ENUM_WORDS = {
    r"\bexpat(?:riate)?[ _-]famil(?:y|ies)\b": "EXPAT_FAMILY",
    r"\bstudents?\b": "STUDENT", r"\bsalaried\b": "SALARIED",
    r"\bbusiness\b": "BUSINESS", r"\belderly\b": "ELDERLY", r"\bgeneral\b": "GENERAL",
    r"\b(?:point of sale|pos)\b": "POS", r"\bonline\b": "ONLINE",
    r"\bbeftn\b": "BEFTN", r"\bnpsb\b": "NPSB", r"\brtgs\b": "RTGS",
    r"\b(?:internal|within the bank|same.bank)\b": "INTERNAL",
    r"\b(?:legitimate|legit)\b": "LEGIT", r"\bfraud\b": "FRAUD",
}
FIELD_WORDS = (
    (r"\b(?:usual|home)\s+(?:geography|geo|city|district|location)\b", "event.customer.home_geo"),
    (r"\b(?:monthly|month)\b.*\b(?:percentage|percent|%)|\b(?:percentage|percent|%).*\bmonthly\b", "txn.amount_pct_of_monthly_avg"),
    (r"\b(?:monthly|month)\b.*\b(?:spend|outgo|average|outgoing)\w*|\b(?:average|usual)\b.*\bmonthly\b", "event.customer.avg_monthly_out"),
    (r"\b(?:available|spendable|current)\s+balance\b|\baccount(?:'s)? balance\b", "account.balance"),
    (r"\b(?:dhaka|local|clock)\b.*\bhour\b|\bhour\b.*\b(?:clock|dhaka|local)\b", "txn.hour"),
    (r"\b(?:geo(?:graphy)?|city|district|location).*\b(?:usual|home)\b|\b(?:outside|away from|in)\s+(?:their|the customer's)\s+(?:home|usual)\b", "txn.geo_is_home"),
    (r"\blast active\b|\bsince (?:their|the customer's) last activity\b|\b(?:inactive|dormant)\b", "event.customer.last_active_days"),
    (r"\baccount(?:'s)? age\b|\baccount (?:was )?opened\b|\baccount (?:is|has been open)\b.*\bdays\b", "event.customer.account_age_days"),
    (r"\bage band\b|\baged\b|\bcustomer(?:'s)? age\b", "event.customer.age_band"),
    (r"\bsegment\b|\b(?:student|salaried|business|elderly|expat[ -]famil\w+|general) customers?\b", "event.customer.segment"),
    (r"\bmerchant(?:'s)? (?:category|type)\b", "event.merchant.category"),
    (r"\bmerchant(?:'s)? country\b|\bmerchant (?:is |was )?(?:based )?in\b", "event.merchant.country"),
    (r"\bmerchant(?:'s)? (?:id|identifier)\b", "event.merchant.id"),
    (r"\b(?:entry mode|point of sale|online|pos)\b", "event.entry_mode"),
    (r"\b(?:bill(?:er)? category|category of bill)\b", "event.biller_category"),
    (r"\bremittance\b.*\b(?:from|country)\b|\bsource country\b", "event.source_country"),
    (r"\bsalary\b.*\b(?:from|source|employer)\b", "event.source"),
    (r"\bbeneficiary(?:'s)? (?:bank|name|account)\b", "event.beneficiary."),
    (r"\b(?:payee|counterparty|recipient)(?:'s)? (?:bank|name|account)\b", "event.counterparty."),
    (r"\b(?:agent|card|customer|account|device)(?:'s)? (?:id|identifier)\b", "identifier"),
    (r"\b(?:rail|npsb|beftn|rtgs|internal)\b", "event.rail"),
    (r"\b(?:memo|payment note|reference text)\b", "event.memo"),
    (r"\bamount\b|\btaka\b", "event.amount"),
    (r"\b(?:geo(?:graphy)?|location|city|district)\b", "event.geo"),
    (r"\breset method\b|\bpassword\b.*\bmethod\b", "event.method"),
    (r"\bverdict\b", "event.verdict"),
    (r"\b(?:login|log[ -]?in)\b.*\b(?:successful|failed|success)\b", "event.success"),
)


def leaf(fact, op, value=None):
    return {"fact": fact, "op": op, "value": value}


def group(operator, children):
    return children[0] if len(children) == 1 else {operator: children}


def locate_fact(clause):
    window_match = WINDOW.search(clause)
    window = int(window_match[1] or window_match[2]) if window_match else None
    includes = bool(re.search(r"\b(?:includ\w+|count\w*|add\w*)\s+(?:in\s+)?(?:this|the current)\b|"
                              r"\b(?:this|the current)\s+[\w -]+\s+(?:also\s+)?counts\b", clause)) and not re.search(
                                  r"\b(?:excluding|not counting|does not count)\b", clause)
    latest = re.search(r"\b(?:since|latest|last|ago|most recent)\b", clause)
    failure = re.search(r"\b(?:failed|failures?|unsuccessful)\b|failed to log in", clause)
    log = re.search(r"\b(?:login|logins|log in|login attempts)\b", clause)
    device = re.search(r"\b(?:same|this|that|current|one)\s+device\b|on the device", clause)
    outgoing = re.search(r"\b(?:outgoing|money going out|money.out|outbound)\b", clause)
    card = re.search(r"\bcard\b", clause)
    cash = re.search(r"\b(?:mfs|cash[ -]?outs?)\b", clause)
    transfer = re.search(r"\btransfers?\b", clause)
    payee = re.search(r"\b(?:payee|recipient|counterparty)\b", clause)
    maximum = re.search(r"\b(?:largest|biggest|highest|max(?:imum)?|most expensive)\b", clause)
    total = re.search(r"\b(?:sum|combined|total (?:amount|value|taka)|total (?:outgoing|outbound)(?=.*\btaka\b)|totaled|in total|together)\b", clause)
    if payee and re.search(r"confirmed.*fraud|fraudster|analysts?.*fraud", clause):
        return "counterparty.confirmed_fraud"
    if payee and re.search(r"never (?:been )?paid|has not paid before|has already paid|has paid before|new (?:payee|recipient)|(?:payee|recipient).*(?:is new|isn't new)|first.time payee", clause):
        return "counterparty.is_new"
    if payee and re.search(r"first (?:paid|seen|sent)|days.*(?:known|paying)", clause):
        return "counterparty.first_seen_days"
    if re.search(r"\b(?:beneficiary|saved payee)\b", clause) and re.search(r"\b(?:since|last added|was added|ago)\b", clause):
        return "counterparty.mins_since_beneficiary_add"
    if ("sim" in clause and ("swap" in clause or "replaced" in clause)) and (latest or "minutes" in clause):
        return "f.mins_since_sim_swap"
    if latest and window is None:
        if re.search(r"\b(?:reset method|method)\b", clause) and "reset" in clause:
            return "f.last_reset_method"
        if "password" in clause and "reset" in clause:
            return "f.mins_since_reset"
        if re.search(r"\b(?:device change|changed devices?|changed (?:their|the) device|device (?:was )?changed|moved.*device)\b", clause):
            return "f.new_device" if re.search(r"\bnew device\b.*(?:id|equals|equal|one of|missing)", clause) else "f.mins_since_device_change"
        if "memo" in clause and (outgoing or cash or transfer):
            return "f.last_out_memo" if outgoing or cash else "f.last_memo"
        if log:
            return "f.mins_since_fail" if failure else "f.mins_since_login"
        if outgoing:
            return "f.mins_since_out"
    if window is not None:
        if outgoing:
            if total:
                if includes and window == 30:
                    return "f.out_sum_30m_inc"
                return f"f.out_sum_{window}m"
            return "f.out_cnt_60m" if window == 60 else f"f.out_count_{window}m"
        if log and failure:
            if device:
                return f"f.dev_fail_{window}m"
            return "f.failed_25m" if window == 25 else f"f.failed_logins_{window}m"
        if device and (log or transfer or cash):
            if re.search(r"\b(?:customers?|people)\b", clause) and re.search(r"\b(?:distinct|different|unique)\b", clause):
                return f"f.dev_people_{window}m"
            return f"f.dev_big_{window}m"
        if log and re.search(r"\b(?:devices)\b", clause):
            return f"f.devices_{window}m"
        if transfer and payee and re.search(r"\b(?:senders|payers|sending accounts|different accounts|distinct accounts)\b", clause):
            if window == 30:
                return "f.cp_senders_30m"
            if window == 15:
                return "f.senders_15m"
            return "f.senders_to_cp_60m" if includes else f"f.payers_{window}m"
        if transfer and total and re.search(r"\b(?:new|never paid)\b", clause):
            return f"f.out_new_sum_{window}m"
        if transfer and total and log:
            return f"f.cust_amt_{window}m"
        if transfer and maximum:
            return f"f.tr_max_{window}m"
        if card:
            if maximum:
                return f"f.card_max_{window}m"
            if re.search(r"\b100\s*(?:taka)?\s*or less\b|\b(?:no more than|at most)\s+100\b|\bsmall\b", clause):
                return f"f.small_card_{window}m"
            names = {5: "card_cnt", 10: "card_count", 15: "card_txn"}
            return f"f.{names.get(window, 'card')}_{window}m"
        if cash:
            if "agents" in clause:
                return f"f.agents_{window}m"
            if maximum:
                return f"f.cash_max_{window}m"
            return f"f.cash_count_{window}m" if "customer" in clause or window == 60 else f"f.cashouts_{window}m"
        if re.search(r"\bbill payments?\b", clause):
            return f"f.bills_{window}m"
    if re.search(r"\b(?:event|transaction|payment) type\b|\btype of (?:event|transaction|payment)\b", clause):
        return "event.type"
    if re.search(r"\b(?:geo|city|district|location|made).*\b(?:usual|home)\b|\b(?:outside|away from|in)\s+(?:their|the customer's)\s+(?:home|usual)\b", clause):
        return "txn.geo_is_home"
    for pattern, name in FIELD_WORDS:
        if re.search(pattern, clause):
            if name.endswith("."):
                return name + next(key for key in ("bank", "name", "account") if re.search(r"\b" + key + r"\b", clause)).replace("account", "account_id")
            if name == "identifier":
                match = re.search(r"\b(agent|card|customer|account|device)(?:'s)? (?:id|identifier)\b", clause)
                title = match[1]
                return "event.customer.id" if title == "customer" else "event." + title + "_id"
            return name
    if any(re.search(pattern, clause) for pattern in TYPE_WORDS):
        return "event.type"
    if re.search(r"\b(?:risk score|reputation score|unpublished|unknown|undefined|unsupported)\b", clause):
        return "undefined"
    return None


def resolve_value(clause, tokens, fact):
    token = re.search(r"§(\d+)§", clause)
    if token:
        return tokens[int(token[1])]
    boolean = re.search(r"\b(true|false|null)\b", clause)
    if boolean:
        return {"true": True, "false": False, "null": None}[boolean[1]]
    if fact == "event.customer.age_band":
        if re.search(r"\b60(?:\+|\s+or\s+more|\s+and\s+older)", clause):
            return "60+"
        age = re.search(r"\b(18-25|26-35|36-45|46-59)\b", clause)
        if age:
            return age[1]
    choices = TYPE_WORDS if fact == "event.type" else ENUM_WORDS
    for pattern, value in choices.items():
        if re.search(pattern, clause):
            return value
    number = re.search(NUMBER, clause)
    if number:
        return int(number[0])
    raise ValueError("No value in condition")


def parse_atom(clause, tokens):
    fact = locate_fact(clause)
    if not fact:
        raise ValueError(f"Unrecognized condition: {clause}")
    if re.search(r"\bis missing or null\b|\bis null or missing\b", clause):
        return leaf(fact, "is_missing")
    search = WINDOW.sub(" ", clause)
    op_match = re.search(r"\b(contains any of|is one of|is none of|is not equal to|is something other than|is equal to|equals|equal to)\b", search)
    if op_match:
        phrase = op_match[1]
        tail = search[op_match.end():]
        list_operators = {"contains any of": "contains_any", "is one of": "in", "is none of": "not_in"}
        if phrase in list_operators:
            values = []
            if "empty list" not in tail:
                if phrase == "contains any of":
                    values = [tokens[int(token)] for token in re.findall(r"§(\d+)§", tail)]
                else:
                    values = [resolve_value(piece, tokens, fact) for piece in re.split(r"\s*(?:,|\bor\b|\band\b)\s*", tail.strip(" :,")) if piece.strip()]
            return leaf(fact, list_operators[phrase], values)
        return leaf(fact, OPS[phrase], resolve_value(tail, tokens, fact))
    if fact == "event.customer.age_band":
        return leaf(fact, "eq", resolve_value(search, tokens, fact))
    if fact == "txn.geo_is_home":
        value = not bool(re.search(r"\b(?:outside|away from|different from|not at|not the same as|not in)\b", search))
        return leaf(fact, "eq", value)
    numeric = list(re.finditer(BOUND + rf"|\b({BEFORE_NUMBER})\s+({NUMBER})", search))
    if numeric:
        if fact in ("f.dev_big_60m", "f.small_card_10m"):
            limit = 10000 if fact == "f.dev_big_60m" else 100
            usable = [match for match in numeric if int(match[1] or match[4]) != limit]
            if usable:
                numeric = usable
        selected = numeric[0]
        if selected[1] is not None:
            return leaf(fact, OPS[selected[2]], int(selected[1]))
        return leaf(fact, OPS[selected[3]], int(selected[4]))
    if fact in ("counterparty.is_new", "counterparty.confirmed_fraud", "event.success"):
        return leaf(fact, "eq", not bool(re.search(r"\b(?:false|isn't new|not new|has already paid|has paid before|never confirmed|failed|unsuccessful)\b", search)))
    if fact in FEATURES and not re.search(r"\b(?:is|was|equals)\s+(?:exactly\s+)?(?:§|-?\d|true|false|null)", search):
        raise ValueError("No feature comparison")
    return leaf(fact, "eq", resolve_value(search, tokens, fact))


GROUP_PREFIX = re.compile(
    r"^(?:all of (?:these|the following)|any (?:one )?of (?:these|the following)|"
    r"(?:two|three|four|five|\d+) (?:things|conditions)(?: come together| hold| are true)?|"
    r"either|both)\s*(?::\s*|\s+)"
)


def parse_condition(clause, tokens):
    clause = clause.strip(" .,:;")
    clause = re.sub(r"^on top of (?:both|all)(?: of)? (?:those|these)\s*", "", clause)
    if clause.startswith("it is not the case that"):
        return {"not": parse_condition(clause.removeprefix("it is not the case that"), tokens)}
    if re.fullmatch(r"(?:all|any)(?: one)? of an empty list of conditions(?: are met)?(?:,? which is (?:always|never) true)?", clause):
        return {"all" if clause.startswith("all") else "any": []}
    prefix = GROUP_PREFIX.match(clause + " ")
    if prefix:
        label = prefix[0].strip()
        child = clause[prefix.end():].strip()
        operator = "any" if label.startswith(("any", "either")) else "all"
        return split_condition(child, tokens, operator)
    return split_condition(clause, tokens, "all")


def split_condition(clause, tokens, operator):
    conjunction = "or" if operator == "any" else "and"
    separators = re.compile(r",\s*(?:" + conjunction + r"\s+)?|\b" + conjunction + r"\s+")
    for sep in separators.finditer(clause):
        left, right = clause[:sep.start()].strip(), clause[sep.end():].strip()
        if not left or not right or re.match(r"(?:more|less|equal|older|null|bill payments|mfs cash|card payments)\b", right):
            continue
        if re.search(r"\b(?:is|contains) (?:none|one|any) of\b", left):
            if re.match(r"§\d+§|(?:(?:the )?(?:number|string|boolean) )?-?\d+\b", right):
                continue
            if not (GROUP_PREFIX.match(right + " ") or locate_fact(right)):
                continue
        if re.match(r"(?:ignoring case|which is|this (?:one|event) (?:does|also)|including (?:the|this)|excluding (?:the|this))\b", right):
            continue
        try:
            first = parse_atom(left, tokens) if not GROUP_PREFIX.match(left + " ") else parse_condition(left, tokens)
            second = parse_condition(right, tokens) if GROUP_PREFIX.match(right + " ") or right.startswith(("it is not the case that", "on top of ")) else split_condition(right, tokens, operator)
        except ValueError:
            continue
        return group(operator, [first, second])
    return parse_atom(clause, tokens)


OUTCOME = re.compile(r"\b(approve|hold|decline)\b(?:\s+(?:it|the (?:event|transaction|payment|transfer)))")
REASONS = {
    "account takeover": "ACCOUNT_TAKEOVER", "mule activity": "MULE_ACTIVITY",
    "social engineering scam": "SOCIAL_ENGINEERING_SCAM", "card testing": "CARD_TESTING",
    "dormant reactivation": "DORMANT_REACTIVATION", "no fraud reason": "NONE",
}


def parse_english(text):
    quotes = []

    def save(match):
        quotes.append(match[1] if match[1] is not None else match[2])
        return f"§{len(quotes)-1}§"

    text = re.sub(r'"([^"]*)"|“([^”]*)”', save, text)
    text = re.sub(r"\s+", " ", text.lower().replace("’", "'").replace("–", "-")).strip()
    text = re.sub(r"\(([^()]*)\)", lambda m: " " if all(x in m[1] for x in ("transfer", "cash", "card", "bill")) else m[0], text)
    outcome = OUTCOME.search(text)
    if not outcome:
        raise ValueError("Missing rule outcome")
    reason = next((code for words, code in REASONS.items() if words in text[outcome.end():]), None)
    stop = "don't check any further rules" in text or "do not check any further rules" in text
    if reason is None or not (stop or "keep checking the rest" in text):
        raise ValueError("Missing reason or stop flag")
    before = text[:outcome.start()].strip(" ,.")
    after = text[outcome.end():]
    if before.startswith(("if ", "when ")):
        condition = re.sub(r"^(?:if|when)\s+", "", before)
        condition = re.sub(r"\bthen\s*$", "", condition)
    else:
        start = re.search(r"\b(?:if|when|whenever)\b", after)
        if not start:
            raise ValueError("Missing condition introducer")
        condition = after[start.end():]
        condition = re.split(r"(?:[.;]\s*(?:once|if|when)|[.;,]\s*(?:and\s+)?(?:don't check|do not check|keep checking))", condition)[0]
    return {
        "when": parse_condition(condition, quotes),
        "then": {"decision": outcome[1].upper(), "reason": reason, "freeze": "freeze the account" in text},
        "stop": stop,
    }


"""Redis coordination for Vercel. Lua only orders work and commits opaque JSON."""

import hashlib
import json
import os
import random
import time
from urllib.request import Request, urlopen
from uuid import uuid4

from engine import Session, error, internal_recipient
from schema import EventError, MONEY, known_fields, validate

ENQUEUE = """
local state, pending, events = KEYS[1], KEYS[2], KEYS[3]
local seq, fingerprint, event, initial, gap_ms, now, account, recipient = unpack(ARGV, 1, 8)
local function account_exists(id)
    return id == '' or redis.call('HEXISTS', state, id) == 1
end
local next_seq = redis.call('HGET', state, 'next')
if not next_seq then
    if initial == '' then return {'unknown_session'} end
    next_seq = '1'
    redis.call('HSET', state, 'next', next_seq, 'snapshot', initial, 'gap_ms', gap_ms)
    for index = 9, #ARGV do
        redis.call('HSET', state, 'account:' .. ARGV[index], '1')
    end
end
local first = redis.call('HGET', events, 'f:' .. seq)
if first then
    if first ~= fingerprint then return {'mismatch'} end
    local response = redis.call('HGET', events, 'r:' .. seq)
    if response then return {'done', response} end
    return {'queued'}
end
if tonumber(seq) < tonumber(next_seq) or redis.call('HEXISTS', state, 'ended') == 1 then
    return {'stale'}
end
if not account_exists(account) or not account_exists(recipient) then
    return {'unknown_account'}
end
local deadline = tonumber(redis.call('HGET', state, 'gap_deadline') or '0')
local lowest = redis.call('ZRANGE', pending, 0, 0)[1]
if lowest and tonumber(lowest) > tonumber(next_seq) and
   deadline ~= 0 and tonumber(now) >= deadline and tonumber(seq) < tonumber(lowest) then
    return {'stale'}
end
redis.call('HSET', events, 'f:' .. seq, fingerprint, 'e:' .. seq, event)
redis.call('ZADD', pending, seq, seq)
if not lowest and tonumber(seq) > tonumber(next_seq) then
    local wait = tonumber(redis.call('HGET', state, 'gap_ms'))
    redis.call('HSET', state, 'gap_deadline', tonumber(now) + wait)
end
for index = 1, 3 do redis.call('EXPIRE', KEYS[index], 345600) end
return {'queued'}
"""

CLAIM = """
local state, pending, events = KEYS[1], KEYS[2], KEYS[3]
local wanted, now, worker = ARGV[1], tonumber(ARGV[2]), ARGV[3]
local response = redis.call('HGET', events, 'r:' .. wanted)
if response then return {'done', response} end
if redis.call('HEXISTS', state, 'ended') == 1 then return {'stale'} end
local queued = redis.call('ZRANGE', pending, 0, 39)
if #queued == 0 then return {'wait'} end
local next_seq = tonumber(redis.call('HGET', state, 'next'))
if tonumber(queued[1]) > next_seq then
    local deadline = tonumber(redis.call('HGET', state, 'gap_deadline') or '0')
    if deadline == 0 then
        deadline = now + tonumber(redis.call('HGET', state, 'gap_ms'))
        redis.call('HSET', state, 'gap_deadline', deadline)
    end
    if now < deadline then return {'wait'} end
end
local lease_until = tonumber(redis.call('HGET', state, 'lease_until') or '0')
if lease_until > now then return {'wait'} end
redis.call('HSET', state, 'owner', worker, 'lease_until', now + 5500)
local answer = {'work', redis.call('HGET', state, 'snapshot')}
local current = tonumber(queued[1])
for _, seq in ipairs(queued) do
    if tonumber(seq) ~= current then break end
    table.insert(answer, redis.call('HGET', events, 'e:' .. seq))
    current = current + 1
end
return answer
"""

COMMIT = """
local state, pending, events = KEYS[1], KEYS[2], KEYS[3]
local worker, snapshot, next_seq, ended, now = unpack(ARGV, 1, 5)
if redis.call('HGET', state, 'owner') ~= worker then return 0 end
for index = 6, #ARGV, 2 do
    local seq, result = ARGV[index], ARGV[index + 1]
    redis.call('HSET', events, 'r:' .. seq, result)
    redis.call('HDEL', events, 'e:' .. seq)
    redis.call('ZREM', pending, seq)
end
redis.call('HSET', state, 'snapshot', snapshot, 'next', next_seq)
redis.call('HDEL', state, 'owner', 'lease_until', 'gap_deadline')
if ended == '1' then
    redis.call('HSET', state, 'ended', '1')
else
    local lowest = redis.call('ZRANGE', pending, 0, 0)[1]
    if lowest and tonumber(lowest) > tonumber(next_seq) then
        local wait = tonumber(redis.call('HGET', state, 'gap_ms'))
        redis.call('HSET', state, 'gap_deadline', tonumber(now) + wait)
    end
end
return 1
"""

EXPECTED_ERRORS = {
    "unknown_session": (400, "UNKNOWN_SESSION"),
    "unknown_account": (400, "UNKNOWN_ACCOUNT"),
    "stale": (409, "STALE_SEQ"),
    "mismatch": (409, "PAYLOAD_MISMATCH"),
}


def dump(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def milliseconds():
    return time.time_ns() // 1_000_000


class RedisHTTP:
    def __init__(self, url, token):
        self.url = url.rstrip("/") + "/"
        self.headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

    def call(self, script, keys, *args):
        command = ["EVAL", script, len(keys), *keys, *(str(a) for a in args)]
        request = Request(self.url, data=dump(command).encode(), headers=self.headers)
        with urlopen(request, timeout=2) as response:
            result = json.load(response)
        if "error" in result:
            raise RuntimeError("Redis coordination failed")
        return result["result"]


class RedisEngine:
    def __init__(self, client):
        self.client = client

    @classmethod
    def from_env(cls):
        url = os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL")
        token = os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.getenv("KV_REST_API_TOKEN")
        return cls(RedisHTTP(url, token)) if url and token else None

    def decide(self, event):
        if not isinstance(event, dict):
            return error(400, "MALFORMED_JSON")
        try:
            validate(event)
        except EventError as exc:
            return error(400, str(exc))

        session = hashlib.sha256(event["session_id"].encode("utf-8", "surrogatepass")).hexdigest()
        keys = [f"night-watch:v1:{{{session}}}:{label}" for label in ("state", "pending", "events")]
        fingerprint = hashlib.sha256(dump(event).encode()).hexdigest()
        event = known_fields(event)
        seq = event["seq"]
        settings = event.get("config") if event["type"] == "SESSION_START" else None
        opening = dump(Session(settings).snapshot()) if settings is not None else ""
        gap = settings["gap_timeout_ms"] if settings is not None else 0
        accounts = [item["account_id"] for item in settings["accounts"]] if settings is not None else []
        account = "account:" + event["account_id"] if event["type"] in MONEY else ""
        destination = internal_recipient(event)
        recipient = "account:" + destination if destination is not None else ""
        deadline = time.monotonic() + 7.25
        answer = self.client.call(ENQUEUE, keys, seq, fingerprint, dump(event), opening, gap,
                                  milliseconds(), account, recipient, *accounts)
        worker = uuid4().hex
        while True:
            flag = answer[0]
            if flag == "done":
                return json.loads(answer[1])
            if flag in EXPECTED_ERRORS:
                return error(*EXPECTED_ERRORS[flag])
            if time.monotonic() >= deadline:
                return error(503, "SESSION_BUSY")
            if flag == "work":
                result = self.run_batch(keys, worker, answer[1], answer[2:], seq)
                if result is not None:
                    return result
            elif flag == "wait":
                time.sleep(random.uniform(0.065, 0.145))
            answer = self.client.call(CLAIM, keys, seq, milliseconds(), worker)

    def run_batch(self, keys, worker, snapshot, entries, wanted):
        state = Session.restore(json.loads(snapshot))
        changes = []
        response_for_caller = None
        for encoded in entries:
            event = json.loads(encoded)
            seq = event["seq"]
            response = state.process(event)
            changes.extend((seq, dump(response)))
            if seq == wanted:
                response_for_caller = response
            # One English compilation per lease bounds the time holding the session.
            if state.ended or event["type"] in ("SESSION_START", "RULES_UPDATE"):
                break
        applied = self.client.call(COMMIT, keys, worker, dump(state.snapshot()), seq + 1,
                                   int(state.ended), milliseconds(), *changes)
        return response_for_caller if applied else None

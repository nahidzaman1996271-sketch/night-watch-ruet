
# Night Watch

Night Watch is a synthetic banking rules API for Byte City Mission 01. It receives one event at a time and returns a synchronous decision. Open the [live decision replay](https://night-watch-ruet-five.vercel.app/) to try a synthetic sequence in the browser.

| Method | Path | Response |
| --- | --- | --- |
| GET | `/health` | HTTP 200 with `{"status":"ok"}` |
| POST | `/decide` | A single event decision or the specified JSON error |

## Run locally

Use Python 3.13. The API has no third-party Python runtime dependencies.

```powershell
python -B app.py --host 127.0.0.1 --port 8000
```

Run the synthetic HTTP tests and optionally replay the organizers' practice fixture.

```powershell
python -B verify.py
python -B verify.py --fixture "path/to/Night_Watch_Night_0.json"
```

The replay submits the out-of-order wave in delivery order and checks the response status and contract fields.

## Deploy on Vercel

Link the project and connect the Upstash Redis Marketplace integration to the Production environment before deploying. This supplies either `KV_REST_API_URL` and `KV_REST_API_TOKEN`, or `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN`. Then run `vercel --prod`. The production Vercel host must allow the grader to reach both endpoints without signing in.

Run `python -B verify.py --url https://your-project.vercel.app --fixture "path/to/Night_Watch_Night_0.json"`. The test uses fresh session IDs so it can run more than once.

## Preliminary entry

- API base URL: https://night-watch-ruet-five.vercel.app
- Explanation video: https://night-watch-ruet-five.vercel.app/explanation.mp4
- Verified over public HTTPS: Night 0 matched 7 of 7 responses. Synthetic cases covered malformed requests, concurrent debits, duplicate delivery, a timed-out sequence gap, analyst holds, and session isolation.

If multiple enabled rules match, the implementation applies the strongest decision (DECLINE, HOLD, APPROVE in descending order) and emits their reasons in evaluation order.

## How it works

- `schema.py` checks the event envelope, event-specific fields, and value types. Invalid events leave the session unchanged.
- `engine.py` owns the ledger and money pipeline. Sequences, fingerprints, and stored answers control processing and retries. An analyst verdict can settle an open reservation exactly once.
- `facts.py` indexes event history by account, customer, device, card, and transfer payee. Rule updates can read the whole applicable history.
- `grammar.py` translates spoken rules into condition trees. `rules.py` validates those trees, computes strict comparisons, and walks enabled rules in priority order.
- `redis_engine.py` queues events and leases a session to one worker at a time on Vercel. A worker commits the new session state and its responses atomically. The local server uses a per-session condition variable for the same sequencing contract.

The local English compiler handles the supplied examples and supported wording patterns. An optional OpenAI-compatible compiler accepts additional phrasings when `RULE_MODEL_URL`, `RULE_MODEL_NAME`, and, when needed, `RULE_MODEL_KEY` are configured. Set `RULE_MODEL_FIRST=1` to try the model first. No inference service is needed for the local tests. Hidden grader nights were unavailable for verification.

## Credits

- RUET CSE Fest 2K27 Byte City Night Watch problem statement, rule-language reference, and Night 0 practice fixture.
- Python standard library, Vercel Python Functions, and Upstash Redis. Local Redis coordination tests used fakeredis and Lupa.
- OpenAI Codex assisted with implementation, tests, documentation, and deployment.

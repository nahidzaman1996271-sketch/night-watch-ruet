# Night Watch

**Byte City · Mission 01**

Night Watch is a fraud decision API for a simulated bank. It applies live rules to incoming transactions and keeps the ledger consistent when events arrive late, out of order, or more than once.

[Open the live replay](https://night-watch-ruet-five.vercel.app/) · [Watch the 84-second explanation](https://night-watch-ruet-five.vercel.app/explanation.mp4) · [Check API health](https://night-watch-ruet-five.vercel.app/health)

[![Completed Night Watch replay showing the first transfer held, the second declined, and the API response with a freeze action](docs/decision-replay.png)](https://night-watch-ruet-five.vercel.app/)

## Try the replay

Select **Run replay**. A transfer arrives before the preceding SIM-swap event, so Night Watch waits for the missing sequence number. The first transfer is held. An analyst fraud verdict releases the reservation and records the payee. The next transfer to that payee is declined, and the source account is frozen. Select any event to inspect its HTTP status and JSON response.

## API

**Base URL:** `https://night-watch-ruet-five.vercel.app`

| Method | Route | Response |
| --- | --- | --- |
| `GET` | `/health` | HTTP 200 with `{"status":"ok"}` |
| `POST` | `/decide` | One event in, one JSON decision or contract error out |

**Deployed revision:** [`440e0f6`](https://github.com/nahidzaman1996271-sketch/night-watch-ruet/commit/440e0f60c8184ee32ac70a7b70ca546c78c5bde0)

## How it works

```mermaid
flowchart LR
    Demo["Browser replay"] --> API["POST /decide"]
    Grader["Judge or test client"] --> API
    API --> Validate["Validate event"]
    Validate --> Queue["Order events per session"]
    Queue --> Ledger["Apply rules and update ledger"]
    Ledger --> Result["Return stored decision"]
    Queue --- Redis[("Redis on Vercel")]
    Ledger --- Redis
```

- **Ordering.** Each session processes events by sequence number. Duplicate requests reuse the stored response. After the configured timeout, processing advances past a missing event.
- **Rules.** English rules compile to condition trees and evaluate in priority order. New rules can read earlier event history. If multiple rules match, the strongest decision wins, in the order `DECLINE`, `HOLD`, `APPROVE`.
- **Ledger.** Holds reserve funds, and analyst verdicts release or capture open holds. On Vercel, Redis leases each session to one worker at a time and commits ledger state and responses together.

## Run locally

Requires **Python 3.13**. The API uses the Python standard library.

```sh
python -B app.py --host 127.0.0.1 --port 8000
```

Open [localhost:8000](http://127.0.0.1:8000/) for the replay.

## Verification

| Check | Result |
| --- | --- |
| Organizer's Night 0 practice fixture | **7 of 7** HTTP responses matched on the public Vercel URL |
| Concurrent debits | **30 requests** processed with the expected balances and decisions |
| Delivery and ledger behavior | Duplicate requests, timed-out gaps, analyst holds, malformed requests, and session isolation passed |
| Browser replay | Hold, fraud release, decline, and freeze verified on the deployed site |

```sh
python -B verify.py
python -B verify.py --fixture "path/to/Night_Watch_Night_0.json"
python -B verify.py --url https://night-watch-ruet-five.vercel.app --fixture "path/to/Night_Watch_Night_0.json"
```

The fixture runner sends the out-of-order wave in delivery order and checks the HTTP status and contract fields. Hosted runs use fresh session IDs. The built-in English compiler is verified against the supplied examples and supported wording patterns. Hidden grader nights were unavailable for verification.

## Deploy on Vercel

1. Link the project in the Vercel CLI.
2. Connect Upstash Redis to the production environment. The API accepts either the `KV_REST_API_URL` and `KV_REST_API_TOKEN` pair or the `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` pair.
3. Run `vercel --prod`. Verify that the production URL allows the grader to call both endpoints without signing in.

<details>
<summary>Optional model-assisted rule compilation</summary>

Set `RULE_MODEL_URL` and `RULE_MODEL_NAME` to use an OpenAI-compatible endpoint for additional rule phrasings. Set `RULE_MODEL_KEY` through your environment if the endpoint needs authentication. With `RULE_MODEL_FIRST=1`, the service tries the model before its built-in compiler.

</details>

## Project layout

| File or folder | Role |
| --- | --- |
| [`app.py`](app.py), [`schema.py`](schema.py) | HTTP routes and event validation |
| [`engine.py`](engine.py), [`facts.py`](facts.py) | Session sequencing, ledger, and event history |
| [`grammar.py`](grammar.py), [`rules.py`](rules.py) | English-to-rule compilation and decision evaluation |
| [`redis_engine.py`](redis_engine.py) | Shared session storage and worker coordination on Vercel |
| [`public/`](public), [`verify.py`](verify.py) | Browser replay, explanation video, and HTTP verification |

## Credits

- RUET CSE Fest 2K27 provided the Byte City Night Watch problem statement, rule-language reference, and Night 0 practice fixture.
- Built with Python, Vercel Python Functions, and Upstash Redis. Local Redis coordination tests used fakeredis and Lupa.
- OpenAI Codex assisted with implementation, testing, documentation, and deployment.


"use strict";

const rows = Array.from(document.querySelectorAll("#events button"));
const run = document.querySelector("#run");
const statusMessage = document.querySelector("#run-message");
const title = document.querySelector("#inspect-title");
const description = document.querySelector("#event-description");
const httpStatus = document.querySelector("#http-status");
const balanceBlock = document.querySelector("#balance-block");
const balance = document.querySelector("#balance");
const details = document.querySelector("#response-details");
const responseCode = document.querySelector("#response");
const empty = document.querySelector("#empty");
const taka = new Intl.NumberFormat("en-BD");

const eventsInfo = [
  ["Open the session", "Load two fraud rules and start the synthetic account at ৳80,000."],
  ["SIM swap", "This event happened first, but its request is sent after the transfer request."],
  ["Transfer", "The first transfer is sent before the preceding SIM swap reaches the API."],
  ["Analyst verdict", "The analyst marks the held transfer as fraud. A fraud verdict releases the reservation and records the payee."],
  ["Transfer", "A second payment attempts to reach the same payee after the fraud verdict."],
  ["Close the session", "The API acknowledges the last event and closes the simulated night."],
];
const results = new Map();
let selected = 3;

function inspect(seq) {
  selected = seq;
  for (const row of rows) {
    row.setAttribute("aria-pressed", String(Number(row.dataset.seq) === seq));
  }
  const [name, note] = eventsInfo[seq - 1];
  const result = results.get(seq);
  title.textContent = "Seq " + String(seq).padStart(2, "0") + " · " + name;
  description.textContent = note;
  httpStatus.textContent = result?.status ? "HTTP " + result.status : "";
  const amount = result?.body?.balance_after;
  balanceBlock.hidden = !Number.isInteger(amount);
  balance.textContent = balanceBlock.hidden ? "" : "৳" + taka.format(amount);
  details.hidden = !result;
  responseCode.textContent = result ? JSON.stringify(result.body, null, 2) : "";
  empty.hidden = Boolean(result);
  empty.textContent = run.disabled ? "Waiting for the server" : "Waiting for replay";
}

function updateRow(seq, value) {
  const decision = rows[seq - 1].querySelector(".decision");
  decision.textContent = value;
  decision.dataset.decision = value;
}

async function healthCheck() {
  const dot = document.querySelector("#health-dot");
  const label = document.querySelector("#health-text");
  try {
    const response = await fetch("/health", { cache: "no-store", signal: AbortSignal.timeout(10000) });
    if (!response.ok || (await response.json()).status !== "ok") throw new Error("Unhealthy");
    dot.dataset.status = "up";
    label.textContent = "API ready";
  } catch {
    dot.dataset.status = "down";
    label.textContent = "API unavailable";
  }
}

function sampleEvents() {
  const session = "demo-" + crypto.randomUUID();
  const customer = {
    id: "DEMO-C-01",
    segment: "GENERAL",
    age_band: "26-35",
    avg_monthly_out: 30000,
    account_age_days: 760,
    last_active_days: 1,
    home_geo: "Dhaka",
  };
  const account = "DEMO-A-01";
  const payee = { account_id: "DEMO-X-42", name: "Harbour Supplies", bank: "Demo bank", first_seen: null };
  const transfer = { account_id: account, rail: "NPSB", customer, device_id: "DEMO-D-01", geo: "Dhaka", counterparty: payee };
  const start = "2026-12-10T22:30:00+06:00";
  const config = {
    night_start: start,
    night_end: "2026-12-11T04:00:00+06:00",
    hold_capacity_per_hour: 5,
    gap_timeout_ms: 1500,
    accounts: [{ account_id: account, customer_id: customer.id, balance: 80000 }],
    rules: {
      version: "Demo-1",
      default: { decision: "APPROVE", reason: "NONE" },
      rules: [
        {
          id: "DEMO-FRAUD-PAYEE", priority: 10, enabled: true,
          text: "If the payee is confirmed as fraud by the analysts, then decline it as an account takeover, freeze the account, and don't check any further rules.",
        },
        {
          id: "DEMO-NEW-PAYEE", priority: 20, enabled: true,
          text: "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and the amount is at least 25000 Taka, then hold it as an account takeover, and don't check any further rules.",
        },
      ],
    },
  };

  function event(seq, type, fields = {}) {
    const seconds = String(seq === 2 ? 3 : seq === 3 ? 2 : seq).padStart(2, "0");
    return { session_id: session, seq, type, ts: "2026-12-10T22:30:0" + seq + "+06:00",
      received_at: "2026-12-10T22:31:" + seconds + "+06:00", ...fields };
  }
  return [
    null,
    event(1, "SESSION_START", { config }),
    event(2, "SIM_SWAP", { customer }),
    event(3, "TRANSFER", { ...transfer, amount: 30000 }),
    event(4, "ANALYST_VERDICT", { ref_seq: 3, verdict: "FRAUD" }),
    event(5, "TRANSFER", { ...transfer, amount: 12000 }),
    event(6, "SESSION_END"),
  ];
}

async function send(event) {
  updateRow(event.seq, "Sent");
  let result;
  try {
    const response = await fetch("/decide", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(event),
      signal: AbortSignal.timeout(10000),
    });
    const raw = await response.text();
    let body;
    try {
      body = JSON.parse(raw);
    } catch {
      body = { error: raw || "Empty server response" };
    }
    result = { status: response.status, body };
  } catch {
    result = { status: null, body: { error: "The API request did not complete" } };
  }
  results.set(event.seq, result);
  updateRow(event.seq, result.body.decision || "Error");
  if (selected === event.seq) inspect(selected);
  return result.status === 200;
}

async function replay() {
  run.disabled = true;
  run.firstChild.nodeValue = "Running replay ";
  results.clear();
  for (const row of rows) updateRow(Number(row.dataset.seq), "");
  inspect(3);
  statusMessage.textContent = "Opening a new session…";
  try {
    const events = sampleEvents();
    if (!await send(events[1])) throw new Error("The session could not start. Select event 01 for details.");
    statusMessage.textContent = "Sending seq 03 before seq 02…";
    const transfer = send(events[3]);
    await new Promise(resolve => setTimeout(resolve, 100));
    const swap = send(events[2]);
    const wave = await Promise.all([transfer, swap]);
    if (!wave.every(Boolean)) throw new Error("The out-of-order wave failed. Select events 02 and 03 for details.");
    for (const seq of [4, 5, 6]) {
      if (!await send(events[seq])) throw new Error("The replay stopped at event " + String(seq).padStart(2, "0") + ".");
    }
    const earlier = results.get(3).body.decision;
    const later = results.get(5).body.decision;
    statusMessage.textContent = "Replay complete. First transfer: " + earlier + " · second transfer: " + later + ".";
  } catch (error) {
    statusMessage.textContent = error.message || "Replay failed. Try running it again.";
  } finally {
    run.disabled = false;
    run.firstChild.nodeValue = "Run replay ";
    inspect(selected);
  }
}

for (const row of rows) {
  row.addEventListener("click", () => inspect(Number(row.dataset.seq)));
}
run.addEventListener("click", replay);
healthCheck();

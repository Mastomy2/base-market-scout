# Base Market Scout — a live Base AI agent on vAPI Network

A standalone Python agent that runs end to end against **live vAPI Network**
services on **Base mainnet** — no mocked responses:

1. **Wallet check** — reads the linked agent wallet's USDC balance on Base
   through a public RPC.
2. **Paid data via vAPI Call (x402)** — pays the verified CoinGecko x402
   endpoint (`coingecko-x402` / `simple_price`, **$0.005 USDC per call**)
   for live BTC/ETH prices, market cap, 24h volume and 24h change. The
   payment settles in Base USDC and the transaction hash is printed with a
   BaseScan link.
3. **Inference via vAPI Router** — routes the purchased data through
   `dolphin/deepseek-v4.1-flash` on vAPI Router for a short market brief.
4. **Proof** — writes `runs/proof-<timestamp>.json` containing the wallet,
   payment tx hash, BaseScan URL, raw prices, the Router brief and the
   before/after USDC balances.

Built for the vAPI bounty *"Ship a Live Base AI Agent Using vAPI Call (x402)
or Staked Router Compute"* — this agent uses the **vAPI Call x402** path
(and Router inference on top).

## Reproduce in under 10 minutes

Prerequisites: Python 3.10+, Node 18+, and a vAPI account with a linked
agent wallet holding a few cents of Base USDC.

```bash
# 1. Install the vAPI CLI and link an agent wallet to your account
npm i -g vapi-network
vapi setup
vapi login            # approve the link in the browser, set a small allowance

# 2. Fund the agent wallet with a little Base USDC (a few cents is enough)
vapi balance --account main

# 3. Clone and run
git clone <this-repo>
cd base-market-scout
cp .env.example .env  # adjust if your account/model differ
python3 agent.py --coins bitcoin,ethereum --max-usd 0.01
```

Expected output (abridged):

```
[..] agent: Base Market Scout starting
[..] wallet: linked agent wallet 0x… (owner 0x…)
[..] wallet: Base USDC balance before: 0.375000
[..] call: paying coingecko-x402/simple_price via x402 (max $0.01) for bitcoin,ethereum
[..] call: paid data received: {"bitcoin": {"usd": …, …}}
[..] call: x402 payment tx: https://basescan.org/tx/0x…
[..] router: brief: …
[..] wallet: Base USDC balance after: 0.370000 (spent 0.005000)
[..] agent: proof written to runs/proof-….json
```

## Configuration

All configuration is via environment variables (see `.env.example`):
`VAPI_BIN`, `VAPI_ACCOUNT`, `ROUTER_MODEL`, `CALL_LISTING`, `CALL_ENDPOINT`,
`BASE_RPC_URL`. No secrets live in this repo — payments are signed by the
vAPI CLI's linked agent wallet, which the account owner caps with per-call
and per-day allowances.

## Safety

- `--max-usd` is a hard cap passed to `vapi pay`; the agent refuses to pay
  more than that for one call.
- The agent only reads balances and pays for data; it never moves funds
  anywhere else.

## License

MIT — see `LICENSE`.


## Live proof

A live run paid CoinGecko via x402 on Base and produced a Router brief. Demo transaction: https://basescan.org/tx/0x231bd3d7448f3b3a3950bceae44f482306b128f46bd0de957e3fe50b8e330001

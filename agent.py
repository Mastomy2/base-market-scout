#!/usr/bin/env python3
"""Base Market Scout — a standalone Base AI agent powered by vAPI Network.

What it does, end to end, against live services (no mocks):

1. Checks the agent wallet's USDC balance on Base mainnet (public RPC).
2. Pays for live BTC/ETH market data through a vAPI Call x402 endpoint
   (CoinGecko, $0.005 USDC settled on Base) using the vapi-network CLI,
   which signs the x402 payment from the linked agent wallet.
3. Routes the raw data through an LLM on vAPI Router
   (dolphin/deepseek-v4.1-flash) for a short market brief.
4. Writes a timestamped report plus a proof file containing the Base
   transaction hash of the x402 payment, verifiable on BaseScan.

Usage:
    python3 agent.py [--coins bitcoin,ethereum] [--max-usd 0.01]

Configuration is via environment variables, see .env.example.
Only the Python standard library is required; the vapi-network CLI
(`npm i -g vapi-network`, then `vapi setup` + `vapi login`) provides
the linked agent wallet that signs payments.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

BASE_RPC = os.environ.get("BASE_RPC_URL", "https://mainnet.base.org")
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
VAPI_BIN = os.environ.get("VAPI_BIN", "vapi")
VAPI_ACCOUNT = os.environ.get("VAPI_ACCOUNT", "main")
ROUTER_MODEL = os.environ.get("ROUTER_MODEL", "dolphin/deepseek-v4.1-flash")
CALL_LISTING = os.environ.get("CALL_LISTING", "coingecko-x402")
CALL_ENDPOINT = os.environ.get("CALL_ENDPOINT", "simple_price")


def log(step, message):
    print(f"[{time.strftime('%H:%M:%S')}] {step}: {message}", flush=True)


def run_cli(args, timeout=120):
    """Run the vapi CLI and return parsed JSON output."""
    cmd = VAPI_BIN.split() + args + ["--account", VAPI_ACCOUNT, "--json"]
    log("cli", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out = proc.stdout.strip()
    if proc.returncode != 0:
        raise RuntimeError(f"vapi CLI failed ({proc.returncode}): {out or proc.stderr.strip()}")
    return json.loads(out)


def usdc_balance(address):
    """Read the wallet's Base USDC balance via a public RPC eth_call."""
    data = "0x70a08231" + address.lower().replace("0x", "").rjust(64, "0")
    payload = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "eth_call",
        "params": [{"to": USDC_BASE, "data": data}, "latest"],
    }).encode()
    req = urllib.request.Request(BASE_RPC, data=payload,
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "base-market-scout/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.load(resp)["result"]
    return int(result, 16) / 1e6


def find_tx_hash(obj):
    """Extract a 0x…64-hex transaction hash from a nested CLI response."""
    text = json.dumps(obj)
    for match in re.findall(r"0x[0-9a-fA-F]{64}", text):
        return match
    return None


def pay_for_market_data(coins, max_usd):
    """Pay the CoinGecko x402 endpoint on vAPI Call for live prices."""
    body = {
        "ids": coins,
        "vs_currencies": "usd",
        "include_market_cap": "true",
        "include_24hr_vol": "true",
        "include_24hr_change": "true",
        "include_last_updated_at": "true",
    }
    log("call", f"paying {CALL_LISTING}/{CALL_ENDPOINT} via x402 (max ${max_usd}) for {coins}")
    return run_cli([
        "pay", CALL_LISTING,
        "--endpoint", CALL_ENDPOINT,
        "--body", json.dumps(body),
        "--max", str(max_usd),
        "--timeout", "90",
    ])


def router_brief(prices):
    """Ask an LLM on vAPI Router to summarise the paid market data."""
    prompt = (
        "You are a market scout agent on Base. In at most 80 words, brief "
        "the operator on this live market data bought via x402: "
        + json.dumps(prices)
    )
    log("router", f"requesting brief from {ROUTER_MODEL} via vAPI Router")
    result = run_cli([
        "router", "chat",
        "--model", ROUTER_MODEL,
        "--max-tokens", "800",
        prompt,
    ])
    content = result.get("content")
    if content:
        return str(content).strip()
    try:
        return result["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        return json.dumps(result)[:1000]


def main():
    parser = argparse.ArgumentParser(description="Base Market Scout agent (vAPI Call + Router)")
    parser.add_argument("--coins", default="bitcoin,ethereum",
                        help="comma-separated CoinGecko ids")
    parser.add_argument("--max-usd", type=float, default=0.01,
                        help="hard cap for the x402 payment, in USDC")
    parser.add_argument("--out-dir", default="runs", help="report output directory")
    args = parser.parse_args()

    log("agent", "Base Market Scout starting")
    who = run_cli(["whoami"])
    address = who["address"]
    log("wallet", f"linked agent wallet {address} (owner {who.get('owner')})")

    before = usdc_balance(address)
    log("wallet", f"Base USDC balance before: {before:.6f}")

    payment = pay_for_market_data(args.coins, args.max_usd)
    tx = find_tx_hash(payment)
    prices = payment.get("body") or payment.get("data") or payment.get("result") or payment
    log("call", f"paid data received: {json.dumps(prices)[:300]}")
    if tx:
        log("call", f"x402 payment tx: https://basescan.org/tx/{tx}")

    brief = router_brief(prices)
    log("router", f"brief: {brief}")

    after = usdc_balance(address)
    log("wallet", f"Base USDC balance after: {after:.6f} (spent {before - after:.6f})")

    os.makedirs(args.out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    proof = {
        "agent": "base-market-scout",
        "network": "Base mainnet (eip155:8453)",
        "wallet": address,
        "callListing": CALL_LISTING,
        "callEndpoint": CALL_ENDPOINT,
        "paymentTx": tx,
        "basescan": f"https://basescan.org/tx/{tx}" if tx else None,
        "routerModel": ROUTER_MODEL,
        "prices": prices,
        "brief": brief,
        "balanceBeforeUsdc": before,
        "balanceAfterUsdc": after,
        "ranAtUtc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    proof_path = os.path.join(args.out_dir, f"proof-{stamp}.json")
    with open(proof_path, "w") as fh:
        json.dump(proof, fh, indent=2)
    log("agent", f"proof written to {proof_path}")
    print(json.dumps(proof, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

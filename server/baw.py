"""Official Binance Agentic Wallet CLI wrapper. Sessions stay in per-wallet homes."""

import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAW = os.path.join(ROOT, "node_modules", ".bin", "baw")


class WalletError(Exception):
    pass


def available():
    return os.path.isfile(BAW)


def run(session_dir, args, timeout=90):
    if not available():
        raise WalletError("Binance Agentic Wallet CLI is not installed. Run npm install.")
    os.makedirs(session_dir, exist_ok=True)
    env = os.environ.copy()
    env["HOME"] = session_dir
    env["XDG_CONFIG_HOME"] = os.path.join(session_dir, ".config")
    try:
        proc = subprocess.run(
            [BAW, *args, "--json"],
            cwd=session_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise WalletError("Wallet command timed out") from exc
    text = (proc.stdout or "").strip() or (proc.stderr or "").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WalletError(text[:400] or "Wallet command returned no JSON") from exc
    if proc.returncode != 0 or data.get("success") is False:
        err = data.get("error") or data.get("message") or text
        raise WalletError(str(err)[:400])
    return data.get("data", data)


def status(session_dir):
    return run(session_dir, ["wallet", "status"])


def address(session_dir):
    data = run(session_dir, ["wallet", "address"])
    if isinstance(data, list):
        for item in data:
            if str(item.get("binanceChainId")) == "56":
                return item.get("address")
        if data:
            return data[0].get("address")
    if isinstance(data, dict):
        return data.get("address") or data.get("evm")
    return None


def settings(session_dir):
    return run(session_dir, ["wallet", "settings"])


def agent_id(session_dir):
    return run(session_dir, ["wallet", "agent-id"])


def signin(session_dir):
    return run(session_dir, ["auth", "signin"], timeout=40)


def verify_wait(session_dir, qr_id):
    return run(session_dir, ["auth", "verify", "--qrCodeId", qr_id], timeout=320)


def verify_code(session_dir, qr_id, code):
    return run(session_dir, ["auth", "verify", "--qrCodeId", qr_id, "--code", code], timeout=40)


def signout(session_dir):
    try:
        return run(session_dir, ["auth", "signout"], timeout=30)
    except WalletError:
        return {"signed_out": False}


def preview_contract(session_dir, from_addr, to, value_wei, calldata):
    return run(
        session_dir,
        [
            "contract-call", "preview",
            "--binanceChainId", "56",
            "--from", from_addr,
            "--to", to,
            "--value", str(int(value_wei)),
            "--inputData", calldata,
        ],
        timeout=60,
    )


def execute_contract(session_dir, request_id):
    return run(
        session_dir,
        ["contract-call", "execute", "--requestId", request_id],
        timeout=120,
    )


def send(session_dir, amount, recipient, token):
    return run(
        session_dir,
        [
            "wallet", "send",
            "--binanceChainId", "56",
            "--amount", str(amount),
            "--recipient", recipient,
            "--tokenAddress", token,
        ],
        timeout=120,
    )


def swap_to_bnb(session_dir, qty, token):
    return run(
        session_dir,
        [
            "market-order", "swap",
            "--binanceChainId", "56",
            "--fromTokenQty", str(qty),
            "--fromToken", token,
            "--toToken", "0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
        ],
        timeout=120,
    )

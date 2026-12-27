"""Read-only BNB Smart Chain access for the documented YiBin contracts."""

import json
import os
import time
import urllib.request

from keccak import selector

SALE = "0xd3dd079b361Ee790134c89A72451bF8EBcf0a551"
TOKEN = "0xA5ED4454479504891F49d61066D09D6ce16bdEBf"
ROUTER = "0x10ED43C718714eb63d5aA57B78B54704E256024E"
FACTORY = "0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73"
WBNB = "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c"
USDT = "0x55d398326f99059fF775485246999027B3197955"
NATIVE = "0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
CHAIN_ID = 56
TOKENS_PER_MINT = 50_000_000 * 10**18
MAX_SUPPLY_TOKENS = 444_000_000_000_000
PHASE2_BASE_QUOTA = 10

RPCS = [
    os.environ.get("BSC_RPC", "https://bsc-dataseed.binance.org"),
    "https://bsc-dataseed1.binance.org",
    "https://bsc-dataseed2.binance.org",
]
_cache = {}


class ChainError(Exception):
    pass


def _rpc(method, params):
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    last = None
    for url in RPCS:
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = json.load(resp)
            if body.get("error"):
                last = body["error"]
                continue
            return body.get("result")
        except Exception as exc:
            last = exc
    raise ChainError("Could not read BNB Chain: %s" % last)


def _cached(key, ttl, loader):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    value = loader()
    _cache[key] = (now, value)
    return value


def eth_call(to, data):
    result = _rpc("eth_call", [{"to": to, "data": data}, "latest"])
    if not result or result == "0x":
        raise ChainError("Empty contract response")
    return result


def u256(hexdata):
    return int(hexdata, 16)


def pad_addr(addr):
    return addr.lower().replace("0x", "").rjust(64, "0")


def pad_u256(value):
    return format(int(value), "064x")


def call_uint(to, sig, *args):
    data = selector(sig)
    for arg in args:
        if isinstance(arg, str) and arg.startswith("0x"):
            data += pad_addr(arg)
        else:
            data += pad_u256(arg)
    return u256(eth_call(to, data))


def call_bool(to, sig, addr):
    return call_uint(to, sig, addr) != 0


def call_string(to, sig, addr):
    raw = eth_call(to, selector(sig) + pad_addr(addr))
    blob = bytes.fromhex(raw[2:])
    if len(blob) < 64:
        return ""
    length = int.from_bytes(blob[32:64], "big")
    return blob[64:64 + length].decode("utf-8", "replace")


def bnb_balance(addr):
    return u256(_rpc("eth_getBalance", [addr, "latest"])) / 1e18


def token_balance(addr):
    return call_uint(TOKEN, "balanceOf(address)", addr) / 1e18


def usdt_balance(addr):
    return call_uint(USDT, "balanceOf(address)", addr) / 1e18


def receipt(tx_hash):
    return _rpc("eth_getTransactionReceipt", [tx_hash])


def bnb_usdt():
    """USDT per BNB from the PancakeSwap WBNB/USDT pool."""
    def load():
        pair_raw = eth_call(FACTORY, selector("getPair(address,address)") + pad_addr(WBNB) + pad_addr(USDT))
        pair = "0x" + pair_raw[-40:]
        if int(pair, 16) == 0:
            raise ChainError("WBNB/USDT pair was not found")
        token0 = "0x" + eth_call(pair, selector("token0()"))[-40:]
        raw = eth_call(pair, selector("getReserves()"))
        blob = bytes.fromhex(raw[2:])
        reserve0 = int.from_bytes(blob[0:32], "big")
        reserve1 = int.from_bytes(blob[32:64], "big")
        if reserve0 == 0 or reserve1 == 0:
            raise ChainError("WBNB/USDT pool reserves are empty")
        if token0.lower() == WBNB.lower():
            return (reserve1 / 1e18) / (reserve0 / 1e18)
        return (reserve0 / 1e18) / (reserve1 / 1e18)
    try:
        return _cached("bnb", 30, load)
    except Exception as exc:
        raise ChainError("Could not read BNB price: %s" % exc) from exc


def quote_sell_bnb(token_amount_wei):
    """PancakeSwap quote for selling token_amount_wei of YiBin into BNB."""
    if token_amount_wei <= 0:
        return 0
    # getAmountsOut(uint256,address[])
    data = selector("getAmountsOut(uint256,address[])")
    data += pad_u256(token_amount_wei)
    data += pad_u256(64)  # offset of path
    data += pad_u256(2)
    data += pad_addr(TOKEN)
    data += pad_addr(WBNB)
    raw = eth_call(ROUTER, data)
    blob = bytes.fromhex(raw[2:])
    # dynamic uint256[] : offset, length, values
    length = int.from_bytes(blob[32:64], "big")
    if length < 2:
        raise ChainError("Sell quote returned no path")
    out = int.from_bytes(blob[64 + 32:64 + 64], "big")
    return out


def offer_snapshot():
    def load():
        phase = call_uint(SALE, "phase()")
        quote = call_uint(SALE, "quotePhase2()")
        phase2_minted = call_uint(SALE, "phase2Minted()")
        total_minted = call_uint(SALE, "totalMinted()")
        ended = call_uint(SALE, "saleEnded()") != 0
        migrated = call_uint(SALE, "migrated()") != 0
        headroom = call_uint(SALE, "supplyHeadroom()")
        supply = call_uint(TOKEN, "totalSupply()")
        price = None
        try:
            price = bnb_usdt()
        except ChainError:
            price = None
        sell_wei = 0
        sell_error = None
        try:
            # One mint credits 50M tokens before the 1% sell tax is applied by the token.
            sell_wei = quote_sell_bnb(TOKENS_PER_MINT)
        except ChainError as exc:
            sell_error = str(exc)
        left_pct = (headroom / 1e18) / MAX_SUPPLY_TOKENS * 100 if headroom else 0
        mint_bnb = quote / 1e18
        sell_bnb = sell_wei / 1e18
        fee_bnb = max(0.0, mint_bnb - sell_bnb) if sell_wei else None
        return {
            "name": "YiBin",
            "slug": "yibin",
            "chain_id": CHAIN_ID,
            "sale": SALE,
            "token": TOKEN,
            "phase": phase,
            "live": phase == 2 and not ended and migrated,
            "ended": ended or phase == 0,
            "quote_wei": str(quote),
            "mint_bnb": mint_bnb,
            "sell_bnb": sell_bnb if sell_wei else None,
            "sell_error": sell_error,
            "fee_bnb": fee_bnb,
            "bnb_usdt": price,
            "mint_usdt": (mint_bnb * price) if price is not None else None,
            "sell_usdt": (sell_bnb * price) if price is not None and sell_wei else None,
            "fee_usdt": (fee_bnb * price) if price is not None and fee_bnb is not None else None,
            "net_usdt": ((sell_bnb - mint_bnb) * price) if price is not None and sell_wei else None,
            "phase2_minted": phase2_minted,
            "total_minted": total_minted,
            "supply_tokens": supply / 1e18,
            "supply_left_pct": left_pct,
            "source": "BNB Chain read",
            "read_at": int(time.time()),
        }
    return _cached("offer", 20, load)


def wallet_offer_state(addr):
    minted = call_uint(SALE, "phase2MintedBy(address)", addr)
    quota = call_uint(SALE, "phase2QuotaOf(address)", addr)
    agent = call_bool(SALE, "isAgentWallet(address)", addr)
    handle = ""
    try:
        handle = call_string(SALE, "agentHandleOf(address)", addr)
    except ChainError:
        handle = ""
    return {
        "minted": minted,
        "quota": quota or PHASE2_BASE_QUOTA,
        "remaining": max(0, (quota or PHASE2_BASE_QUOTA) - minted),
        "agent": agent,
        "handle": handle,
        "bnb": bnb_balance(addr),
        "yibin": token_balance(addr),
        "usdt": usdt_balance(addr),
    }


def mint_calldata(referrer):
    ref = referrer or "0x0000000000000000000000000000000000000000"
    return selector("mintPhase2(address)") + pad_addr(ref)

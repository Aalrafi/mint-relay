"""Offer checks and mint/sell execution. Dry-run never broadcasts."""

import os
import threading
import time

import baw
import chain
import db

LIVE = os.environ.get("EXECUTION_MODE", "dry-run").strip().lower() == "live"
REFERRER = os.environ.get("YIBIN_REFERRER", "").strip()
STOP = threading.Event()
LOCK = threading.Lock()
JOBS = {}


def mode():
    return "live" if LIVE else "dry-run"


def request_stop():
    STOP.set()


def clear_stop():
    STOP.clear()


def stopped():
    return STOP.is_set()


def _job(user_id):
    return JOBS.get(user_id)


def job_state(user_id):
    job = _job(user_id)
    if not job:
        return None
    return {
        "running": job["running"],
        "step": job["step"],
        "pct": job["pct"],
        "label": job["label"],
        "logs": list(job["logs"]),
        "alert": job.get("alert"),
        "mode": job["mode"],
    }


def _log(job, line):
    job["logs"].append(line)
    job["logs"] = job["logs"][-12:]


def wallet_view(row, offer):
    view = {
        "id": row["id"],
        "slot": row["slot"],
        "address": row["address"],
        "handle": row["handle"] or row["nickname"] or ("Wallet %s" % row["slot"]),
        "nickname": row["nickname"],
        "is_main": bool(row["is_main"]),
        "connected": bool(row["connected"]),
        "bnb": 0.0,
        "usdt": 0.0,
        "usd": 0.0,
        "minted": None,
        "quota": 10,
        "remaining": None,
        "agent": None,
        "low_gas": False,
        "funded": False,
        "ready": False,
        "skip": None,
        "dev_mode": None,
        "chain_error": None,
        "leftover": {"bnb": 0.0, "usdt": 0.0, "low_gas": False, "needs_sweep": False},
    }
    if not row["address"]:
        view["skip"] = "Wallet is not signed in"
        return view
    try:
        state = chain.wallet_offer_state(row["address"])
    except chain.ChainError as exc:
        view["chain_error"] = str(exc)
        view["skip"] = "Chain read failed"
        return view
    price = offer.get("bnb_usdt") or 0
    view.update({
        "bnb": state["bnb"],
        "usdt": state["usdt"],
        "usd": state["bnb"] * price,
        "minted": state["minted"],
        "quota": state["quota"],
        "remaining": state["remaining"],
        "agent": state["agent"],
        "handle": state["handle"] or view["handle"],
        "yibin": state["yibin"],
        "leftover": {
            "bnb": state["bnb"],
            "usdt": state["usdt"],
            "low_gas": state["bnb"] < max(offer.get("mint_bnb") or 0, 0.00003),
            "needs_sweep": (not row["is_main"]) and state["bnb"] > 0.00003,
        },
    })
    quote = offer.get("mint_bnb") or 0
    view["low_gas"] = state["bnb"] < max(quote, 0.00003)
    view["funded"] = state["bnb"] >= 0.01
    if state["remaining"] <= 0:
        view["skip"] = "Wallet %s has already minted %s/%s YiBin Phase-2 shares." % (
            view["handle"], state["minted"], state["quota"]
        )
    elif not state["agent"]:
        view["skip"] = "Wallet %s has no .ai Agent ID" % view["handle"]
    elif view["low_gas"]:
        view["skip"] = "Fund ≥ 0.01 BNB in 1 wallet" if not view["funded"] else "Low gas"
    elif not offer.get("live"):
        view["skip"] = "Offer is not live"
    else:
        view["ready"] = bool(row["connected"]) or mode() == "dry-run"
        if mode() == "live" and not row["connected"]:
            view["ready"] = False
            view["skip"] = "Sign in this wallet before a live mint"
    if row["connected"] and row["session_dir"]:
        try:
            st = baw.settings(row["session_dir"])
            dev = (st or {}).get("devMode") or {}
            view["dev_mode"] = bool(dev.get("enabled"))
        except Exception:
            view["dev_mode"] = None
    return view


def preflight(user_id):
    offer = chain.offer_snapshot()
    db.remember_quote(offer.get("mint_bnb") or 0, offer.get("sell_bnb") or 0)
    views = [wallet_view(w, offer) for w in db.wallets(user_id)]
    eligible = [w for w in views if w["ready"] and not w["skip"]]
    blocked = []
    if not views:
        blocked.append("No wallets connected")
    if not offer.get("live"):
        blocked.append("YiBin is not in a live Phase-2 mint")
    if views and not eligible:
        blocked.append("Pre-Flight Blocked. No connected wallets are currently eligible to mint (check skip reasons below).")
    return {"offer": offer, "wallets": views, "eligible": eligible, "blocked": blocked, "mode": mode()}


def _confirm_live_allowed(wallet_row):
    if not LIVE:
        return
    if not wallet_row or not wallet_row["connected"] or not wallet_row["session_dir"]:
        raise RuntimeError("Live execution needs a signed-in Agentic Wallet")
    st = baw.status(wallet_row["session_dir"])
    if str(st.get("status", "")).upper() not in ("CONNECTED", "SUCCESS") and not wallet_row["address"]:
        raise RuntimeError("Agentic Wallet session is not connected")


def _live_mint_once(wallet_row, quote_wei):
    calldata = chain.mint_calldata(REFERRER)
    preview = baw.preview_contract(
        wallet_row["session_dir"], wallet_row["address"], chain.SALE, quote_wei, calldata
    )
    request_id = preview.get("requestId")
    if not request_id:
        raise RuntimeError("Mint preview did not return a request id")
    executed = baw.execute_contract(wallet_row["session_dir"], request_id)
    tx = executed.get("txHash") or executed.get("transactionHash")
    status = executed.get("status")
    if status == "PENDING_CONFIRMATION":
        raise RuntimeError("Approve the mint in the Binance App, then retry")
    if not tx:
        raise RuntimeError("Mint did not return a transaction hash")
    rec = None
    for _ in range(20):
        rec = chain.receipt(tx)
        if rec:
            break
        time.sleep(1.5)
    if not rec or rec.get("status") != "0x1":
        raise RuntimeError("Mint transaction was not confirmed")
    return tx


def _live_sell(wallet_row):
    bal = chain.token_balance(wallet_row["address"])
    if bal <= 0:
        return None
    result = baw.swap_to_bnb(wallet_row["session_dir"], bal, chain.TOKEN)
    tx = result.get("txHash") or result.get("transactionHash") or result.get("orderId")
    return tx


def start_run(user_id, wallet_ids, kind):
    with LOCK:
        current = JOBS.get(user_id)
        if current and current["running"]:
            raise RuntimeError("A run is already in progress")
        clear_stop()
        job = {
            "running": True,
            "step": "Check",
            "pct": 8,
            "label": "Step 1/6: Verifying wallet, Developer Mode & live offer status...",
            "logs": [],
            "alert": None,
            "mode": mode(),
        }
        JOBS[user_id] = job
    thread = threading.Thread(target=_run, args=(user_id, wallet_ids, kind, job), daemon=True)
    thread.start()
    return job_state(user_id)


def _run(user_id, wallet_ids, kind, job):
    try:
        _log(job, "Mode: %s. %s" % (mode(), "No transaction will be sent." if mode() != "live" else "Live sends require wallet confirmation."))
        flight = preflight(user_id)
        offer = flight["offer"]
        chosen = [w for w in flight["wallets"] if w["id"] in wallet_ids] if wallet_ids else flight["eligible"]
        if not chosen:
            job["alert"] = flight["blocked"][0] if flight["blocked"] else "No eligible wallet"
            job["label"] = "Finished with alert"
            job["pct"] = 100
            _log(job, job["alert"])
            return
        for view in chosen:
            if stopped():
                job["alert"] = "Stopped"
                job["label"] = "Stopped"
                _log(job, "Emergency stop")
                return
            job["step"] = "Check"
            job["pct"] = 15
            job["label"] = "Step 1/6: Verifying wallet, Developer Mode & live offer status..."
            if view["skip"]:
                job["alert"] = view["skip"]
                _log(job, view["skip"])
                db.add_order(
                    user_id,
                    wallet_id=view["id"],
                    status="blocked",
                    mode=mode(),
                    detail=view["skip"],
                )
                continue
            row = db.wallet(view["id"], user_id)
            remaining = int(view["remaining"] or 0)
            job["step"] = "Mint"
            job["pct"] = 40
            job["label"] = "Step 3/6: Minting remaining YiBin shares..."
            mint_tx = None
            sell_tx = None
            if mode() == "live":
                _confirm_live_allowed(row)
                if view.get("dev_mode") is False:
                    raise RuntimeError("Developer Mode is off. Enable it in the Binance App.")
                for i in range(remaining):
                    if stopped():
                        raise RuntimeError("Stopped")
                    fresh = chain.call_uint(chain.SALE, "quotePhase2()")
                    _log(job, "Mint %s/%s quote %s wei" % (i + 1, remaining, fresh))
                    mint_tx = _live_mint_once(row, fresh)
                    _log(job, "Mint confirmed %s" % mint_tx)
                job["step"] = "Sell"
                job["pct"] = 75
                job["label"] = "Step 5/6: Selling minted YiBin..."
                if db.settings(user_id).get("rebound_guard"):
                    _log(job, "Rebound guard: waiting up to 14s and re-reading the sell quote")
                    first = chain.quote_sell_bnb(chain.TOKENS_PER_MINT)
                    time.sleep(2)
                    second = chain.quote_sell_bnb(chain.TOKENS_PER_MINT)
                    _log(job, "Sell quote %s then %s" % (first, second))
                sell_tx = _live_sell(row)
                if sell_tx:
                    _log(job, "Sell submitted %s" % sell_tx)
                status = "credited" if mint_tx else "failed"
            else:
                _log(job, "Dry-run: would mint %s share(s) on %s" % (remaining, view["handle"]))
                _log(job, "Dry-run: would sell the minted YiBin. No transaction sent.")
                status = "dry_run"
            fee = offer.get("fee_usdt") or 0
            net = offer.get("net_usdt") or 0
            db.add_order(
                user_id,
                wallet_id=view["id"],
                status=status,
                mode=mode(),
                reward_usdt=0,
                fee_usdt=fee * max(remaining, 1),
                net_usdt=net * max(remaining, 1) if mode() == "live" else 0,
                mint_tx=mint_tx,
                sell_tx=sell_tx,
                detail="%s %s" % (kind, view["handle"]),
            )
        job["step"] = "Done"
        job["pct"] = 100
        if job.get("alert"):
            job["label"] = "Finished with alert"
        else:
            job["label"] = "Finished" if mode() == "live" else "Dry-run finished. No transaction was sent."
            _log(job, job["label"])
    except Exception as exc:
        job["alert"] = str(exc)
        job["label"] = "Finished with alert"
        job["pct"] = 100
        _log(job, str(exc))
        db.audit(user_id, "run_error", str(exc))
    finally:
        job["running"] = False

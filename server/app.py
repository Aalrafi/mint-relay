#!/usr/bin/env python3
"""Team Ghost Agent HTTP API, Mini App host, and optional Telegram poller."""

import hashlib
import hmac
import json
import os
import threading
import time
import traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

import baw
import chain
import db
import engine
import qr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8787"))
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
LOCAL_PREVIEW = os.environ.get("LOCAL_PREVIEW", "1") == "1" and not BOT_TOKEN
ADMIN_IDS = {x.strip() for x in os.environ.get("ADMIN_TELEGRAM_IDS", "").split(",") if x.strip()}
MIN_WITHDRAW = 0.10

CONNECT = {}
CONNECT_LOCK = threading.Lock()


def load_dotenv():
    path = os.path.join(ROOT, ".env")
    if not os.path.isfile(path):
        return
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def valid_init_data(init_data):
    if not BOT_TOKEN or not init_data:
        return None
    parsed = parse_qs(init_data, keep_blank_values=True)
    received = (parsed.get("hash") or [""])[0]
    pairs = []
    for key, values in parsed.items():
        if key == "hash":
            continue
        pairs.append("%s=%s" % (key, values[0]))
    pairs.sort()
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, "\n".join(pairs).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(digest, received):
        return None
    user_raw = (parsed.get("user") or ["{}"])[0]
    try:
        return json.loads(user_raw)
    except json.JSONDecodeError:
        return None


def current_user(handler):
    init_data = handler.headers.get("X-Telegram-Init-Data", "")
    tg_user = valid_init_data(init_data)
    if tg_user and tg_user.get("id"):
        name = tg_user.get("username") or tg_user.get("first_name") or "Operator"
        return db.user_for(tg_user["id"], name), True
    if LOCAL_PREVIEW:
        return db.user_for("local", "Local preview"), False
    return None, False


def mask(addr):
    if not addr or len(addr) < 12:
        return addr or "—"
    return addr[:6] + "..." + addr[-4:]


def state_payload(user, telegram_ok):
    settings = db.settings(user["id"])
    offer = None
    offer_error = None
    try:
        flight = engine.preflight(user["id"])
        offer = flight["offer"]
        wallets = flight["wallets"]
        blocked = flight["blocked"]
    except chain.ChainError as exc:
        offer_error = str(exc)
        wallets = []
        blocked = [offer_error]
        for row in db.wallets(user["id"]):
            wallets.append({
                "id": row["id"], "slot": row["slot"], "handle": row["handle"] or "Wallet",
                "address": row["address"], "connected": bool(row["connected"]),
                "is_main": bool(row["is_main"]), "bnb": 0, "usd": 0, "usdt": 0,
                "skip": offer_error, "ready": False, "low_gas": False, "funded": False,
            })
    orders = db.orders(user["id"])
    live_orders = [o for o in orders if o["mode"] == "live" and o["status"] == "credited"]
    earned = sum(o["reward_usdt"] or 0 for o in live_orders)
    paid = sum(p["amount_usdt"] or 0 for p in db.payouts(user["id"]) if p["status"] == "APPROVED")
    runs = len(live_orders)
    vault_bnb = sum(w.get("bnb") or 0 for w in wallets)
    price = (offer or {}).get("bnb_usdt")
    payout = db.meta_get("payout:%s" % user["id"], "")
    history_quotes = db.quotes()
    pulse = "CAUTION"
    if len(history_quotes) >= 2:
        a = history_quotes[-2]["sell_bnb"] or 0
        b = history_quotes[-1]["sell_bnb"] or 0
        if a and abs(b - a) / a < 0.01:
            pulse = "CALM"
        elif a and b < a:
            pulse = "CAUTION"
        else:
            pulse = "FIRM"
    return {
        "ok": True,
        "preview": not telegram_ok,
        "mode": engine.mode(),
        "user": {"name": user["name"], "telegram_id": user["telegram_id"]},
        "admin": user["telegram_id"] in ADMIN_IDS or (LOCAL_PREVIEW and os.environ.get("ADMIN_LOCAL") == "1"),
        "settings": settings,
        "offer": offer,
        "offer_error": offer_error,
        "wallets": wallets,
        "blocked": blocked,
        "vault_bnb": vault_bnb,
        "vault_usd": vault_bnb * price if price else None,
        "bnb_usdt": price,
        "balance_usdt": max(0.0, earned - paid),
        "earned_usdt": earned,
        "paid_usdt": paid,
        "runs": runs,
        "rank": "Bronze",
        "level": 1 + runs // 8,
        "next_runs": 15,
        "min_withdraw": MIN_WITHDRAW,
        "payout": payout,
        "payout_masked": mask(payout) if payout else "Not set",
        "orders": orders,
        "payouts": db.payouts(user["id"]),
        "quotes": history_quotes,
        "pulse": pulse,
        "job": engine.job_state(user["id"]),
        "stopped": engine.stopped() or db.meta_get("stopped:%s" % user["id"]) == "1",
        "product": "Mint Relay",
        "baw_installed": baw.available(),
        "reward_note": "External USDT reward credits are not configured. Balances below count only confirmed live credits.",
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, code, payload, content_type="application/json"):
        body = payload if isinstance(payload, (bytes, bytearray)) else (
            payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
        )
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 20000:
            raise ValueError("Request too large")
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode() or "{}")

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self.api("GET", parsed.path)
        rel = parsed.path.lstrip("/") or "index.html"
        if ".." in rel or rel.startswith("/"):
            return self._send(400, {"ok": False, "error": "Bad path"})
        candidates = [
            os.path.join(WEB, rel),
            os.path.join(ROOT, rel),
        ]
        path = next((item for item in candidates if os.path.isfile(item)), os.path.join(WEB, "index.html"))
        ext = os.path.splitext(path)[1]
        types = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
        with open(path, "rb") as fh:
            self._send(200, fh.read(), types.get(ext, "application/octet-stream"))

    def do_POST(self):
        self.api("POST", urlparse(self.path).path)

    def api(self, method, path):
        try:
            user, telegram_ok = current_user(self)
            if not user:
                return self._send(401, {"ok": False, "error": "Open this Mini App from the Telegram bot."})
            body = self._json() if method == "POST" else {}
            if path == "/api/state" and method == "GET":
                return self._send(200, state_payload(user, telegram_ok))
            if path == "/api/settings" and method == "POST":
                return self._send(200, {"ok": True, "settings": db.save_settings(user["id"], body)})
            if path == "/api/connect/start" and method == "POST":
                return self._send(200, start_connect(user))
            if path == "/api/connect/status" and method == "GET":
                return self._send(200, connect_status(user))
            if path == "/api/connect/code" and method == "POST":
                return self._send(200, submit_code(user, str(body.get("code") or "")))
            if path == "/api/connect/cancel" and method == "POST":
                cancel_connect(user)
                return self._send(200, {"ok": True})
            if path == "/api/wallet/main" and method == "POST":
                db.set_main(user["id"], int(body["id"]))
                return self._send(200, {"ok": True})
            if path == "/api/wallet/nickname" and method == "POST":
                row = db.wallet(int(body["id"]), user["id"])
                if not row:
                    raise ValueError("Wallet not found")
                db.update_wallet(row["id"], nickname=str(body.get("nickname") or "")[:40])
                return self._send(200, {"ok": True})
            if path == "/api/wallet/remove" and method == "POST":
                row = db.wallet(int(body["id"]), user["id"])
                if not row:
                    raise ValueError("Wallet not found")
                if row["session_dir"]:
                    baw.signout(row["session_dir"])
                db.delete_wallet(user["id"], row["id"])
                db.audit(user["id"], "wallet_remove", str(row["id"]))
                return self._send(200, {"ok": True})
            if path == "/api/run" and method == "POST":
                return self._send(200, start_run(user, body))
            if path == "/api/stop" and method == "POST":
                engine.request_stop()
                db.save_settings(user["id"], {"snipe_armed": False})
                db.meta_set("stopped:%s" % user["id"], "1")
                return self._send(200, {"ok": True, "message": "Stop requested. Auto-snipe disarmed."})
            if path == "/api/resume" and method == "POST":
                engine.clear_stop()
                db.meta_set("stopped:%s" % user["id"], "0")
                return self._send(200, {"ok": True, "message": "Emergency stop cleared."})
            if path == "/api/relay/preview" and method == "POST":
                return self._send(200, start_run(user, {"kind": "relay", "confirm": False}))
            if path == "/api/relay/confirm" and method == "POST":
                if db.meta_get("stopped:%s" % user["id"]) == "1" or engine.stopped():
                    raise ValueError("Emergency stop is on")
                return self._send(200, start_run(user, {"kind": "relay", "confirm": True}))
            if path == "/api/withdraw/preview" and method == "POST":
                amount = float(body.get("amount") or 0)
                payload = state_payload(user, telegram_ok)
                blocked = []
                if amount and amount < MIN_WITHDRAW:
                    blocked.append("Minimum withdrawal is $0.10")
                if amount and amount > payload["balance_usdt"] + 1e-9:
                    blocked.append("Amount is above the available balance")
                if not payload["payout"]:
                    blocked.append("Set a payout wallet first")
                if engine.mode() != "live":
                    blocked.append("Dry-run cannot send USDT")
                return self._send(200, {
                    "ok": True,
                    "detail": "Available %s. Mode %s." % (payload["balance_usdt"], engine.mode()),
                    "blocked": blocked,
                })
            if path == "/api/sweep/preview" and method == "POST":
                return self._send(200, transfer_preview(user, {"asset": "BNB"}))
            if path == "/api/snipe" and method == "POST":
                return self._send(200, set_snipe(user, body))
            if path == "/api/payout" and method == "POST":
                addr = str(body.get("address") or "").strip()
                if not (addr.startswith("0x") and len(addr) == 42):
                    raise ValueError("Enter a BSC address")
                db.meta_set("payout:%s" % user["id"], addr)
                return self._send(200, {"ok": True, "payout_masked": mask(addr)})
            if path == "/api/withdraw" and method == "POST":
                return self._send(200, withdraw(user, body))
            if path == "/api/transfer/preview" and method == "POST":
                return self._send(200, transfer_preview(user, body))
            if path == "/api/sim" and method == "POST":
                payload = state_payload(user, telegram_ok)
                if not payload["admin"]:
                    return self._send(200, {"ok": True, "admin_required": True, "message": "Admin access required."})
                offer = payload["offer"] or {}
                return self._send(200, {
                    "ok": True,
                    "admin_required": False,
                    "message": "Estimate from the latest chain read. Not a promise of profit.",
                    "mint_usdt": offer.get("mint_usdt"),
                    "sell_usdt": offer.get("sell_usdt"),
                    "net_usdt": offer.get("net_usdt"),
                })
            if path == "/api/mystery" and method == "POST":
                return self._send(200, {
                    "ok": True,
                    "message": "Mystery Box is on the Home screen in the reference, but the video never opens it. No box reward is issued.",
                })
            return self._send(404, {"ok": False, "error": "Unknown endpoint"})
        except Exception as exc:
            traceback.print_exc()
            return self._send(400, {"ok": False, "error": str(exc)})


def start_connect(user):
    if not baw.available():
        raise RuntimeError("Binance Agentic Wallet CLI is not installed")
    session_dir = os.path.join(db.DATA, "sessions", str(user["id"]), "pending-%s" % int(time.time()))
    started = baw.signin(session_dir)
    qr_id = started.get("qrCodeId")
    url = started.get("urlForWeb")
    if not qr_id or not url:
        raise RuntimeError("Sign-in did not return a QR link")
    with CONNECT_LOCK:
        CONNECT[user["id"]] = {
            "stage": "waiting_confirm",
            "qr": qr_id,
            "url": url,
            "session_dir": session_dir,
            "expires": int(time.time()) + 300,
            "error": None,
            "wallet": None,
        }
    threading.Thread(target=wait_confirm, args=(user["id"],), daemon=True).start()
    return {
        "ok": True,
        "stage": "waiting_confirm",
        "url": url,
        "qr_png": qr.png_data_url(url),
        "expires_in_sec": 300,
        "warning": "Scan only a QR this app just created. The pairing code stays in this app.",
    }


def wait_confirm(user_id):
    with CONNECT_LOCK:
        pending = CONNECT.get(user_id)
    if not pending:
        return
    try:
        result = baw.verify_wait(pending["session_dir"], pending["qr"])
        status = str(result.get("status") or "")
        with CONNECT_LOCK:
            current = CONNECT.get(user_id)
            if not current:
                return
            if status == "PAIRING_REQUIRED":
                current["stage"] = "pairing"
                current["attempts_left"] = result.get("attemptsLeft")
            else:
                current["stage"] = "failed"
                current["error"] = status or "Sign-in did not reach the pairing step"
    except Exception as exc:
        with CONNECT_LOCK:
            current = CONNECT.get(user_id)
            if current:
                current["stage"] = "failed"
                current["error"] = str(exc)


def connect_status(user):
    with CONNECT_LOCK:
        pending = CONNECT.get(user["id"])
        if not pending:
            return {"ok": True, "stage": "idle"}
        return {
            "ok": True,
            "stage": pending["stage"],
            "expires_in_sec": max(0, pending["expires"] - int(time.time())),
            "attempts_left": pending.get("attempts_left"),
            "error": pending.get("error"),
            "wallet": pending.get("wallet"),
        }


def submit_code(user, code):
    code = code.strip().upper()
    if len(code) != 6 or not code.isalnum():
        raise ValueError("Pairing code is 6 characters")
    with CONNECT_LOCK:
        pending = CONNECT.get(user["id"])
    if not pending or pending["stage"] != "pairing":
        raise ValueError("Confirm the sign-in in the Binance App first")
    result = baw.verify_code(pending["session_dir"], pending["qr"], code)
    if str(result.get("status")) != "SUCCESS":
        raise ValueError(result.get("status") or "Pairing code was not accepted")
    addr = baw.address(pending["session_dir"])
    if not addr:
        raise RuntimeError("Signed in, but the BSC address was not returned")
    handle = ""
    try:
        handle = chain.call_string(chain.SALE, "agentHandleOf(address)", addr)
    except chain.ChainError:
        handle = ""
    row = db.add_wallet(user["id"], pending["session_dir"])
    db.update_wallet(row["id"], address=addr, handle=handle, connected=1)
    wallet = {"id": row["id"], "address": addr, "handle": handle or mask(addr)}
    with CONNECT_LOCK:
        pending["stage"] = "done"
        pending["wallet"] = wallet
    db.audit(user["id"], "wallet_connect", mask(addr))
    return {"ok": True, "stage": "done", "wallet": wallet}


def cancel_connect(user):
    with CONNECT_LOCK:
        CONNECT.pop(user["id"], None)


def start_run(user, body):
    if db.meta_get("stopped:%s" % user["id"]) == "1" or engine.stopped():
        raise ValueError("Emergency stop is on")
    if not body.get("confirm"):
        flight = engine.preflight(user["id"])
        return {
            "ok": True,
            "needs_confirmation": True,
            "mode": engine.mode(),
            "blocked": flight["blocked"],
            "eligible": [w["handle"] for w in flight["eligible"]],
            "offer": {
                "mint_bnb": flight["offer"].get("mint_bnb"),
                "sell_bnb": flight["offer"].get("sell_bnb"),
                "net_usdt": flight["offer"].get("net_usdt"),
                "sale": flight["offer"].get("sale"),
            },
            "message": "Dry-run will not send a transaction." if engine.mode() != "live" else "Live mode can spend BNB after you confirm.",
        }
    kind = str(body.get("kind") or "mint")
    ids = body.get("wallet_ids") or []
    ids = [int(x) for x in ids]
    if kind in ("main", "mint", "sell") and not ids:
        mains = [w for w in db.wallets(user["id"]) if w["is_main"]]
        ids = [mains[0]["id"]] if mains else []
    if kind == "rush":
        lanes = int(body.get("lanes") or 2)
        if lanes not in (2, 3, 4):
            raise ValueError("Parallel lanes must be 2, 3, or 4")
        flight = engine.preflight(user["id"])
        funded = [w["id"] for w in flight["wallets"] if w.get("funded") and w.get("ready")]
        if len(funded) < lanes:
            raise ValueError("Use Split BNB in Wallets first to fund %s wallets." % lanes)
        ids = funded[:lanes]
    job = engine.start_run(user["id"], ids, kind)
    db.audit(user["id"], "run", kind)
    return {"ok": True, "job": job}


def set_snipe(user, body):
    armed = bool(body.get("armed"))
    minimum = float(body.get("min_profit") or 0.25)
    if minimum <= 0 or minimum > 100:
        raise ValueError("Minimum profit is out of range")
    if armed and not body.get("confirm"):
        return {
            "ok": True,
            "needs_confirmation": True,
            "message": "Arming watches the live offer and can start a run when estimated net meets your minimum. It stays in %s mode." % engine.mode(),
        }
    settings = db.save_settings(user["id"], {"snipe_armed": armed, "snipe_min_profit": minimum})
    db.audit(user["id"], "snipe", "armed" if armed else "disarmed")
    return {"ok": True, "settings": settings}


def withdraw(user, body):
    amount = float(body.get("amount") or 0)
    payload = state_payload(user, True)
    if amount < MIN_WITHDRAW:
        raise ValueError("Minimum withdrawal is $0.10")
    if amount > payload["balance_usdt"] + 1e-9:
        raise ValueError("Amount is above the available balance")
    if not payload["payout"]:
        raise ValueError("Set a payout wallet first")
    if engine.mode() != "live":
        db.add_payout(user["id"], amount, "BLOCKED_DRY_RUN", payload["payout"])
        return {
            "ok": True,
            "status": "BLOCKED_DRY_RUN",
            "message": "Dry-run cannot send USDT. No withdrawal was submitted.",
        }
    raise RuntimeError("Live USDT payout needs a funded treasury wallet. None is configured, so nothing was sent.")


def transfer_preview(user, body):
    asset = str(body.get("asset") or "BNB")
    wallets = db.wallets(user["id"])
    return {
        "ok": True,
        "asset": asset,
        "wallets": [{"id": w["id"], "handle": w["handle"] or mask(w["address"]), "address": w["address"]} for w in wallets],
        "message": "Transfers stay between your connected wallets. Live send stays off until EXECUTION_MODE=live and you confirm.",
        "mode": engine.mode(),
    }


def snipe_loop():
    while True:
        time.sleep(20)
        try:
            con = db.connect()
            users = con.execute("SELECT id FROM users").fetchall()
            con.close()
            for row in users:
                settings = db.settings(row["id"])
                if not settings.get("snipe_armed") or engine.stopped():
                    continue
                job = engine.job_state(row["id"])
                if job and job.get("running"):
                    continue
                flight = engine.preflight(row["id"])
                net = flight["offer"].get("net_usdt")
                if flight["offer"].get("live") and net is not None and net >= float(settings.get("snipe_min_profit") or 0) and flight["eligible"]:
                    engine.start_run(row["id"], [w["id"] for w in flight["eligible"]], "snipe")
        except Exception:
            traceback.print_exc()


def main():
    load_dotenv()
    # Re-read after dotenv.
    global BOT_TOKEN, LOCAL_PREVIEW, HOST, PORT
    BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    LOCAL_PREVIEW = os.environ.get("LOCAL_PREVIEW", "1") == "1" and not BOT_TOKEN
    HOST = os.environ.get("HOST", HOST)
    PORT = int(os.environ.get("PORT", PORT))
    db.init()
    threading.Thread(target=snipe_loop, daemon=True).start()
    if BOT_TOKEN:
        import bot
        threading.Thread(target=bot.poll, args=(BOT_TOKEN,), daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("Team Ghost Agent on http://%s:%s  mode=%s" % (HOST, PORT, engine.mode()), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

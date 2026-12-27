"""Telegram long-polling bot for the Team Ghost dashboard."""

import json
import os
import time
import urllib.parse
import urllib.request

import db
import engine

MINIAPP_URL = os.environ.get("MINIAPP_URL", "http://127.0.0.1:8787")


def api(token, method, payload):
    data = urllib.parse.urlencode({k: v if isinstance(v, str) else json.dumps(v) for k, v in payload.items()}).encode()
    req = urllib.request.Request("https://api.telegram.org/bot%s/%s" % (token, method), data=data)
    with urllib.request.urlopen(req, timeout=40) as resp:
        return json.load(resp)


def dashboard(user):
    wallets = db.wallets(user["id"])
    connected = [w for w in wallets if w["connected"]]
    payout = db.meta_get("payout:%s" % user["id"], "")
    payout_txt = (payout[:6] + "..." + payout[-4:]) if payout else "not set"
    names = connected[0]["handle"] if connected else "none"
    extra = " + %s more" % (len(connected) - 1) if len(connected) > 1 else ""
    text = (
        "Mint Relay · Team Ghost\n"
        "Offer: YiBin\n"
        "Wallets: %s/%s Connected\n"
        "(%s%s)\n"
        "Payout: %s\n"
        "Balance: see Mini App\n"
        "Mode: %s"
    ) % (len(connected), len(wallets), names, extra, payout_txt, engine.mode())
    keyboard = {
        "inline_keyboard": [
            [{"text": "Open Mini App", "web_app": {"url": MINIAPP_URL}}],
            [{"text": "1-Click Relay ALL (%s Wallets)" % len(connected), "callback_data": "relay"}],
            [
                {"text": "Run Offer (Main)", "callback_data": "main"},
                {"text": "My Wallets (%s)" % len(wallets), "callback_data": "wallets"},
            ],
            [
                {"text": "Withdraw", "callback_data": "withdraw"},
                {"text": "Earnings", "callback_data": "earnings"},
            ],
            [
                {"text": "Payout Wallet", "callback_data": "payout"},
                {"text": "History", "callback_data": "history"},
            ],
            [
                {"text": "Transfer BNB/USDT", "callback_data": "transfer"},
                {"text": "Sweep BNB -> #1", "callback_data": "sweep"},
            ],
            [{"text": "Emergency Stop", "callback_data": "stop"}],
        ]
    }
    return text, keyboard


def poll(token):
    db.init()
    offset = 0
    while True:
        try:
            data = api(token, "getUpdates", {"timeout": 25, "offset": offset})
            for update in data.get("result") or []:
                offset = update["update_id"] + 1
                handle(token, update)
        except Exception as exc:
            print("bot poll error:", exc, flush=True)
            time.sleep(3)


def handle(token, update):
    if "callback_query" in update:
        query = update["callback_query"]
        chat_id = query["message"]["chat"]["id"]
        message_id = query["message"]["message_id"]
        user = db.user_for(query["from"]["id"], query["from"].get("username") or query["from"].get("first_name"))
        text, keyboard = callback_view(user, query.get("data"))
        api(token, "editMessageText", {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "reply_markup": keyboard,
        })
        api(token, "answerCallbackQuery", {"callback_query_id": query["id"]})
        return
    message = update.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    if not chat_id:
        return
    user = db.user_for(message["from"]["id"], message["from"].get("username") or message["from"].get("first_name"))
    text = (message.get("text") or "").strip()
    if text.startswith("/start") or text.lower() == "menu":
        body, keyboard = dashboard(user)
        api(token, "sendMessage", {"chat_id": chat_id, "text": body, "reply_markup": keyboard})
        return
    if text.startswith("0x") and len(text) == 42:
        db.meta_set("payout:%s" % user["id"], text)
        api(token, "sendMessage", {"chat_id": chat_id, "text": "Payout wallet saved: %s...%s" % (text[:6], text[-4:])})
        return
    body, keyboard = dashboard(user)
    api(token, "sendMessage", {"chat_id": chat_id, "text": body, "reply_markup": keyboard})


def callback_view(user, data):
    back = {"inline_keyboard": [[{"text": "Back", "callback_data": "back"}]]}
    wallets = db.wallets(user["id"])
    if data == "back":
        return dashboard(user)
    if data == "wallets":
        lines = ["My Connected Wallets", ""]
        if not wallets:
            lines.append("No wallets connected. Open the Mini App and use Connect.")
        for wallet in wallets:
            lines.append("%s. %s" % (wallet["slot"], wallet["handle"] or "unsigned"))
            lines.append("%s" % (wallet["address"] or "not signed in"))
        return "\n".join(lines), back
    if data == "withdraw":
        payout = db.meta_get("payout:%s" % user["id"], "not set")
        text = (
            "Withdraw USDT (BEP20)\n\n"
            "Available balance counts only confirmed live credits.\n"
            "Payout Wallet:\n%s\n\n"
            "Minimum withdrawal is $0.10. Dry-run will not send USDT."
        ) % payout
        return text, {"inline_keyboard": [
            [{"text": "Change Wallet", "callback_data": "payout"}],
            [{"text": "Cancel", "callback_data": "back"}],
        ]}
    if data == "earnings":
        orders = db.orders(user["id"])
        text = "My Earnings & Withdrawals\n\nCompleted orders: %s\nMode: %s" % (len(orders), engine.mode())
        return text, back
    if data == "history":
        orders = db.orders(user["id"], 8)
        if not orders:
            return "Your Recent Orders\n\nNo orders yet.", back
        lines = ["Your Recent Orders", ""]
        for order in orders:
            lines.append("#%s %s %s" % (order["id"], order["status"], order["detail"]))
        return "\n".join(lines), back
    if data == "payout":
        return "Send the BSC payout address as a message. It must start with 0x.", back
    if data == "transfer":
        return (
            "Wallet-to-Wallet Transfer\n\n"
            "Transfers only between your own connected wallets.\n"
            "Open the Mini App to preview a transfer. Live send stays off in dry-run.",
            back,
        )
    if data == "stop":
        engine.request_stop()
        db.save_settings(user["id"], {"snipe_armed": False})
        db.meta_set("stopped:%s" % user["id"], "1")
        return "Emergency stop is on. Auto-snipe is disarmed. Open the Mini App to resume.", back
    if data in ("relay", "main", "sweep"):
        return (
            "This action opens a confirmation in the Mini App.\n"
            "Current mode: %s.\n"
            "Dry-run does not send a transaction."
        ) % engine.mode(), back
    return dashboard(user)

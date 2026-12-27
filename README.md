# Mint Relay

One Telegram bot and Mini App. This repo combines the earlier Mint Relay operator app with the Team Ghost Agent screens.

Telegram bot and Mini App for the operator's own Binance Agentic Wallets.

The Mini App reads YiBin on BNB Smart Chain from the sale contract published at [yibin.app/llms.txt](https://yibin.app/llms.txt):

- Sale: `0xd3dd079b361Ee790134c89A72451bF8EBcf0a551`
- Token: `0xA5ED4454479504891F49d61066D09D6ce16bdEBf`
- Chain ID: 56

Default mode is **dry-run**. The app reads live chain data and wallet eligibility, and it does not broadcast mint, sell, transfer, or withdrawal transactions.

## Run

```bash
npm install
pip install qrcode
python3 server/app.py
```

Open `http://127.0.0.1:8787`.

To run the Telegram bot, set `TELEGRAM_BOT_TOKEN` and `MINIAPP_URL` in the environment. Telegram Mini Apps need an HTTPS URL.

## Wallet connect

Connect uses the official `@binance/agentic-wallet` CLI:

1. The app creates a sign-in QR for that wallet slot.
2. The wallet owner scans it in the Binance App and confirms.
3. The owner types the 6-character pairing code into this app.

Only the wallet owner should scan a QR this app just created. Pairing codes are wallet credentials. This app never asks for a seed phrase or private key.

Developer Mode can be turned on only in the Binance App. Live minting also needs that switch, plus `EXECUTION_MODE=live`, and an explicit confirmation in the Mini App.

## What stays blocked until configured

- Live USDT payouts need a funded treasury. Dry-run records a blocked withdrawal and sends nothing.
- External USDT reward credits from the reference bot are not assumed. The ledger counts confirmed live credits only.
- Mystery Box opening and Arena Proof Hall were not shown in the reference video, so those screens say so instead of inventing rules.
- Profit Simulator stays locked unless the Telegram user is listed in `ADMIN_TELEGRAM_IDS`.

## GitHub Pages

`index.html` at the repo root is the Mini App shell. Pages can show the screen. Live balances, wallet connect, and relay need `python3 server/app.py` or the Telegram bot server, because Pages cannot run that backend.

The previous Mint Relay page remains at `legacy/mint-relay.html` for the old bot link. The merged app is the home page.

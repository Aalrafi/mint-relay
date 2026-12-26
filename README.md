# Mint Relay Mini App

Single-file Telegram Mini App UI for @mint_relay_bot. No fake data:
balances/wallets/history are $0 / 0 until connect + ledger backend;
project economics try live config fetch, else labelled snapshot.

## Deploy (GitHub Pages)
GitHub integration cannot create repositories (403, verified 2026-12-26).
Rafi creates empty **public** repo `mint-relay` under Aalrafi, then:
1. Push `index.html` to repo root (main branch).
2. Repo Settings → Pages → Deploy from branch `main` / root.
3. Verify https://aalrafi.github.io/mint-relay/ returns 200.
4. Set `"live": true` under `miniapp` in `~/workspace/mint-bot/config.json`
   and restart bot — ✨ Open Mini App button + chat menu button appear.

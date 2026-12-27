const tg = window.Telegram && window.Telegram.WebApp;
if (tg) { tg.ready(); tg.expand(); }

const I18N = {
  en: {
    home: "Home", wallets: "Wallets", payouts: "Payouts", arena: "Arena",
    withdraw: "Withdraw", snipe: "Snipe", settings: "Control Hub & Alerts",
    guide: "Quick Guide", language: "Language",
  },
  bn: {
    home: "হোম", wallets: "ওয়ালেট", payouts: "পেআউট", arena: "অ্যারেনা",
    withdraw: "উত্তোলন", snipe: "স্নাইপ", settings: "কন্ট্রোল হাব ও অ্যালার্ট",
    guide: "কুইক গাইড", language: "ভাষা",
  },
};

let S = null;
let page = "home";
let sub = "orders";
let arenaTab = "board";
let filter = "all";
let query = "";
let pollTimer = null;

function t(key) {
  const lang = (S && S.settings && S.settings.lang) || "en";
  return (I18N[lang] && I18N[lang][key]) || I18N.en[key] || key;
}
function $(id) { return document.getElementById(id); }
function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function money(n) {
  if (n == null || Number.isNaN(Number(n))) return "—";
  const v = Number(n);
  const cur = S && S.settings && S.settings.currency === "BNB" ? " BNB" : "";
  if (cur) return v.toFixed(4) + cur;
  return (v < 0 ? "-$" : "$") + Math.abs(v).toFixed(2);
}
function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("on");
  setTimeout(() => el.classList.remove("on"), 3200);
}
function apiUrl(path) {
  const clean = path.replace(/^\//, "");
  const dir = location.pathname.endsWith("/") ? location.pathname : location.pathname.replace(/[^/]+$/, "");
  const prefix = dir.includes("/web/") ? dir.replace(/web\/$/, "") : dir;
  return prefix + clean;
}
async function api(path, body) {
  const headers = { "Content-Type": "application/json" };
  if (tg && tg.initData) headers["X-Telegram-Init-Data"] = tg.initData;
  const res = await fetch(apiUrl(path), {
    method: body ? "POST" : "GET",
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.ok === false) throw new Error(data.error || "Request failed");
  return data;
}
function openSheet(html) {
  $("sheet").innerHTML = html;
  $("overlay").hidden = false;
}
function closeSheet() {
  $("overlay").hidden = true;
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}
$("sheet-x").onclick = closeSheet;
$("overlay").onclick = (e) => { if (e.target === $("overlay")) closeSheet(); };

async function load() {
  $("sync").querySelector("span").textContent = "Syncing...";
  S = await api("/api/state");
  document.body.classList.toggle("light", S.settings.theme === "light");
  $("currency").textContent = S.settings.currency === "BNB" ? "BNB" : "$ USD";
  $("sync").querySelector("span").textContent = S.preview ? "Local preview" : "Live";
  const banner = $("banner");
  if (S.mode !== "live") {
    banner.hidden = false;
    banner.className = "banner";
    banner.textContent = "Dry-run mode. Chain numbers are live reads. Mint, sell, transfer, and withdraw do not send transactions.";
  } else {
    banner.hidden = true;
    banner.textContent = "";
  }
  renderTabs();
  render();
}

function renderTabs() {
  $("tabs").innerHTML = `<div class="in">
    ${["home","wallets","payouts","arena"].map(id => `<button class="tab ${page===id?"on":""}" data-page="${id}">${t(id)}</button>`).join("")}
  </div>`;
  $("tabs").querySelectorAll(".tab").forEach(btn => btn.onclick = () => { page = btn.dataset.page; renderTabs(); render(); });
}

function render() {
  if (!S) return;
  if (page === "home") $("view").innerHTML = homeView();
  if (page === "wallets") $("view").innerHTML = walletsView();
  if (page === "payouts") $("view").innerHTML = payoutsView();
  if (page === "arena") $("view").innerHTML = arenaView();
  bind();
}

function homeView() {
  const o = S.offer || {};
  const low = (S.wallets || []).filter(w => w.low_gas).length;
  const quotes = S.quotes || [];
  const max = Math.max(...quotes.map(q => q.sell_bnb || 0), 0.000001);
  const bars = quotes.slice(-16).map(q => `<i style="height:${Math.max(8, (q.sell_bnb || 0) / max * 54)}px"></i>`).join("");
  return `
    <div class="card">
      <div class="row"><span class="badge">🥉 ${esc(S.rank)}</span><span class="muted">${S.runs} runs</span></div>
      <div class="big">${money(S.balance_usdt)}</div>
      <div class="muted">Earned: ${money(S.earned_usdt)} • ${S.runs} runs</div>
      <div class="muted">${esc(S.reward_note)}</div>
      <div class="row" style="margin-top:10px">
        <button class="btn green" id="go-withdraw">${t("withdraw")}</button>
        <button class="btn red" id="go-snipe">🎯 ${t("snipe")}</button>
      </div>
    </div>
    <div class="card">
      <div class="row"><b>YB</b><b>YiBin</b><span class="badge live">${o.live ? "LIVE NOW" : "NOT LIVE"} • ${o.supply_left_pct != null ? o.supply_left_pct.toFixed(1) : "—"}% left</span></div>
      <div class="muted">${esc(o.source || S.offer_error || "Chain read pending")}</div>
      <div class="grid">
        <div class="stat"><span class="muted">Mint / share</span><b>${o.mint_usdt != null ? money(o.mint_usdt) : (o.mint_bnb != null ? o.mint_bnb.toFixed(6) + " BNB" : "—")}</b></div>
        <div class="stat"><span class="muted">Est. sell</span><b>${o.sell_usdt != null ? money(o.sell_usdt) : (o.sell_bnb != null ? o.sell_bnb.toFixed(6) + " BNB" : "—")}</b></div>
        <div class="stat"><span class="muted">Supply Left</span><b>${o.supply_left_pct != null ? o.supply_left_pct.toFixed(1) + "%" : "—"}</b></div>
      </div>
      <div class="row" style="margin-top:10px;align-items:center">
        <b>PULSE</b><span class="badge">${esc(S.pulse)}</span>
        <button class="chip" id="sim">Sim</button>
      </div>
      <div class="chart">${bars || "<span class='muted'>Pulse fills in as quotes are read.</span>"}</div>
      <div class="muted">Est. net / share after mint vs sell quote: ${o.net_usdt != null ? money(o.net_usdt) : (o.sell_bnb != null && o.mint_bnb != null ? (o.sell_bnb - o.mint_bnb).toFixed(6) + " BNB" : "—")}</div>
      ${low ? `<p class="warn">🚨 Fund ≥ 0.01 BNB in 1 wallet <button class="chip" id="manage-link">Manage</button></p>` : ""}
      <div class="actions">
        <button class="btn" id="relay">⚡ Smart Relay • ${(S.wallets||[]).length} Wallets</button>
        <button class="btn orange" id="rush">🚀 Rush</button>
        <button class="btn ghost" id="mint1">🔨 #1 Mint</button>
        <button class="btn ghost" id="sell">🔥 Sell</button>
      </div>
      <div id="job"></div>
      <button class="btn ${S.stopped ? "green" : "red"}" id="estop">${S.stopped ? "Resume" : "Emergency Stop"}</button>
    </div>
    <div class="row">
      <button class="card" id="mystery" style="text-align:left"><b>🎁 Mystery Box</b><div class="muted">Opening rules were not shown in the reference.</div></button>
      <button class="card" id="fleet" style="text-align:left"><b>🚢 Fleet ${(S.wallets||[]).filter(w=>w.connected).length}/${(S.wallets||[]).length}</b><div class="muted">${S.vault_bnb.toFixed(4)} BNB</div></button>
    </div>`;
}

function walletsView() {
  const list = (S.wallets || []).filter(w => {
    const hay = `${w.handle||""} ${w.address||""} ${w.nickname||""}`.toLowerCase();
    if (query && !hay.includes(query)) return false;
    if (filter === "ready") return w.ready;
    if (filter === "funded") return w.funded;
    if (filter === "low") return w.low_gas;
    return true;
  });
  return `
    <div class="card">
      <div class="muted">VAULT VALUE</div>
      <div class="big">${S.vault_usd != null ? money(S.vault_usd) : "—"}</div>
      <div class="muted">${S.vault_bnb.toFixed(4)} BNB • FLEET ${S.wallets.filter(w=>w.connected).length}/${S.wallets.length}</div>
      <div class="muted">1 BNB = ${S.bnb_usdt != null ? "$" + Number(S.bnb_usdt).toFixed(2) : "—"}</div>
    </div>
    <div class="chips">
      <button class="btn" id="connect">➕ Connect</button>
      <button class="btn ghost" id="transfer">🔄 Transfer</button>
      <button class="btn ghost" id="split">🔀 Split BNB</button>
      <button class="btn ghost" id="sweep">🧹 Sweep #1</button>
      <button class="btn ghost" id="dust">🗑 Dust</button>
    </div>
    <input id="search" placeholder="Search wallet or 0x..." value="${esc(query)}">
    <div class="chips">
      ${[["all","All"],["ready","Ready"],["funded","Funded"],["low","Low Gas"]].map(([id,label]) => `<button class="chip ${filter===id?"on":""}" data-filter="${id}">${label}</button>`).join("")}
    </div>
    ${list.map(w => `<div class="wallet">
      <b>${w.is_main ? "★ " : ""}${esc(w.handle)}</b>
      <div class="muted">${esc(w.address || "Not signed in")}</div>
      <div>${Number(w.bnb||0).toFixed(4)} BNB ${w.low_gas ? "<span class='badge'>Low Gas</span>" : ""}</div>
      <div class="muted">${w.skip ? esc(w.skip) : "Ready"}</div>
      <div class="row" style="margin-top:8px">
        <button class="btn ghost" data-mint="${w.id}">🔨 Mint</button>
        <button class="btn ghost" data-manage="${w.id}">Manage</button>
      </div>
    </div>`).join("") || `<div class="card"><p class="note">No wallet matches this filter.</p></div>`}
    <div class="card"><div class="muted">Leftover scan</div>
      ${(S.wallets || []).map(w => {
        const l = w.leftover || {};
        return `<div class="kv"><span>${esc(w.handle)}${l.needs_sweep ? " · sweep" : ""}${l.low_gas ? " · low gas" : ""}</span><b>${Number(l.bnb || 0).toFixed(6)} BNB · ${Number(l.usdt || 0).toFixed(2)} USDT</b></div>`;
      }).join("") || `<div class="kv"><span>Connect a wallet to scan leftovers</span><b>—</b></div>`}
    </div>`;
}

function payoutsView() {
  const orders = S.orders || [];
  const pays = S.payouts || [];
  let body = "";
  if (sub === "orders") {
    body = orders.map(o => `<div class="wallet">
      <b>${esc(o.project)} #${o.id}</b>
      <div class="muted">${esc(o.status)} • ${esc(o.mode)} • ${esc(o.detail)}</div>
      <div>Net ${money(o.net_usdt)} • Fee ${money(o.fee_usdt)}</div>
      <div class="muted">${o.mint_tx ? `<a href="https://bscscan.com/tx/${esc(o.mint_tx)}" target="_blank" rel="noopener">Mint TX</a>` : "No mint tx"}
      ${o.sell_tx ? ` • <a href="https://bscscan.com/tx/${esc(o.sell_tx)}" target="_blank" rel="noopener">Sell TX</a>` : ""}</div>
    </div>`).join("") || `<p class="note">No orders yet.</p>`;
  } else if (sub === "pays") {
    body = pays.map(p => `<div class="kv"><span>#${p.id} ${esc(p.status)}</span><b>${money(p.amount_usdt)}</b></div>`).join("") || `<p class="note">No withdrawal requests yet.</p>`;
  } else {
    const days = [0,0,0,0,0,0,0];
    body = `<div class="chart">${days.map(v => `<i style="height:8px"></i>`).join("")}</div>
      <p class="note">7-day chart uses confirmed live credits only. Current window net ${money(S.earned_usdt - S.paid_usdt)}.</p>`;
  }
  return `
    <div class="card">
      <div class="muted">AVAILABLE TO WITHDRAW</div>
      <div class="big">${money(S.balance_usdt)}</div>
      <div class="muted">${esc(S.payout_masked)}</div>
      <div class="grid">
        <div class="stat"><span class="muted">Total Earned</span><b>${money(S.earned_usdt)}</b></div>
        <div class="stat"><span class="muted">Total Paid</span><b>${money(S.paid_usdt)}</b></div>
        <div class="stat"><span class="muted">Min Withdraw</span><b>${money(S.min_withdraw)}</b></div>
      </div>
      <div class="row" style="margin-top:10px">
        <button class="btn green" id="do-withdraw">Withdraw</button>
        <button class="btn" id="flex">Flex Card</button>
      </div>
    </div>
    <div class="chips">
      <button class="chip ${sub==="orders"?"on":""}" data-sub="orders">Orders</button>
      <button class="chip ${sub==="pays"?"on":""}" data-sub="pays">Payouts</button>
      <button class="chip ${sub==="stats"?"on":""}" data-sub="stats">Stats</button>
    </div>
    <div class="card">${body}</div>`;
}

function arenaView() {
  return `
    <div class="card">
      <b>${esc(S.user.name)}</b>
      <div class="muted">🥉 ${esc(S.rank)} • Lv ${S.level}</div>
      <div class="bar"><span style="width:${Math.min(100, S.runs / S.next_runs * 100)}%"></span></div>
      <div class="muted">${S.runs}/${S.next_runs} runs</div>
      <button class="btn" id="flex2">Flex</button>
    </div>
    <div class="chips">
      <button class="chip ${arenaTab==="board"?"on":""}" data-arena="board">Leaderboard</button>
      <button class="chip ${arenaTab==="proof"?"on":""}" data-arena="proof">Proof Hall</button>
    </div>
    <div class="card">${arenaTab === "proof"
      ? `<p class="note">Proof Hall is a tab in the reference. The video never opens it, so no proof records are invented.</p>`
      : `<p class="note">This board lists only users of this bot, ranked by confirmed live net. Other operators from the reference video are not copied in.</p>
         <div class="kv"><span>${esc(S.user.name)}</span><b>${money(S.earned_usdt)} • ${S.runs} runs</b></div>`}</div>`;
}

function bind() {
  const on = (id, fn) => { const el = $(id); if (el) el.onclick = fn; };
  on("go-withdraw", () => { page = "payouts"; renderTabs(); render(); });
  on("go-snipe", openSnipe);
  on("sim", openSim);
  on("relay", () => confirmRun("relay"));
  on("rush", openRush);
  on("mint1", () => confirmRun("main"));
  on("sell", () => confirmRun("sell"));
  on("estop", async () => {
    const d = await api(S.stopped ? "/api/resume" : "/api/stop", {});
    toast(d.message);
    load();
  });
  on("mystery", async () => { const d = await api("/api/mystery", {}); openSheet(`<h3>Mystery Box</h3><p class="note">${esc(d.message)}</p>`); });
  on("fleet", () => { page = "wallets"; renderTabs(); render(); });
  on("manage-link", () => { page = "wallets"; renderTabs(); render(); });
  on("connect", startConnect);
  on("transfer", openTransfer);
  on("split", () => openSheet(`<h3>Split BNB</h3><p class="note">Split moves BNB from #1 across your other connected wallets. ${S.mode === "live" ? "Live send still needs confirmation." : "Dry-run will only show this preview and will not send."}</p><button class="btn" id="split-go">Preview split</button>` ) || ($("split-go").onclick = () => toast(S.mode === "live" ? "Confirm each send in the wallet flow." : "Dry-run: no BNB was moved.")));
  on("sweep", () => openSheet(`<h3>Sweep BNB → #1</h3><p class="note">${S.mode === "live" ? "Live sweep sends from each wallet to #1 after confirmation." : "Dry-run: sweep is preview only. No BNB was moved."}</p>`));
  on("dust", () => {
    const dusty = (S.wallets || []).filter(w => w.bnb > 0 && w.bnb < 0.00003);
    openSheet(`<h3>Dust</h3><p class="note">${dusty.length} wallet(s) are under 0.00003 BNB. This scan is read-only.</p>` + dusty.map(w => `<div class="kv"><span>${esc(w.handle)}</span><b>${w.bnb}</b></div>`).join(""));
  });
  on("do-withdraw", openWithdraw);
  on("flex", openFlex);
  on("flex2", openFlex);
  const search = $("search");
  if (search) search.oninput = () => { query = search.value.toLowerCase(); render(); };
  document.querySelectorAll("[data-filter]").forEach(btn => btn.onclick = () => { filter = btn.dataset.filter; render(); });
  document.querySelectorAll("[data-sub]").forEach(btn => btn.onclick = () => { sub = btn.dataset.sub; render(); });
  document.querySelectorAll("[data-arena]").forEach(btn => btn.onclick = () => { arenaTab = btn.dataset.arena; render(); });
  document.querySelectorAll("[data-mint]").forEach(btn => btn.onclick = () => confirmRun("mint", [Number(btn.dataset.mint)]));
  document.querySelectorAll("[data-manage]").forEach(btn => btn.onclick = () => manage(Number(btn.dataset.manage)));
  paintJob();
}

function paintJob() {
  const box = $("job");
  if (!box || !S.job) return;
  const job = S.job;
  box.innerHTML = `<div class="bar"><span style="width:${job.pct || 0}%"></span></div>
    <div>${esc(job.label || "")}</div>
    <div class="muted">${esc(job.step || "")}</div>
    <button class="btn red" id="stop-run">Stop</button>
    <details><summary>Logs (${(job.logs||[]).length})</summary><pre class="note">${esc((job.logs||[]).join("\n"))}</pre></details>`;
  $("stop-run").onclick = async () => { await api("/api/stop", {}); toast("Stop requested"); load(); };
  if (job.alert) box.insertAdjacentHTML("afterbegin", `<p class="warn">${esc(job.alert)}</p>`);
  if (job.running) setTimeout(() => load().catch(() => {}), 1200);
}

async function confirmRun(kind, walletIds) {
  try {
    const preview = await api("/api/run", { kind, wallet_ids: walletIds || [], confirm: false });
    openSheet(`<h3>${esc(kind)}</h3>
      <p class="note">${esc(preview.message)}</p>
      <div class="kv"><span>Mode</span><b>${esc(preview.mode)}</b></div>
      <div class="kv"><span>Sale</span><b>${esc((preview.offer && preview.offer.sale) || "—")}</b></div>
      <div class="kv"><span>Mint BNB</span><b>${preview.offer && preview.offer.mint_bnb != null ? preview.offer.mint_bnb : "—"}</b></div>
      <div class="kv"><span>Eligible</span><b>${esc((preview.eligible || []).join(", ") || "none")}</b></div>
      ${(preview.blocked || []).map(b => `<p class="warn">${esc(b)}</p>`).join("")}
      <button class="btn" id="run-yes">Confirm</button>`);
    $("run-yes").onclick = async () => {
      try {
        await api("/api/run", { kind, wallet_ids: walletIds || [], confirm: true });
        closeSheet();
        toast(S.mode === "live" ? "Run requested" : "Dry-run requested. No transaction will be sent.");
        await load();
      } catch (e) { toast(e.message); }
    };
  } catch (e) { toast(e.message); }
}

function openSnipe() {
  const min = S.settings.snipe_min_profit || 0.25;
  openSheet(`<h3>Hands-Free Auto-Snipe</h3>
    <p class="note">Watches the live YiBin offer and starts a run only when the estimated net per share meets your minimum. Auto-snipe starts disarmed. Mode: ${esc(S.mode)}.</p>
    <label class="muted">Min Net Profit / Wallet (USDT)</label>
    <input id="snipe-min" value="${esc(min)}">
    <div class="chips">${[0.10,0.25,0.50,1].map(v => `<button class="chip" data-min="${v}">$${v.toFixed(2)}</button>`).join("")}</div>
    <button class="btn ghost" id="snipe-cancel">Cancel</button>
    <button class="btn" id="snipe-arm">${S.settings.snipe_armed ? "Disarm" : "Arm Snipe"}</button>`);
  document.querySelectorAll("[data-min]").forEach(btn => btn.onclick = () => { $("snipe-min").value = btn.dataset.min; });
  $("snipe-cancel").onclick = closeSheet;
  $("snipe-arm").onclick = async () => {
    const armed = !S.settings.snipe_armed;
    const minProfit = Number($("snipe-min").value);
    const first = await api("/api/snipe", { armed, min_profit: minProfit, confirm: !armed });
    if (first.needs_confirmation) {
      openSheet(`<h3>Arm Snipe?</h3><p class="note">${esc(first.message)}</p><button class="btn" id="snipe-yes">Arm Snipe</button>`);
      $("snipe-yes").onclick = async () => {
        await api("/api/snipe", { armed: true, min_profit: minProfit, confirm: true });
        closeSheet(); toast("Snipe armed"); load();
      };
      return;
    }
    closeSheet(); toast(armed ? "Snipe armed" : "Snipe disarmed"); load();
  };
}

function openRush() {
  const funded = (S.wallets || []).filter(w => w.funded).length;
  openSheet(`<h3>Parallel Multi-Wallet Rush</h3>
    <p class="note">Uses 2-4 funded wallets. YiBin's own docs say each mint is a separate transaction and the quote must be re-read before every mint.</p>
    <div class="kv"><span>Funded Ready</span><b>${funded} / ${(S.wallets||[]).length}</b></div>
    <div class="chips">${[2,3,4].map(n => `<button class="chip" data-lane="${n}">${n}x${n===4?" Max":""}</button>`).join("")}</div>
    <p class="note">Use Split BNB in Wallets first to fund 2-4 wallets.</p>
    <button class="btn orange" id="rush-go" ${funded < 2 ? "disabled" : ""}>Launch Parallel Rush</button>`);
  let lanes = 2;
  document.querySelectorAll("[data-lane]").forEach(btn => btn.onclick = () => {
    lanes = Number(btn.dataset.lane);
    document.querySelectorAll("[data-lane]").forEach(x => x.classList.remove("on"));
    btn.classList.add("on");
  });
  $("rush-go").onclick = () => confirmRun("rush");
  const go = $("rush-go");
  if (go) go.onclick = async () => {
    closeSheet();
    const preview = await api("/api/run", { kind: "rush", lanes, confirm: false });
    openSheet(`<h3>Confirm Rush</h3><p class="note">${esc(preview.message)}</p><button class="btn" id="rush-yes">Confirm</button>`);
    $("rush-yes").onclick = async () => {
      try { await api("/api/run", { kind: "rush", lanes, confirm: true }); closeSheet(); load(); }
      catch (e) { toast(e.message); }
    };
  };
}

async function openSim() {
  const d = await api("/api/sim", {});
  openSheet(`<h3>Profit Simulator • YiBin</h3><p class="note">${esc(d.message)}</p>
    ${d.admin_required ? "" : `<div class="kv"><span>Mint</span><b>${money(d.mint_usdt)}</b></div><div class="kv"><span>Sell quote</span><b>${money(d.sell_usdt)}</b></div><div class="kv"><span>Est. net</span><b>${money(d.net_usdt)}</b></div>`}`);
}

function manage(id) {
  const w = (S.wallets || []).find(x => x.id === id);
  if (!w) return;
  openSheet(`<h3>${esc(w.handle)}</h3>
    <p class="note">${esc(w.address || "Not signed in")}</p>
    <p class="note">Minted ${w.minted ?? "—"} / ${w.quota ?? "—"} • Dev Mode ${w.dev_mode == null ? "unknown" : (w.dev_mode ? "ON" : "OFF")}</p>
    <input id="nick" placeholder="Nickname" value="${esc(w.nickname || "")}">
    <button class="btn ghost" id="save-nick">Save nickname</button>
    <button class="btn ghost" id="make-main">Set #1</button>
    <button class="btn red" id="drop">Disconnect</button>`);
  $("save-nick").onclick = async () => { await api("/api/wallet/nickname", { id, nickname: $("nick").value }); closeSheet(); load(); };
  $("make-main").onclick = async () => { await api("/api/wallet/main", { id }); closeSheet(); load(); };
  $("drop").onclick = async () => { await api("/api/wallet/remove", { id }); closeSheet(); load(); };
}

async function startConnect() {
  openSheet(`<h3>Connect Wallet</h3><p class="note">Starting Binance Agentic Wallet sign-in…</p>`);
  try {
    const d = await api("/api/connect/start", {});
    openSheet(`<h3>Connect Wallet</h3>
      <img alt="QR" src="${d.qr_png}" style="width:220px;display:block;margin:12px auto;background:#fff;padding:8px;border-radius:12px">
      <p class="note">${esc(d.warning)}</p>
      <p class="note"><a href="${esc(d.url)}" target="_blank" rel="noopener">Open sign-in link</a></p>
      <div id="cn-status" class="note">Waiting for Binance App confirmation…</div>
      <input id="cn-code" maxlength="6" placeholder="Pairing code" disabled>
      <button class="btn" id="cn-submit" disabled>Connect</button>`);
    pollTimer = setInterval(async () => {
      const st = await api("/api/connect/status");
      const el = $("cn-status");
      if (!el) return;
      if (st.stage === "pairing") {
        el.textContent = "Enter the 6-character code from the Binance App.";
        $("cn-code").disabled = false;
        $("cn-submit").disabled = false;
      } else if (st.stage === "failed") {
        el.textContent = st.error || "Sign-in failed";
      } else if (st.stage === "done") {
        closeSheet(); toast("Wallet connected"); load();
      }
    }, 1500);
    $("cn-submit").onclick = async () => {
      try {
        await api("/api/connect/code", { code: $("cn-code").value });
        closeSheet(); toast("Wallet connected"); load();
      } catch (e) { toast(e.message); }
    };
  } catch (e) {
    openSheet(`<h3>Connect Wallet</h3><p class="warn">${esc(e.message)}</p>`);
  }
}

async function openTransfer() {
  const d = await api("/api/transfer/preview", { asset: "BNB" });
  openSheet(`<h3>Transfer</h3><p class="note">${esc(d.message)}</p>
    ${(d.wallets || []).map(w => `<div class="kv"><span>${esc(w.handle)}</span><b>${esc(w.address || "—")}</b></div>`).join("")}`);
}

function openWithdraw() {
  openSheet(`<h3>Withdraw USDT (BEP20)</h3>
    <p class="note">Available ${money(S.balance_usdt)}. Minimum ${money(S.min_withdraw)}. Payout ${esc(S.payout_masked)}.</p>
    <input id="wd-amt" placeholder="Amount">
    <input id="wd-addr" placeholder="Payout 0x address" value="${esc(S.payout || "")}">
    <button class="btn ghost" id="save-payout">Save payout wallet</button>
    <button class="btn" id="wd-go">Withdraw</button>
    <div id="wd-msg" class="note"></div>`);
  $("save-payout").onclick = async () => {
    try { await api("/api/payout", { address: $("wd-addr").value.trim() }); toast("Payout wallet saved"); load(); }
    catch (e) { toast(e.message); }
  };
  $("wd-go").onclick = async () => {
    try {
      const d = await api("/api/withdraw", { amount: Number($("wd-amt").value) });
      $("wd-msg").textContent = d.message;
    } catch (e) { $("wd-msg").textContent = e.message; }
  };
}

function openFlex() {
  openSheet(`<h3>Share Profit Flex Card</h3>
    <canvas id="flex-canvas" width="640" height="360"></canvas>
    <button class="btn" id="save-png">Save HD PNG</button>
    <button class="btn ghost" id="copy-cap">Copy Caption</button>`);
  const c = $("flex-canvas");
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#0c1224"; ctx.fillRect(0, 0, 640, 360);
  ctx.fillStyle = "#3dffb0"; ctx.font = "28px sans-serif";
  ctx.fillText("TOTAL NET PROFIT", 36, 70);
  ctx.font = "64px sans-serif";
  ctx.fillText(money(S.earned_usdt - S.paid_usdt), 36, 160);
  ctx.fillStyle = "#93a0c2"; ctx.font = "20px sans-serif";
  ctx.fillText("Confirmed live credits only • " + S.runs + " runs", 36, 210);
  ctx.fillText(S.mode === "live" ? "Live ledger" : "Dry-run ledger — not a payout", 36, 250);
  $("save-png").onclick = () => {
    const a = document.createElement("a");
    a.href = c.toDataURL("image/png");
    a.download = "team-ghost-flex.png";
    a.click();
  };
  $("copy-cap").onclick = async () => {
    const text = `Team Ghost net ${money(S.earned_usdt - S.paid_usdt)} from ${S.runs} confirmed runs.`;
    try { await navigator.clipboard.writeText(text); toast("Caption copied"); }
    catch { toast(text); }
  };
}

function openSettings() {
  const s = S.settings;
  const row = (key, title, hint) => `<label class="kv"><span>${title}<div class="muted">${hint}</div></span>
    <input type="checkbox" data-set="${key}" ${s[key] ? "checked" : ""} style="width:auto"></label>`;
  openSheet(`<h3>${t("settings")}</h3>
    <div class="kv"><span>${t("language")}</span>
      <span><button class="chip ${s.lang==="en"?"on":""}" data-lang="en">EN</button>
      <button class="chip ${s.lang==="bn"?"on":""}" data-lang="bn">বাংলা</button></span></div>
    ${row("offer_live", "Offer Live Alerts", "Instant notice on new launches")}
    ${row("offer_ended", "Offer Ended & Recap Card", "Recap when an offer closes")}
    ${row("red_packet", "Red Packet Alerts", "Notice on bonus drops")}
    ${row("hd_png", "HD Visual PNG Cards", "PNG receipts")}
    ${row("rebound_guard", "Smart Rebound Sell Guard", "Re-read the sell quote for up to 14s")}
    <button class="btn ghost" id="open-guide">${t("guide")}</button>
    <p class="note">Support: @teamghost360</p>`);
  document.querySelectorAll("[data-lang]").forEach(btn => btn.onclick = async () => {
    await api("/api/settings", { lang: btn.dataset.lang });
    await load(); openSettings();
  });
  document.querySelectorAll("[data-set]").forEach(box => box.onchange = async () => {
    await api("/api/settings", { [box.dataset.set]: box.checked });
    await load();
  });
  $("open-guide").onclick = () => openSheet(`<h3>Quick Start Guide</h3>
    <p class="note">1. Connect Binance Agent Wallets: Wallets → Connect, scan the QR, then enter the 6-character code from your own Binance App.</p>
    <p class="note">2. Keep Developer Mode on in the Binance App and leave a little BNB for gas.</p>
    <p class="note">3. Smart Relay and Rush show a confirmation first. This build stays in dry-run until live mode is explicitly enabled.</p>
    <button class="btn" id="got-it">Got It</button>`);
  const got = $("got-it");
  if (got) got.onclick = closeSheet;
}

$("settings").onclick = () => S && openSettings();
$("theme").onclick = async () => {
  if (!S) return;
  await api("/api/settings", { theme: S.settings.theme === "light" ? "dark" : "light" });
  load();
};
$("currency").onclick = async () => {
  if (!S) return;
  await api("/api/settings", { currency: S.settings.currency === "BNB" ? "USD" : "BNB" });
  load();
};

load().catch(err => {
  $("sync").querySelector("span").textContent = "Offline";
  $("view").innerHTML = `<div class="card"><p class="warn">${esc(err.message)}</p>
    <p class="note">This Mini App needs the Mint Relay server. GitHub Pages can show the screen, but balances and relay need the bot server.</p>
    <p class="note"><a href="legacy/mint-relay.html">Open the previous Mint Relay page</a></p></div>`;
});

const $ = id => document.getElementById(id);
const POLICIES = ["FCFS", "SJF", "ONCELIK", "RR"];
const SETTINGS = { isci_sayisi: [1, 1, 16], kuantum_ms: [5, 1, 999], baglam_ms: [1, 0, 999], yaslanma_ms: [10, 1, 9999] }; // adım, en az, en çok

let lang = localStorage.lang || (navigator.language.startsWith("tr") ? "tr" : "en");
let T = TEXTS[lang];
let samples = [], sampleId = null, input = null;   // input: {baslangic, talepler}
let set = {}, tab = "sim";
let sim = null, cmp = null, time = 0, playing = 0, shown = "";
let runs = [], liveBusy = false, liveLast = null;

const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const wants = r => esc(T.kinds[r.tur] ?? "") + esc(r.istek).replaceAll(" slot ", " ");
const roleName = r => T.roles[r] ?? r;
const statusText = r => r.durum === "TAMAM" ? T.state.TAMAM : (T.codes[r.kod] ?? r.kod);

function color(users, name) {
  const i = Object.keys(users).indexOf(name);
  return `background:var(--u${i < 0 || i > 7 ? 8 : i})`;   // sekizden sonrası gri, ad zaten yazıyor
}

async function call(path, body) {
  const r = await fetch(path, body && { method: "POST", body: JSON.stringify(body) });
  const data = await r.json();
  if (!r.ok) throw new Error(data.hata);
  return data;
}

function showError(e) {
  $("error").hidden = !e;
  if (e) $("error").textContent = `${T.problem}: ${e.message}`;
}

// ---------------------------------------------------------------- zaman çizelgesi

function axis(total) {
  const step = [5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000].find(s => total / s <= 12) ?? total;
  let html = "";
  for (let ms = 0; ms <= total; ms += step) html += `<span style="left:${ms / total * 100}%">${ms}</span>`;
  return `<div class="axis">${html}</div>`;
}

function piece(p, users, total, width) {
  const from = p.calisma_baslangic_ms, to = p.calisma_bitis_ms;
  const px = (to - from) / total * width, end = p.son_parca_mi, bad = end && p.durum === "RED";
  const mark = end ? `<i class="${bad ? "" : "good"}">${bad ? "✕" : "✓"}</i>` : "";
  const cls = ["piece", bad && "refused", px < 34 && "narrow", p.live && "live"].filter(Boolean).join(" ");
  const title = `${p.talep_no}. ${p.kullanici}, ${from}–${to} ms${end ? ", " + statusText(p) : ""}`;
  let html = `<div class="${cls}" data-no="${p.talep_no}" title="${esc(title)}" style="left:${from / total * 100}%;width:${(to - from) / total * 100}%;${color(users, p.kullanici)}">`
    + `${p.talep_no}${px > 78 ? `<span>${esc(p.kullanici)}</span>` : ""}${mark}</div>`;
  if (p.baglam_baslangic_ms != null)
    html += `<div class="switch" style="left:${p.baglam_baslangic_ms / total * 100}%;width:${(p.baglam_bitis_ms - p.baglam_baslangic_ms) / total * 100}%"></div>`;
  return html;
}

function lanes(count, pieces, users, total, box) {
  const width = Math.max(240, box.clientWidth - 92);
  let html = "";
  for (let w = 1; w <= count; w++)
    html += `<div class="lane"><span>${T.worker(w)}</span><div class="track">${pieces.filter(p => p.isci === w).map(p => piece(p, users, total, width)).join("")}</div></div>`;
  return html;
}

// ---------------------------------------------------------------- simülasyon

function withUsers(result) {
  const by = Object.fromEntries(result.talepler.map(r => [r.no, r.kullanici]));
  for (const p of result.cizelge) p.kullanici = by[p.talep_no];
  return result;
}

async function simulate() {
  stop();
  sim = withUsers(await call("/api/simulate", { ...input, ayar: set }));
  time = sim.ozet.toplam_sure_ms;
  drawSim();
}

function drawSim() {
  if (!sim) return;
  const total = sim.ozet.toplam_sure_ms, box = $("chart"), seen = {};
  const arrivals = sim.talepler.filter(r => r.varis_ms <= total).map(r => {
    const n = seen[r.varis_ms] = (seen[r.varis_ms] ?? -1) + 1;    // aynı anda gelenler yan yana
    return `<b title="${esc(r.kullanici)}, ${r.varis_ms} ms" style="left:calc(${r.varis_ms / total * 100}% + ${n * 19}px);${color(sim.kullanicilar, r.kullanici)}">${r.no}</b>`;
  });
  box.innerHTML = `<div class="arrivals">${arrivals.join("")}</div>` + lanes(sim.isci_sayisi, sim.cizelge, sim.kullanicilar, total, box)
    + axis(total) + `<div class="curtain"></div>`;
  $("summary").innerHTML = T.summary(sim.ozet);
  $("legend").innerHTML = `<span><u></u><b class="good">✓</b> ${T.legend[0]}</span><span><u class="r"></u><b class="bad">✕</b> ${T.legend[1]}</span><span><u class="s"></u>${T.legend[2]}</span>`;
  $("requestHead").innerHTML = T.head.map(h => `<th>${h}</th>`).join("");
  URL.revokeObjectURL($("download").href);
  $("download").href = URL.createObjectURL(new Blob([sim.jsonl + "\n"]));
  $("time").max = total;
  shown = "";
  drawTime();
}

function stateAt(r, t) {
  if (t >= r.bitis_ms) return [r.durum === "TAMAM" ? "good" : "bad", `${r.durum === "TAMAM" ? "✓" : "✕"} ${statusText(r)}`];
  if (t < r.varis_ms) return ["later", T.state.later];
  const p = sim.cizelge.find(p => p.talep_no === r.no && (p.baglam_baslangic_ms ?? p.calisma_baslangic_ms) <= t && t < p.calisma_bitis_ms);
  return p ? ["", T.state.running(p.isci)] : ["", T.state.waiting];
}

function drawTime() {
  const total = sim.ozet.toplam_sure_ms, t = Math.floor(time), curtain = $("chart").querySelector(".curtain");
  $("clock").value = `${t} ms`;
  $("time").value = t;
  curtain.style.left = `calc(var(--name) + (100% - var(--name)) * ${time / total})`;
  curtain.hidden = time >= total;

  const states = sim.talepler.map(r => stateAt(r, t));
  const event = sim.olaylar.findLast(e => e.zaman_ms <= t);
  const key = lang + (event?.zaman_ms ?? -1) + states.map(s => s[1]).join();
  if (key === shown) return;                          // bu iki olay arasında liste değişmez
  shown = key;
  $("requests").innerHTML = sim.talepler.map((r, i) => `<tr data-no="${r.no}" class="${states[i][0] === "later" ? "later" : ""}"><td class="n">${r.no}</td>`
    + `<td><span class="user" style="${color(sim.kullanicilar, r.kullanici)}">${esc(r.kullanici)}</span><span class="role">${esc(roleName(sim.kullanicilar[r.kullanici] ?? ""))}</span></td>`
    + `<td>${wants(r)}</td><td class="n">${r.varis_ms} ms</td><td class="n">${r.islem_ms} ms</td><td class="${states[i][0]}">${esc(states[i][1])}</td></tr>`).join("");
  $("queue").innerHTML = event?.hazir_kuyruk.map(q => `<li class="item" style="${color(sim.kullanicilar, q.kullanici)}">${q.no} ${esc(q.kullanici)} <small>${q.kalan_is_ms} ms</small></li>`).join("")
    || `<li>${T.emptyQueue}</li>`;
  $("slots").innerHTML = Object.entries((event ?? sim.olaylar[0]).slot_sahipleri).map(([name, slots]) => `<div><strong>${esc(name)}</strong><ul>`
    + Object.values(slots).map((o, i) => !event || !o ? `<li>${i + 1}</li>` : `<li class="taken" style="${color(sim.kullanicilar, o)}" title="${esc(o)}">${esc(o)}</li>`).join("") + `</ul></div>`).join("");
}

function stop() {
  cancelAnimationFrame(playing);
  playing = 0;
  $("play").textContent = T.play;
}

function play() {
  if (playing) return stop();
  const total = sim.ozet.toplam_sure_ms, speed = total / 11000;    // bütün çizelge on bir saniyede
  if (time >= total) time = 0;
  let last = performance.now();
  $("play").textContent = T.pause;
  const step = now => {
    time = Math.min(total, time + (now - last) * speed);
    last = now;
    drawTime();
    if (time >= total) stop(); else playing = requestAnimationFrame(step);
  };
  playing = requestAnimationFrame(step);
}

function focusRequest(no) {
  $("chart").classList.toggle("focus", no != null);
  for (const p of $("chart").querySelectorAll(".piece")) p.classList.toggle("same", p.dataset.no === no);
}

// ---------------------------------------------------------------- karşılaştırma

async function compare() {
  cmp = await call("/api/compare", { ...input, ayar: set });
  Object.values(cmp.politikalar).forEach(withUsers);
  drawCompare();
}

function drawCompare() {
  if (!cmp) return;
  const all = cmp.politikalar, box = $("compare");
  const total = Math.max(...POLICIES.map(p => all[p].ozet.toplam_sure_ms));
  const best = Math.min(...POLICIES.map(p => all[p].ozet.toplam_bekleme_ms));
  box.innerHTML = POLICIES.map(p => `<div class="cmp chart"><header><b>${T.policies[p][0]}</b><small>${T.compareRow(all[p].ozet)}</small>`
    + `<span class="wait ${all[p].ozet.toplam_bekleme_ms === best ? "good" : ""}">${T.waited(all[p].ozet.toplam_bekleme_ms)}</span></header>`
    + lanes(cmp.isci_sayisi, all[p].cizelge, cmp.kullanicilar, total, box) + `</div>`).join("") + `<div class="chart">${axis(total)}</div>`;

  const rows = all.FCFS.talepler.map((r, i) => [r, POLICIES.map(p => all[p].talepler[i])])
    .filter(([, rs]) => new Set(rs.map(r => r.durum + r.kod)).size > 1);
  $("diffNote").textContent = T.diffNote(rows.length);
  $("diffs").innerHTML = rows.length ? `<thead><tr><th></th><th>${T.head[1]}</th><th>${T.head[2]}</th>${POLICIES.map(p => `<th>${T.policies[p][0]}</th>`).join("")}</tr></thead><tbody>`
    + rows.map(([r, rs]) => `<tr><td class="n">${r.no}</td><td><span class="user" style="${color(cmp.kullanicilar, r.kullanici)}">${esc(r.kullanici)}</span></td><td>${wants(r)}</td>`
      + rs.map(x => `<td class="${x.durum === "TAMAM" ? "good" : "bad"}">${x.durum === "TAMAM" ? "✓" : "✕"} ${esc(statusText(x))}</td>`).join("") + `</tr>`).join("") + "</tbody>" : "";
}

// ---------------------------------------------------------------- gerçek iş parçacıkları

async function runLive() {
  liveBusy = true;
  drawLiveText();
  try {
    const slow = +$("slow").value;
    const { id } = await call("/api/live", { ...input, ayar: set, yavaslatma: slow });
    do {
      await new Promise(r => setTimeout(r, 70));
      liveLast = await call(`/api/live/${id}`);
      liveLast.tahmin = input.talepler.split("\n").filter(s => s.trim()).reduce((n, s) => n + JSON.parse(s).islem_ms, 0) * slow / liveLast.isci_sayisi * 1.15;
      drawLive();
    } while (!liveLast.bitti);
    runs = [...runs.slice(-4), liveLast];
  } finally {
    liveBusy = false;
    drawLiveText();
    drawRuns();
  }
}

function drawLive() {
  const box = $("liveChart"), n = liveLast?.isci_sayisi ?? set.isci_sayisi;
  const log = liveLast ? liveLast.gunluk.map(k => ({ ...k, talep_no: k.no, calisma_baslangic_ms: k.baslama_ms, calisma_bitis_ms: k.bitis_ms, son_parca_mi: true }))
    .concat(liveLast.calisan.map(k => ({ ...k, talep_no: k.no, calisma_baslangic_ms: k.baslama_ms, calisma_bitis_ms: Math.max(k.baslama_ms + 1, liveLast.gecen_ms), live: true }))) : [];
  const total = liveLast?.bitti ? Math.max(1, liveLast.sonuc.sure_ms) : Math.max(liveLast?.tahmin ?? 100, ...log.map(p => p.calisma_bitis_ms));
  box.innerHTML = lanes(n, log, liveLast?.kullanicilar ?? {}, total, box) + (liveLast ? axis(Math.round(total)) : "");
}

function drawLiveText() {
  $("run").disabled = liveBusy;
  $("run").textContent = liveBusy ? T.running : T.run(set.isci_sayisi);
  if (liveBusy) $("liveText").textContent = "";
  else $("liveText").innerHTML = liveLast?.sonuc ? T.liveDone(liveLast.sonuc) : T.liveIdle;
}

function drawRuns() {
  $("runs").parentElement.hidden = !runs.length;
  $("runs").innerHTML = runs.map((r, i) => `<li><span>${i + 1}.</span>` + r.gunluk.map(k => `<b class="${k.durum === "RED" ? "refused" : ""}" title="${esc(k.kullanici)}, ${esc(statusText(k))}" style="${color(r.kullanicilar, k.kullanici)}">${k.no}</b>`).join("") + `</li>`).join("");
}

// ---------------------------------------------------------------- ayarlar ve sayfa

async function refresh() {
  try {
    if (tab === "sim") await simulate();
    else if (tab === "cmp") await compare();
    else { drawLive(); drawLiveText(); drawRuns(); }
    showError(null);
  } catch (e) { showError(e); }
}

function drawSettings() {
  $("policyBox").hidden = tab !== "sim";
  $("policies").innerHTML = POLICIES.map(p => `<button role="radio" aria-checked="${p === set.politika}" data-policy="${p}">${T.policies[p][0]}</button>`).join("");
  $("policyText").textContent = T.policies[set.politika]?.[1] ?? "";
  const used = { isci_sayisi: true, kuantum_ms: tab === "cmp" || tab === "sim" && set.politika === "RR", baglam_ms: tab !== "live",
    yaslanma_ms: tab === "cmp" || tab === "sim" && set.politika === "ONCELIK" };
  $("steppers").innerHTML = Object.keys(SETTINGS).filter(k => used[k]).map(k => `<label class="stepper"><span>${T.settings[k]}${k === "isci_sayisi" ? "" : " (ms)"}</span>`
    + `<div><button type="button" data-step="-1" data-key="${k}" aria-label="−">−</button><input type="number" data-key="${k}" value="${set[k]}"><button type="button" data-step="1" data-key="${k}" aria-label="+">+</button></div></label>`).join("");
}

function setValue(key, value) {
  const [, min, max] = SETTINGS[key];
  set[key] = Math.min(max, Math.max(min, Math.round(value) || min));
  if (key === "isci_sayisi" && !liveBusy) liveLast = null;
  drawSettings();
  refresh();
}

function useInput(next, id) {
  const s = JSON.parse(next.baslangic);
  input = next;
  sampleId = id;
  set = { politika: s.politika ?? "FCFS", isci_sayisi: s.isci_sayisi ?? 1, kuantum_ms: s.kuantum_ms ?? 20, baglam_ms: s.baglam_ms ?? 0, yaslanma_ms: s.yaslanma_ms ?? 50 };
  runs = [];
  liveLast = null;
  drawAll();
}

function drawAll() {
  T = TEXTS[lang];
  document.documentElement.lang = lang;
  document.title = T.title;
  for (const e of document.querySelectorAll("[data-t]")) e.textContent = T[e.dataset.t];
  for (const b of document.querySelectorAll("[data-tab]")) b.setAttribute("aria-selected", b.dataset.tab === tab);
  for (const id of ["sim", "cmp", "live"]) $(id).hidden = id !== tab;
  $("lang").textContent = lang === "en" ? "TR" : "EN";
  $("play").textContent = T.play;
  $("scenario").innerHTML = samples.map(s => `<option value="${esc(s.id)}">${esc(T.samples[s.id] ?? s.id)}</option>`).join("") + (sampleId === "" ? `<option value="">${T.custom}</option>` : "");
  $("scenario").value = sampleId;
  const slow = $("slow").value || "20";
  $("slow").innerHTML = [1, 10, 20, 50].map(n => `<option value="${n}">${T.slowed(n)}</option>`).join("");
  $("slow").value = slow;
  drawSettings();
  refresh();
}

$("policies").onclick = e => { const p = e.target.dataset.policy; if (p) { set.politika = p; drawSettings(); $("policies").querySelector(`[data-policy=${p}]`).focus({ focusVisible: false }); refresh(); } };
$("steppers").onclick = e => { const { step, key } = e.target.dataset; if (step) { e.preventDefault(); setValue(key, set[key] + step * SETTINGS[key][0]); } };
$("steppers").onchange = e => setValue(e.target.dataset.key, +e.target.value);
document.querySelector(".tabs").onclick = e => { if (e.target.dataset.tab) { stop(); tab = e.target.dataset.tab; drawAll(); } };
$("scenario").onchange = e => { const s = samples.find(s => s.id === e.target.value); if (s) useInput(s, s.id); };
$("play").onclick = play;
$("time").oninput = e => { stop(); time = +e.target.value; drawTime(); };
$("requests").onmouseover = e => focusRequest(e.target.closest("tr")?.dataset.no);
$("requests").onmouseleave = () => focusRequest(null);
$("run").onclick = () => runLive().catch(showError);
$("lang").onclick = () => { lang = localStorage.lang = lang === "en" ? "tr" : "en"; drawAll(); };
$("theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true);
$("edit").onclick = () => { $("startText").value = input.baslangic; $("requestText").value = input.talepler; $("editError").hidden = true; $("editor").showModal(); };
for (const [file, text] of [["startInput", "startText"], ["requestInput", "requestText"]])
  $(file).onchange = async e => { if (e.target.files[0]) $(text).value = await e.target.files[0].text(); e.target.value = ""; };
$("apply").onclick = async () => {
  const next = { baslangic: $("startText").value, talepler: $("requestText").value };
  try {
    await call("/api/simulate", next);                 // önce denenir, hatalıysa ekrandaki senaryo bozulmaz
    $("editor").close();
    useInput(next, "");
  } catch (e) { $("editError").hidden = false; $("editError").textContent = `${T.problem}: ${e.message}`; }
};
addEventListener("resize", () => { if (tab === "sim") drawSim(); else if (tab === "cmp") drawCompare(); else drawLive(); });

function setTheme(name, save) {
  document.documentElement.dataset.theme = name;
  if (save) localStorage.theme = name;
}
setTheme(localStorage.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
call("/api/samples").then(list => { samples = list; useInput(list[0], list[0].id); }).catch(showError);

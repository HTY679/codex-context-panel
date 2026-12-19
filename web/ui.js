"use strict";
const $ = id => document.getElementById(id);
const sections = [
  ["goals","任务目标","还没有可显示的用户请求。",'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>'],
  ["files","已读文件","还没有识别到成功的文件读取记录。",'<path d="M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4"/>'],
  ["decisions","关键决策","暂未提取到明确的决策。",'<path d="M5 19v-4c0-4 3-6 6-6h8M15 5l4 4-4 4M5 5v1M5 9v1"/>'],
  ["done","已完成工作","尚未记录已完成的工作。",'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>'],
  ["todo","待完成工作","当前没有记录在案的待办。",'<rect x="3" y="3" width="18" height="18" rx="5"/><path d="M8 9h8m-8 6h5"/>']
];
const groups = new Map();
let latest, refreshing = false, toastTimer;
const full = n => Number.isFinite(n) ? n.toLocaleString("en-US") : "—";
const pretty = n => !Number.isFinite(n) ? "—" : n < 1000 ? full(n) :
  n < 1e6 ? +(n/1e3).toFixed(1)+"K" : +(n/1e6).toFixed(2)+"M";
const fmtTime = date => date.toLocaleTimeString("zh-CN",{hour12:false});
const element = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};
const displayModel = m => (m || "—").replace(/^gpt-(\d+(?:\.\d+)?)/i, "GPT-$1")
  .replace(/-(astra|codex|mini|nano|pro)\b/gi, (_,word) => " " + word[0].toUpperCase() + word.slice(1));

function updateAllLabel() {
  $("all").textContent = [...groups.values()].every(g => g.box.open) ? "全部收起" : "全部展开";
}
for (const [key,label,empty,paths] of sections) {
  const box = element("details","group");
  const summary = element("summary");
  // Only static bundled SVG geometry is parsed as markup. Log data always uses textContent.
  summary.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24">'+paths+'</svg>';
  const count = element("span","count","—");
  const source = element("span","source");
  const title = element("span","name",label);
  title.append(source);
  summary.append(title, count);
  summary.append(document.querySelector("#info .arrow").cloneNode(true));
  const list = element("ul","list");
  list.dataset.name = key;
  list.append(element("li","empty","正在读取…"));
  box.append(summary, list);
  box.open = key === "goals";
  groups.set(key, {box,count,list,source,empty});
  $("sections").append(box);
  box.addEventListener("toggle", updateAllLabel);
}
$("all").onclick = () => {
  const open = [...groups.values()].some(g => !g.box.open);
  for (const {box} of groups.values()) box.open = open;
  updateAllLabel();
};

function entries(d,key) {
  const curated = d.brief?.[key];
  const inferred = d[key] || [];
  if (!curated) return inferred;
  // A curated checklist describes this specific request. Older tasks may still be in the log.
  return curated;
}

function paint(d) {
  latest = d;
  $("copy").disabled = false;
  $("model").textContent = displayModel(d.model);
  $("model").title = d.model || "";
  const valid = Number.isFinite(d.used) && d.capacity > 0;
  const ratio = valid ? d.used / d.capacity : 0;
  const percentage = valid ? (ratio*100).toFixed(1)+"%" : "—";
  const left = valid ? Math.max(d.capacity - d.used,0) : null;
  $("pct").textContent = percentage;
  $("stats").dataset.level = ratio >= .9 ? "full" : ratio >= .75 ? "high" : "normal";
  $("fill").style.transform = "scaleX("+ Math.min(1,ratio) +")";
  if (valid) $("meter").setAttribute("aria-valuenow",Math.min(100,ratio*100).toFixed(1));
  else $("meter").removeAttribute("aria-valuenow");
  $("capacity").textContent = "窗口 " + pretty(d.capacity) + " tokens";
  for (const [id,n] of [["used",d.used],["left",left],["compact",d.compactions]]) {
    $(id).textContent = id === "compact" ? full(n) : pretty(n);
    $(id).title = full(n) + (id === "compact" ? " 次" : " tokens");
  }
  for (const [key,g] of groups) {
    const items = entries(d,key);
    const fingerprint = JSON.stringify([items,!!d.brief?.[key]]);
    if (fingerprint === g.fingerprint) continue;
    g.fingerprint = fingerprint;
    g.count.textContent = items.length;
    g.source.textContent = d.brief?.[key] ? "整理" : "";
    g.list.replaceChildren(...(items.length ? items.map(t => element("li","",t)) :
      [element("li","empty",g.empty)]));
  }
  $("exact").textContent = "已用 " + full(d.used) + "，剩余 " + full(left) + "，窗口上限 " + full(d.capacity) + " tokens。";
  const when = new Date(d.updated || NaN);
  $("time").textContent = Number.isNaN(+when) ? "还没有用量记录。" : "最近用量记录于 " + when.toLocaleString("zh-CN",{hour12:false}) + "。";
  $("bound").textContent = "仅查看当前绑定的本地对话（尾号 " + d.thread_suffix + "）。在其他对话中输入 $context-panel 可另开面板。";
  $("briefMeta").hidden = !d.brief_at;
  if (d.brief_at) $("briefMeta").textContent = "标注“整理”的条目由 Codex 在 " + new Date(d.brief_at*1000).toLocaleString("zh-CN",{hour12:false}) + " 根据本轮公开进展整理。它们是当时的快照，可用 $context-panel 更新。";
  status("ok","已同步 "+fmtTime(new Date()), (d.notes || []).join("。"));
}

function status(state, text, warning) {
  $("warn").textContent = warning || "";
  $("warn").hidden = !warning;
  $("live").dataset.state = state;
  $("liveText").textContent = text;
}

function notify(text) {
  clearTimeout(toastTimer);
  $("toast").textContent = text;
  $("toast").hidden = false;
  toastTimer = setTimeout(()=>{ $("toast").hidden = true; },2100);
}

async function refresh(manual=false) {
  if (refreshing) return;
  const secret = location.hash.slice(1);
  if (!/^[\w-]{43}$/.test(secret)) {
    status("error","未连接","请在目标对话输入 $context-panel，重新打开专属面板。");
    return;
  }
  refreshing = true;
  if (manual) $("refresh").classList.add("busy");
  try {
    const res = await fetch("/data",{method:"POST",cache:"no-store",credentials:"omit",
      headers:{"Authorization":"Bearer "+secret}, signal:AbortSignal.timeout(4600)});
    if (!res.ok) throw Error(String(res.status));
    paint(await res.json());
    if (manual) notify("已刷新");
  } catch(e) {
    status("error","连接中断",(latest ? "保留上次同步结果。" : "") +
      (e.message === "403" ? "面板链接已失效。" : "暂时无法读取会话，正在重试。") +
      "可在本对话输入 $context-panel 重新打开。");
  } finally {
    refreshing = false;
    $("refresh").classList.remove("busy");
  }
}
$("copy").onclick = async () => {
  if (!latest) return;
  const rows = ["上下文监控 · "+$("model").textContent, "占用 "+$("pct").textContent+"，"+$("exact").textContent,
    "压缩次数 "+full(latest.compactions), $("time").textContent];
  for (const [key,label] of sections) {
    const lines = entries(latest,key);
    if (lines.length) rows.push("",label,...lines.map(t => "· "+t));
  }
  try {
    await navigator.clipboard.writeText(rows.join("\n"));
    notify("摘要已复制");
  } catch {
    const box = element("textarea");
    box.value = rows.join("\n");
    document.body.append(box); box.select();
    const ok = document.execCommand("copy");
    box.remove();
    notify(ok ? "摘要已复制" : "请允许访问剪贴板后重试");
  }
};
$("refresh").onclick = () => refresh(true);
document.addEventListener("visibilitychange",()=>{ if (!document.hidden) refresh(); });
window.addEventListener("hashchange",()=>location.reload());
refresh();
setInterval(()=>{ if (!document.hidden) refresh(); },5000);

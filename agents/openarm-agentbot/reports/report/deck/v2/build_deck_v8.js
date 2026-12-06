// OpenArm＋O6 skill-system deck v8 (2026-12-04; + DexAgent / VABAR p.19–23) — built from v7 (2026-12-03; + PyRUA-Dex p.16–18) — built from v6 (2026-11-27; reordered, appendix, timeline), itself from v4 (2026-11-26; v3 + old p.9 residual RL expanded to p.9–12). Base: the 20261118 deck's theme/layouts. All flow charts are native,
// editable PowerPoint shapes (rounded boxes + freeform orthogonal connectors), not pictures. Run:
//   APPLY_THEME=<pptx skill>/scripts/apply_theme.js NODE_PATH=/tmp/deck_node/node_modules node v2/build_deck_v8.js <out.pptx>
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const JSZip = require("jszip");
const React = require("react");
const RDS = require("react-dom/server");
const sharp = require("sharp");
const FA = require("react-icons/fa6");
const { applyTheme } = require(process.env.APPLY_THEME || "./apply_theme.js");

const OA = path.resolve(__dirname, "../../..");  // agents/openarm-agentbot/reports
const V2 = path.join(OA, "report/deck/v2");
const P = (rel) => path.join(OA, rel);
const MD = (n) => path.join(V2, "media", n);
const OUT = process.argv[2] || "deck.pptx";

const THEME = {
  name: "OpenArm O6 Skill System",
  headFontFace: "Microsoft JhengHei", bodyFontFace: "Microsoft JhengHei",
  colors: { dk1: "1B2430", lt1: "FFFFFF", dk2: "2E3A48", lt2: "F1F4F2", accent1: "23784A", accent2: "2A63B8",
    accent3: "B4531F", accent4: "A3332B", accent5: "0E7C86", accent6: "8A6A00", hlink: "2A63B8", folHlink: "6D4C9F" },
};
const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "從示範與失敗到可驗證技能：OpenArm＋O6 技能系統";
pres.author = "OpenArm agent team";
const C = pres.SchemeColor;
const MUTED = "5A6472";
// kind -> [stroke, fill]
const KC = { skill: ["23784A", "E4F1E8"], vla: ["2A63B8", "E7EEF8"], llm: ["B4531F", "F8ECE3"], fail: ["A3332B", "F7E6E4"],
  gate: ["0E7C86", "E0F1F2"], plan: ["8A6A00", "F5EEDB"], base: ["5A6472", "FFFFFF"], dark: ["1B2430", "1B2430"] };

// ---------- links (footer references) ----------
const ART = (id) => `https://claude.ai/artifact/${id}`;
const LINK = {
  "GR00T 2": "https://research.nvidia.com/labs/gear/gr00t-2/", ASPIRE: "https://arxiv.org/abs/2607.00272",
  "PyRUA-Lean": "https://arxiv.org/abs/2610.01939", GaP: "https://arxiv.org/abs/2607.05369",
  ASL: "https://graph-robots.github.io/agentic-self-learning/", "Graph of Skills": "https://arxiv.org/abs/2604.05333",
  Recova: "https://arxiv.org/abs/2610.01178", "Code as Policies": "https://arxiv.org/abs/2209.07753",
  DAgger: "https://proceedings.mlr.press/v15/ross11a.html", DexAgent: "https://dexagent1.github.io/",
  V2D: "https://github.com/nvidia-isaac/video_to_data", ResFiT: "https://arxiv.org/abs/2509.19301",
  ResiP: "https://arxiv.org/abs/2407.16677", RESPRECT: "https://arxiv.org/abs/2401.14858",
  Auriga: "https://auriga.stelledge.com/", RAX: "https://robot-agent-exploration.com/", Pink: "https://github.com/pink-kinematics/pink",
  "M1 報告": ART("ExZjMPP2R8dBUMJwggwbmz"), "M2 報告": ART("GoF8gKxzVtCGCWpX3Xojnu"), "M3 報告": ART("LzdYDSpH3rpZmyKYdpPaZp"),
  "M4 報告": ART("1g5UdgsDK4nkuTcraMnsjg"), "M5 報告": ART("Bd99j1BZ6iju9jmxVNMcK9"), "進度總覽": ART("9nw63mnsehpAcyM9KUHbNd"),
  "Residual Policy Learning": "https://arxiv.org/abs/1812.06298", "Residual RL": "https://arxiv.org/abs/1812.03201",
  "Residual RL 導讀（程式在 rl_grasp/）": "https://claude.ai/artifact/LEmWSDFga8zSkAjdn5PZGH",
  DAPG: "https://arxiv.org/abs/1709.10087", "Asymmetric AC": "https://arxiv.org/abs/1710.06542", PPO: "https://arxiv.org/abs/1707.06347",
  "PyRUA-Dex 論文": "https://arxiv.org/abs/2611.33144", "PyRUA-Dex 專案頁": "https://vme0522.github.io/PyRUA-Dex/",
  "PyRUA-Lean（dex 分支）": "https://github.com/DAGroup-PKU/PyRUA-Lean/tree/dex", Bench2Dex: "https://arxiv.org/abs/2605.16257",
  cuRobo: "https://curobo.org/",
  "DexAgent 論文": "https://arxiv.org/abs/2609.35318", "DexAgent 專案頁": "https://dexagent1.github.io/", "DexAgent 程式碼": "https://github.com/dexagent1/DexAgent",
  "VABAR 論文": "https://arxiv.org/abs/2611.06881", "VABAR 專案頁": "https://berkeleyautomation.github.io/vabar-website/", "VABAR 程式碼": "https://github.com/BerkeleyAutomation/VABAR",
  "流程播放器": ART("Wnw258mjeKxqpHcZ3d1Rxb"), "抓取調姿報告": ART("5ThPp3P8PrLYbLMmgiyyRF"),
};

pres.defineSlideMaster({ title: "TITLE_DARK", background: { color: C.text1 }, objects: [
  { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.55, w: 6.9, h: 0.95, fontSize: 38, bold: true, color: C.background1, valign: "middle", align: "left", margin: 0 }, text: "" } },
  { placeholder: { options: { name: "body", type: "body", x: 0.6, y: 1.6, w: 6.8, h: 1.25, fontSize: 18, color: C.background2, valign: "top", align: "left", margin: 0 }, text: "" } }] });
pres.defineSlideMaster({ title: "CONTENT", background: { color: C.background1 }, objects: [
  { placeholder: { options: { name: "title", type: "title", x: 0.45, y: 0.2, w: 12.4, h: 0.62, fontSize: 26, bold: true, color: C.text1, valign: "middle", margin: 0, align: "left" }, text: "" } }],
  slideNumber: { x: 12.45, y: 7.1, w: 0.45, h: 0.28, fontSize: 11, color: "6B7480", align: "right" } });
pres.defineSlideMaster({ title: "CLOSE_DARK", background: { color: C.text1 }, objects: [
  { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.75, fontSize: 30, bold: true, color: C.background1, margin: 0, align: "left" }, text: "" } }] });

let N = 0;
const nm = (s) => `${s}-${++N}`;
const tw = (t, pt) => [...t].reduce((a, ch) => a + (ch.codePointAt(0) > 0x2e80 ? 1.0 : 0.62) * pt / 72, 0);
function box(s, x, y, w, h, o = {}) {
  const { fill = C.background2, tint = null, line = null, dash = null, radius = 0.08 } = o;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: radius, objectName: nm("box"),
    fill: tint ? { color: tint, transparency: 88 } : { color: fill },
    line: line ? { color: line, width: 1.1, dashType: dash || "solid" } : { color: fill, width: 0 } });
}
function text(s, t, x, y, w, h, o = {}) {
  s.addText(t, { x, y, w, h, isTextBox: true, margin: 0, fontSize: 14, color: C.text1, valign: "top", objectName: nm("txt"), ...o });
}
const B = (t, o = {}) => ({ text: t, options: { bold: true, ...o } });
const T = (t, o = {}) => ({ text: t, options: o });
// bulleted paragraphs: items = [string | [runs...]]; head = optional bold heading line
function bullets(s, items, x, y, w, h, o = {}) {
  const fs_ = o.fontSize || 14; const out = [];
  if (o.head) out.push({ text: o.head, options: { bold: true, fontSize: o.headSize || fs_ + 1, color: o.headColor || C.text1, breakLine: true, paraSpaceAfter: 3 } });
  items.forEach((it, i) => {
    const runs = typeof it === "string" ? [T(it)] : it;
    runs.forEach((r, j) => out.push({ text: r.text, options: { fontSize: fs_, color: o.color || C.text1, ...r.options,
      ...(j === 0 ? { bullet: { indent: 14 }, paraSpaceAfter: o.gap ?? 4 } : {}), ...(j === runs.length - 1 && i < items.length - 1 ? { breakLine: true } : {}) } }));
  });
  text(s, out, x, y, w, h, { valign: o.valign || "top" });
}
async function ibullets(s, Ic, col, head, items, x, y, w, h, o = {}) {
  const d = o.iconD || 0.32; await icon(s, Ic, x, y, d, col);
  text(s, head, x + d + 0.08, y, w - d - 0.08, d, { fontSize: o.headSize || 14, bold: true, color: col, valign: "middle" });
  bullets(s, items, x, y + d + 0.04, w, h - d - 0.04, { ...o, head: undefined });
}
function sub(s, t) { text(s, t, 0.45, 0.84, 12.4, 0.4, { fontSize: 15, color: C.text2, valign: "middle" }); }
function img(s, file, x, y, w, h, cap, capH = 0.3) {
  s.addImage({ path: file, x, y, w, h, objectName: nm("img") });
  if (cap) text(s, cap, x, y + h + 0.04, w, capH, { fontSize: 11, color: MUTED });
}
function vid(s, name, x, y, w, cap, h = null, capH = 0.42) {
  const hh = h || w * 0.75;
  s.addMedia({ type: "video", path: MD(name + ".mp4"), cover: "image/jpeg;base64," + fs.readFileSync(MD(name + ".jpg")).toString("base64"),
    x, y, w, h: hh, objectName: nm("video") });
  if (cap) text(s, cap, x, y + hh + 0.04, w, capH, { fontSize: 11, color: MUTED });
}
function refs(s, names) {
  const runs = [T("參考：", { color: "6B7480" })];
  names.forEach((n, i) => { runs.push(T(n, LINK[n] ? { hyperlink: { url: LINK[n], tooltip: LINK[n] }, color: THEME.colors.hlink } : { color: "6B7480" }));
    if (i < names.length - 1) runs.push(T("、", { color: "6B7480" })); });
  text(s, runs, 3.5, 7.1, 8.85, 0.28, { fontSize: 11, align: "right", valign: "middle" });
}
function pill(s, x, y, t, col, o = {}) {
  const fs_ = o.fontSize || 11; const w = tw(t, fs_) + 0.22; const h = o.h || 0.26;
  s.addText(t, { shape: pres.shapes.ROUNDED_RECTANGLE, x, y, w, h, rectRadius: h / 2, fill: { color: col }, line: { color: col, width: 0 },
    fontSize: fs_, bold: true, color: "FFFFFF", align: "center", valign: "middle", margin: 0, objectName: nm("tag") });
  return w;
}
function table(s, rows, x, y, w, colW, o = {}) {
  const fs_ = o.fontSize || 12;
  const body = rows.map((r, i) => r.map((c) => {
    const cell = (c && typeof c === "object" && !Array.isArray(c)) ? c : { text: c };
    const txt = Array.isArray(cell.text) ? cell.text : String(cell.text);
    return { text: txt, options: { bold: i === 0, color: i === 0 ? C.background1 : C.text1, fill: { color: i === 0 ? THEME.colors.dk2 : (i % 2 ? "FFFFFF" : "F1F4F2") },
      fontSize: fs_, valign: "middle", ...(cell.options || {}) } };
  }));
  s.addTable(body, { x, y, w, colW, border: { type: "solid", color: "D9DED6", pt: 0.5 }, margin: [2, 5, 2, 5], rowH: o.rowH || 0.32, objectName: nm("table") });
}
const chartText = { catAxisLabelColor: "4A5462", valAxisLabelColor: "4A5462", catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt",
  catAxisLabelFontSize: 12, valAxisLabelFontSize: 11, dataLabelFontFace: "+mn-lt", dataLabelFontSize: 12, dataLabelColor: "1B2430",
  legendFontFace: "+mn-lt", legendFontSize: 12, legendColor: "4A5462", titleFontFace: "+mn-lt", titleFontSize: 13, titleColor: "1B2430",
  valGridLine: { color: "E1E5E0", size: 0.5 }, catGridLine: { style: "none" } };

// ---------- native, editable diagram primitives ----------
function nb(s, x, y, w, h, title, subs = [], kind = "base", o = {}) {
  const [st, fi] = KC[kind]; const dark = kind === "dark"; const ss = Array.isArray(subs) ? subs : [subs];
  const runs = [{ text: title, options: { bold: true, fontSize: 12, color: dark ? "FFFFFF" : "1B2430", breakLine: ss.length > 0 } }];
  ss.forEach((t, i) => runs.push({ text: t, options: { fontSize: 10, color: dark ? "DDE3EA" : "3F4A57", breakLine: i < ss.length - 1 } }));
  s.addText(runs, { shape: pres.shapes.ROUNDED_RECTANGLE, x, y, w, h, rectRadius: 0.07, fill: { color: fi },
    line: { color: st, width: 1.25, dashType: o.dash ? "dash" : "solid" }, align: o.align || "center", valign: "middle", margin: 3, objectName: nm("node") });
  return { x, y, w, h, cx: x + w / 2, cy: y + h / 2, r: x + w, b: y + h };
}
function ne(s, pts, kind = "base", o = {}) {
  const [st] = KC[kind]; const R = o.r ?? 0.07;
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  let x0 = Math.min(...xs), y0 = Math.min(...ys), w = Math.max(...xs) - x0, h = Math.max(...ys) - y0;
  if (w < 0.02) { x0 -= 0.01; w = 0.02; } if (h < 0.02) { y0 -= 0.01; h = 0.02; }
  const Q = pts.map(([x, y]) => [x - x0, y - y0]); const sg = Math.sign;
  const out = [{ x: Q[0][0], y: Q[0][1] }];
  for (let i = 1; i < Q.length - 1; i++) {
    const [ax, ay] = Q[i - 1], [bx, by] = Q[i], [cx, cy] = Q[i + 1];
    const rr = Math.min(R, Math.hypot(bx - ax, by - ay) / 2, Math.hypot(cx - bx, cy - by) / 2);
    out.push({ x: bx - rr * sg(bx - ax), y: by - rr * sg(by - ay) });
    out.push({ x: bx + rr * sg(cx - bx), y: by + rr * sg(cy - by), curve: { type: "quadratic", x1: bx, y1: by } });
  }
  out.push({ x: Q[Q.length - 1][0], y: Q[Q.length - 1][1] });
  const line = { color: st, width: o.wd || 1.25, dashType: o.dash ? "dash" : "solid" };
  if (o.arrow !== false) line.endArrowType = "triangle";
  s.addShape(pres.shapes.CUSTOM_GEOMETRY, { x: x0, y: y0, w, h, points: out, fill: { type: "none" }, line, objectName: nm("edge") });
  if (o.label) {
    const [lx, ly] = o.lpos; const ls = 9; const lw = tw(o.label, ls) + 0.14;
    s.addText(o.label, { x: lx - lw / 2, y: ly - 0.13, w: lw, h: 0.26, fontSize: ls, bold: true, color: st, fill: { color: "FFFFFF" },
      align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: nm("elabel") });
  }
}
function legend(s, x, y, items, fs_ = 11) {
  let cx = x;
  items.forEach(([kind, dash, t]) => {
    s.addShape(pres.shapes.LINE, { x: cx, y, w: 0.34, h: 0, line: { color: KC[kind][0], width: 1.75, dashType: dash ? "dash" : "solid" }, objectName: nm("leg") });
    const w = tw(t, fs_) + 0.2; text(s, t, cx + 0.4, y - 0.12, w, 0.24, { fontSize: fs_, color: "4A5562", valign: "middle" });
    cx += 0.55 + w;
  });
}
async function iconPng(Comp, color = "FFFFFF") {
  const svg = RDS.renderToStaticMarkup(React.createElement(Comp, { color: "#" + color, size: 256 }));
  return "image/png;base64," + (await sharp(Buffer.from(svg)).png().toBuffer()).toString("base64");
}
async function icon(s, Comp, x, y, d, col) {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: col }, line: { color: col, width: 0 }, objectName: nm("iconbg") });
  const p = d * 0.22; s.addImage({ data: await iconPng(Comp), x: x + p, y: y + p, w: d - 2 * p, h: d - 2 * p, objectName: nm("icon") });
}
// math runs: italic symbol with optional sub/superscript
const MI = (t, o = {}) => ({ text: t, options: { italic: true, fontFace: "Cambria Math", ...o } });
const SB = (t) => ({ text: t, options: { subscript: true, fontFace: "Cambria Math" } });
const SP = (t) => ({ text: t, options: { superscript: true, fontFace: "Cambria Math" } });


// formula PNG at natural 18 pt size (260 dpi) unless a width is given; height follows the aspect ratio
function pngWH(f) { const b = fs.readFileSync(f); return [b.readUInt32BE(16), b.readUInt32BE(20)]; }
// alt text carries the LaTeX source
const TEX = { ...JSON.parse(fs.readFileSync(MD("formulas_tex.json"), "utf8")), ...JSON.parse(fs.readFileSync(MD("formulas_tex_pyrua.json"), "utf8")), ...JSON.parse(fs.readFileSync(MD("formulas_tex_v8.json"), "utf8")) };
// formulas are TeX-typeset by make_formulas_tex.js (MathJax); shown at 15 pt (beside 14 pt body text), shrunk only to fit maxW; returns bottom y
function fimg(s, name, x, y, maxW = 99, pt = 15) { const f = MD(name + ".png"); const [pw, ph] = pngWH(f); const ww = Math.min(pw / 260 * pt / 18, maxW);
  const hh = ww * ph / pw; s.addImage({ path: f, x, y, w: ww, h: hh, objectName: "formula_" + name, altText: "LaTeX: " + TEX[name] }); return y + hh; }
// R2 training success rate per iteration (runs/rrl/r2_perceived/iterations.jsonl)
const R2_CURVE = [0.778, 0.75, 0.757, 0.66, 0.59, 0.653, 0.66, 0.556, 0.611, 0.576, 0.451, 0.583, 0.528, 0.562, 0.646, 0.542, 0.569, 0.576, 0.535, 0.618, 0.604, 0.625, 0.66, 0.681, 0.618, 0.535, 0.611, 0.667, 0.757, 0.639, 0.729, 0.757, 0.708, 0.75, 0.722, 0.771, 0.736, 0.792, 0.736, 0.722, 0.75, 0.715, 0.715, 0.75, 0.764, 0.819, 0.778, 0.778, 0.792, 0.785, 0.75, 0.826, 0.819, 0.826, 0.854, 0.84, 0.868, 0.819, 0.819, 0.889, 0.882, 0.854, 0.847, 0.84, 0.861, 0.903, 0.861, 0.854, 0.889, 0.833, 0.833, 0.868, 0.854, 0.826, 0.861, 0.847, 0.861, 0.854, 0.861, 0.875, 0.882, 0.889, 0.861, 0.875, 0.889, 0.903, 0.875, 0.903, 0.917, 0.944, 0.833, 0.903, 0.903, 0.91, 0.882, 0.917, 0.896, 0.944, 0.854, 0.91];

async function main() {
// ===== 1. Title =====
{
  const s = pres.addSlide({ masterName: "TITLE_DARK" });
  s.addText("從示範與失敗到可驗證技能", { placeholder: "title" });
  s.addText("OpenArm＋LinkerHand O6 倒水任務：技能負責移動、VLA 負責接觸、LLM 只在必要時出現；每一次修改都要通過檢查與准入才部署", { placeholder: "body" });
  text(s, "Isaac Sim 5.1 · 領域隨機化（DR）開 · GR00T N1.7 · ZED 2i＋SAM3", 0.6, 2.95, 6.8, 0.32, { fontSize: 14, color: "AEB8C4" });
  const st = [["50／50", "部署版流程 v3 完成倒水", "50 個沒用過的 seed（4250–4299）", "6FC495"],
    ["0 次", "接近時撞倒杯子", "36 個高難度擺放（杯 yaw 39–45°）；修正前 3 次", "6FC495"],
    ["16 → 28", "抓取通過（／30）", "杯位估計偏 10 mm：原抓法 → Residual RL", "E99A6A"],
    ["3 次", "LLM 提案到通過檢查", "第 3 次通過離線 gate；模擬准入後部署", "E99A6A"]];
  st.forEach(([v, l, c, col], i) => { const x = 0.6 + (i % 2) * 3.5, y = 3.55 + Math.floor(i / 2) * 1.45;
    box(s, x, y, 3.3, 1.3, { fill: "26313F" });
    text(s, v, x + 0.18, y + 0.1, 3.0, 0.52, { fontSize: 28, bold: true, color: col, fontFace: "Arial", valign: "middle" });
    text(s, [B(l, { fontSize: 14, color: "FFFFFF", breakLine: true }), T(c, { fontSize: 11, color: "AEB8C4" })], x + 0.18, y + 0.64, 3.0, 0.6); });
  text(s, "分工的依據：本案 P3 對照實驗（全技能／全 VLA／混合式，見 p.26）與研究附件的 L0–L5「最少必要介入」原則；相近做法有 PyRUA-Lean、GR00T 2 的 System 2，不是照單一論文的架構。",
    0.6, 6.5, 6.8, 0.65, { fontSize: 11, color: "AEB8C4" });
  // right: stage grid (which stage is skill / VLA / check)
  const cells = [["技能", "從上方接近杯", "s4252_0.jpg", "skill"], ["VLA", "近端抓起", "s4252_1.jpg", "vla"], ["VLA", "放到杯墊", "s4252_2.jpg", "vla"],
    ["檢查", "G5 拒絕（偏 18.5）", "s4252_3.jpg", "fail"], ["技能", "復原：residual 抓取", "s4252_4.jpg", "skill"], ["技能", "量測後重放：2.7 mm", "s4252_5.jpg", "skill"],
    ["技能", "G5 通過 → 右手倒水", "s4252_6.jpg", "skill"]];
  text(s, "部署流程 v3 的一集（seed 4252）：每一段由誰負責", 7.75, 0.3, 5.1, 0.3, { fontSize: 14, bold: true, color: "FFFFFF" });
  cells.forEach(([k, t, f, kind], i) => { const x = 7.75 + (i % 2) * 2.62, y = 0.72 + Math.floor(i / 2) * 1.6;
    s.addImage({ path: MD(f), x, y, w: 2.45, h: 1.025, objectName: nm("frame") });
    const pw = pill(s, x, y + 1.1, `${i + 1} ${k}`, KC[kind][0]);
    text(s, t, x + pw + 0.08, y + 1.08, 2.45 - pw - 0.08, 0.32, { fontSize: 12, color: "FFFFFF", valign: "middle" }); });
  const x8 = 7.75 + 2.62, y8 = 0.72 + 3 * 1.6;
  box(s, x8, y8, 2.45, 1.4, { fill: "26313F" });
  bullets(s, [[B("技能", { color: "6FC495" }), T("：長距移動、搬運、倒水")], [B("VLA", { color: "8FB4EA" }), T("：最後幾公分的抓與放")],
    [B("檢查器", { color: "E99A6A" }), T("：每段結束時判斷")], [B("LLM", { color: "E99A6A" }), T("：這一集 0 次")], [B("搬運", { color: "6FC495" }), T("：也由技能負責")]], x8 + 0.1, y8 + 0.08, 2.3, 1.26,
    { fontSize: 12, color: "FFFFFF", gap: 1 });
  s.addNotes("一句話：用少量示範與模擬做出可靠技能；執行時以最少 LLM 呼叫完成任務；失敗會被診斷成可驗證的修改（技能版本或執行圖版本），通過准入才部署。\n左下四個數字：①部署流程 v3 在 50 個沒用過的 seed 全部完成；②修正接近路徑後，36 個高難度擺放 0 次撞杯（修正前 4111 倒、4180 推、4151 回 idle 時倒）；③抓取在 10 mm 感知誤差下從 16 提升到 28（／30）；④LLM 第 3 次提案通過離線 gate，模擬准入後部署為 v3。\n分工依據：P3 實驗（全技能 10 mm 誤差 21／50、全 VLA 41／50、混合式 48／50）與研究附件的 L0–L5 最少介入原則。PyRUA-Lean（技能＋VLA＋檢查在 Python cell 中組合）與 GR00T 2 System 2 是相近做法，但本案的分工是自己的實驗結果。");
}

// ===== 2. Research questions → approach → admission gates =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("研究問題 → 做法 → 准入關卡", { placeholder: "title" });
  sub(s, "上半：兩個研究問題與對應做法（一集裡誰負責哪一段見 p.4）；下半：任何一層換新版本前的 5 道關卡");
  const rq = [[FA.FaHand, "RQ1 跨手型", "人手與 O6 的尺寸、自由度、接觸面都不同：示範只能當先驗，O6 要有自己的接觸策略",
    "做法：接觸段交給 VLA，抓取再用 Residual RL 補強；每段結束由檢查器驗收"],
    [FA.FaCoins, "RQ2 取得成本", "最小化「新任務 → 可重用 O6 能力」的 token、模擬與人力總成本",
    "做法：token 與算力只花在 Stage 1 找技能、修失敗；凍結後執行，正常 0 token"]];
  for (const [i, [Ic, t, d, a]] of rq.entries()) { const x = 0.45 + i * 6.3; box(s, x, 1.38, 6.1, 1.98, { fill: C.background2 });
    await icon(s, Ic, x + 0.15, 1.5, 0.46, THEME.colors.dk2);
    text(s, t, x + 0.74, 1.5, 5.2, 0.46, { fontSize: 16, bold: true, valign: "middle" });
    text(s, d, x + 0.18, 2.04, 5.75, 0.66, { fontSize: 14, color: C.text2 });
    s.addShape(pres.shapes.LINE, { x: x + 0.18, y: 2.74, w: 5.74, h: 0, line: { color: "CBD3CC", width: 0.75 }, objectName: nm("rule") });
    text(s, a, x + 0.18, 2.8, 5.75, 0.5, { fontSize: 14, bold: true, color: THEME.colors.accent1, valign: "middle" }); }
  text(s, "任何一層換新版本（新技能、新技能版本、新執行圖）→ 先過 5 道關卡；每道關卡都來自一次真實的失敗", 0.45, 3.58, 12.4, 0.32, { fontSize: 15, bold: true });
  const gates = [[FA.FaMagnifyingGlass, "① 檢查器", "先證明抓得到假成功", "只看手高會把推倒的杯判成抓起：判 4／10，實際 0／10"],
    [FA.FaChartColumn, "② 基準", "固定 seed × 0／3／10 mm 誤差", "同一組條件才能比版本；R0 重現原結果 ±1 seed"],
    [FA.FaDice, "③ 新 seed", "沒用過的 seed ≥ 90% 才算", "調參 seed 上 18／20 的技能，新 seed 只剩 25／30"],
    [FA.FaBook, "④ 登錄", "記版本、證據、耦合", "換抓法 R2，放置沒改卻 44 → 34／50"],
    [FA.FaArrowsRotate, "⑤ 影響重跑", "列出要重驗的組合再跑", "M4、M5 各重跑 2 組 × 50 集才准入"]];
  for (const [i, [Ic, t, r, e]] of gates.entries()) { const x = 0.45 + i * 2.52;
    box(s, x, 4.02, 2.3, 2.6, { tint: THEME.colors.accent5, line: THEME.colors.accent5 }); await icon(s, Ic, x + 0.12, 4.12, 0.46, THEME.colors.accent5);
    text(s, t, x + 0.64, 4.12, 1.64, 0.46, { fontSize: 15, bold: true, color: THEME.colors.accent5, valign: "middle" });
    text(s, r, x + 0.14, 4.68, 2.05, 0.7, { fontSize: 15, bold: true });
    s.addShape(pres.shapes.LINE, { x: x + 0.14, y: 5.45, w: 2.02, h: 0, line: { color: "B8D6D9", width: 0.75 }, objectName: nm("rule") });
    text(s, [T("由來：", { bold: true, color: THEME.colors.accent5 }), T(e)], x + 0.14, 5.52, 2.05, 1.05, { fontSize: 13, color: C.text2 });
    if (i < 4) ne(s, [[x + 2.3, 5.3], [x + 2.52, 5.3]], "gate"); }
  refs(s, ["GR00T 2", "ASPIRE", "PyRUA-Lean"]);
  s.addNotes("上半：兩個研究問題各自對應的做法；做法的細節（一集倒水裡技能、VLA、檢查器、復原庫、LLM 各負責哪一段）在下一頁的泳道圖。\n下半不是再講 verifier，而是「換版本前的准入流程」：任何一層要換新版本，都要依序通過 5 道關卡，每道關卡都對應一次真實發生過的失敗。Stage 1＝花 token／算力找出技能或修正；Stage 2＝凍結後執行，正常 0 token。准入一律在 DR 開、GUI 錄影、沒用過的 seed 上量。");
}

// ===== v6-3. Development timeline + codes (native) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("開發時間軸：前期研究 → 里程碑 M1–M5 → 規劃 M6–M9", { placeholder: "title" });
  sub(s, "Residual RL 是 M1 之前的前期研究（P4c），不屬於任何里程碑；它的 R2 抓取在 M1 起成為評測與復原用的兩種抓法之一");
  const lab = (t, y, col) => text(s, t, 0.45, y, 8.0, 0.28, { fontSize: 13, bold: true, color: col, valign: "middle" });
  lab("前期研究（2026-11-09～11-20）：先找出可行的分工與抓法", 1.3, MUTED);
  const pre = [["P0–P1 技能調參", ["11-09～12", "Codex 試錯調常數、蒸餾"], "skill"],
    ["P2 感知", ["11-12", "ZED 2i＋SAM3 取代真值"], "llm"],
    ["P3 混合分工", ["11-12～13", "技能＋VLA 對照 → 附錄 A"], "vla"],
    ["P4／P4b 復原與抓取", ["11-13～14", "復原庫、6-DoF 搖晃基準"], "fail"],
    ["P4c Residual RL", ["11-15～18", "R0–R2c → 附錄 B"], "vla"],
    ["R3 放置復原", ["11-16～20", "R2 接進復原、修正"], "skill"]];
  const pb = pre.map(([t, d, k], i) => { const x = 0.45 + i * 2.08; const b = nb(s, x, 1.65, 1.95, 0.82, t, d, k);
    if (i) ne(s, [[x - 0.13, 2.06], [x, 2.06]], "base"); return b; });
  lab("里程碑 M1–M5（11-20～11-23，已完成）：把找到的做法變成可部署、可驗證", 2.95, THEME.colors.accent5);
  const ms = [["M1 閉迴路品質", ["11-20～22", "R3-F/G 修正併入；判斷不讀真值"], "gate"],
    ["M2 技能登錄", ["11-22", "版本・證據・耦合・impact"], "gate"],
    ["M3 可部署執行圖", ["11-22", "流程變成 JSON → 附錄 C"], "gate"],
    ["M4 接近路徑防撞杯", ["11-23", "人工改圖 → v2"], "gate"],
    ["M5 失敗證據改圖", ["11-23", "LLM 提案 → v3（部署中）"], "llm"]];
  const mb = ms.map(([t, d, k], i) => { const x = 0.45 + i * 2.5; const b = nb(s, x, 3.3, 2.3, 0.82, t, d, k);
    if (i) ne(s, [[x - 0.2, 3.71], [x, 3.71]], "gate"); return b; });
  ne(s, [[pb[5].cx, pb[5].b], [pb[5].cx, 2.72], [mb[0].cx + 0.5, 2.72], [mb[0].cx + 0.5, mb[0].y]], "skill",
    { label: "R3-F/G 修正與 R2 抓取帶進 M1", lpos: [9.2, 2.72] });
  lab("規劃 M6–M9：沿用 M1–M5 的准入路（p.14）", 4.33, "8A6A00");
  ["M6 示範 → 技能", "M7 人類修正 → 技能", "M8 RL 規模擴充", "M9 實機 residual 微調"].forEach((t, i) =>
    nb(s, 0.45 + i * 3.12, 4.65, 2.95, 0.45, t, [], "plan", { dash: true }));
  const C1 = [["編號", "意思", "見"],
    ["P0–P4c", "M1 之前的前期研究階段", "附錄 A、B"],
    ["R0–R2c", "Residual RL 版本：R0 原抓法、R1 真值上限、R2 可部署、R2b／R2c 加杯姿權重", "附錄 B"],
    ["R3-A～G", "把 R2 接進放置復原的修正；R3-F／G 在 M1 驗收", "p.9"],
    ["M1–M9", "開發里程碑：M1–M5 完成，M6–M9 規劃", "p.8–14"]];
  const C2 = [["編號", "意思", "見"],
    ["SOP ①–⑧", "一個技能從來源到登記的 8 步，每個里程碑共用", "p.7"],
    ["G1／G3／G5", "檢查器：持杯、直立、放好（只讀感知與本體感覺）", "p.4／10"],
    ["L0–L5", "執行時遇到失敗的升級層級，成本由低到高", "p.6"],
    ["A1／A2／B1／B2", "舊版沿用的研究附件編號，v6 已改成文字名稱", "—"]];
  table(s, C1, 0.45, 5.3, 6.1, [1.05, 3.95, 1.1], { fontSize: 11, rowH: 0.3 });
  table(s, C2, 6.75, 5.3, 6.1, [1.3, 3.65, 1.15], { fontSize: 11, rowH: 0.3 });
  s.addNotes("這頁回答「先做 Residual RL 還是先做 M1–M5」：時間上 P0–P4c（含 Residual RL R0–R2c）與 R3 都在 M1 之前，是找出可行分工與抓法的前期研究；M1 從 11-20 開始，把 R3-F/G 的修正與 R2 抓取一起放進新 seed 驗收，並把判斷改成不讀模擬真值。M2–M5 依序做登錄、執行圖、人工改圖、LLM 改圖。技能生產 SOP 不屬於單一里程碑，是每個里程碑准入技能時共用的流程。");
}

// ===== 3. Division of labour inside one episode (swimlane, native) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("三層分工：一集倒水裡誰負責哪一段", { placeholder: "title" });
  sub(s, "部署中的執行圖 v3 · 實線框＝每集都會走；虛線框＝只在失敗或離線時出現 · 灰色箭頭＝正常路徑");
  const X0 = 2.35, CW = 1.5, LH = 0.62, LY = (k) => 1.66 + k * 0.7;
  ["接近", "抓", "搬運", "放", "收手", "倒水判定", "倒水"].forEach((t, i) =>
    text(s, t, X0 + i * CW, 1.32, CW, 0.28, { fontSize: 12, bold: true, color: MUTED, align: "center", valign: "middle" }));
  const lanes = [[FA.FaGears, "Skill", "skill"], [FA.FaRobot, "VLA / WAM", "vla"], [FA.FaClipboardCheck, "Verifier", "gate"],
    [FA.FaKitMedical, "Recovery skill library", "fail"], [FA.FaComments, "LLM agent", "llm"]];
  for (const [k, [Ic, t, kind]] of lanes.entries()) { const y = LY(k);
    box(s, 0.45, y, 12.4, LH, { fill: C.background2 });
    await icon(s, Ic, 0.55, y + (LH - 0.32) / 2, 0.32, KC[kind][0]);
    text(s, t, 0.95, y, 1.35, LH, { fontSize: 13, bold: true, color: KC[kind][0], valign: "middle" }); }
  const cell = (k, c, t, d, kind, o = {}) => nb(s, X0 + c * CW + 0.07, LY(k) + 0.06, (o.span || 1) * CW - 0.14, LH - 0.12, t, d ? [d] : [], kind,
    { ts: 12, ss: 10, dash: o.dash });
  const sk0 = cell(0, 0, "上方 1 cm 接近", "clear_m 0.01", "skill"), sk2 = cell(0, 2, "握持搬運", "到杯墊上方", "skill"),
    sk4 = cell(0, 4, "張手、收手", "回休息姿", "skill"), sk6 = cell(0, 6, "右手倒水", "pour 技能", "skill");
  const vp = cell(1, 1, "最後幾公分抓", "GR00T N1.7", "vla"), vl = cell(1, 3, "最後幾公分放", "GR00T N1.7", "vla");
  const st1 = cell(2, 1, "停止規則", "拇指受阻＋手升", "gate"), st3 = cell(2, 3, "放下規則", "重握×3 後張開", "gate"),
    g5 = cell(2, 5, "G3 直立＋G5", "杯墊距 ≤ 13.5 mm", "gate");
  const r1 = cell(3, 1, "沒抓到 → 分類 → 復原技能", "Residual RL 重抓、量測式放置", "fail", { span: 2, dash: true });
  const r2 = cell(3, 5, "G5 拒絕 → 杯在墊旁／桌上", "重抓重放；杯或瓶倒 → 安全放棄", "fail", { span: 2, dash: true });
  cell(4, 0, "部署路徑上不出現", "離線：提案修改執行圖（M5，需過 gate＋模擬准入）· 復原庫沒有對應技能時的修補（L3，研究用）", "llm", { span: 7, dash: true });
  text(s, [B("VLA 訓練前（資料收集期）", { breakLine: true }), T("抓、放兩段由技能代打，成功集數錄成訓練資料")],
    X0 + 5 * CW + 0.42, LY(1) + 0.04, 2.0, LH - 0.08, { fontSize: 10, color: THEME.colors.accent1, valign: "middle" });
  const E = { wd: 1 };
  const down = (a, b, kind = "base", o = {}) => ne(s, [[a.r, a.cy], [b.x + 0.3, a.cy], [b.x + 0.3, b.y]], kind, { ...E, ...o });
  const up = (a, b, kind = "base", o = {}) => ne(s, [[a.r, a.cy], [b.x + 0.3, a.cy], [b.x + 0.3, b.b]], kind, { ...E, ...o });
  down(sk0, vp); ne(s, [[vp.cx, vp.b], [vp.cx, st1.y]], "vla", E);
  up(st1, sk2, "base", { label: "lifted", lpos: [sk2.x + 0.3, LY(1) + LH / 2], lsize: 10 });
  down(sk2, vl); ne(s, [[vl.cx, vl.b], [vl.cx, st3.y]], "vla", E);
  up(st3, sk4, "base", { label: "released", lpos: [sk4.x + 0.3, LY(1) + LH / 2], lsize: 10 });
  down(sk4, g5);
  ne(s, [[g5.r, g5.cy], [12.66, g5.cy], [12.66, sk6.b]], "gate", { ...E, label: "poured", lpos: [11.95, g5.cy], lsize: 10 });
  ne(s, [[st1.cx, st1.b], [st1.cx, r1.y]], "fail", { ...E, dash: true });
  ne(s, [[g5.cx, g5.b], [g5.cx, r2.y]], "fail", { ...E, dash: true });
  const cards = [["Skill · 0 token", ["示範常數＋Pink IK", "開迴路，遇感知誤差會失手 → 不碰接觸（證據 p.26）"], "skill"],
    ["VLA / WAM", ["GR00T N1.7 150k（FluxVLA）", "由停止規則交棒；此位置可換 WAM，換版本同樣過准入"], "vla"],
    ["Verifier", ["只讀感知（SAM3 杯中心、杯口圓）與本體感覺（拇指、FK 手高）", "不讀模擬真值；決定走哪條邊"], "gate"],
    ["Recovery skill library", ["只在失敗時出現、0 token", "依失敗分類查登錄檔：墊旁、桌上、杯倒、瓶倒"], "fail"],
    ["LLM agent", ["Codex，必要時才呼叫", "P4.1：平均 3.3 千 tokens／成功"], "llm"]];
  cards.forEach(([t, d, kind], i) => { const x = 0.45 + i * 2.5, col = KC[kind][0];
    box(s, x, 5.28, 2.4, 1.55, { tint: col, line: col });
    bullets(s, d, x + 0.1, 5.34, 2.22, 1.45, { head: t, headColor: col, headSize: 13, fontSize: 12, gap: 2 }); });
  refs(s, ["GR00T 2", "PyRUA-Lean", "流程播放器"]);
  s.addNotes("泳道圖全部是原生圖形，可編輯。每一欄是一集倒水的一個階段，每一列是一層：Skill（技能，0 token）、VLA／WAM（接觸段的學習式策略；目前是 GR00T N1.7，這個位置也可換成 world action model，換版本一樣要過准入）、Verifier（停止規則與 G1／G3／G5，只讀感知與本體感覺）、Recovery skill library（已准入的復原技能，只在失敗時出現）、LLM agent（不在部署路徑上）。\n正常路徑：技能接近 → VLA 抓 → 停止規則判 lifted → 技能搬運 → VLA 放 → 放下規則判 released → 技能張手收手 → G3＋G5 → 倒水。\nVLA 訓練前（資料收集期）：接觸段由技能代打，成功的集數同時錄成 VLA 訓練資料——P1.3 用技能 P11pH2 收 199／524、P11pH3 收 50／54，人類示範收 200／246；VLA 訓練好、過准入後才接手接觸段。");
}

// ===== 4. Architecture (native diagram) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("系統架構：技能取得 → 准入登錄 → 執行 → 失敗變成修改", { placeholder: "title" });
  sub(s, "左到右：技能怎麼來 → 准入與登錄 → 線上執行（L0）→ 失敗處理（L1–L5）· 所有編號的意思見 p.3");
  const H = (x, t) => text(s, t, x, 1.32, 3, 0.3, { fontSize: 14, bold: true });
  H(0.45, "技能怎麼來"); H(3.5, "准入與登錄"); H(6.85, "線上執行（L0）"); H(10.0, "失敗處理（L1–L5）");
  const a1 = nb(s, 0.45, 1.72, 2.7, 0.85, "模擬試錯（P1、P4c）", ["Agent 調參常數", "＋Residual RL 補強抓取"], "vla");
  const a2 = nb(s, 0.45, 2.77, 2.7, 0.85, "人手示範（M6 規劃）", ["ZED 2i＋Manus＋PICO 錄製", "重定向到 O6"], "plan", { dash: true });
  const pe = nb(s, 0.45, 3.82, 2.7, 0.85, "感知 ZED 2i＋SAM3", ["杯位 p95 0.62 mm"], "llm");
  const sop = nb(s, 3.5, 1.72, 2.5, 0.88, "技能生產 SOP ①–⑧", ["檢查器 → 基準 → 新 seed"], "gate");
  const reg = nb(s, 3.5, 3.3, 2.5, 0.95, "登錄 Registry（M2）", ["版本 · 證據 · 耦合", "impact：要重驗什麼"], "gate");
  const l0 = nb(s, 6.85, 1.72, 2.8, 1.08, "L0 混合式執行圖 v3", ["技能移動＋VLA 抓放", "G1／G3／G5 只用感知"], "skill");
  const ok = nb(s, 6.85, 3.3, 1.3, 0.95, "成功", ["0 token"], "skill");
  const cls = nb(s, 8.35, 3.3, 1.3, 0.95, "失敗分類", ["7 型"], "fail");
  const rec = nb(s, 10.0, 1.72, 2.85, 0.72, "L1–L2 復原庫", ["已准入技能，0 token"], "skill");
  const llm = nb(s, 10.0, 2.7, 2.85, 0.72, "L3 LLM 修補", ["庫裡沒有才呼叫"], "llm");
  const m5 = nb(s, 10.0, 3.66, 2.85, 0.72, "M5 編輯執行圖", ["LLM 提案 → gate → 准入"], "llm");
  const hum = nb(s, 10.0, 4.6, 2.85, 0.62, "L5 人類修正（M7）", ["遙操作 → 候選技能"], "plan", { dash: true, ss: 11 });
  ne(s, [[a1.r, 2.145], [sop.x, 2.145]], "vla");
  ne(s, [[a2.r, a2.cy], [3.32, a2.cy], [3.32, 2.42], [sop.x, 2.42]], "plan", { dash: true });
  ne(s, [[pe.r, pe.cy], [3.32, pe.cy], [3.32, 4.05], [reg.x, 4.05]], "llm");
  ne(s, [[sop.cx, sop.b], [sop.cx, reg.y]], "gate", { label: "准入", lpos: [sop.cx, 2.95] });
  ne(s, [[reg.r, 3.95], [6.42, 3.95], [6.42, 2.26], [l0.x, 2.26]], "gate", { label: "取用", lpos: [6.42, 3.1] });
  ne(s, [[7.5, l0.b], [7.5, ok.y]], "skill"); ne(s, [[9.0, l0.b], [9.0, cls.y]], "fail");
  ne(s, [[cls.r, 3.55], [9.82, 3.55], [9.82, 2.08], [rec.x, 2.08]], "fail");
  ne(s, [[cls.r, 4.02], [m5.x, 4.02]], "fail");
  ne(s, [[rec.cx, rec.b], [rec.cx, llm.y]], "llm");
  ne(s, [[m5.x, 4.25], [9.9, 4.25], [9.9, 5.3], [5.5, 5.3], [5.5, reg.b]], "llm", { label: "新圖版本", lpos: [8.4, 5.3] });
  ne(s, [[hum.cx, hum.b], [hum.cx, 5.45], [4.75, 5.45], [4.75, reg.b]], "plan", { dash: true });
  ne(s, [[llm.r, llm.cy], [13.05, llm.cy], [13.05, 5.6], [4.0, 5.6], [4.0, reg.b]], "llm", { label: "候選技能 → 准入", lpos: [6.6, 5.6] });
  legend(s, 0.45, 5.86, [["skill", false, "技能／0 token"], ["vla", false, "VLA／RL"], ["llm", false, "LLM／感知"], ["gate", false, "關卡／登錄"],
    ["fail", false, "失敗"], ["plan", true, "規劃（虛線）"]]);
  text(s, "實線＝已驗證　虛線＝規劃", 9.6, 5.74, 3.25, 0.24, { fontSize: 11, color: MUTED, align: "right" });
  const cols = [[FA.FaFlask, "模擬試錯（完成）", ["抓取 10 mm 誤差：16 → 28／30"], THEME.colors.accent2], [FA.FaBook, "Registry → 執行（完成）", ["只取已准入組合", "啟動時 strict 比對"], THEME.colors.accent5],
    [FA.FaGaugeHigh, "P4.1 完整倒水基準", ["46／48 完成", "其中 44 次 0 token（L0）"], THEME.colors.accent1], [FA.FaScrewdriverWrench, "失敗 → 修改", ["L1–L3、M5：完成", "L5 人類修正：M7 規劃"], THEME.colors.accent3]];
  for (const [i, [Ic, t, d, col]] of cols.entries()) { const x = 0.45 + i * 3.12; box(s, x, 6.08, 3.0, 0.95, { tint: col, line: col });
    await ibullets(s, Ic, col, t, d, x + 0.1, 6.12, 2.85, 0.88, { iconD: 0.28, fontSize: 13, gap: 0 }); }
  refs(s, ["Graph of Skills", "Recova", "PyRUA-Lean", "ASL"]);
  s.addNotes("圖中所有方塊與連線都是 PowerPoint 原生圖形，可直接編輯。\n編號：舊版用研究附件的 A1／A2／B1／B2，v6 起改用文字名稱；編號總表見 p.3。L0–L5 是執行時失敗的升級層級（p.6），M1–M9 是開發里程碑。\n與 11-18 版相比：技能登錄（M2）、執行圖（M3）、從失敗證據修改執行圖（M5）都已完成並畫成實線；人手示範（M6）與 L5 人類修正（M7）仍為虛線規劃。P4.1＝完整倒水基準（完整流程＋復原庫＋LLM 備援，seed 0–49）。");
}

// ===== 5. Execution + escalation =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("執行與失敗升級：先用最便宜的方式解決", { placeholder: "title" });
  sub(s, "正常 0 token，失敗才逐級升級 · 部署中的執行圖 v3，seed 4252 實例");
  const fr = [["技能：從上方接近", "skill"], ["VLA 抓起", "vla"], ["VLA 放杯", "vla"], ["G5 拒絕：偏 18.5 mm", "fail"],
    ["復原：residual 抓取", "skill"], ["量測後重放 2.7 mm", "skill"], ["G5 通過 → 倒水", "skill"]];
  fr.forEach(([c, k], i) => { const x = 0.45 + i * 1.78; s.addImage({ path: MD(`s4252_${i}.jpg`), x, y: 1.35, w: 1.7, h: 0.712, objectName: nm("frame") });
    const [st] = KC[k]; s.addText(c, { shape: pres.shapes.ROUNDED_RECTANGLE, x, y: 2.1, w: 1.7, h: 0.34, rectRadius: 0.05, fill: { color: KC[k][1] }, line: { color: st, width: 1 },
      fontSize: 11, bold: true, color: st, align: "center", valign: "middle", margin: 0, objectName: nm("flab") });
    if (i < 6) ne(s, [[x + 1.7, 2.27], [x + 1.78, 2.27]], "base", { arrow: false }); });
  vid(s, "v3_4252", 0.45, 2.65, 3.45, "完整影片；可點時間軸的版本見「流程播放器」（右下連結）", 2.59);
  box(s, 0.45, 5.72, 3.45, 1.28, { tint: THEME.colors.accent6, line: THEME.colors.accent6 });
  await ibullets(s, FA.FaCodeCompare, THEME.colors.accent6, "L 與 M 的差別", ["L0–L5：執行時遇到失敗的處理層級", "M1–M9：建出這些層級的開發里程碑", "所有編號的意思見 p.3"], 0.55, 5.78, 3.3, 1.2,
    { iconD: 0.28, fontSize: 13, gap: 1 });
  const hdr = [["層級", 4.25, 0.55], ["成本", 4.85, 1.1], ["做什麼", 6.0, 2.95], ["證據", 9.0, 2.6], ["建於", 11.65, 1.2]];
  hdr.forEach(([t, x, w]) => text(s, t, x, 2.65, w, 0.26, { fontSize: 12, bold: true, color: MUTED }));
  const lad = [["L0", "0", "混合式：技能＋VLA＋檢查器", "P4.1：48 次成功中 44 次在此完成", "M3–M5", "skill"],
    ["L1", "0", "已准入的程序復原", "abort×2（杯倒、瓶倒 → 安全放棄）", "M1、M2", "skill"],
    ["L2", "0", "程式碼復原技能（PyRUA 式）", "near_mat.v1、on_table.v4：新 seed 47–50／50", "M1、M2", "skill"],
    ["L3", "千–萬 tokens", "LLM 修補（Codex）", "P4.1 救回 2／2；沒有復原庫時 0／7", "P4.1", "llm"],
    ["L4", "GPU 時數", "離線搜尋：調參、Residual RL、改執行圖", "R2 抓取 27／28／28；v3 圖 50／50", "P4c、M5\nM8", "vla"],
    ["L5", "人力", "人類修正 → 歸納成技能", "規劃中（Recova＋DAgger）", "M7", "plan"]];
  lad.forEach(([l, c, t, e, m, k], i) => { const y = 2.95 + i * 0.68; const [st] = KC[k];
    box(s, 4.15, y, 8.7, 0.6, { tint: st, line: st, dash: k === "plan" ? "dash" : null });
    text(s, l, 4.25, y, 0.55, 0.6, { bold: true, fontSize: 16, color: st, valign: "middle" });
    text(s, c, 4.85, y, 1.1, 0.6, { fontSize: 12, color: C.text2, valign: "middle" });
    text(s, t, 6.0, y, 2.95, 0.6, { fontSize: 14, bold: true, valign: "middle" });
    text(s, e, 9.0, y, 2.65, 0.6, { fontSize: 12, color: C.text2, valign: "middle" });
    text(s, m, 11.65, y, 1.2, 0.6, { fontSize: 12, bold: true, color: st, valign: "middle" }); });
  refs(s, ["PyRUA-Lean", "Recova", "DAgger", "流程播放器"]);
  s.addNotes("上排：v3 部署流程的一集（seed 4252）。VLA 放偏後 G5 拒絕倒水，由登錄檔取得 near_mat 復原（residual 抓取＋量測後重放），再倒水成功，全程 0 token。\n右側：研究附件的「最少必要介入」階梯，往下一級才多花 token、算力或人力；最後一欄是建出這一級的里程碑。L 是執行時的層級，M 是開發順序：例如 L2 的復原技能在 M1 做出、在 M2 登錄；L4 的「改執行圖」是 M5。");
}

// ===== 6. Skill production SOP + grasp example (native + videos) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("技能生產 SOP（各里程碑共用）：8 個步驟，每步都有門檻", { placeholder: "title" });
  sub(s, "以抓杯技能為例：上游＝抓取本身；下游＝放置與復原，吃的是抓完後的「手中杯姿」；⑤ Residual RL 的原理與驗證見 p.27–30");
  const st = [["① 來源", "人工常數／示範", "skill"], ["② Agent 調參", "DR 開；dev 20＋gate 50", "skill"], ["③ 檢查器", "先抓到假成功", "gate"],
    ["④ 基準", "30 seed × 0／3／10 mm", "skill"], ["⑤ RL 補強", "R0 → R1 → R2", "vla"], ["⑥ 整合測試", "接上下游再測", "skill"],
    ["⑦ 新 seed 准入", "≥ 90%", "gate"], ["⑧ 登記", "版本・證據", "gate"]];
  const nodes = st.map(([t, d, k], i) => { const x = 0.45 + i * 1.565; const b = nb(s, x, 1.38, 1.42, 0.88, t, [d], k, { ts: 14, ss: 12 });
    if (i) ne(s, [[x - 0.145, 1.82], [x, 1.82]], "base"); return b; });
  ne(s, [[nodes[7].cx, nodes[7].b], [nodes[7].cx, 2.55], [nodes[5].cx, 2.55], [nodes[5].cx, nodes[5].b]], "gate",
    { label: "登記新版本 → impact 列出要重跑的 ⑥ ⑦", lpos: [nodes[6].cx - 0.2, 2.55] });
  const cards = [["② 第 10 輪 agent 調參", "p11pH2_111", "接近抬高 0.09 → 0.115 m；開發 seed 19／20，保留 seed 放好 46／50", "skill"],
    ["④ 原抓法的弱點", "p4c_r0_fail_7001", "基準 0／3／10 mm 誤差：25／20／17（／30）；影片：10 mm 下沒包住握把", "fail"],
    ["⑤ R2 感知 residual 抓取", "p4c_r2_pass_7001", "只看感知杯姿的有界修正：27／28／28；10 mm 下 16 → 28", "vla"],
    ["⑥ 整合測試抓到耦合", "r3_res_offcentre_3125", "R2 讓杯在手中偏約 12 mm → 下游開迴路放置 44 → 34／50；改量測後重放回到 43–45", "llm"]];
  cards.forEach(([t, v, d, k], i) => { const x = 0.45 + i * 3.133; const [col] = KC[k];
    box(s, x, 2.88, 3.0, 3.6, { tint: col, line: col });
    text(s, t, x + 0.12, 2.94, 2.8, 0.34, { fontSize: 14, bold: true, color: col, valign: "middle" });
    vid(s, v, x + 0.1, 3.3, 2.8, null, 2.1);
    text(s, d, x + 0.12, 5.47, 2.78, 0.98, { fontSize: 13 }); });
  text(s, [B("⑦⑧ 准入與登記："), T("grasp.mug_r2.v2 與 base.v2 在 M1-3 新 seed 49／49 後准入；耦合（手中杯姿 ↔ 放置）記在 registry，任一邊換版本都會被 impact 列出")], 0.45, 6.58, 12.4, 0.45, { fontSize: 13, valign: "middle" });
  refs(s, ["ASPIRE", "RESPRECT", "ResFiT", "Graph of Skills", "抓取調姿報告"]);
  s.addNotes("上排 SOP 是原生圖形，可編輯。回饋線從 ⑧ 出發：任一技能登記新版本時，Registry.impact 列出所有用到它的組合，要重跑 ⑥ 整合測試與 ⑦ 新 seed 准入，所以箭頭回到 ⑥。\n下排是抓杯技能真的走過的四步，各附影片：② agent 第 10 輪調參；④ 原抓法在 10 mm 誤差下沒包住握把（seed 7001）；⑤ 同 seed 的 R2 residual 抓取通過；⑥ R2 讓杯在手中偏心，下游放置因此放偏（R3-A，seed 3125）。⑦⑧：grasp.mug_r2.v2 與 base.v2 在 M1-3 新 seed 49／49 後准入，耦合（手中杯姿 ↔ 放置）記在 registry。P1.2＝自動提煉姿態後凍結重播，候選 A 側抓放好 0／50，是第一次看到耦合。");
}

// ===== 8. Roadmap (native) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("M1–M9：每個里程碑解決一類問題，成果是下一階段的輸入", { placeholder: "title" });
  sub(s, "完成順序 M1 → M5（11-20～11-23）；M6–M9 規劃。M1 之前的前期研究（含 Residual RL）見 p.3 時間軸");
  text(s, "已完成（依序相依）", 0.45, 1.3, 4, 0.28, { fontSize: 14, bold: true, color: THEME.colors.accent1 });
  const done = [["M1 閉迴路品質", "失敗逐項修正、不讀真值", "完成", "ASPIRE · PyRUA"], ["M2 技能登錄", "版本＋證據＋耦合；impact", "完成", "Graph of Skills"],
    ["M3 可部署執行圖", "節點＝技能，邊＝檢查結果", "完成", "GaP"], ["M4 接近路徑防撞杯", "人工修正 → 執行圖 v2", "已准入", "GaP"],
    ["M5 失敗證據改圖", "LLM 提案 → gate → v3", "已准入、部署", "ASL · RAX"]];
  const top = done.map(([t, d, st, tg], i) => { const x = 0.45 + i * 2.5;
    const b = nb(s, x, 1.62, 2.22, 1.0, t, [d, "狀態：" + st], i < 3 ? "skill" : "gate");
    pill(s, x + 0.06, 2.68, tg, KC.gate[0]); if (i) ne(s, [[x - 0.28, 2.12], [x, 2.12]], "skill"); return b; });
  text(s, "規劃（輸入來自上排）", 0.45, 3.24, 4, 0.28, { fontSize: 14, bold: true, color: THEME.colors.accent6 });
  const plans = [["M6 示範 → 技能", "示範 → V2D → SOP ①–⑧", "DexAgent · V2D"], ["M7 人類修正 → 技能", "遙操作 → 分段分群 → 准入", "Recova · DAgger"],
    ["M8 RL 規模擴充", "Pegasus 平行 Residual RL", "RESPRECT"], ["M9 實機 residual 微調", "SAC 少量微調＋指尖觸覺", "ResFiT"]];
  const bot = plans.map(([t, d, tg], i) => { const x = 0.45 + i * 3.12;
    const b = nb(s, x, 3.55, 2.85, 0.85, t, [d], "plan", { dash: true }); pill(s, x + 0.06, 4.46, tg, KC.plan[0]);
    if (i === 3) ne(s, [[x - 0.27, 3.975], [x, 3.975]], "plan", { dash: true }); return b; });
  ne(s, [[top[0].x + 1.75, top[0].b], [top[0].x + 1.75, 3.08], [bot[0].x + 2.3, 3.08], [bot[0].x + 2.3, bot[0].y]], "plan", { dash: true, label: "SOP＋准入", lpos: [2.5, 3.08] });
  ne(s, [[top[2].x + 1.75, top[2].b], [top[2].x + 1.75, 3.08], [bot[1].x + 2.3, 3.08], [bot[1].x + 2.3, bot[1].y]], "plan", { dash: true, label: "復原路由", lpos: [6.15, 3.08] });
  ne(s, [[top[4].x + 1.75, top[4].b], [top[4].x + 1.75, 3.08], [bot[2].x + 2.3, 3.08], [bot[2].x + 2.3, bot[2].y]], "plan", { dash: true, label: "gate 離線檢查", lpos: [9.6, 3.08] });
  table(s, [["里程碑", "解決的問題", "關鍵結果（DR 開、沒用過的 seed）"],
    ["M1 閉迴路品質", "放偏、遮擋、搆不到；判斷不讀真值", "復原 49／49、47／48；完整流程 47／50"],
    ["M2 技能登錄", "換元件要重驗哪些組合", "13／13 元件准入；冒煙測試 5／5"],
    ["M3 可部署執行圖", "流程寫成資料；去掉讀真值的分支", "v1 新 seed 48／50"],
    ["M4 接近路徑防撞杯", "「VLA 掉杯」其實是接近時撞杯", "v2 50／50；impact 重跑 48、50 → 准入"],
    ["M5 失敗證據改圖", "讓 LLM 安全地提出流程修改", "v3 50／50；impact 重跑 49、50 → 部署"]],
    0.45, 4.92, 12.4, [2.6, 4.6, 5.2], { fontSize: 12, rowH: 0.34 });
  refs(s, ["ASPIRE", "Graph of Skills", "GaP", "ASL", "RAX", "進度總覽"]);
  s.addNotes("上排已完成，依序相依：M1 的閉迴路技能 → M2 登錄版本與耦合 → M3 把流程寫成可檢查的圖 → M4 人工修一類失敗並用 impact 准入 → M5 讓 LLM 提出同類修改並經 gate 准入。下排規劃項的輸入都來自上排，細節見下一頁。圖為 PowerPoint 原生圖形，可直接編輯。");
}

// ===== 10. M1 =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("M1 閉迴路品質：每個失敗 → 原因 → 局部修正 → 新 seed 驗證", { placeholder: "title" });
  sub(s, "R3-F／R3-G＝M1 之前「把 R2 接進放置復原」研究中的修正，在 M1 一起驗收（時間軸見 p.3）");
  table(s, [["修正（旗標）", "症狀", "原因", "修正", "驗證（DR 開）"],
    ["M1-1 量測後重放", "R2 抓取放偏", "手中杯姿偏 12 mm", ">8 mm 就重放", "R2 34 → 43／50"],
    ["R3-F 提示詞備援", "SAM3 找不到杯", "\"black mug\" 偶爾失敗", "改用 \"black cup\"", "197 次未觸發"],
    ["R3-F 讓出視線", "放後看不到杯", "手擋住相機", "側移 8 cm、上 6 cm 再量", "看不到 37 → 0"],
    ["R3-F 依手高補抬", "抓著卻判沒抓到", "DR 抵消抬升", "依手高補到 +40 mm", "87／100 全完成"],
    ["R3-F 可達檢查", "接近不到仍閉手", "接近誤差大", ">15 mm 才擋，換角度重試", "救回 3505"],
    ["R3-G 安全退回", "重試時掃倒杯", "在杯高度橫移", "先抬 ≥10 cm 再平移", "3527 成功"],
    ["M1-3 判斷不讀真值", "判斷讀模擬器", "實機拿不到", "改用 G1、G3、G5", "新 seed 49／49"],
    ["M1-4 桌上杯復原", "VLA 沒抬起杯", "—", "擋視線時回起始位再看", "新 seed 47／48"],
    ["M1-5 VLA 停止規則", "交棒讀真值", "實機拿不到", "拇指受阻＋手升 20 mm", "新 seed 47／50"]],
    0.45, 1.35, 8.75, [2.0, 1.6, 1.65, 1.95, 1.55], { fontSize: 12, rowH: 0.5 });
  vid(s, "old_blind_3453", 9.45, 1.35, 1.65, "修正前 3453：手擋視線", 1.24, 0.38);
  vid(s, "v2_3453", 11.2, 1.35, 1.65, "修正後：讓出視線再量", 1.24, 0.38);
  vid(s, "knock_before_3527", 9.45, 3.05, 1.65, "修正前 3527：退回掃倒杯", 1.24, 0.38);
  vid(s, "gate15_3527", 11.2, 3.05, 1.65, "修正後：先抬再平移", 1.24, 0.38);
  box(s, 9.45, 4.85, 3.4, 2.15, { tint: THEME.colors.accent5, line: THEME.colors.accent5 });
  await ibullets(s, FA.FaScaleBalanced, THEME.colors.accent5, "與 ASPIRE／PyRUA 的對應", [[B("相同："), T("逐段紀錄＋影片診斷 → 只改出錯的一步 → 新 seed 重驗")], [B("不同："), T("診斷可看模擬真值，判斷與准入都不讀；每個修正單獨 A/B 歸因")], [B("M1-5 47／50："), T("4111 撞杯（M4 修）、4127 運動學極限、4109 靠真值復原（M3 更正）", { fontSize: 12 })]],
    9.57, 4.93, 3.2, 2.02, { iconD: 0.28, fontSize: 12, gap: 3 });
  refs(s, ["ASPIRE", "PyRUA-Lean", "M1 報告"]);
  s.addNotes("一張表看完 M1 的所有修正。M1-1：R2 34 → 43／50，原抓取 44 → 45。讓出視線：37 次看不到杯 → 0。可達檢查：救回 3505、正確拒絕 3510。R3-G：3527 R2 成功、其他 seed 不受影響。M1-5：seed 0–49 50／50，新 seed 47／50。右側兩組影片是最有代表性的兩類失敗：遮擋看不到杯、退回時掃倒杯。");
}

// ===== 11. M2 registry (native) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("M2 技能登錄：改一個元件，要重驗哪些組合？", { placeholder: "title" });
  sub(s, "是的，登錄的證據直接取自 M1 的新 seed 報告（M1-3／M1-4／M1-5）與 P4c、R3 基準，每筆附報告路徑");
  const H = (x, t) => text(s, t, x, 1.35, 2.2, 0.28, { fontSize: 13, bold: true });
  H(0.45, "感知／VLA"); H(2.75, "技能"); H(5.2, "檢查器");
  const R = (i) => 1.7 + i * 0.88; const o = { ts: 12, ss: 11 };
  const pe = nb(s, 0.45, R(0), 1.95, 0.64, "perception.sam3.v2", ["杯中心·杯口圓·墊"], "llm", o);
  const po = nb(s, 0.45, R(2), 1.95, 0.64, "policy.vla_n17_150k", ["GR00T N1.7 抓放"], "vla", o);
  const sp = nb(s, 0.45, R(3), 1.95, 0.64, "stop.vla_proprio.v1", ["拇指差＋手升 20 mm"], "vla", o);
  const gr = nb(s, 2.75, R(0), 2.15, 0.64, "grasp.mug_r2.v2", ["感知 residual 抓取"], "vla", o);
  const pl = nb(s, 2.75, R(1), 2.15, 0.64, "place.mat_measure.v1", ["偏 >12 mm 重放"], "skill", o);
  const ap = nb(s, 2.75, R(2), 2.15, 0.64, "motion.approach_clear.v2", ["從上方接近"], "skill", { ts: 11, ss: 11 });
  const rc = nb(s, 2.75, R(3), 2.15, 0.64, "recover.*（4 個）", ["near_mat、on_table…"], "skill", o);
  const g1 = nb(s, 5.2, R(0), 1.65, 0.64, "G1 持杯", ["拇指差 ≥ 0.0445 rad"], "gate", o);
  const g3 = nb(s, 5.2, R(1), 1.65, 0.64, "G3 直立", ["杯口圓比例 ≥ 0.60"], "gate", o);
  const g5 = nb(s, 5.2, R(2), 1.65, 0.64, "G5 放好", ["杯墊距 ≤ 13.5 mm"], "gate", o);
  ne(s, [[pe.r, pe.cy], [gr.x, gr.cy]], "llm");
  ne(s, [[pe.cx, pe.b], [pe.cx, pl.cy], [pl.x, pl.cy]], "llm", { label: "杯中心", lpos: [1.95, pl.cy] });
  ne(s, [[gr.cx, gr.b], [gr.cx, pl.y]], "llm", { label: "手中杯姿", lpos: [gr.cx + 0.55, (gr.b + pl.y) / 2] });
  ne(s, [[po.r, po.cy], [ap.x, ap.cy]], "llm");
  ne(s, [[sp.cx, sp.y], [sp.cx, po.b]], "llm");
  ne(s, [[gr.r, gr.cy - 0.1], [g1.x, gr.cy - 0.1]], "base");
  ne(s, [[gr.r, gr.cy + 0.16], [5.05, gr.cy + 0.16], [5.05, g3.cy], [g3.x, g3.cy]], "base", { r: 0.05 });
  ne(s, [[pl.r, pl.cy + 0.16], [5.12, pl.cy + 0.16], [5.12, g5.cy], [g5.x, g5.cy]], "base", { r: 0.05 });
  ne(s, [[rc.r, rc.cy], [g5.cx, rc.cy], [g5.cx, g5.b]], "gate", { label: "由 G5 判", lpos: [5.55, rc.cy] });
  ne(s, [[sp.cx, sp.b], [sp.cx, 5.2], [7.02, 5.2], [7.02, g1.cy], [g1.r, g1.cy]], "vla", { label: "共用拇指門檻", lpos: [3.9, 5.2] });
  legend(s, 0.45, 5.52, [["llm", false, "耦合"], ["base", false, "由檢查器判定"], ["vla", false, "共用門檻"], ["gate", false, "復原判定"]]);
  s.addChart(pres.charts.BAR, [{ name: "抓取失敗", labels: ["base", "R2", "R2＋補償", "R2b", "R2c"], values: [2, null, null, null, 2] },
    { name: "放偏", labels: ["base", "R2", "R2＋補償", "R2b", "R2c"], values: [3, 10, 6, 7, 8] }, { name: "杯子倒", labels: ["base", "R2", "R2＋補償", "R2b", "R2c"], values: [3, 1, null, 3, null] }],
    { x: 7.3, y: 1.35, w: 3.2, h: 3.6, barDir: "col", barGrouping: "stacked", valAxisMinVal: 0, showValue: true, dataLabelPosition: "ctr", chartColors: [THEME.colors.accent4, THEME.colors.accent3, "9AA4AF"],
      showTitle: true, title: "復原失敗出在哪一步（／40）", showLegend: true, legendPos: "b", ...chartText, objectName: nm("chart") });
  vid(s, "r3_base_tip_3134", 10.65, 1.35, 2.2, "base 抓取：復原中碰倒杯", 1.65, 0.36);
  vid(s, "r3_comp_ok_3134", 10.65, 3.42, 2.2, "R2＋補償：抓起、放好、倒水", 1.65, 0.36);
  const bx = [["登錄檔回答三件事", ["覆蓋：每對耦合都有同時 pin 住兩邊版本的證據？", "影響：換掉 X 要重跑哪些、幾集？", "執行：參數、權重 md5 與驗證時一致（strict）"], THEME.colors.dk2],
    ["例：能事先擋下 R3-A", ["放置換回開迴路 → 立刻回報 uncovered COUPLED_WITH", "當時跑完 50 集、看到 34／50 才發現"], THEME.colors.dk2],
    ["杯口圓 vs 杯中心", ["G3：深度影像的杯口點擬合成圓，落在圓上 ≥ 0.60", "G5：杯中心到杯墊 ≤ 13.5 mm 才倒水"], THEME.colors.accent5]];
  box(s, 7.3, 5.55, 5.55, 1.45, { fill: C.background2 });
  await ibullets(s, FA.FaBook, THEME.colors.dk2, "登錄檔回答的問題", bx[0][1].concat(["例：把放置換回開迴路，檢查立刻回報 uncovered COUPLED_WITH；當時是跑完 50 集看到 34／50 才發現"]), 7.42, 5.6, 5.35, 1.4,
    { iconD: 0.26, fontSize: 12, gap: 2 });
  box(s, 0.45, 5.8, 6.6, 1.2, { tint: THEME.colors.accent5, line: THEME.colors.accent5 });
  await ibullets(s, FA.FaBullseye, THEME.colors.accent5, "杯口圓 vs 杯中心、收緊門檻的代價", bx[2][1].concat(["G5 收緊到 12 mm：impact 列出 4 項重驗、150 集、約 5 小時"]), 0.57, 5.86, 6.4, 1.12,
    { iconD: 0.26, fontSize: 12, gap: 1 });
  refs(s, ["Graph of Skills", "ASPIRE", "M2 報告"]);
  s.addNotes("左：部署組合的元件與耦合，原生圖形可編輯；線條都走在方塊之間的通道，不壓過方塊。橘線＝耦合（COUPLED_WITH），灰線＝由檢查器判定（VERIFIED_BY），藍線＝共用門檻，青線＝復原由 G5 判定。中：把 R2 接進復原後，失敗從抓取移到放置——單一技能基準看不到，只有整合測試抓得到。登錄的證據都從 M1 的新 seed 報告與先前基準複製，build_registry.py 會在每筆證據附上報告路徑。");
}

// ===== 12. M3 exec graph (native) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("M3 可部署執行圖：流程變成資料，真值只計分不決策", { placeholder: "title" });
  sub(s, "部署中 v3 ＝ v1 ＋ clear_m = 0.01；可部署圖沒有讀真值的邊（v0 的 task_done 分支已移除）");
  const row = [["approach_pick", "從上方接近", "skill"], ["vla_pick", "VLA 抓", "vla"], ["grasp_carry", "技能搬運", "skill"], ["approach_place", "到放杯前", "skill"],
    ["vla_place", "VLA 放", "vla"], ["open_hand", "張手", "skill"], ["retract", "收手", "skill"], ["pour_gate", "G5 → 倒水", "gate"]];
  const n = row.map(([t, d, k], i) => { const x = 0.45 + i * 1.565; const b = nb(s, x, 1.4, 1.42, 0.78, t, [d], k, { ts: 11, ss: 12 });
    if (i) ne(s, [[x - 0.145, 1.79], [x, 1.79]], row[i - 1][2] === "vla" ? "vla" : "base"); return b; });
  const rp = nb(s, 1.2, 3.0, 2.0, 0.68, "recover_pick", ["分類 → 查登錄復原"], "skill", { ts: 12, ss: 12 });
  const v2 = nb(s, 3.75, 3.0, 4.1, 0.68, "v2（M4）另有：missed → approach_pick_direct", ["FK 誤差 > 10 mm／5° → 回 idle 走直線"], "plan", { dash: true, ts: 12, ss: 12 });
  const rpl = nb(s, 8.4, 3.0, 2.15, 0.68, "recover_place", ["分類 → 查登錄復原"], "skill", { ts: 12, ss: 12 });
  const end = nb(s, 11.35, 3.0, 1.5, 0.68, "end（計分）", ["模擬器只計分"], "dark", { ts: 12, ss: 11 });
  ne(s, [[2.45, n[1].b], [2.45, rp.y]], "fail", { label: "none：沒抓到", lpos: [2.45, 2.72] });
  ne(s, [[3.0, n[1].b], [3.0, 2.48], [n[4].cx, 2.48], [n[4].cx, n[4].b]], "vla", { label: "released：抓杯段就放下", lpos: [5.2, 2.48] });
  ne(s, [[11.9, n[7].b], [11.9, 2.72], [9.45, 2.72], [9.45, rpl.y]], "fail", { label: "refused（G5 拒絕）", lpos: [10.65, 2.72] });
  ne(s, [[12.35, n[7].b], [12.35, end.y]], "gate", { label: "poured", lpos: [12.5, 2.45] });
  ne(s, [[rpl.r, rpl.cy], [end.x, rpl.cy]], "base");
  ne(s, [[rp.cx, rp.b], [rp.cx, 3.92], [end.cx, 3.92], [end.cx, end.b]], "base");
  legend(s, 0.45, 4.2, [["vla", false, "VLA 停止規則（lifted／released）"], ["gate", false, "G5 判定"], ["fail", false, "失敗分支"], ["base", false, "下一步"], ["plan", true, "v2 的退回邊"]]);
  img(s, P("report_m3/v/img/m3_g5.png"), 0.45, 4.5, 4.9, 1.462, "150 次部署的倒水判斷：誤放行只有 4109（紅叉）；12–13.5 mm 帶另有 2 次放行後成功", 0.5);
  vid(s, "m15_4109", 5.55, 4.5, 2.3, "4109：G5 在 13.498 mm 放行，靠真值復原才成功 → 算失敗", 1.72, 0.55);
  vid(s, "m3_3690_reject", 8.0, 4.5, 2.3, "3690：G5 收緊到 12 mm 後誤拒（其實已放好）", 1.72, 0.55);
  box(s, 10.5, 4.5, 2.35, 2.1, { tint: THEME.colors.accent5, line: THEME.colors.accent5 });
  await ibullets(s, FA.FaSquarePollVertical, THEME.colors.accent5, "結果", ["v0 重現：50／50", "v1 新 seed：48／50", "G5 收緊 12 mm：46／50，不採用", "靜態檢查：無真值邊"], 10.6, 4.58, 2.2, 2.0,
    { iconD: 0.28, fontSize: 12, gap: 3 });
  refs(s, ["GaP", "Code as Policies", "M3 報告"]);
  s.addNotes("執行圖（原生圖形，可編輯）：每一步是節點，每個檢查結果是一條邊；啟動時對照登錄檔檢查。畫圖時發現 M1-5 倒水後有一條讀模擬器 task_done 的分支（4109 靠它救回），實機拿不到，所以 v0 標為不可部署、v1 移除。現在部署的是 v3（M5），圖上虛線框是 v2 的退回邊。");
}

// ===== 13. M4 =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("M4 接近路徑防撞杯：「VLA 半空掉杯」其實是交棒前就撞倒", { placeholder: "title" });
  sub(s, "結果：36 個高 yaw seed 撞杯 1＋推 2 → 0；v2 新 seed 50／50；impact 重跑 48／50、50／50 → 准入");
  table(s, [["seed", "杯 yaw", "VLA 開始時傾斜", "什麼時候倒"], ["4111", "44°", "89.9°（第 0 步）", "接近動作"], ["4151", "45°", "89°", "回 idle 那一步"], ["4180", "39°", "84°", "技能接近"], ["4185", "−45°", "44°", "VLA 抓歪（真 VLA 失敗）"]],
    0.45, 1.35, 6.15, [0.85, 0.9, 1.9, 2.5], { fontSize: 12, rowH: 0.34 });
  // side view (native, inches)
  const ln = (x, y, w, col, dash, wd = 0.75) => s.addShape(pres.shapes.LINE, { x, y, w, h: 0, line: { color: col, width: wd, dashType: dash }, objectName: nm("guide") });
  ne(s, [[0.75, 4.47], [4.33, 4.47]], "fail", { dash: true, label: "v1 直線：拇指掃過杯緣 → 4111 倒、4180 推 63 mm", lpos: [2.45, 4.72] });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.45, y: 5.22, w: 6.1, h: 0.06, fill: { color: "D9DED6" }, line: { color: "D9DED6", width: 0 }, objectName: nm("tabletop") });
  s.addText("杯", { shape: pres.shapes.ROUNDED_RECTANGLE, x: 4.33, y: 4.4, w: 0.8, h: 0.82, rectRadius: 0.05, fill: { color: "1B2430" }, line: { color: "1B2430", width: 0 },
    fontSize: 14, bold: true, color: "FFFFFF", align: "center", valign: "middle", objectName: nm("cup") });
  ln(4.2, 4.4, 2.35, "9AA4AF", "sysDot"); text(s, "杯緣 z ≈ 0.67–0.69 m", 4.75, 4.16, 1.8, 0.2, { fontSize: 10, color: MUTED, align: "right" });
  s.addShape(pres.shapes.OVAL, { x: 0.65, y: 4.37, w: 0.2, h: 0.2, fill: { color: "1B2430" }, line: { color: "1B2430", width: 0 }, objectName: nm("idle") });
  text(s, "idle", 0.85, 4.1, 0.5, 0.22, { fontSize: 11, bold: true });
  ne(s, [[0.75, 4.37], [0.75, 3.95], [3.95, 3.95], [3.95, 4.37]], "skill", { label: "v2／v3：抬高 → 平移 → 垂直下降", lpos: [2.35, 3.95] });
  ne(s, [[4.05, 3.95], [4.05, 3.62], [0.55, 3.62], [0.55, 4.47], [0.65, 4.47]], "plan", { dash: true, label: "v2：沒到位（FK > 10 mm）→ 回 idle 走直線", lpos: [2.35, 3.62] });
  s.addShape(pres.shapes.OVAL, { x: 3.87, y: 4.39, w: 0.16, h: 0.16, fill: { color: "23784A" }, line: { color: "23784A", width: 0 }, objectName: nm("apt") });
  text(s, "接近點（VLA 起點）", 2.8, 4.92, 1.5, 0.22, { fontSize: 11, align: "right" });
  text(s, "拇指高度（m）：v1 0.68 · v2 ≈ 0.71 · v3 ≈ 0.69", 0.45, 5.3, 6.1, 0.22, { fontSize: 11, color: MUTED });
  table(s, [["版本", "路徑", "撞杯", "沒到位"], ["bench 2", "回 idle 上方 10 cm 再平移", "0", "10／36"], ["bench 3", "回 idle、+5 cm", "0", "2／36"], ["定版 v2", "回 idle、+3 cm；沒到位退回直線", "0", "1／36（4127）"]],
    0.45, 5.62, 6.15, [1.05, 2.75, 0.6, 1.75], { fontSize: 12, rowH: 0.33 });
  vid(s, "v1_4111", 7.0, 1.35, 2.7, "4111 v1 直線：拇指掃過杯緣，杯倒", 2.02, 0.4);
  vid(s, "b_m4b_clear4_4111", 9.95, 1.35, 2.7, "同 seed，v2 從上方下降：杯不動", 2.02, 0.4);
  vid(s, "bench2_49", 7.0, 3.85, 2.7, "bench 2，seed 49：肩關節甩到上限，手停在目標上方", 2.02, 0.4);
  vid(s, "final_49", 9.95, 3.85, 2.7, "定版：沒到位 → 判 missed → 回 idle 走直線，到位", 2.02, 0.4);
  text(s, "問題在手臂冗餘（DiffIK 把 joint 1 推到 80° 上限），不在高度；這 4 版本應先用離線 IK 篩，M5 補上了這一關。", 7.0, 6.38, 5.85, 0.62, { fontSize: 12, color: C.text2 });
  refs(s, ["GaP", "Graph of Skills", "M4 報告"]);
  s.addNotes("診斷用 VLA 第 0 步的傾斜角與影片：4 個疑似 VLA 掉杯中 3 個在 VLA 開始前就倒了（yaw 39–45° 時接近點在杯子另一側，直線路徑橫過杯子）。修法是從上方接近；過程中發現高處轉腕會讓 DiffIK 進入關節極限分支，所以定版保留回 idle、只抬 3 cm，並在 proprio 判沒到位時退回 v1 直線。四支影片取代舊版截圖，點開可放大播放。側視圖為原生圖形。");
}

// ===== 14. M5 (native gate diagram) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("M5 從失敗證據改執行圖：LLM 只能提案，gate 決定，模擬准入", { placeholder: "title" });
  sub(s, "三道檢查都過才產生可跑的提案；影響範圍重跑由人決定是否執行");
  const steps = [["失敗摘要", "每集 < 1 kB", "fail"], ["LLM 提案", "7 種型別化修改", "llm"], ["① 結構＋登錄", "check_graph", "gate"], ["② handler 契約", "op／參數白名單", "gate"],
    ["③ 離線運動學", "CPU IK 36 seed", "gate"], ["impact＋提案", "列出要重跑的", "gate"], ["模擬驗證", "bench＋新 seed", "skill"]];
  const g = steps.map(([t, d, k], i) => { const x = 0.45 + i * 1.8; const b = nb(s, x, 1.38, 1.6, 0.82, t, [d], k, { ts: 14, ss: 12 });
    if (i) ne(s, [[x - 0.2, 1.79], [x, 1.79]], k === "skill" ? "gate" : k === "gate" ? "gate" : "llm"); return b; });
  ne(s, [[g[4].cx, g[4].b], [g[4].cx, 2.5], [g[1].cx, 2.5], [g[1].cx, g[1].b]], "fail", { label: "被拒：理由原文回饋（最多 3 次呼叫）", lpos: [4.95, 2.5] });
  legend(s, 9.2, 2.5, [["llm", false, "LLM"], ["gate", false, "靜態／離線檢查"], ["fail", false, "回饋"]]);
  table(s, [["LLM 呼叫", "提案", "gate 預測（36 seed）", "模擬實測", "一致"], ["1", "clear_m 0.10，無退回", "12 沒到位 → 擋下", "9 沒到位，0 碰杯", "33／36"],
    ["2", "clear_m 0.03，無退回", "49、4127 → 擋下", "49、4127", "36／36"], ["3", "clear_m 0.01，無退回", "只有 4127 → 通過", "只有 4127，0 碰杯", "36／36"]],
    0.45, 2.85, 7.6, [1.0, 1.9, 2.0, 1.75, 0.95], { fontSize: 12, rowH: 0.34 });
  text(s, "LLM 依回饋把抬高 0.10 → 0.03 → 0.01 m 逐步調低；它沒想到 M4 的退回邊，而是調到「剛好不撞關節極限」。gate 0 漏判。", 0.45, 4.3, 7.6, 0.62, { fontSize: 13, color: C.text2 });
  table(s, [["版本", "改了什麼", "新 seed", "impact 重跑", "狀態"], ["v1（M3）", "直線接近", "48／50", "—", "已准入"], ["v2（M4，人工）", "上方 3 cm＋退回直線", "50／50", "48、50／50", "已准入（備選）"],
    ["v3（M5，LLM）", "上方 1 cm，無退回", "50／50", "49、50／50", "已准入、部署"]], 0.45, 5.05, 7.6, [1.8, 2.1, 0.95, 1.3, 1.45], { fontSize: 12, rowH: 0.34 });
  vid(s, "v2_4115", 8.3, 2.85, 2.2, "v2，4115：VLA 抓不穩 → 失敗", 1.65, 0.36);
  vid(s, "v3_4115", 10.65, 2.85, 2.2, "v3，同 seed：復原救回", 1.65, 0.36);
  box(s, 8.3, 4.95, 4.55, 1.9, { tint: THEME.colors.accent5, line: THEME.colors.accent5 });
  await ibullets(s, FA.FaShieldHalved, THEME.colors.accent5, "gate 的三道檢查", ["① 結構＋登錄：每個結果有去處、無真值邊；候選不能自帶證據", "② 契約：op／參數白名單（由程式 AST 讀出）；擋下沒有行為改變的修改", "③ 運動學：CPU 版 Pink IK 重放 36 seed，與模擬到位一致 94–100%"],
    8.42, 5.02, 4.35, 1.95, { iconD: 0.28, fontSize: 12, gap: 3 });
  refs(s, ["ASL", "RAX", "GaP", "Auriga", "Pink", "M5 報告"]);
  s.addNotes("M5 的重點不是再提高成功率，而是讓流程修改可以安全、便宜、自動：LLM 讀失敗摘要（含 VLA 第 0 步的傾斜證據）提出型別化修改，三道檢查都過才產生可跑的提案。v2、v3 各 150 集 VLA 累計 148／150、149／150，差別只在 4115 這一集的復原（VLA 本身的變異）。碰杯模型仍是校準所得，尚未獨立驗證。");
}

// ===== 9. M6–M9 plan (merged from old p.9) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("M6–M9：要準備什麼、怎麼做", { placeholder: "title" });
  sub(s, "四條都走 M1–M5 已建好的同一條准入路；右欄是直接沿用的成果");
  const lanes = [["M6", "示範 → 技能", [["錄倒水示範", "ZED 2i＋Manus＋PICO"], ["V2D 物體軌跡", "4090 已跑通"], ["SOP ①–⑧", "O6 抓姿搜尋／Residual RL"], ["新 seed 准入", "DR 開 90–95%"]], "M1 SOP、M2 登錄"],
    ["M7", "人類修正 → 技能", [["未復原狀態", "M1 失敗注入"], ["遙操作修正", "錄修正軌跡"], ["分段分群", "Recova 式候選"], ["同一准入", "新失敗狀態 ≥ 90%"]], "M3 路由、M5 gate"],
    ["M8", "RL 規模擴充", [["R2 抓取基準", "同一 benchmark"], ["決定執行規則", "headless／GUI 錄影"], ["Pegasus 平行訓練", "H100 多環境"], ["對齊驗收", "與本機 GUI 版一致"]], "R2 benchmark"],
    ["M9", "實機 residual 微調", [["實機量測介面", "手姿、指尖觸覺"], ["安全界限", "力與速度上限"], ["SAC 少量微調", "ResFiT 式"], ["實機驗收", "門檻另訂"]], "M8 residual、M5 gate"]];
  lanes.forEach(([m, t, steps, reuse], i) => { const y = 1.36 + i * 0.9;
    const lb = nb(s, 0.45, y, 1.75, 0.76, m, [t], "plan", { ts: 16, ss: 12 });
    steps.forEach(([a, b], j) => { const x = 2.5 + j * 2.25; nb(s, x, y, 1.98, 0.76, a, [b], "plan", { dash: true, ts: 14, ss: 12 });
      ne(s, [[j ? x - 0.27 : lb.r, y + 0.38], [x, y + 0.38]], "plan", { dash: j > 0 }); });
    const rx = 2.5 + 4 * 2.25 - 0.05; ne(s, [[rx - 0.22, y + 0.38], [rx, y + 0.38]], "gate", { arrow: false, dash: true });
    nb(s, rx, y, 12.85 - rx, 0.76, "沿用", [reuse], "gate", { ts: 12, ss: 12 }); });
  table(s, [["里程碑", "要準備什麼", "驗收門檻", "參考"], ["M6 示範 → 技能", "一段倒水示範錄製（ZED 2i＋Manus 手套＋PICO）", "DR 開、新 seed 90–95%", "DexAgent、V2D"],
    ["M7 人類修正 → 技能", "針對未復原失敗的遙操作紀錄；修正軌跡另存給 DAgger", "新失敗狀態 ≥ 90%", "Recova、DAgger"],
    ["M8 RL 規模擴充", "Pegasus headless 執行與 GUI 錄影抽驗的規則", "與本機 GUI 版一致", "RESPRECT"],
    ["M9 實機 residual 微調", "實機量測介面、安全界限", "另訂", "ResFiT"]], 0.45, 5.05, 12.4, [2.4, 5.6, 2.8, 1.6], { fontSize: 12, rowH: 0.34 });
  refs(s, ["DexAgent", "V2D", "Recova", "DAgger", "RESPRECT", "ResFiT"]);
  s.addNotes("這一頁取代舊版第 15 頁，接在路線圖之後，讓 M1–M5 的成果和 M6–M9 直接對上：每一條規劃線最後都回到同一條准入（新 seed ≥ 90%＋登錄＋impact），右欄寫出直接沿用的已完成成果。下表是開工前要準備的輸入與驗收門檻。");
}

// ===== 15. Methods vs us =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("與研究架構對照：已有什麼、缺口在哪、引入了什麼", { placeholder: "title" });
  sub(s, "每項引入都對應一個觀察到的缺口與一個測試；方法名稱可點開論文或專案頁");
  const L = (n, label = n) => ({ text: [{ text: label, options: { hyperlink: { url: LINK[n] }, color: THEME.colors.hlink, bold: true } }] });
  table(s, [["方法（點開原文）", "解決的問題", "我們的對應（狀態）", "仍缺的部分", "里程碑"],
    [L("Graph of Skills"), "技能關係與相依檢索", "registry 的耦合／驗證關係＋impact（完成）", "跨任務技能檢索", "M2"],
    [L("GaP", "GaP（Graph-as-Policy）"), "有條件、可檢查的執行圖", "型別化執行圖 v1–v3；無真值邊（完成）", "多任務共用節點", "M3"],
    [L("ASL", "ASL（Agentic Self-Learning）"), "依失敗證據修改流程", "LLM 提案 → 三道 gate → impact 重跑（完成）", "碰杯模型獨立驗證", "M5"],
    [L("ASPIRE"), "模擬中搜尋、除錯、技能文件", "agent 調參、dev／gate seed 分離、逐項歸因（完成）", "多候選並行的預算比較", "M1"],
    [L("PyRUA-Lean"), "Python cell 內檢查與重試", "程式碼復原技能（L2）＝ 0 token 主力", "—", "M1"],
    [L("DexAgent", "DexAgent／V2D"), "人類示範 → 機器人可行技能", "V2D 元件在 4090 跑通", "一段示範走完 ①–⑧", "M6"],
    [L("Recova", "Recova／DAgger"), "失敗狀態生成、復原、人類修正", "注入 2 種失敗＋新 seed ≥ 90% 准入（完成）", "人類修正資料", "M7"],
    [L("RESPRECT", "RESPRECT／ResFiT"), "Residual RL 與實機微調", "R2 感知 residual 抓取（完成）", "大量平行訓練、實機 SAC", "M8／M9"],
    [L("RAX"), "大規模線上探索與證據累積", "流程播放器；gate 回饋迴圈", "探索預算系統化", "M5"],
    [L("Auriga"), "任務無關代理、顯式任務狀態", "失敗摘要＋檢查器狀態", "校準 3D 感知統一介面", "—"],
    [L("GR00T 2", "GR00T 2（對照）"), "跨形態 WAM、System 2 復原", "N1.7 150k 混合式", "N2 權重可用時替換對照", "—"]],
    0.45, 1.35, 12.4, [2.7, 2.6, 3.9, 2.25, 0.95], { fontSize: 12, rowH: 0.44 });
  refs(s, ["Code as Policies", "ResFiT", "V2D", "DAgger", "Pink"]);
  s.addNotes("書目：Graph of Skills (arXiv 2604.05333, 2026)；GaP: A Graph-as-Policy Multi-Agent Self-Learning Harness (arXiv 2607.05369, 2026)；A Controlled Study of Models, Skills, Feedback, and Curriculum in Agentic Robotics（ASL，arXiv 2611.09030, 2026）；ASPIRE (arXiv 2607.00272, 2026)；Fewer Tokens, Better Action（PyRUA-Lean，arXiv 2610.01939, 2026）；DexAgent (arXiv 2609.35318, 2026)；NVIDIA Isaac Video to Data (github.com/nvidia-isaac/video_to_data)；Recova (arXiv 2610.01178, 2026)；DAgger (AISTATS 2011)；RESPRECT (arXiv 2401.14858, 2024)；ResFiT (arXiv 2509.19301, 2025)；GR00T 2 (research.nvidia.com/labs/gear/gr00t-2)；RAX (arXiv 2610.22496, 2026; robot-agent-exploration.com)；Auriga Technical Report (auriga.stelledge.com)。");
}

// ===== v7-P1. PyRUA-Dex: principle + pipeline =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("PyRUA-Dex ①：coding agent 在模擬中寫出分階段程式，部署時凍結執行", { placeholder: "title" });
  sub(s, "arXiv 2611.33144（2026-11）：開發時用 LLM、執行時不用；Bench2Dex 72.9 分（第一）、DexJoCo 88.5%");
  img(s, MD("pyrua_fig_method.png"), 0.45, 1.33, 8.3, 8.3 * 293 / 784, "論文 Fig. 2：輸入不含物體姿態與模擬狀態；Stage 1 八個 agent 探索 → 蒸餾成一支程式；Stage 2 一個 agent 依各階段失敗修瓶頸", 0.42);
  const vw = 2.4, vh = vw * 0.75, vy = 5.0;
  vid(s, "pyrua_b2d_12", 0.45, vy, vw, "Bench2Dex 任務 12（UR5＋RH56DFX）", vh, 0.24);
  vid(s, "pyrua_dj_hanoi", 0.45 + vw + 0.25, vy, vw, "DexJoCo 河內塔（雙臂，95.3%）", vh, 0.24);
  vid(s, "pyrua_piano-close", 0.45 + 2 * (vw + 0.25), vy, vw, "實機：雙手彈琴（凍結程式）", vh, 0.24);
  const X = 9.05, W = 3.85, col = ["A3332B", "2A63B8", "0E7C86", "23784A"];
  const head = (i, y, t) => { text(s, [B(["①", "②", "③", "④"][i] + " ", { color: col[i], fontSize: 16 }), B(t, { color: col[i] })], X, y, W, 0.32, { fontSize: 14, valign: "middle" }); };
  head(0, 1.33, "目標：成功率拆成各階段連乘");
  let y = fimg(s, "pyrua_sr", X + 0.1, 1.7, W - 0.1);
  text(s, [MI("r"), SB("k"), T("＝已到第 "), MI("k"), T("−1 段時，第 "), MI("k"), T(" 段成功的比例。對數梯度是 1/"), MI("r"), SB("k"),
    T("，所以最弱的一段修好，整體收益最大。")], X, y + 0.04, W, 0.68, { fontSize: 12, color: "3A4452" });
  head(1, 3.14, "探索（8 個 agent 平行）");
  bullets(s, ["每個 agent 一個訓練場景；卡住時回到模擬存檔，只重試那一段（每場景 ≤8 次）",
    "共用記憶：事件紀錄、各段筆記、成功過的函式；蒸餾 agent 逐段挑選，組成一支程式"], X, 3.48, W, 1.0, { fontSize: 12, gap: 3 });
  head(2, 4.55, "精修（1 個 agent）");
  bullets(s, ["32 個新場景的失敗依「第一個沒過的階段」分組，先修瓶頸",
    "只重跑到要修的那段；在 32 個驗證場景上不比原本差才替換（agent 只看得到計數）"], X, 4.89, W, 1.0, { fontSize: 12, gap: 3 });
  head(3, 5.98, "部署：凍結程式＋固定 runner");
  text(s, "每段檢查進出條件，失敗用 AGAIN 再跑；執行時 0 LLM、0 訓練網路（只用 SAM 3 分割）", X, 6.3, W, 0.56, { fontSize: 12, color: "3A4452" });
  refs(s, ["PyRUA-Dex 論文", "PyRUA-Dex 專案頁", "PyRUA-Lean（dex 分支）"]);
  s.addNotes("PyRUA-Dex 的核心是把成功率寫成各階段條件成功率的連乘（論文式 3）：SR = s·∏ r_k。因為 ∂logSR/∂r_k = 1/r_k，最不可靠的階段修好收益最大，所以整個開發流程都圍繞『找瓶頸、只修那段』。Stage 1 探索：8 個 Codex（GPT-6 Astra）各拿一個訓練場景，可以在模擬中存檔、回到卡住的階段重試（每場景最多 8 次），彼此共用事件紀錄、階段筆記與成功過的函式；探索到的路徑會編成以物體為參考的手掌路徑點（在握合／放開處切段），再補上閉迴路檢查。蒸餾 agent 依完成數 → 平均階段成功率 → 步數逐段挑選，組成一支程式。Stage 2 精修：每輪 32 個新場景，失敗依第一個沒過的階段分組；修改時用存檔只跑到該階段；在 32 個驗證場景不比原本差才替換。部署時程式凍結，不呼叫 LLM，也沒有訓練出來的策略網路。開發預算：探索 117 億 tokens、精修 66 億 tokens（26 個任務）。");
}

// ===== v7-P2. PyRUA-Dex: primitives, touch, real robot, limits =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("PyRUA-Dex ②：基本動作庫、觸覺與實機校正，以及它的限制", { placeholder: "title" });
  sub(s, "同一套基本動作從機器人描述檔產生，可用在 12 種手；實機靠馬達參數辨識讓模擬貼近真機，再把落差寫回模擬");
  const fw = 7.3, fh = fw * 360 / 784;
  img(s, MD("pyrua_fig_r2s2r.png"), 0.45, 1.33, fw, fh, "論文 Fig. 5：(a) 校正後的模擬（相機、手部驅動、指尖觸覺、物體）(b)(c) 模擬學、實機跑 (d) 實機回饋後的精修輪次", 0.42);
  const cy = 1.33 + fh + 0.5;
  text(s, "Bench2Dex 進度分數（26 任務、12 種手）", 0.45, cy, 4.9, 0.28, { fontSize: 12, bold: true, valign: "middle" });
  s.addChart(pres.charts.BAR, [{ name: "Bench2Dex 分數", labels: ["PyRUA-Dex", "ME-Dex 1.5", "GR00T N1.7＋觸覺", "GR00T N1.7", "π0.5"], values: [72.9, 70.5, 44.6, 42.1, 42.0] }],
    { x: 0.45, y: cy + 0.28, w: 4.9, h: 7.02 - cy - 0.28, barDir: "bar", catAxisOrientation: "maxMin", chartColors: ["A3332B", "9AA3AE", "9AA3AE", "9AA3AE", "9AA3AE"],
      showValue: true, dataLabelPosition: "outEnd", valAxisHidden: true, valAxisMaxVal: 85, valAxisMinVal: 0, showLegend: false,
      showTitle: false, barGapWidthPct: 35, ...chartText, catAxisLabelFontSize: 11, dataLabelFontSize: 11, dataLabelFormatCode: "0.0", valGridLine: { style: "none" }, objectName: nm("chart") });
  vid(s, "pyrua_open-box", 5.5, cy + 0.02, 2.25, "實機：開盒子", 2.25 * 0.75, 0.24);
  const X = 8.0, W = 4.9, col = ["2A63B8", "0E7C86", "8A6A00"];
  const head = (i, y, t) => { text(s, [B(["①", "②", "③"][i] + " ", { color: col[i], fontSize: 16 }), B(t, { color: col[i] })], X, y, W, 0.32, { fontSize: 14, valign: "middle" }); };
  head(0, 1.33, "基本動作庫：每個呼叫都回報原因");
  text(s, [T("所有動作回傳 "), T("Outcome(ok, reason, data, steps)", { fontFace: "Courier New" }), T("。move_to 先規劃整段再動，事前就回報 "),
    T("ik_unreachable", { fontFace: "Courier New" }), T("（附最近可達姿態）等原因；grasp(size) 依尺寸自己挑手指和開口。")], X, 1.67, W, 0.95, { fontSize: 12, color: "3A4452" });
  head(1, 2.68, "觸覺：主要看關節落後量");
  text(s, "模擬的觸覺圖太粗（只在正對指腹的平面有反應），程式改用「指令位置 − 實際位置」判斷有沒有碰到、握住。", X, 3.02, W, 0.6, { fontSize: 12, color: "3A4452" });
  head(2, 3.66, "實機：手部馬達參數辨識（44 個關節）");
  let y = fimg(s, "pyrua_pd", X + 0.1, 4.0, W - 0.2);
  y = fimg(s, "pyrua_sysid", X + 0.1, y + 0.02, W - 0.2);
  text(s, "每個關節只擬合摩擦 f 和 armature a（Nelder–Mead，10／50／150°/s 單關節運動）；誤差 0.8–3.1° → 0.12–0.18°。實機落差寫回模擬再精修：6 任務 119 → 168／192。", X, y + 0.03, W, 0.8, { fontSize: 12, color: "3A4452" });
  box(s, X, 6.0, W, 1.02, { fill: "FBEFE6", line: "B4531F" });
  text(s, [B("主要限制", { color: "B4531F", breakLine: true }),
    T("持續接觸、力與滑移弱：倒水換手、煎鍋、拼圖接近 0；精修救不了「從沒成功過」的階段；每個任務各自學（中位數 4.27 億 tokens）；實機可靠度是在校正後的模擬裡量的", { color: "3A4452" })],
    X + 0.12, 6.04, W - 0.24, 0.96, { fontSize: 12 });
  refs(s, ["PyRUA-Dex 論文", "PyRUA-Dex 專案頁", "Bench2Dex"]);
  s.addNotes("基本動作庫（codebox）從機器人描述檔生成，手部有 shape／close／grasp(size)／release／holding／feel，手臂有 move_to／arc／雙臂呼叫，感知有 segment（SAM 3）／locate／relocate／look／probe；全部回傳 Outcome(ok, reason, data, steps)，失敗原因是程式分支的依據。觸覺：Bench2Dex 的觸覺圖只在正對指腹的平面有反應，所以程式主要靠關節落後量判斷接觸。實機（2×FR3、2×Sharpa Wave SE、ZED-M、腕部 D405）：論文式 5 是 PD 驅動模型，式 6 對每個關節以 Nelder–Mead 擬合摩擦與 armature，單關節運動 10／50／150°/s；追蹤誤差由原廠模型的 0.80–3.1° 降到 0.12–0.18°。實機與模擬的落差寫回校正後的模擬，再做一輪精修；6 個任務 119／192 → 168／192（驗證場景是在校正後的模擬裡數的）。限制皆為論文自述。");
}

// ===== v7-P3. PyRUA-Dex vs ours =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("PyRUA-Dex 對照我們：差異、缺點與可導入的做法", { placeholder: "title" });
  sub(s, "兩者執行時都不靠 LLM；它強在「開發迴路」的效率，我們強在接觸段與元件組合的可驗證性");
  const H = (t) => ({ text: t, options: { bold: true } });
  const rows = [["面向", "PyRUA-Dex", "我們（OpenArm＋O6）"],
    [H("接觸段"), "程式＋閾值；倒水換手、煎鍋接近 0", "VLA 負責；抓取加 residual RL"],
    [H("執行時 LLM"), "0（凍結程式）", "正常路徑 0；失敗才走 L3／M5"],
    [H("技能怎麼找"), "8 agent 平行＋存檔重試＋共用記憶", "人工常數；單 agent 抓取 0／10"],
    [H("修正迴路"), "依各段成功率修瓶頸，局部重跑", "逐個失敗診斷，整集重跑（約 2 分）"],
    [H("准入"), "32 個驗證場景不比原本差", "新 seed ≥90%＋耦合／impact 重跑"],
    [H("可達性"), "move_to 事前回報不可達", "事後才發現（M4 撞杯、seed 3445）"],
    [H("流程表示"), "一支 Python 程式＋固定 runner", "執行圖 JSON＋有版本的登錄檔"],
    [H("開發成本"), "每任務中位數 4.27 億 tokens", "約為它的千分之一"],
    [H("實機"), "馬達辨識＋real→sim：62% → 88%", "M9 規劃中"]];
  table(s, rows, 0.45, 1.33, 7.45, [1.25, 3.0, 3.2], { fontSize: 12, rowH: 0.48 });
  const X = 8.15, W = 4.75;
  text(s, "可導入的做法（依優先順序）", X, 1.33, W, 0.32, { fontSize: 14, bold: true, valign: "middle" });
  const items = [["①", "存檔＋局部重跑", "在階段入口存 Isaac Lab 狀態，只重跑要修的那段", "現在", "23784A"],
    ["②", "各階段條件成功率表", [T("失敗依第一個沒過的檢查點分組，先修 "), MI("r"), SB("k"), T(" 最低的段")], "現在", "23784A"],
    ["③", "事前可達檢查", "Pink IK 先試算整段，回報不可達＋最近可達姿態", "現在", "23784A"],
    ["④", "統一 Outcome 回傳", "op 回傳 (ok, reason, data, steps)，依 reason 選邊", "現在", "23784A"],
    ["⑤", "示範只學目標姿態", "示範 → 物體座標系目標姿態；路徑由 cuRobo 規劃", "M6", "2A63B8"],
    ["⑥", "手部馬達參數辨識", "O6 每關節擬合摩擦＋armature；關節落後量當接觸訊號", "M9 前", "8A6A00"]];
  items.forEach(([n, t, d, tag, c], i) => {
    const y = 1.72 + i * 0.68;
    text(s, n, X, y, 0.34, 0.32, { fontSize: 16, bold: true, color: c, valign: "middle" });
    text(s, t, X + 0.36, y, 2.9, 0.32, { fontSize: 14, bold: true, valign: "middle" });
    const pw = tw(tag, 11) + 0.22; pill(s, X + W - pw, y + 0.03, tag, c);
    text(s, d, X + 0.36, y + 0.32, W - 0.36, 0.34, { fontSize: 12, color: "3A4452", valign: "top" });
  });
  text(s, [B("不引入：", { color: "A3332B" }), T("接觸段改寫成純程式；每任務數億 tokens 的預算", { color: "3A4452" })], X, 5.86, W, 0.3, { fontSize: 12, valign: "middle" });
  box(s, 0.45, 6.38, 12.45, 0.62, { fill: "E4F1E8", line: "23784A" });
  text(s, [B("結論：", { color: "23784A" }), T("接觸段交給 VLA＋residual RL，正好避開它自承的弱點；要學的是它的開發迴路：存檔局部重跑、各段成功率、事前可達檢查。")],
    0.65, 6.4, 12.1, 0.58, { fontSize: 14, valign: "middle" });
  refs(s, ["PyRUA-Dex 論文", "cuRobo", "M5 報告"]);
  s.addNotes("左表逐項對照。PyRUA-Dex 的程式在接觸段靠閾值，論文自述持續接觸、力與滑移是弱點（倒水換手等接近 0）；我們把接觸交給 VLA、抓取用 residual RL 修感知誤差，正好避開。我們的缺點在開發迴路：技能常數靠人工、修一個失敗要重跑整集、不可達要事後才發現。右側 ①–④ 只改工具與報表，不需新資料，可先做：①在每個階段入口存 Isaac Lab 狀態，修改時只重跑該段（類似 DAgger 從失敗狀態收資料的精神，但這裡是重放驗證，不是訓練）；②各段條件成功率；③Pink IK 事前試算；④統一回傳格式。⑤留到 M6：示範只提供物體座標系的目標姿態，中間路徑交給 cuRobo／cuMotion 規劃，不花 token 試誤。⑥留到 M9 前：O6 手部馬達參數辨識。");
}

// ===== v8-D1. DexAgent: pipeline =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("DexAgent ①：一段人手影片 → 經模擬驗證的場景與軌跡 → 機器人訓練資料", { placeholder: "title" });
  sub(s, "arXiv 2609.35318（Stanford／Columbia，2026-09）：VLM agent 只在離線生成資料；實機只跑用這些資料微調的 π0.5");
  const fw = 8.4; img(s, MD("v8_dex_method.png"), 0.45, 1.33, fw, fw * 645 / 2000, "論文 Fig. 2：四個階段都從工具庫挑技能（產生資產、姿態、動作）和驗證器（用模擬互動判定），全部通過才進下一段", 0.42);
  const vw = 2.55, vh = vw * 0.75, vy = 4.62;
  vid(s, "v8_dex_human", 0.45, vy, vw, "① 人手示範：開抽屜", vh, 0.24);
  vid(s, "v8_dex_sim", 0.45 + vw + 0.22, vy, vw, "② 重建的模擬與軌跡", vh, 0.24);
  vid(s, "v8_dex_roll", 0.45 + 2 * (vw + 0.22), vy, vw, "③ 實機 π0.5（6× 速）", vh, 0.24);
  const X = 9.1, W = 3.8, col = ["2A63B8", "0E7C86", "8A6A00", "23784A"];
  const head = (i, y, t) => text(s, [B(["①", "②", "③", "④"][i] + " ", { color: col[i], fontSize: 16 }), B(t, { color: col[i] })], X, y, W, 0.32, { fontSize: 14, valign: "middle" });
  const body = (y, t, h) => text(s, t, X, y, W, h, { fontSize: 12, color: "3A4452" });
  head(0, 1.33, "語意理解");
  body(1.66, "輸出 scene_semantics.json：物件與類型（剛體／關節／可變形）、子目標、由哪隻手做、看得到的完成條件", 0.62);
  head(1, 2.36, "依物體性質重建模擬");
  body(2.69, "剛體查輪廓、尺度、質量、靜置；關節查軸與行程；可變形查拓樸。擺位用模擬與影片的遮罩 IoU 最佳化", 0.62);
  head(2, 3.39, "軌跡最佳化");
  body(3.72, "目標手姿：人手重定向、重現接觸或抓取合成；再做搖晃、滑動壓力測試。手臂用 IK，關鍵姿態之間的連接動作由 LLM 寫程式產生", 0.82);
  head(3, 4.62, "資料生成");
  body(4.95, "1,500 個初始狀態留 500 個可行；VOID 抹掉人手、Blender 重貼圖、加腕部視角 → 微調 π0.5", 0.62);
  box(s, X, 5.72, W, 1.28, { fill: "E7EEF8", line: "2A63B8" });
  text(s, [B("核心迴圈", { color: "2A63B8", breakLine: true }), T("產生 → 驗證 → 修正，直到所有驗證器通過；每段上限 100 回合。下游卡住時用 report_blocked 退回上游重做", { color: "3A4452" })],
    X + 0.12, 5.76, W - 0.24, 1.2, { fontSize: 12 });
  refs(s, ["DexAgent 論文", "DexAgent 專案頁", "DexAgent 程式碼"]);
  s.addNotes("DexAgent 是 Human2Sim2Robot 框架：輸入一段第一人稱人手 RGB 影片加一句任務描述，VLM agent 分四段產生機器人訓練資料。每一段 agent 都從工具庫挑『技能』（產生資產、姿態或動作的函式）與『驗證器』（用模擬互動判定接受或拒絕），或自己寫新的；產生、驗證、修正循環到所有驗證器通過才往下。Stage 1 語意理解；Stage 2 依物體性質重建（剛體、關節、可變形各有驗證器），用遮罩 IoU 擺位；Stage 3 目標手姿來自重定向、接觸重現或抓取合成，經搖晃、滑動壓力測試，手臂 IK，連接動作由 LLM 寫；Stage 4 隨機化初始狀態（1500 留 500），用 VOID 抹掉人手、Blender 重貼圖、加腕部視角，拿來微調 π0.5。LLM 只在離線生成資料時使用。");
}

// ===== v8-D2. DexAgent: tool library, results, limits =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("DexAgent ②：自我演化的工具庫、結果與限制", { placeholder: "title" });
  sub(s, "新工具通過驗證就留下，後面的影片處理得更快；閉迴路成功率是最強基準的 3.5 倍");
  text(s, "閉迴路 π0.5 成功率（11 個實機任務 × 10 次，平均 %）", 0.45, 1.33, 4.7, 0.28, { fontSize: 12, bold: true, valign: "middle" });
  s.addChart(pres.charts.BAR, [{ name: "成功率", labels: ["DexAgent", "SPIDER", "V2D", "GPT-6 Astra", "Do as I Do", "TopoRetarget"], values: [63.6, 18.2, 17.3, 16.4, 10.9, 8.2] }],
    { x: 0.45, y: 1.61, w: 4.7, h: 2.45, barDir: "bar", catAxisOrientation: "maxMin", chartColors: ["23784A", "9AA3AE", "9AA3AE", "9AA3AE", "9AA3AE", "9AA3AE"],
      showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0", valAxisHidden: true, valAxisMaxVal: 80, valAxisMinVal: 0, showLegend: false,
      showTitle: false, barGapWidthPct: 35, ...chartText, catAxisLabelFontSize: 11, dataLabelFontSize: 11, valGridLine: { style: "none" }, objectName: nm("chart") });
  img(s, MD("v8_dex_lifelong.png"), 5.35, 1.33, 3.45, 3.45 * 550 / 703, null);
  const lw = 5.9; img(s, MD("v8_dex_library.png"), 0.45, 4.42, lw, lw * 496 / 2000, "論文 Fig. 4（右上）：處理 100 段影片，工具庫長到 85 技能、168 驗證器，每段時間 4.3 h → 13 分鐘；下：工具庫分類", 0.42);
  vid(s, "v8_dex_rope", 6.55, 4.42, 2.25, "實機：打繩結（6× 速）", 2.25 * 0.75, 0.24);
  const X = 9.1, W = 3.8, col = ["2A63B8", "23784A", "8A6A00"];
  const head = (i, y, t) => text(s, [B(["①", "②", "③"][i] + " ", { color: col[i], fontSize: 16 }), B(t, { color: col[i] })], X, y, W, 0.32, { fontSize: 14, valign: "middle" });
  const body = (y, t, h) => text(s, t, X, y, W, h, { fontSize: 12, color: "3A4452" });
  head(0, 1.33, "工具庫：只增不改");
  body(1.66, "新技能要通過驗證器、再加一輪驗證，並另外生成 3 個變體都通過才收錄；改良一律另開分支（fork），不覆寫原版", 0.82);
  head(1, 2.56, "結果");
  body(2.89, "OakInk 重定向 85.7%；實機開迴路重播 11／11 任務（10 次有 1 次成功即算）；閉迴路 63.6% vs SPIDER 18.2%", 0.82);
  head(2, 3.79, "LLM 什麼時候用");
  body(4.12, "只在離線生成資料；實機上只跑 π0.5（頭部＋雙腕相機），沒有 LLM 迴圈", 0.6);
  box(s, X, 4.85, W, 2.17, { fill: "FBEFE6", line: "B4531F" });
  text(s, [B("主要限制", { color: "B4531F", breakLine: true }),
    T("作者：語意或幾何錯誤、驗證不完整；沒抓到的錯會經工具庫傳下去；力敏感互動即使模擬通過仍會失敗。", { color: "3A4452", breakLine: true }),
    T("我們看：每任務只有一段示範、10 次試驗；開迴路 1／10 即算過太寬；每段影片數小時 LLM，未報 token／成本；VOID 需 40 GB GPU；單一機台", { color: "3A4452" })],
    X + 0.12, 4.89, W - 0.24, 2.1, { fontSize: 12 });
  refs(s, ["DexAgent 論文", "DexAgent 專案頁", "DexAgent 程式碼"]);
  s.addNotes("工具庫：技能與驗證器都是有型別參數的 Python 函式。新的重建技能要同時通過它的驗證器、再過一輪額外驗證器，並另外生成 3 個變體也通過才收錄；改良都另開分支，不覆寫。處理 EgoDex 100 段影片後工具庫到 85 技能、168 驗證器（論文定稿時 103／188，程式碼裡約 151／208）；第一段 4.3 小時，技能重用後 2.2 小時，資產重用後 13.1 分鐘。結果：HOI4D 重建 F-5 0.83（剛體），OakInk 重定向 85.7%，實機開迴路 11／11（判定是 10 次中至少 1 次成功），π0.5 閉迴路 11 任務平均 63.6%，SPIDER 18.2%、V2D 17.3%、GPT-6 Astra 零樣本 16.4%。程式碼 MIT、一個壓縮過的 commit，π0.5 微調程式與資料未釋出。");
}

// ===== v8-V1. VABAR: what it measures =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("VABAR ①：評估 coding agent 組合技能的模擬基準", { placeholder: "title" });
  sub(s, "arXiv 2611.06881（Berkeley＋NVIDIA，2026-11）：工作站固定、物件在界內變化；6 類任務 × 2 難度＋33 個技能");
  const fw = 6.4; img(s, MD("v8_vabar_main.png"), 0.45, 1.33, fw, fw * 1108 / 2000, "論文 Fig. 2：任務定義（初始／目標設定、資產、機器人）→ L1／L2 可接受的變異 → 策略評估", 0.42);
  const vy = 1.33 + fw * 1108 / 2000 + 0.5, vw = 3.08;
  vid(s, "v8_vabar_gear", 0.45, vy, vw, "齒輪嚙合（人寫的技能圖）", vw * 360 / 640, 0.24);
  vid(s, "v8_vabar_usb", 0.45 + vw + 0.24, vy, vw, "USB-C 插入", vw * 360 / 640, 0.24);
  const X = 7.15, W = 5.75, col = ["2A63B8", "0E7C86", "8A6A00", "23784A"];
  const head = (i, y, t) => text(s, [B(["①", "②", "③", "④"][i] + " ", { color: col[i], fontSize: 16 }), B(t, { color: col[i] })], X, y, W, 0.32, { fontSize: 14, valign: "middle" });
  const body = (y, t, h) => text(s, t, X, y, W, h, { fontSize: 12, color: "3A4452" });
  head(0, 1.33, "任務類別與實例");
  let y = fimg(s, "vabar_task", X + 0.1, 1.68, W - 0.2);
  body(y + 0.02, "環境、機器人、資產、可接受的物件配置與分布、可量測的成功條件；每格（任務 × L1／L2）凍結 30 個實例，共 12 格", 0.45);
  head(1, 2.95, "33 個技能（MORSL 擴充）");
  body(3.28, "感知（SAM 3、GroundingDINO、VLM）、抓取、cuRobo 運動規劃與執行、驗證；策略就是把技能接成一張圖或一段程式", 0.45);
  head(2, 3.83, "診斷式執行紀錄：每一段對應一種失敗");
  y = fimg(s, "vabar_flow", X + 0.1, 4.18, W - 0.2);
  body(y + 0.02, "感知（o→ŝ）、程式／技能選擇（ŝ→a）、抓取／運動／接觸（a→s′）、驗證與復原（s′→e）", 0.45);
  head(3, 5.55, "比較三種寫法");
  body(5.88, "GaP-Human（人寫的技能圖）、Claude Code 直接寫程式（無機器人框架）、GaP 由同一模型自動產生技能圖；另在專案頁比 8 個 coding 模型", 0.62);
  refs(s, ["VABAR 論文", "VABAR 專案頁", "VABAR 程式碼"]);
  s.addNotes("VABAR＝Variational Automation Benchmark for Agentic Robotics。它針對『變異式自動化』：工作站固定、任務重複，但物件形狀與姿態在已知範圍內變化。一個任務類別寫成 T=(E,R,A,O,p_O,S)，實例是從 p_O 抽出的物件與 SE(3) 姿態；變異要守五條規則（任務不變、物理可行、機器人可達、難度可控、技能保留）。6 類任務：工具分類、掛工具、齒輪嚙合、針筒裝箱、USB-C 插入、理線，各分 L1／L2，每格凍結 30 個實例。技能庫 33 個（感知、抓取、cuRobo 運動、驗證）。執行紀錄把每一步拆成 s→o→ŝ→a→(s′,C)→e，每一段對應一種失敗來源，可以做失敗歸因。比較對象：人寫的 GaP 技能圖、Claude Code 直接寫程式、GaP 自動生成。全部只在模擬（Newton 與 Isaac Lab-Arena）。");
}

// ===== v8-V2. VABAR: results, case, limits =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("VABAR ②：結果、失敗歸因、回饋迭代與限制", { placeholder: "title" });
  sub(s, "自動產生的技能圖贏過直接寫程式，但 12 格全部輸給人寫的圖；失敗主要在運動規劃與雜亂場景的感知");
  text(s, "L1 成功率（%，每格 30 個實例）", 0.45, 1.33, 7.2, 0.28, { fontSize: 12, bold: true, valign: "middle" });
  const L = ["工具分類", "掛工具", "齒輪嚙合", "針筒裝箱", "USB-C 插入", "理線"];
  s.addChart(pres.charts.BAR, [{ name: "人寫圖（Newton）", labels: L, values: [47.1, 86.7, 100, 87.0, 86.7, 46.7] },
    { name: "GaP 自動產生", labels: L, values: [26.7, 33.3, 70.0, 33.3, 36.7, 36.7] }, { name: "Claude Code 直接寫", labels: L, values: [0, 16.7, 0, 0, 0, 3.3] }],
    { x: 0.45, y: 1.61, w: 7.2, h: 2.75, barDir: "col", barGrouping: "clustered", chartColors: ["5A6472", "2A63B8", "B4531F"], showValue: true, dataLabelPosition: "outEnd",
      dataLabelFormatCode: "0", valAxisHidden: true, valAxisMaxVal: 115, valAxisMinVal: 0, showLegend: true, legendPos: "t", barGapWidthPct: 40,
      ...chartText, catAxisLabelFontSize: 11, dataLabelFontSize: 9, valGridLine: { style: "none" }, objectName: nm("chart") });
  const jw = 3.9; img(s, MD("v8_vabar_jam.png"), 0.45, 4.55, jw, jw * 974 / 1614, null);
  vid(s, "v8_vabar_unjam", 4.55, 4.55, 3.1, "案例：針筒卡箱 → agent 讀物理狀態找原因 → 加「推開再驗證」技能後完成（論文 Fig. 5）", 3.1 * 290 / 640, 0.62);
  const X = 7.9, W = 5.0, col = ["2A63B8", "8A6A00", "23784A"];
  const head = (i, y, t) => text(s, [B(["①", "②", "③"][i] + " ", { color: col[i], fontSize: 16 }), B(t, { color: col[i] })], X, y, W, 0.32, { fontSize: 14, valign: "middle" });
  const body = (y, t, h) => text(s, t, X, y, W, h, { fontSize: 12, color: "3A4452" });
  head(0, 1.33, "結果");
  body(1.66, "GaP 自動產生在 11／12 格贏過 Claude Code 直接寫程式（後者多數是 0）；但每一格都低於人寫的技能圖", 0.62);
  head(1, 2.36, "失敗歸因");
  body(2.69, "變異小時以運動規劃為主（掛工具 L1 100%、USB-C L2 96%）；雜亂場景感知比例升到 56–58%（工具分類、針筒裝箱 L2）", 0.62);
  head(2, 3.39, "回饋迭代（專案頁）");
  body(3.72, "8 個模型零樣本只差幾分，給兩輪執行回饋後拉開約 30 分（Opus 5.5 77、人 82）。針筒卡箱：加推開技能後 8 → 16／30（同輪還改了別的，增益不能全算在它）", 1.0);
  box(s, X, 4.85, W, 1.85, { fill: "FBEFE6", line: "B4531F" });
  text(s, [B("主要限制", { color: "B4531F", breakLine: true }),
    T("作者：自動產生仍不如人寫；沒有拆開「框架」與「技能庫」的貢獻；Newton 與 Isaac Lab-Arena 結果不同；更難的測試集尚未釋出。", { color: "3A4452", breakLine: true }),
    T("我們看：只有模擬、沒有實機；每格 N＝30、無信賴區間；沒有 VLA 或模仿學習基準；計算重（最多 90 GB GPU、一格數小時）；和作者自家 GaP／MORSL 綁得緊", { color: "3A4452" })],
    X + 0.12, 4.89, W - 0.24, 2.1, { fontSize: 12 });
  refs(s, ["VABAR 論文", "VABAR 專案頁", "VABAR 程式碼"]);
  s.addNotes("表 II（N=30）：人寫技能圖在 Newton 上 L1 介於 46.7–100%；GaP 由 Claude Opus 5 自動產生的圖 26.7–70%；Claude Code 直接寫程式幾乎全是 0（掛工具 16.7%、理線 3.3%）。GaP 在 12 格中 11 格贏過 Claude Code，但全部低於人寫的圖。表 III 失敗來源：低變異格以運動規劃為主，雜亂場景感知比例升高。專案頁另比 8 個 coding 模型：零樣本只差幾分，兩輪執行回饋後最好的 Opus 5.5 77、人 82，最差約 44。針筒裝箱 L2 案例：從物理狀態診斷卡箱，加推開再驗證的技能，8/30 → 13/30 → 16/30，但每輪同時改了多項。限制中『作者』與『我們看』分開列。程式碼 Apache-2.0，需要 Linux＋NVIDIA GPU、約 12 GB 安裝。");
}

// ===== v8-E. DexAgent / VABAR vs ours =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("DexAgent、VABAR 對照我們：差異與可導入的做法", { placeholder: "title" });
  sub(s, "DexAgent 是 M6「示範 → 技能」的範本；VABAR 提供的是評估方法：分層變異與逐段失敗歸因");
  const H = (t) => ({ text: t, options: { bold: true } });
  const rows = [["面向", "DexAgent", "VABAR", "我們"],
    [H("目的"), "人手影片 → 訓練資料", "評估 agent 組技能", "可部署的倒水技能系統"],
    [H("LLM 做什麼"), "離線建場景、寫驗證器與動作", "寫／改技能圖或程式", "失敗時修補、提案改圖"],
    [H("驗證"), "依物體性質選驗證器", "執行紀錄逐段歸因", "G1／G3／G5＋新 seed 准入"],
    [H("執行時"), "π0.5（學習）", "凍結的技能圖", "技能＋VLA，0 token"],
    [H("實機"), "11 任務 63.6%", "無", "M9 規劃"],
    [H("成本"), "每段影片 2–4 h", "每格數小時 GPU", "低"],
    [H("弱點"), "沒抓到的錯會傳下去", "只在模擬", "技能常數靠人工"]];
  table(s, rows, 0.45, 1.33, 7.45, [1.15, 2.1, 2.1, 2.1], { fontSize: 12, rowH: 0.5 });
  const X = 8.15, W = 4.75;
  text(s, "可導入的做法（依優先順序）", X, 1.33, W, 0.32, { fontSize: 14, bold: true, valign: "middle" });
  const items = [["①", "失敗四段歸因", "感知／程式選擇／動作與接觸／驗證，寫進每集紀錄", "現在", "23784A"],
    ["②", "凍結的 L1／L2 測試集", "新 seed 改成固定實例，依變異程度分層報告", "現在", "23784A"],
    ["③", "新技能准入加變體", "除了新 seed，再生成 3 個變體都要過；只 fork 不覆寫", "現在", "23784A"],
    ["④", "依物體性質選驗證器", "剛體查靜置與搖晃、關節查軸與行程", "M6", "2A63B8"],
    ["⑤", "M6 前三段照 DexAgent", "影片 → 子目標與物件 → 重建驗證 → 目標手姿", "M6", "2A63B8"],
    ["⑥", "跨階段回退", "下游卡住時回報上游重做（report_blocked）", "M6", "2A63B8"]];
  items.forEach(([n, t, d, tag, c], i) => {
    const y = 1.72 + i * 0.68;
    text(s, n, X, y, 0.34, 0.32, { fontSize: 16, bold: true, color: c, valign: "middle" });
    text(s, t, X + 0.36, y, 3.4, 0.32, { fontSize: 14, bold: true, valign: "middle" });
    const pw = tw(tag, 11) + 0.22; pill(s, X + W - pw, y + 0.03, tag, c);
    text(s, d, X + 0.36, y + 0.32, W - 0.36, 0.34, { fontSize: 12, color: "3A4452", valign: "top" });
  });
  text(s, [B("不引入：", { color: "A3332B" }), T("VOID／Blender 重渲染；VABAR 整套任務", { color: "3A4452" })], X, 5.86, W, 0.3, { fontSize: 12, valign: "middle" });
  box(s, 0.45, 6.38, 12.45, 0.62, { fill: "E4F1E8", line: "23784A" });
  text(s, [B("結論：", { color: "23784A" }), T("兩者都不改變我們的三層分工；①–③ 只改紀錄與准入規則，可以先做；④–⑥ 留到 M6，與路徑規劃（cuRobo）的做法一起用。")],
    0.65, 6.4, 12.1, 0.58, { fontSize: 14, valign: "middle" });
  refs(s, ["DexAgent 論文", "VABAR 論文", "PyRUA-Dex 論文"]);
  s.addNotes("左表逐項對照。DexAgent 和我們都把 LLM 放在離線或失敗時，執行時不靠 LLM；它的執行端是學習的 π0.5，我們是技能加 VLA。VABAR 是評估基準，只在模擬，沒有 VLA 基準。可導入：①失敗四段歸因（VABAR 的執行紀錄），和 PyRUA-Dex 的各段條件成功率表合併成一張報表；②把新 seed 改成凍結的 L1／L2 實例集，分層報告；③新技能准入時另外生成 3 個變體都要通過（DexAgent 的工具准入規則），工具只 fork 不覆寫，對應我們 registry 的版本規則；④依物體性質選驗證器；⑤M6 前三段照 DexAgent：影片 → 子目標與物件 → 重建並驗證 → 目標手姿，中間路徑交給 cuRobo；⑥下游失敗回報上游重做。不引入：DexAgent 的 VOID／Blender 重渲染（需 40 GB GPU，我們已在模擬中直接收資料）；VABAR 的任務本身與我們不同。");
}

// ===== 16. Conclusion =====
{
  const s = pres.addSlide({ masterName: "CLOSE_DARK" });
  s.addText("結論與現行部署", { placeholder: "title" });
  const pts = [[FA.FaLayerGroup, "三層分工有效", "技能管移動、VLA 管接觸、LLM 只在必要時出現；部署 v3 新 seed 50／50，正常路徑 0 token"],
    [FA.FaListCheck, "技能生產可流程化", "檢查器 → 基準 → RL 補強 → 整合測試 → 新 seed 准入 → 登錄；耦合由 impact 自動列出重驗"],
    [FA.FaArrowsRotate, "失敗變成可驗證的修改", "人工（M4 v2）與 LLM（M5 v3）的改圖走同一條路：診斷 → gate → 模擬 → 新 seed → 重跑 → 准入"],
    [FA.FaDatabase, "下一步缺資料，不缺方法", "M6 示範、M7 人類修正需要錄製；M8 需要 Pegasus 執行規則；M9 需要實機介面"]];
  const pcol = ["2F8F5B", "0E7C86", "B4531F", "8A6A00"];
  for (const [i, [Ic, t, d]] of pts.entries()) { const x = 0.6 + (i % 2) * 6.2, y = 1.3 + Math.floor(i / 2) * 1.6;
    await icon(s, Ic, x, y + 0.04, 0.5, pcol[i]);
    text(s, [B(t, { fontSize: 18, color: C.background1, breakLine: true }), T(d, { fontSize: 14, color: C.background2 })], x + 0.65, y, 5.35, 1.45); }
  box(s, 0.6, 4.6, 8.15, 2.5, { fill: "26313F" });
  await icon(s, FA.FaTerminal, 0.8, 4.72, 0.3, "2F8F5B");
  text(s, "部署指令（registry/DEPLOYED.json → graph.pour_water.v3）", 1.18, 4.7, 7.4, 0.32, { fontSize: 14, bold: true, color: "FFFFFF" });
  const cmd = ["A=~/Gits/IsaacLab-GR00T/agents/openarm-agentbot", "cd ~/Gits/IsaacLab-GR00T/engines/sim/IsaacLab   # 必須在這裡執行", "PYTHONPATH=$A python -m openarm_agent run <chain_local.sh 共通參數> \\", "  --exec_graph $A/registry/graph_pour_water_v3.json \\", "  --registry $A/registry/registry.json --registry_strict \\", "  --registry_pipeline pipeline.pour_water.v3 \\",
    "  --vla <host>:3333 --vla_hybrid --vla_hold right \\", "  --vla_stops '<停止參數 JSON>'"];
  text(s, cmd.map((l, i) => T(l, { breakLine: i < cmd.length - 1 })), 0.8, 5.05, 7.85, 2.0, { fontSize: 12, color: "DDE3EA", fontFace: "Courier New", paraSpaceAfter: 0 });
  box(s, 8.95, 4.6, 3.75, 2.5, { fill: "26313F" });
  const lk = [["進度總覽", "M1–M9 狀態、指令、影片"], ["流程播放器", "影片＋可點時間軸"], ["M5 報告", "M1–M5 各有里程碑報告"]];
  await icon(s, FA.FaLink, 9.15, 4.72, 0.3, "2A63B8");
  text(s, "報告連結", 9.53, 4.7, 3.0, 0.32, { fontSize: 14, bold: true, color: "FFFFFF" });
  text(s, lk.flatMap(([n, d], i) => [T(n, { hyperlink: { url: LINK[n] }, color: "8FB4EA", bold: true, fontSize: 14, breakLine: true }),
    T(d, { color: "AEB8C4", fontSize: 12, breakLine: i < lk.length - 1, paraSpaceAfter: 6 })]), 9.15, 5.1, 3.4, 1.9);
  s.addNotes("四個結論對應：架構有效、流程可固定、失敗變成可驗證的修改（人工與 LLM 同一條准入路徑）、下一步缺的是資料與執行規則。下方是現行部署的執行指令（共通參數見 agents/openarm-agentbot/tools/chain_local.sh；工作目錄必須是 engines/sim/IsaacLab）與報告連結。");
}

// ===== v6-appendix divider =====
{
  const s = pres.addSlide({ masterName: "CLOSE_DARK" });
  s.addText("附錄", { placeholder: "title" });
  const ap = [["A", "為什麼分工要混合：P2–P4 對照實驗", "p.26"], ["B", "Residual RL ①–④：原理、怎麼抓、怎麼訓練、結果", "p.27–30"],
    ["C", "M3 執行圖的 JSON 格式", "p.31"], ["D", "流程播放器：部署 v3 seed 4252", "p.32"]];
  ap.forEach(([k, t, p], i) => text(s, [B(`附錄 ${k}　`, { color: "6FC495" }), T(t, { color: "FFFFFF" }), T(`　${p}`, { color: "AEB8C4" })],
    0.6, 1.5 + i * 0.7, 11.5, 0.5, { fontSize: 20, valign: "middle" }));
}

// ===== 3. Evidence A =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("附錄 A　為什麼分工要混合：P2–P4 對照實驗", { placeholder: "title" });
  sub(s, "DR 開；全 VLA 只測了無額外誤差的一組（P3.2）；ZED 2i＋SAM3 的估計姿態可取代真值");
  s.addChart(pres.charts.BAR, [{ name: "全技能", labels: ["無額外誤差", "＋10 mm 誤差"], values: [39, 21] }, { name: "全 VLA", labels: ["無額外誤差", "＋10 mm 誤差"], values: [41, null] },
    { name: "混合式", labels: ["無額外誤差", "＋10 mm 誤差"], values: [49, 48] }],
    { x: 0.45, y: 1.35, w: 4.9, h: 2.95, barDir: "col", showValue: true, dataLabelPosition: "outEnd", chartColors: [THEME.colors.accent1, THEME.colors.accent2, THEME.colors.accent5], valAxisMaxVal: 55, valAxisMinVal: 0,
      showTitle: true, title: "放好杯（／50）；全 VLA 的 10 mm 組未測", showLegend: true, legendPos: "b", ...chartText, objectName: nm("chart") });
  vid(s, "p33_skill10_2", 5.55, 1.35, 2.6, "10 mm 誤差，全技能：沒對準握把", 1.95, 0.4);
  vid(s, "p33_hybrid10_2", 8.3, 1.35, 2.6, "同 seed，混合式：VLA 補最後幾公分", 1.95, 0.4);
  img(s, P("report/v/img/p2_masks.jpg"), 11.05, 1.35, 1.8, 1.128, "SAM3 分割杯、墊、瓶", 0.42);
  const stats = [["48 vs 21", "10 mm 誤差：混合式 vs 全技能", THEME.colors.accent1], ["0.62 mm", "杯位估計 p95（校正後）", THEME.colors.accent3], ["48 vs 49", "完整流程：估計姿態 vs 真值", THEME.colors.accent1]];
  const sic = [FA.FaShieldHalved, FA.FaCrosshairs, FA.FaEye];
  for (const [i, [v, l, col]] of stats.entries()) { const x = 5.55 + i * 2.45; await icon(s, sic[i], x, 3.84, 0.36, col);
    text(s, v, x + 0.44, 3.8, 1.9, 0.42, { fontSize: 24, bold: true, color: col, fontFace: "Arial" }); text(s, l, x, 4.2, 2.35, 0.26, { fontSize: 11, color: C.text2 }); }
  table(s, [["執行分工", "誤差", "放好杯", "任務完成"], ["全技能", "無", "39／50", "未列"], ["全 VLA", "無", "41／50", "41／50"], ["混合式", "無", "49／50", "48／50"],
    ["全技能", "10 mm", "21／50", "21／50"], ["混合式", "10 mm", "48／50", "47／50"]], 0.45, 4.6, 4.9, [1.4, 1.0, 1.25, 1.25], { fontSize: 12, rowH: 0.4 });
  box(s, 5.55, 4.6, 7.3, 1.78, { fill: C.background2 });
  bullets(s, [[B("為什麼混合式："), T("開迴路技能遇 10 mm 誤差，放好 39 → 21／50；VLA 補最後幾公分，同條件 49 → 48／50")],
    [B("交接點要在 VLA 熟悉的位置："), T("交接點加 DR 偏移時只剩 30／50 → 部署時固定在技能的接近位姿")],
    [B("感知的風險在相機外參："), T("修正後杯位 p95 誤差 0.62 mm（之前 12–14 mm）；完整流程用估計姿態 48／50，真值 49／50")]],
    5.72, 4.66, 7.0, 1.68, { fontSize: 14, gap: 4 });
  refs(s, ["PyRUA-Lean", "GR00T 2"]);
  s.addNotes("這頁的數字都是先前已跑過的實驗：P3.2（DR 開、真值；全 VLA 41／50，9 次逾時）、P3.3（10 mm 感知誤差下全技能 vs 混合式）、P2（ZED 2i＋SAM3 姿態估計與外參修正）、P4.1（完整流程迴圈內用估計姿態）。全 VLA 沒有測 10 mm 誤差組，圖中留空。混合式是部署的分工。");
}

// ===== 7a–7d. Residual RL (R2): principle, how it grasps, how it trains, results (replaces old p.19) =====
{
  // ---- A. principle + relation to imitation learning ----
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("附錄 B①　Residual RL：只學修正，與模仿學習的差別", { placeholder: "title" });
  sub(s, "不是模仿學習：它不擬合示範動作，而是用獎勵學「在基礎動作上該修多少」；但它正好補上人手示範搬到 O6 時缺的那一段");
  const src1 = nb(s, 0.45, 1.45, 2.3, 0.8, "現在：技能腳本", ["left_mug_pick（常數＋調參）", "路徑點內插 → 每步目標"], "skill");
  const src2 = nb(s, 0.45, 2.45, 2.3, 0.8, "M6：人手示範（規劃）", ["ZED 2i＋Manus＋PICO 錄製", "重定向到 O6 → 基礎軌跡"], "plan", { dash: true });
  const base = nb(s, 3.05, 1.95, 1.55, 0.8, "基礎動作", ["左手末端位姿 6 維", "＋四指、拇指 2 維"], "skill");
  s.addText("+", { shape: pres.shapes.OVAL, x: 4.78, y: 2.14, w: 0.42, h: 0.42, fill: { color: "FFFFFF" }, line: { color: "1B2430", width: 1.25 },
    fontSize: 20, bold: true, color: "1B2430", align: "center", valign: "middle", margin: 0, objectName: nm("sum") });
  const out = nb(s, 5.42, 1.95, 1.13, 0.8, "O6 執行", ["Pink IK → 關節", "60 Hz 模擬一步"], "gate");
  const obs = nb(s, 0.45, 3.45, 2.3, 0.8, "感知觀測", ["SAM3 估計杯位（有誤差）", "＋手的位姿與關節"], "base");
  const pol = nb(s, 3.05, 3.45, 1.55, 0.8, "residual 策略", ["MLP 256-128-64", "每 8 步輸出 8 維 u"], "vla");
  const rew = nb(s, 5.42, 3.45, 1.13, 0.8, "獎勵", ["成功 +10", "穩定、不推杯、不傾斜"], "gate");
  ne(s, [[src1.r, 1.85], [2.9, 1.85], [2.9, 2.35], [base.x, 2.35]], "skill");
  ne(s, [[src2.r, 2.85], [2.9, 2.85], [2.9, 2.4]], "plan", { dash: true, arrow: false });
  ne(s, [[base.r, 2.35], [4.78, 2.35]], "skill");
  ne(s, [[5.2, 2.35], [out.x, 2.35]], "gate");
  ne(s, [[obs.r, 3.85], [pol.x, 3.85]], "base");
  ne(s, [[pol.r, 3.7], [4.99, 3.7], [4.99, 2.56]], "vla", { label: "修正（有上限）", lpos: [4.99, 3.1] });
  ne(s, [[out.cx, out.b], [out.cx, rew.y]], "gate", { label: "模擬", lpos: [out.cx, 3.1] });
  ne(s, [[rew.x, 4.02], [pol.r, 4.02]], "gate", { dash: true, label: "PPO 更新", lpos: [5.0, 4.02] });
  let fy = fimg(s, "rl_action", 0.45, 4.4, 6.1) + 0.08;
  fy = fimg(s, "rl_delta", 0.45, fy, 6.1) + 0.08;
  fy = fimg(s, "rl_bounds", 0.45, fy, 6.1) + 0.04;
  text(s, "B：每維上限（位置、轉動、手指）；α：訓練前 10 次迭代由 0 升到 1", 0.45, fy, 6.1, 0.24, { fontSize: 11, color: MUTED, valign: "middle" });
  box(s, 0.45, 5.72, 6.1, 1.25, { tint: KC.plan[0], line: KC.plan[0], dash: "dash" });
  bullets(s, ["人手與 O6 尺寸、自由度不同：示範不能逐點照抄（RQ1）", "示範給基礎動作：往哪抓、什麼時機、手指怎麼合",
    "Residual RL 在模擬學 O6 的接觸修正；M6 只換基礎動作來源"], 0.6, 5.76, 5.85, 1.18,
    { head: "對人手示範的意義", headColor: KC.plan[0], fontSize: 14, gap: 2 });
  text(s, "四種做法：學什麼、需要什麼", 6.85, 1.42, 6.0, 0.32, { fontSize: 15, bold: true });
  table(s, [["做法", "學什麼", "需要", "限制"],
    ["行為複製（模仿學習）", "擬合示範動作", "大量示範", "最多到示範水準"],
    ["從零 RL", "整個策略", "獎勵＋大量模擬", "樣本多、易學怪動作"],
    [{ text: "Residual RL（本案 R2）", options: { bold: true, color: KC.vla[0] } }, "基礎上的小修正", "基礎動作＋獎勵", "基礎要大致可用"],
    ["示範＋RL（DAPG 等）", "模仿策略＋修正", "示範＋獎勵", { text: "M6 的方向", options: { bold: true, color: KC.plan[0] } }]],
    6.85, 1.8, 6.0, [1.95, 1.4, 1.4, 1.25], { fontSize: 12, rowH: 0.42 });
  fy = fimg(s, "rl_bc", 6.85, 4.45, 6.0) + 0.1;
  fy = fimg(s, "rl_rrl", 6.85, fy, 6.0) + 0.1;
  text(s, [B("差別："), T("模仿學習用「像不像示範」評分；residual RL 用「任務有沒有成功」評分，基礎動作只決定起點。")], 6.85, fy, 6.0, 0.62, { fontSize: 14 });
  text(s, "註：本案 R2 的基礎動作來自技能腳本，R2 本身沒有用到人手示範。", 6.85, fy + 0.7, 6.0, 0.3, { fontSize: 12, color: MUTED });
  refs(s, ["Residual Policy Learning", "Residual RL", "DAPG", "ResiP", "ResFiT"]);
  s.addNotes("問：這是不是 imitation learning？答：不是。模仿學習（行為複製）的目標是讓策略輸出接近示範動作 a*，對錯由「像不像示範」決定；Residual RL 的目標是最大化任務獎勵，基礎動作只當起點，網路學的是在它上面加多少修正。兩者可以接起來：示範＋RL（DAPG、ResiP、ResFiT）先用示範得到基礎策略，再用 RL 學修正，這正是 M6 的方向。\n本案 R2 的基礎動作是技能腳本 left_mug_pick（人工常數＋agent 調參），不是人手示範；M6 要把這個來源換成人手示範的重定向軌跡，Residual RL 這一半照用。\n公式：每 8 步算一次策略輸出 u，截到 −1～1，乘上每維上限 B 與漸進係數 α 得到修正 Δ，再和基礎動作合成（位置相加、轉動左乘、手指相加）。");
}
{
  // ---- B. how it grasps: control loop + observations ----
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("附錄 B②　Residual RL 怎麼抓：每 8 步一次、有上限的修正", { placeholder: "title" });
  sub(s, "技能腳本照舊規劃整條抓杯路徑；策略只看部署時拿得到的資訊，決定接下來 8 步要偏多少");
  const per = nb(s, 0.45, 1.45, 1.95, 0.85, "感知杯位", ["SAM3 估計，誤差 0–10 mm", "（訓練時隨機注入）"], "base");
  const sk = nb(s, 2.75, 1.45, 1.9, 0.85, "技能腳本", ["用估計杯位規劃路徑點", "內插成每步基礎動作"], "skill");
  s.addText("+", { shape: pres.shapes.OVAL, x: 4.9, y: 1.665, w: 0.42, h: 0.42, fill: { color: "FFFFFF" }, line: { color: "1B2430", width: 1.25 },
    fontSize: 20, bold: true, color: "1B2430", align: "center", valign: "middle", margin: 0, objectName: nm("sum") });
  const ik = nb(s, 5.6, 1.45, 1.4, 0.85, "Pink IK", ["末端目標 → 關節", "模擬一步（60 Hz）"], "gate");
  const pol = nb(s, 2.75, 2.75, 1.9, 0.85, "R2 策略（actor）", ["MLP 256-128-64", "每 8 步輸出一次 u"], "vla");
  const st = nb(s, 5.6, 2.75, 1.4, 0.85, "機器人狀態", ["末端位姿、6 關節", "上次修正、進度"], "base");
  ne(s, [[per.r, 1.875], [sk.x, 1.875]], "base");
  ne(s, [[sk.r, 1.875], [4.9, 1.875]], "skill");
  ne(s, [[5.32, 1.875], [ik.x, 1.875]], "gate");
  ne(s, [[ik.cx, ik.b], [ik.cx, st.y]], "gate");
  ne(s, [[st.x, 3.175], [pol.r, 3.175]], "base", { label: "手的狀態", lpos: [5.12, 3.175] });
  ne(s, [[4.2, pol.y], [4.2, 2.52], [5.11, 2.52], [5.11, 2.085]], "vla", { label: "修正 Δ", lpos: [4.66, 2.52] });
  ne(s, [[per.cx, per.b], [per.cx, 3.175], [pol.x, 3.175]], "base", { label: "杯相對手（估計）", lpos: [per.cx, 2.75] });
  let fy = fimg(s, "rl_compose1", 0.45, 3.85, 6.55) + 0.08;
  fy = fimg(s, "rl_compose2", 0.45, fy, 6.55) + 0.2;
  bullets(s, [[B("只修左手："), T("轉動左乘（世界座標軸），「轉 5°」不隨手的姿態改變")],
    [B("每 8 步才決策："), T("每步都決策時，探索雜訊讓抓取全失敗（0／8）")],
    [B("部署保護："), T("手到杯前手指修正歸零；抓完把實際末端位姿寫回給下一個技能")]], 0.45, fy, 6.55, 1.6, { fontSize: 14, gap: 4 });
  text(s, "網路看到什麼、輸出什麼", 7.3, 1.42, 5.55, 0.32, { fontSize: 15, bold: true });
  table(s, [["", "內容", "維度"],
    [{ text: "actor（部署用）", options: { bold: true, color: KC.vla[0] } }, "末端位姿 7、左手 6 關節、估計杯位相對末端 7、上一次修正 8、進度 1", "29"],
    [{ text: "critic（只在訓練）", options: { bold: true, color: KC.gate[0] } }, "29 維＋真實杯位姿 7、杯速度 6、真實杯相對末端 7、注入的誤差 3", "52"],
    [{ text: "輸出 u", options: { bold: true } }, "末端移動 3、轉動 3、四指 1、拇指 1；截到 ±1 再乘 α、B", "8"]],
    7.3, 1.8, 5.55, [1.6, 3.35, 0.6], { fontSize: 12, rowH: 0.5 });
  box(s, 7.3, 3.95, 5.55, 2.35, { tint: KC.gate[0], line: KC.gate[0] });
  bullets(s, ["critic 知道真實杯位和注入的誤差 → 估得準每個狀態的好壞，訓練才收斂", "actor 只用部署時拿得到的資訊 → 訓好的權重直接上線",
    "actor 看不到誤差本身：它學到容忍幾公釐誤差的抓法，並從手指碰到杯時的關節反應調整下一段"], 7.45, 4.02, 5.3, 2.2,
    { head: "非對稱 actor-critic：只有 critic 看得到真相", headColor: KC.gate[0], fontSize: 14, gap: 3 });
  fimg(s, "rl_asym", 7.45, 5.78, 5.25);
  refs(s, ["Pink", "Asymmetric AC", "抓取調姿報告"]);
  s.addNotes("控制迴路：技能腳本用感知杯位規劃路徑點，內插成每步的基礎動作；R2 策略每 8 步讀一次觀測，輸出 8 維修正，乘上限後與基礎動作合成，再交給 Pink IK 下達。中間 8 步沿用同一個修正。\n合成方式：位置相加；轉動以旋轉向量左乘，所以轉動軸是世界座標；四指 MCP 共用一個值、拇指 CMC pitch 一個值；右手、右手指、左拇指橫擺維持腳本值。\n非對稱 actor-critic（Pinto 2018）：critic 多看 23 維真值，只用來估優勢；部署只載入 actor。\n部署：rl_grasp/deploy.py 的 ResidualGrasp.run() 可以直接替換 run_skills([\"left_mug_pick\"])，訓練與部署共用 actor_obs() 與 apply_residual()；v3 只在復原技能的 skill_pick 用它，正常路徑由 VLA 抓。");
}
{
  // ---- C. how it trains ----
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("附錄 B③　Residual RL 怎麼訓練：注入誤差、隨機化，用獎勵學", { placeholder: "title" });
  sub(s, "144 個平行環境 × 100 次迭代，約 7.6 小時；訓練成功率（含探索雜訊）78% → 91%");
  const it = R2_CURVE.map((_, i) => (i % 10 ? "" : String(i)));
  const alpha = R2_CURVE.map((_, i) => Math.min((i) / 10, 1) * 100);
  s.addChart(pres.charts.LINE, [{ name: "訓練成功率 %", labels: it, values: R2_CURVE.map((v) => Math.round(v * 1000) / 10) },
    { name: "α（修正放大倍數）%", labels: it, values: alpha }],
    { x: 0.45, y: 1.35, w: 6.1, h: 2.8, lineSize: 2, lineDataSymbol: "none", chartColors: [THEME.colors.accent2, "B4531F"], valAxisMaxVal: 100, valAxisMinVal: 0,
      catAxisLabelFrequency: 10, catAxisTitle: "迭代", showCatAxisTitle: true, catAxisTitleFontSize: 11, catAxisTitleColor: "4A5462",
      showTitle: true, title: "R2 訓練曲線（runs/rrl/r2_perceived/iterations.jsonl）", showLegend: true, legendPos: "b", ...chartText, objectName: nm("chart") });
  bullets(s, ["前 10 次 α 由 0 升到 1：修正放大，成功率先掉到約 45% 再回升", "第 50 次搖晃測試幅度強制從 ±1 cm／±3° 升到 ±3 cm／±10°"],
    0.45, 4.22, 6.1, 0.72, { fontSize: 14, gap: 2 });
  text(s, "PPO 目標（rsl_rl 3.1.2）", 0.45, 4.98, 6.1, 0.28, { fontSize: 14, bold: true });
  let fy = fimg(s, "rl_ppo1", 0.45, 5.3, 6.1) + 0.08;
  fy = fimg(s, "rl_ppo2", 0.45, fy, 6.1) + 0.04;
  text(s, "ρ：新舊策略機率比；Â：優勢（由 critic 算，只在訓練時用）", 0.45, fy, 6.1, 0.26, { fontSize: 11, color: MUTED });
  text(s, "獎勵：每集結算＋小幅連續懲罰", 6.85, 1.42, 6.0, 0.32, { fontSize: 15, bold: true });
  fy = fimg(s, "rl_reward1", 6.85, 1.8, 6.0) + 0.06;
  fy = fimg(s, "rl_reward2", 6.85, fy, 6.0) + 0.04;
  text(s, "帽號＝正規化並截到 ≤ 2；u＝策略輸出（−1～1）；傾斜只在杯在手上時扣", 6.85, fy, 6.0, 0.26, { fontSize: 11, color: MUTED });
  table(s, [["項目", "R2 的設定"],
    ["估計誤差", "每集隨機：水平 0–10 mm、任意方向；把手角度 ±5°。腳本和 actor 都拿帶誤差的杯位"],
    ["物理隨機化", "杯摩擦 0.5–1.2、質量 ×0.7–1.3；起始姿態、路徑點偏移照舊隨機"],
    ["成功", "上升 ≥ 3 mm、傾斜 ≤ 30°；再提高 ≥ 3 cm；5 軸搖晃每軸漂移 ≤ 12 mm、≤ 10°，仍在手上"],
    ["課程", "α：前 10 次 0 → 1；搖晃 ±1 cm／±3° → ±3 cm／±10°（第 50 次強制）"],
    ["PPO", "每次 144 環境 × 150 決策；lr 3e-4（依 KL 調）；γ 0.999、λ 0.99；初始探索 σ 0.15"],
    ["算力", "1 張 RTX 4090、100 次迭代約 7.6 小時 → model_99.pt"]],
    6.85, fy + 0.34, 6.0, [1.3, 4.7], { fontSize: 12, rowH: 0.4 });
  refs(s, ["PPO", "Asymmetric AC", "RESPRECT", "Residual RL 導讀（程式在 rl_grasp/）"]);
  s.addNotes("訓練全在模擬：每集隨機注入估計誤差（水平 0–10 mm、把手 ±5°），腳本與 actor 都拿帶誤差的杯位，所以策略必須學會在估計不準時仍抓得住；物理隨機化讓它不依賴特定摩擦或質量。\n獎勵以成功為主（+10），其餘是小的形狀項：在手上、提起高度、搖晃漂移、推杯、傾斜（R2 加入，因 R1 抓得太斜）、修正量 L2、提起時漂移。\n曲線：前 10 次 α 從 0 放大，探索雜訊使成功率先掉到約 45%；之後回升。搖晃幅度課程原本在最近 10 次平均 > 80% 時升級，R2 沒達到，第 50 次強制升級，最後 10 次平均約 88%。");
}
{
  // ---- D. results, cost, lessons for human demos ----
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("附錄 B④　Residual RL 的結果、代價，與對人手示範的啟示", { placeholder: "title" });
  sub(s, "抓取測試：seed 7000–7029 × 杯位誤差 0／3／10 mm，DR 開，6-DoF 搖晃檢查；影片是同一個 seed 的對照");
  s.addChart(pres.charts.BAR, [{ name: "R0 原抓法", labels: ["0 mm", "3 mm", "10 mm"], values: [25, 20, 16] }, { name: "R1 真值（上限）", labels: ["0 mm", "3 mm", "10 mm"], values: [30, 30, 28] },
    { name: "R2 感知（部署）", labels: ["0 mm", "3 mm", "10 mm"], values: [27, 28, 28] }],
    { x: 0.45, y: 1.35, w: 5.05, h: 2.8, barDir: "col", showValue: true, dataLabelPosition: "outEnd", chartColors: ["9AA4AF", THEME.colors.accent5, THEME.colors.accent2], valAxisMaxVal: 32, valAxisMinVal: 0,
      showTitle: true, title: "抓取通過（／30）× 感知誤差", showLegend: true, legendPos: "b", ...chartText, objectName: nm("chart") });
  vid(s, "p4c_r0_fail_7001", 0.45, 4.3, 1.62, "R0 原抓法 7001：漏握把", 1.215, 0.42);
  vid(s, "p4c_r2_pass_7001", 2.17, 4.3, 1.62, "R2 同一 seed：包住握把", 1.215, 0.42);
  vid(s, "p4c_r2_fail_7022", 3.89, 4.3, 1.62, "R2 剩下的失敗：7022", 1.215, 0.42);
  text(s, [B("剩下的失敗："), T("7022、7028 任何誤差都失敗；移近 1 cm 仍失敗、轉 20° 只救回 7022 → 起始姿態與路徑點偏移待查")], 0.45, 6.05, 5.05, 0.85, { fontSize: 14 });
  text(s, "代價：越要求「跟原抓法一樣」，成功率越低", 5.8, 1.42, 7.05, 0.32, { fontSize: 15, bold: true });
  table(s, [["版本", "杯姿保持權重", "抓取 0／3／10 mm", "手中偏移", "傾斜", "復原／40"],
    ["R0 原抓法", "—", "25／20／16", "基準", "3.6°", "32"],
    [{ text: "R2（部署）", options: { bold: true, color: KC.vla[0] } }, "0", "27／28／28", "12.4 mm", "8.4°", "29"],
    ["R2b", "1", "28／28／28", "10.4 mm", "6.8°", "30"],
    ["R2c", "5", "26／27／26", "6.7 mm", "5.9°", "30"]],
    5.8, 1.8, 7.05, [1.2, 1.2, 1.95, 1.05, 0.7, 0.95], { fontSize: 12, rowH: 0.34 });
  bullets(s, [[B("R2b、R2c："), T("把「手中杯姿接近原抓法」加進獎勵，偏移變小，但復原沒變好（差異在雜訊內）→ 沒採用")],
    [B("改在下游解決："), T("放杯前先量手中杯姿再放（M1-1），R2 復原 34 → 43／50")]], 5.8, 3.9, 7.05, 1.1, { fontSize: 14, gap: 3 });
  box(s, 5.8, 5.1, 7.05, 1.55, { tint: KC.plan[0], line: KC.plan[0], dash: "dash" });
  bullets(s, ["示範給基礎動作，Residual RL 補 O6 的接觸差距：示範不必完全適合 O6", "「像示範」當獎勵裡的軟約束，權重用基準量出取捨（R2b／R2c 就是這個實驗）",
    "下游技能吃量測到的狀態，不假設上游跟示範一模一樣"], 5.95, 5.16, 6.8, 1.45,
    { head: "對 M6 人手示範的啟示", headColor: KC.plan[0], fontSize: 14, gap: 3 });
  refs(s, ["ResiP", "ResFiT", "DAPG", "抓取調姿報告", "M1 報告"]);
  s.addNotes("結果：誤差越大，R2 和原抓法差距越大（10 mm：16 → 28）；R1 是 actor 看真值的上限，R2 只用感知觀測就保住大部分改善。\n代價：R2 抓得較斜、手中杯姿偏約 12 mm，所以開迴路放杯會放偏。R2b（杯姿保持權重 1）與 R2c（權重 5）把「接近原抓法的手中杯姿」放進獎勵：偏移從 12.4 降到 6.7 mm，但 R2c 抓取掉到 26／27／26，近墊復原 29／30／30（／40）與原抓法 32 都在雜訊內，所以沒採用；改由下游量測後再放（M1-1）解決。\n這組實驗對 M6 的意義：「像示範」與「任務成功」會互相拉扯；把示範當基礎動作與軟約束、讓 RL 為 O6 找修正，並讓下游吃量測狀態，是比較穩的組合。");
}

// ===== 6. Deployed exec graph as JSON (native) =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("附錄 C　M3 執行圖 graph.pour_water.v3 的 JSON 格式", { placeholder: "title" });
  sub(s, "節點＝一個 op（綁到機器人 API 的函式）＋它用到的登錄元件；邊＝「這個 op 回傳某個結果時走到哪」· 完整的圖見 p.11");
  box(s, 0.45, 1.38, 5.7, 4.27, { fill: "1B2430" });
  await icon(s, FA.FaFileCode, 0.6, 1.48, 0.3, "2F8F5B");
  text(s, "graph_pour_water_v3.json（節錄 1 個節點、1 條邊）", 0.98, 1.46, 5.0, 0.34, { fontSize: 13, bold: true, color: "FFFFFF", valign: "middle" });
  const K = "8FB4EA", V = "DDE3EA", G = "6FC495", O = "E99A6A";
  const js = [[["{ ", V], ["\"id\"", K], [": \"graph.pour_water.v3\", ", V], ["\"deployable\"", K], [": true,", V]],
    [["  \"start\"", K], [": \"approach_pick\",", V]],
    [["  \"nodes\"", K], [": [ …,", V]],
    [["    { \"id\"", K], [": \"vla_pick\",  ", V], ["\"op\"", K], [": ", V], ["\"vla_segment\"", O], [",", V]],
    [["      \"component\"", K], [": [", V], ["\"policy.vla_n17_150k.v1\"", G], [",", V]],
    [["                    \"stop.vla_proprio.v1\"", G], [",", V]],
    [["                    \"verifier.holding_g1.v1\"", G], ["],", V]],
    [["      \"args\"", K], [": {\"segment\": \"pick\"},", V]],
    [["      \"outcomes\"", K], [": [\"lifted\", \"released\", \"none\"] }, … ],", V]],
    [["  \"edges\"", K], [": [ …,", V]],
    [["    { \"src\"", K], [": \"vla_pick\", ", V], ["\"on\"", K], [": \"lifted\",", V]],
    [["      \"dst\"", K], [": \"grasp_carry\",", V]],
    [["      \"verifier\"", K], [": ", V], ["\"stop.vla_proprio.v1\"", G], [", ", V], ["\"gt\"", K], [": false }, … ] }", V]]];
  const runs = []; js.forEach((ln, i) => ln.forEach(([t, c], j) => runs.push(T(t, { color: c, ...(j === ln.length - 1 && i < js.length - 1 ? { breakLine: true } : {}) }))));
  text(s, runs, 0.62, 1.92, 5.45, 3.0, { fontSize: 11.5, fontFace: "Courier New", paraSpaceAfter: 2 });
  text(s, [T("■ ", { color: O }), T("op → 函式　", { color: "AEB8C4" }), T("■ ", { color: G }), T("登錄元件 ID　", { color: "AEB8C4" }), T("■ ", { color: K }), T("欄位", { color: "AEB8C4" })],
    0.62, 5.22, 5.4, 0.3, { fontSize: 11, valign: "middle" });
  text(s, "怎麼讀：兩個節點的例子", 6.4, 1.38, 6.4, 0.32, { fontSize: 15, bold: true });
  const code = (t) => T(t, { fontFace: "Courier New", fontSize: 11 });
  table(s, [["節點", "op → 實際呼叫", "登錄元件 · args", "結果 → 下一步"],
    [[code("approach_pick")], [code("skill_approach"), T("\nSAM3 估杯姿 → run_skill_to_approach（Pink IK）", { fontSize: 11 })],
      [T("技能腳本、SAM3 感知、上方接近路徑 v2", { fontSize: 11 }), code("\nclear_m=0.01")], [code("done → vla_pick")]],
    [[code("pour_gate")], [code("pour_gate"), T("\ntools.pour()：G3／G5 不過就拒絕", { fontSize: 11 })],
      [T("G5 放好、G3 直立、技能腳本", { fontSize: 11 })], [code("poured → end"), code("\nrefused → recover_place")]]],
    6.4, 1.78, 6.45, [1.35, 1.95, 1.75, 1.4], { fontSize: 12, rowH: [0.34, 0.95, 0.95] });
  box(s, 6.4, 4.18, 6.45, 1.47, { tint: THEME.colors.accent5, line: THEME.colors.accent5 });
  bullets(s, [[B("component："), T("只能引用已准入的登錄 ID")],
    [B("outcomes："), T("每個結果剛好一條邊，否則 run 報錯")],
    [B("gt：false"), T("：不能有讀模擬真值的邊（v0 有 2 條 → 不可部署）")]],
    6.52, 4.24, 6.25, 1.38, { fontSize: 14, gap: 6, valign: "middle" });
  text(s, "執行時（graph/exec_graph.py）", 0.45, 5.8, 3.0, 0.3, { fontSize: 13, bold: true, color: MUTED });
  const fl = [["registry_strict", "參數、權重 md5 同准入", "gate"], ["check_graph", "結構、登錄、無真值邊", "gate"], ["run：從 start", "呼叫 op 的 handler", "skill"],
    ["handler 回傳 outcome", "例：lifted", "vla"], ["查邊 → 下一節點", "直到 end", "skill"]];
  const fn = fl.map(([t, d, k], i) => { const x = 0.45 + i * 2.5; const b = nb(s, x, 6.12, 2.2, 0.62, t, [d], k, { ts: 12, ss: 11 });
    if (i) ne(s, [[x - 0.3, 6.43], [x, 6.43]], "base", { wd: 1 }); return b; });
  ne(s, [[fn[4].r, fn[4].cy], [12.78, fn[4].cy], [12.78, 5.98], [fn[2].cx, 5.98], [fn[2].cx, fn[2].y]], "base", { wd: 1, label: "迴圈", lpos: [9.0, 5.98], lsize: 10 });
  refs(s, ["GaP", "Code as Policies", "M3 報告", "M5 報告"]);
  s.addNotes("左：部署圖 JSON 的節錄，只放 vla_pick 一個節點與它的 lifted 邊；完整 11 個節點、14 條邊見 M3 頁的圖與交接報告。橘色是 op（由 runtime/runner.py 的 graph_handlers 綁到機器人 API 的函式），綠色是登錄元件 ID。\n右上：兩個節點的讀法。approach_pick 呼叫 skill_approach：SAM3 估杯姿後，run_skill_to_approach 用 Pink IK 走到杯上方 1 cm（clear_m＝0.01 是 M5 LLM 提案改出來的參數）。pour_gate 呼叫 tools.pour()，G3／G5 不過就回傳 refused，邊走到 recover_place。\n下：exec_graph.run 的迴圈。啟動時 --registry_strict 比對參數與權重 md5 是否和准入時一致、跑 check_graph；之後就是「呼叫 op → 拿 outcome → 查邊」直到 end。換任務時主要換這份 JSON 與 handler，執行器不用改。");
}

// ===== 19. Appendix: flow player recording, seed 4252 =====
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("附錄 D　流程播放器：部署 v3 seed 4252「復原後成功」", { placeholder: "title" });
  sub(s, "影片與呼叫紀錄同步：上方卡片是目前動作與最近一次判斷（◆），下方色塊是整集時間軸");
  vid(s, "flow_player_4252", 0.45, 1.3, 9.35, "錄自流程播放器（m5_fresh_llm.calls.jsonl，30 格／秒，一格一個 sim_step），61 秒", 9.35 * 9 / 16, 0.3);
  const ev = [["0:20", "G5 拒絕倒水", "杯墊距離 18.45 mm ＞ 13.5 mm → pour_gate 回 refused", "8A6D1F"],
    ["0:22", "復原：residual 重抓", "recover.mug_near_mat.v1 → run_skills_residual（R2 Residual RL 抓取）", "B4531F"],
    ["0:29", "G1 持杯 → 重放", "拇指受阻＋抬升確認後，量測式放置", "B4531F"],
    ["0:35", "G5 通過", "重放後量到 2.73 mm", "23784A"],
    ["0:38", "右手倒水與收瓶", "技能腳本完成，模擬評分：任務完成", "2A63B8"]];
  for (const [i, [t, h, d, col]] of ev.entries()) {
    const y = 1.3 + i * 1.06;
    box(s, 10.0, y, 2.85, 0.96, { fill: "FFFFFF", line: "D9DED6" });
    box(s, 10.0, y, 0.07, 0.96, { fill: col });
    text(s, [B(`${t}  ${h}`, { fontSize: 14, color: col, breakLine: true }), T(d, { fontSize: 11, color: "3A4452" })], 10.15, y + 0.04, 2.65, 0.88, { valign: "top" });
  }
  refs(s, ["流程播放器", "RAX"]);
  s.addNotes("這一集示範部署 v3 的復原路徑：VLA 放杯偏 18.45 mm，G5 放好檢查拒絕倒水，執行圖走 refused 邊進 recover_place；復原庫依失敗類型（mug_near_mat）查到已准入的 recover.mug_near_mat.v1，步驟為 release → estimate → skill_pick（R2 Residual RL 抓取，紀錄中顯示為 run_skills_residual）→ shake_check → skill_place（量測式）→ pour。重放後 2.73 mm，G5 通過，右手倒水。整段 0 token。");
}

  await pres.writeFile({ fileName: OUT });
  // smaller arrowheads on every connector
  const zip = await JSZip.loadAsync(fs.readFileSync(OUT));
  for (const f of Object.keys(zip.files).filter((f) => /^ppt\/slides\/slide\d+\.xml$/.test(f))) {
    const x = (await zip.file(f).async("string")).replace(/<a:tailEnd type="triangle"\/>/g, '<a:tailEnd type="triangle" w="sm" len="sm"/>');
    zip.file(f, x);
  }
  fs.writeFileSync(OUT, await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
}
main().catch((e) => { console.error(e); process.exit(1); });

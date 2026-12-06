// Paper-style formula images for the residual-RL slides: real TeX layout via MathJax 3 (tex -> SVG -> PNG).
// Reads media/formulas_tex.json (written by make_formulas_rl.py), writes media/<name>.png at 18 pt, 260 dpi
// (so build_deck_v4.js' fimg() natural width = png_width / 260 inch).
// Run: NODE_PATH=/tmp/deck_node/node_modules node v2/make_formulas_tex.js
const fs = require("fs"), path = require("path"), sharp = require("sharp");
const { mathjax } = require("mathjax-full/js/mathjax.js");
const { TeX } = require("mathjax-full/js/input/tex.js");
const { SVG } = require("mathjax-full/js/output/svg.js");
const { liteAdaptor } = require("mathjax-full/js/adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = require("mathjax-full/js/handlers/html.js");
const { AllPackages } = require("mathjax-full/js/input/tex/AllPackages.js");
const MEDIA = path.join(__dirname, "media"), PT = 18, DPI = 260, COLOR = "#1B2430";
const adaptor = liteAdaptor(); RegisterHTMLHandler(adaptor);
const doc = mathjax.document("", { InputJax: new TeX({ packages: AllPackages }), OutputJax: new SVG({ fontCache: "none" }) });
const TEX = JSON.parse(fs.readFileSync(path.join(MEDIA, process.argv[2] || "formulas_tex.json"), "utf8"));  // optional: other json in media/
(async () => {
  for (const [name, tex] of Object.entries(TEX)) {
    const node = doc.convert(tex, { display: true, em: PT, ex: PT * 0.431 });
    let svg = adaptor.innerHTML(node);
    const exW = parseFloat(svg.match(/width="([\d.]+)ex"/)[1]), exH = parseFloat(svg.match(/height="([\d.]+)ex"/)[1]);
    const px = (ex) => (ex * 0.431 * PT / 72 * 96).toFixed(2);  // CSS px at 96 dpi
    svg = svg.replace(/width="[\d.]+ex"/, `width="${px(exW)}"`).replace(/height="[\d.]+ex"/, `height="${px(exH)}"`)
      .replace(/style="[^"]*"/, "").replace(/currentColor/g, COLOR);
    await sharp(Buffer.from(svg), { density: DPI }).png().toFile(path.join(MEDIA, name + ".png"));
    console.log(name, (exW * 0.431 * PT / 72).toFixed(2) + " in");
  }
})();

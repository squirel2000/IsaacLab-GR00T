"""LaTeX (mathtext) formula images for the residual-RL slides (deck v4, p.9-12).
Run: /tmp/openarm-p3-venv/bin/python agents/openarm-agentbot/reports/report/deck/v2/make_formulas_rl.py
Writes media/<name>.png (Computer Modern fallback image) and media/formulas_tex.json (LaTeX source;
omml_formulas.py turns each into a native, editable PowerPoint equation after the deck is built).
Symbols: u = policy output in [-1,1]^8, B = per-component bound, alpha = ramp, k = 8-step block."""
import json
from pathlib import Path

import matplotlib

from matplotlib.font_manager import FontProperties
from matplotlib.mathtext import math_to_image

OUT = Path(__file__).resolve().parent / "media"
F = {
    "rl_action": r"$a_t=a_{\mathrm{base}}(t)\ \oplus\ \Delta_k$",
    "rl_delta": r"$\Delta_k=\alpha\,B\odot\operatorname{clip}(u_k,-1,1),\quad u_k=\pi_\theta(o_{8k}),\quad k=\lfloor t/8\rfloor$",
    "rl_bc": r"$\text{Imitation (BC):}\quad \min_\theta\ \mathbb{E}_{(o,a^{*})\sim\mathcal{D}_{\mathrm{demo}}}\ \|\pi_\theta(o)-a^{*}\|^{2}$",
    "rl_rrl": r"$\text{Residual RL:}\quad \max_\theta\ \mathbb{E}_{\pi_\theta}\left[\sum_t\gamma^{t}r_t\right],\quad a_t=a_{\mathrm{base}}(t)\oplus\Delta_\theta(o_t)$",
    "rl_compose1": r"$p_t=p^{\mathrm{base}}_t+\Delta_{1:3},\qquad R_t=\operatorname{Exp}(\Delta_{4:6})\,R^{\mathrm{base}}_t$",
    "rl_compose2": r"$q^{\mathrm{4\,MCP}}_t=q^{\mathrm{base}}_t+\Delta_7,\qquad q^{\mathrm{thumb}}_t=q^{\mathrm{base}}_t+\Delta_8$",
    "rl_bounds": r"$B=(2\,\mathrm{cm}\times3,\ \ 10^{\circ}\times3,\ \ 0.2\,\mathrm{rad}\times2)$",
    "rl_reward1": r"$r=10\,\mathbf{1}_{\mathrm{succ}}+0.5\,\mathbf{1}_{\mathrm{hand}}+0.1\,\hat{h}-1.0\,\hat{\theta}_{\mathrm{tilt}}$",
    "rl_reward2": r"$\quad-0.1\,\hat{d}_{\mathrm{push}}-0.02\,\hat{d}_{\mathrm{shake}}-0.05\,\hat{d}_{\mathrm{lift}}-\frac{0.001}{1200}\,\overline{u^{2}}$",
    "rl_ppo1": r"$L(\theta)=\mathbb{E}_t\left[\min\left(\rho_t\hat{A}_t,\ \operatorname{clip}(\rho_t,1-\epsilon,1+\epsilon)\,\hat{A}_t\right)\right]$",
    "rl_ppo2": r"$\rho_t=\frac{\pi_\theta(u_t\,|\,o_t)}{\pi_{\theta_{\mathrm{old}}}(u_t\,|\,o_t)},\quad \epsilon=0.2,\quad \hat{A}_t=\operatorname{GAE}_{\gamma,\lambda}\left(r_t,\ V_\phi(s_t)\right)$",
    "rl_asym": r"$o_t\in\mathbb{R}^{29}\ \ (\text{actor } \pi_\theta),\qquad s_t\in\mathbb{R}^{52}\ \ (\text{critic } V_\phi)$",
}
matplotlib.rcParams["mathtext.fontset"] = "cm"  # LaTeX Computer Modern look for the fallback images
(OUT / "formulas_tex.json").write_text(json.dumps({k: v.strip("$") for k, v in F.items()}, ensure_ascii=False, indent=1))
import sys
if "--tex-only" in sys.argv:
    raise SystemExit  # PNGs come from make_formulas_tex.js (MathJax)
for name, tex in F.items():
    math_to_image(tex, OUT / f"{name}.png", prop=FontProperties(size=18), dpi=260, format="png", color="#1B2430")
    print(name)

"""Bounded M5 live proposer (run manually after offline validation).

Uses the M4 replay context documented in offline_check.inputs, with onset signals
for M1-5. Writes attempts, per-call usage, and DONE into var/runs/m5_asl/live3/.
"""
import argparse
import json
import sys
import time
import traceback
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from offline_check import REPLAY, ROOT, inputs  # noqa: E402  (puts openarm_agent on sys.path)

from openarm_agent.llm.agent_runner import CodexCli  # noqa: E402
from openarm_agent.graph.edit.digest import digest  # noqa: E402
from openarm_agent.graph.edit.gate import evaluate  # noqa: E402
from openarm_agent.graph.edit.propose import propose_loop  # noqa: E402

OUT = TOOLS.parent / "var/runs/m5_asl/live3"  # outputs of a live call; inputs are the replay fixtures


def main(*, cards=False):
    OUT.mkdir(parents=True, exist_ok=True)
    g1, _, m4_reply, reg = inputs()
    records = []
    for arm in ("m1_5/data/m15_fresh.episodes.jsonl", "m3/data/m3_fresh_g5v1.episodes.jsonl",
                "m3/data/m3_fresh_g5v2.episodes.jsonl"):
        signals = REPLAY / "m1_5/data/m15_fresh.signals.jsonl" if arm.startswith("m1_5/") else None
        records += [{"arm": arm.split("/")[-1].split(".")[0], **r}
                    for r in digest(REPLAY / arm, signals_path=signals)]
    cli = CodexCli("codex", None, "medium", "You edit robot execution graphs. Reply with one JSON object only.",
                   timeout_s=900)
    usage = []

    def llm(prompt):
        index = len(usage)
        (OUT / f"prompt_{index}.txt").write_text(prompt)
        reply = cli(prompt)
        usage.append({key: getattr(reply, key) for key in
                      ("input_tokens", "output_tokens", "cache_read_tokens", "wall_s")})
        (OUT / f"reply_{index}.txt").write_text(reply.text)
        return reply.text

    references = None
    if cards:
        from openarm_agent.graph.exec_graph import bom_of
        from openarm_agent.registry.cards import bom_slots, proposal_cards

        bom = [g1["pipeline_id"], *bom_of(g1)] if g1.get("pipeline_id") else bom_of(g1)
        references = proposal_cards(bom_slots(reg, bom))
    t0 = time.time()
    result = propose_loop(records, g1, reg,
                          gate_fn=lambda p: evaluate(g1, p["ops"], reg, stubs=p["new_components"]),
                          llm=llm, max_tokens=8192, cards=references)
    final = result["final"]
    # With no runnable attempt, summarize the last rejected attempt.
    chosen = result["attempts"][final if final is not None else -1]
    same = chosen["proposal"]["ops"] == m4_reply["ops"]
    verdict = chosen["gate"]["verdict"]
    (OUT / "proposal.json").write_text(json.dumps(
        {**result, "wall_s": round(time.time() - t0, 1), "usage": usage,
         "ops_equal_m4": same, "n_digest": len(records)}, indent=2, allow_nan=False) + "\n")
    return f"verdict={verdict} attempts={len(result['attempts'])} ops_equal_m4={same}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", action="store_true", help="include BOM skill cards in the proposal prompt")
    args = parser.parse_args()
    try:
        line = "DONE " + main(cards=args.cards)
    except Exception:
        line = "FAILED " + traceback.format_exc(limit=3).replace("\n", " | ")
    (OUT / "DONE").write_text(line + "\n")

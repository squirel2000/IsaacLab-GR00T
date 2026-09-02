# DM0.5 Checkpoints

This directory holds checkpoints derived from Dexmal's DM0.5 — LoRA fine-tunes and any
full fine-tunes produced by `dm05-trainbot` — for the pour-water evaluation against the
GR00T N1.7 baseline.

## Why this is separate from `artifacts/checkpoints/gr00t/`

DM0.5's weights are under the **Gemma licence**
(`https://huggingface.co/Dexmal/DM05` declares `license: gemma` in its model card
metadata; the repo carries no `LICENSE` file). Gemma permits commercial use, but attaches
a Prohibited Use Policy whose restrictions **pass through to derivatives** — any
checkpoint fine-tuned from DM0.5 inherits them, even though the OpenDM *code* it runs on
is separately Apache-2.0.

`artifacts/checkpoints/gr00t/` is associated with product work and carries no such
obligation. Keeping the two checkpoint roots separate means nothing that ships from the
GR00T path can be contaminated by a Gemma-derived Prohibited Use Policy it never opted
into, and nothing here is mistaken for a product-track checkpoint.

See [`agents/dm05-trainbot/charter.md`](../../../agents/dm05-trainbot/charter.md) for the
full licence finding.

## Layout

```text
artifacts/checkpoints/dm05/<run>/checkpoint-<step>
```

for example `artifacts/checkpoints/dm05/pourwater_lora_3cam/`.

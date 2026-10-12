# FluxVLA Phase A — Gate A 判定(2026-09-27)

## 結論:Gate A **PASS**

> **更新（2026-10-05）：** 原本的數字（59 對 72）是在 env 的 reset 漏設拇指 `thumb_cmc_yaw` 的情況下測得的（修正前拇指約 0.3，訓練資料是 1.05）。修正 env、兩邊使用相同的 eval 設定之後：Isaac-GR00T N1.7 是 **85/100**（[76.7%, 90.7%]），FluxVLA GR00T N1.7 是 **90/100**（[82.6%, 94.5%]），**Gate A 仍然 PASS**。詳見 `fluxvla_n17_inference_ablation_20261001.md`。


| Arm | Tier | Success | SR | 95% Wilson CI |
|---|---|---|---|---|
| Isaac-GR00T N1.7(sim0519,150k,baseline) | clean | 59/100 | 59.0% | [49.2%, 68.1%] |
| FluxVLA GR00T N1.7(sim0519,150k,bf16,no-letterbox) | clean | 72/100 | **72.0%** | [62.5%, 79.9%] |

- 判定規則(spec):clean tier 的兩個 95% Wilson 區間有重疊 → PASS。這裡重疊區間是 [62.5%, 68.1%]。
- FluxVLA 高出 13 個百分點,但兩比例 z 檢定 z = 1.93、雙尾 p ≈ 0.053,**未達 0.05 顯著**,只能說「至少一樣好」,不能說「比較好」。
  另外,baseline 同一個 checkpoint 在 2026-09-23 跑過 52/78 = 66.7%,落在 FluxVLA 的區間內,所以兩框架差異大部分可歸因於 eval 的抽樣變異。
- 結論:FluxVLA 可以重現 Isaac-GR00T N1.7 在 pour-water 上的效果,可作為後續 DiT4DiT(Phase B)、Cosmos3-Edge(Phase C)的共同訓練框架。

## 失敗分佈與行為

| | Isaac-GR00T N1.7 | FluxVLA N1.7 |
|---|---|---|
| 成功 | 59 | 72 |
| timeout(truncated,1495 步上限) | 32 | 17 |
| unsafe(terminated,例如打翻) | 9 | 11 |
| 成功 episode 步數 min / 中位數 / max | 890 / 999 / 1320 | 954 / 1033 / 1336 |

- FluxVLA 的 timeout 明顯較少,unsafe 略多;成功時的動作速度相近(中位數多約 34 步)。

## 兩邊的 recipe 對照

| 項目 | Isaac-GR00T baseline | FluxVLA |
|---|---|---|
| 資料 | 0519 pour-water(LeRobot v2) | 同一份,透過 `make_lerobot_v21_view.py` 建成 v2.1 symlink view |
| 步數 / global batch | 150K / 32 | 150K / 32 |
| 精度 | backbone bf16 凍結、action head fp32 master | 相同(`GrootN17VLABf16FrozenBackbone`,`keep_params_fp32=True`,backbone 從 FSDP 排除並維持 bf16) |
| 影像前處理 | 不補黑邊,256×340,每 view 88 token | 相同(`GrootN17ImageAugmentationNoLetterbox`) |
| Normalization | `processor/statistics.json["new_embodiment"]` | 直接複製同一份 stats(每步相對 arm stats、手部 q01/q99) |
| Embodiment projector | slot 10 | slot 10 |
| 保留資料 | eval-split 0.1(只看 eval_loss) | `train_episode_fraction=0.9` |
| 訓練硬體 / 時間 | Pegasus H100 | Pegasus H100 GPU0,0.57 s/step,約 24 h,最終 loss 0.0019 |

### 尚未對齊的地方(不影響 Gate A,記錄備查)
- 抽樣方式:FluxVLA 以 shard / episode 為單位抽樣,Isaac-GR00T 是 step-level 抽樣。
- `require_full_window` 在 episode 尾端的處理不同。
- 兩邊保留的 10% episode 不是同一組。
- FluxVLA 這次 LOCAL_EVAL 沒存影片(pipeline 的 local eval 設 `save_video: false`),baseline 有存。

## 推論成本(asus-4090)

| | FluxVLA N1.7 |
|---|---|
| policy server VRAM | 約 10.7 GB(Isaac Sim 另占約 7.3 GB) |
| server latency | 平均 62 ms(59.8–66.1) |
| client 端每次推論 | 平均 112 ms(含 ZMQ 與前處理) |

## 輸出位置

| 內容 | 路徑 |
|---|---|
| Checkpoint | `artifacts/checkpoints/fluxvla/gr00t_n17/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925/checkpoints/latest-checkpoint.safetensors`(zip sha256 `cb3eca71…`) |
| 每個 episode 的結果 | `agents/evalbot/var/eval/logs/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925_combined_episodes.log` |
| client 完整輸出 | `agents/evalbot/var/eval/logs/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925_client_attempt1.log` |
| policy server log | `agents/evalbot/var/eval/logs/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925_server.log` |
| vla-trainbot 報告 | `agents/vla-trainbot/var/report_20260927_013530.html` |
| Baseline 報告 | `var/reports/fluxvla_phase_a_baseline_20260924.md` |

## 自己重跑的指令

先確認本機 GPU 沒有其他 Isaac Sim 或 policy server 在跑:
```bash
nvidia-smi --query-compute-apps=pid,used_memory --format=csv
```

FluxVLA N1.7 跑 clean 100 集(開 Isaac Sim 視窗、存影片,約 2 小時):
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/harness/configs/fluxvla_pourwater_eval_config.yaml --target 100
```

先跑 10 集快速檢查:
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/harness/configs/fluxvla_pourwater_eval_config.yaml --target 10
```

看即時結果:
```bash
tail -f /home/asus/Gits/IsaacLab-GR00T/agents/evalbot/var/eval/logs/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925_client_attempt1.log | grep --line-buffered "finished after"
```

重算 Gate A 表:
```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/evalbot/harness && ~/miniforge3/envs/env_isaaclab/bin/python analysis/wilson_table.py --n-expected 100 "Isaac-GR00T N1.7:clean:../var/eval/logs/n17_sim0519_clean_combined_episodes.log" "FluxVLA GR00T N1.7:clean:../var/eval/logs/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925_combined_episodes.log"
```

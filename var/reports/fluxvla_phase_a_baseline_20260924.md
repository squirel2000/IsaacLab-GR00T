# FluxVLA Phase A — Task 7：Isaac-GR00T N1.7 baseline 固定數字（2026-09-25）

## 結論

| Arm | Tier | Success | SR | 95% Wilson CI |
|---|---|---|---|---|
| Isaac-GR00T N1.7（sim0519，150k） | clean | 59/100 | **59.0%** | [49.2%, 68.1%] |

- 失敗分佈:timeout(truncated,跑到 1495 步上限)32 個;unsafe(terminated,例如打翻)9 個。
- 成功 episode 的步數:最少 890、中位數 999、最多 1320。
- 和 2026-09-23 那次 LOCAL_EVAL(52/78 = 66.7%,同一個 checkpoint、同一個 repo)相比,66.7% 在這次的 95% 區間內,兩次結果一致。
- **`BASELINE_STEPS = 150000`**。FluxVLA 會用相同步數訓練(使用者決定)。
- **只比 clean tier**(使用者決定,2026-09-25)。rand tier 大多是 out-of-distribution:位置範圍約是 clean 的 2 倍、杯子可轉任意方向、燈光也會變,有一部分擺放已超出手臂的工作空間。所以它量到的是「搆不搆得到」,不是「兩個框架是否一致」。停止前的 rand 部分結果是 7/49(14%),只作參考。

## 評估的對象

| 項目 | 值 |
|---|---|
| Checkpoint | `artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921/checkpoint-150000`(最終 150k) |
| 訓練 repo | Pegasus `/data/VLA/tingying/IsaacLab-GR00T/engines/vla/Isaac-GR00T` @ `82bcfc2`(dev-n1.7)。`letter_box_transform=false`,不補黑邊 |
| 推論 repo | 本機 `engines/vla/Isaac-GR00T` @ `82bcfc2`(和訓練同一個 commit) |
| 訓練設定 | dataset 0519、global batch 32、LR 5e-5、warmup 5%、eval-split 0.1(只用來看 eval_loss)、state dropout 0.2、horizon 40、LLM 和 vision 凍結 |
| 場景 | `Isaac-Pour-Water-OpenArm-DexHand-v0`(clean) |
| 相機 | head、wrist_L、wrist_R(640×480) |
| 模式 | 開視窗(`DISPLAY=:0`),`save_video: true`,`filter: true` |

## 過程中修正的問題

- **第一次跑的結果是錯的。** 該次 backend JSON 是從 `_3cam_*.json` 複製的,指向已淘汰的 `engines/vla/Isaac-GR00T_n1d7`,結果只有 3/17。
- **原因**:`_n1d7` 的 eval transform 把 `LetterBoxPad` 寫死,並忽略 checkpoint 的 `letter_box_transform: false`。640×480 的畫面因此被補成 256×256、加上 53 列黑邊,每個 view 只有 64 個 vision token;訓練時則是 256×340、88 個 token。
- **修正**:backend JSON 改指向 `engines/vla/Isaac-GR00T`,先跑 10 集驗證(6/10),再跑正式的 100 集。錯誤那次的 log 已改名為 `WRONGREPO_n1d7_*`。

## 輸出位置

| 內容 | 路徑 |
|---|---|
| 排程 log | `agents/evalbot/var/eval/logs/baseline_sim0519_master.log` |
| client 完整 terminal 輸出 | `agents/evalbot/var/eval/logs/n17_sim0519_clean_client_attempt1.log` |
| 每個 episode 的結果 | `agents/evalbot/var/eval/logs/n17_sim0519_clean_combined_episodes.log` |
| policy server log | `agents/evalbot/var/eval/logs/n17_sim0519_clean_server.log` |
| **影片**(依結果分類) | `engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/{success,truncated,terminated}/episode_XXX/episode_XXX.mp4` |

## 自己重跑的指令

先確認本機 GPU 沒有其他 Isaac Sim 或 policy server 在跑:
```bash
nvidia-smi --query-compute-apps=pid,used_memory --format=csv
```

跑 clean 100 集(會開 Isaac Sim 視窗,約 2 小時 16 分):
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/harness/configs/baseline_n17_sim0519_eval_config.yaml --target 100
```

先跑 10 集做快速檢查:
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/harness/configs/baseline_n17_sim0519_eval_config.yaml --target 10
```

看每個 episode 的即時結果:
```bash
tail -f /home/asus/Gits/IsaacLab-GR00T/agents/evalbot/var/eval/logs/n17_sim0519_clean_client_attempt1.log | grep --line-buffered "finished after"
```

算成功率和 Wilson 區間:
```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/evalbot/harness && ~/miniforge3/envs/env_isaaclab/bin/python analysis/wilson_table.py --n-expected 100 "Isaac-GR00T N1.7:clean:../var/eval/logs/n17_sim0519_clean_combined_episodes.log"
```

# FluxVLA RoboCasa GR1 驗證報告（2026-09-24 ~ 25）

**目的**：確認 FluxVLA 在 asus-4090 的環境架設正確，並驗證官方已 fine-tune 的 checkpoint 在 RoboCasa GR1 上的成功率，與 FluxVLA README / 論文 Table 8 公布的數字是否一致。

**這不是**我們 pour-water 的比較，只是環境與 checkpoint 載入的健全性檢查（spec Step 0 的 optional sanity gate）。

## 結論

| 模型 | 類別 | 我們的結果（n=100） | 95% Wilson 區間 | README | 是否一致 |
|---|---|---|---|---|---|
| FluxVLA GR00T N1.7 | Cabinet | 50% | [40.4%, 59.6%] | 53% | ✅ |
| | Drawer | 46% | [36.6%, 55.7%] | 51% | ✅ |
| | Microwave | 47% | [37.5%, 56.7%] | 47% | ✅ |
| | 6 個任務合計（n=300） | 47.7% | [42.1%, 53.3%] | — | — |
| FluxVLA DiT4DiT | Cabinet | 67% | [57.3%, 75.4%] | 63% | ✅ |
| | Drawer | 49% | [39.4%, 58.7%] | 52% | ✅ |
| | Microwave | 59% | [49.2%, 68.1%] | 59% | ✅ |
| | 6 個任務合計（n=300） | 58.3% | [52.7%, 63.8%] | — | — |

- **兩個模型的 6 個類別全部落在 95% 區間內。** FluxVLA 自己公布的 RoboCasa 數字（至少在這 6 個 in-distribution 任務上）可以重現。
- **環境架設與 checkpoint 載入都正確。**
- 這 6 個任務上 DiT4DiT 比 N1.7 高約 10.6 個百分點，兩者的合計區間不重疊，方向與 README（57.25% vs 46.42%）一致。
- README 的「Average」是 24 個任務的加權平均，其中有 18 個泛化任務。我們只跑了 6 個 in-distribution 任務，所以**不能**拿 47.7% / 58.3% 去對 README 的 46.42% / 57.25%。

各任務明細（每個任務 50 次）：

| 任務 | 類別 | N1.7 | DiT4DiT |
|---|---|---|---|
| PnPBottleToCabinetClose | Cabinet | 26/50（52%） | 34/50（68%） |
| PnPWineToCabinetClose | Cabinet | 24/50（48%） | 33/50（66%） |
| PnPCanToDrawerClose | Drawer | 34/50（68%） | 36/50（72%） |
| PnPCupToDrawerClose | Drawer | 12/50（24%） | 13/50（26%） |
| PnPMilkToMicrowaveClose | Microwave | 24/50（48%） | 32/50（64%） |
| PnPPotatoToMicrowaveClose | Microwave | 23/50（46%） | 27/50（54%） |

兩個模型最難的都是「把杯子放進抽屜」，成功率只有 24–26%。

另外，DiT4DiT 的 smoke（task 0 × 2）是 0/2。以 68% 的成功率來看，這個機率大約 10%，屬於正常波動。我抽看影片畫面，手臂有朝瓶子正確移動，不是權重沒載入。

## 執行資訊

| 項目 | 值 |
|---|---|
| FluxVLA commit | `3fe5d10`（位置 `~/Gits/FluxVLA`，與 plan 的 gitlink 同一個 commit） |
| conda env | `fluxvla`：Python 3.10.21、torch 2.8.0+cu128、flash-attn 2.8.3.post1、transformers 5.3.0、diffusers 0.37.0.dev0、mujoco 3.2.6、robosuite 1.5.1 |
| GPU | RTX 4090 24 GB；N1.7 約 16 GB，DiT4DiT 約 19.4 GB（bf16） |
| N1.7 checkpoint | `checkpoints/gr00t_n17_native_robocasa_full_finetune_bs512/checkpoints/step-100000-epoch-08-loss=0.0126.safetensors` |
| DiT4DiT checkpoint | `checkpoints/dit4dit_robocasa_full_data_full_finetune_bs64/checkpoints/step-200000-epoch-01-loss=0.0678.safetensors`（25.7 GB） |
| 耗時 | N1.7 6×50：約 89 分鐘（22:35 → 00:04）；DiT4DiT 6×50：約 107 分鐘（01:17 → 03:04） |
| 磁碟用量 | env 12 G、checkpoints 41 G（含 4.1 G 可刪的殘留下載暫存）、RoboCasa 素材 9.3 G、結果與影片 201 M |
| DM0.5 影響 | 無。GPU 保護腳本全程監看 `pipeline_state.json`，dm05 一直在 TRAINING，保護腳本從未觸發 |

## 安裝時遇到的問題與處理

1. **pip 從 PyTorch index 下載 torch wheel（889 MB）時逾時兩次。** 改為先下載到本機 wheelhouse 再安裝。
2. **flash-attn wheel 從 GitHub release 下載時連線被重置**（`curl: (56) Connection reset by peer`），安裝腳本因此失敗。改用 `curl -C - --retry` 續傳下載後手動安裝，再執行 `pip install --no-build-isolation -e .`（也就是安裝腳本的最後一步）。
3. **HF 的 xet 傳輸後端讓 DiT4DiT checkpoint 下載卡在 4.3 GB。** 改用 `HF_HUB_DISABLE_XET=1`，並加上「10 分鐘沒進度就重試」的監控。
4. **EGL**：這台機器已經設定好（`/usr/share/glvnd/egl_vendor.d/10_nvidia.json`），所以加上 `--skip-egl-setup`，跳過安裝腳本裡用 `sudo apt` 寫系統檔的步驟。
5. **Cosmos-Predict2.5-2B**：這個 base repo 需要授權，只下載到 config（16 MB）。inference 不需要它的權重，全部權重都在 fine-tuned checkpoint 裡。

## 輸出位置

| 內容 | 路徑（都在 `~/Gits/FluxVLA/` 底下） |
|---|---|
| 總進度 log | `var_logs/eval_n17_6x50.log`、`var_logs/eval_dit_6x50.log` |
| 彙總表 | `work_dirs/sanity/{n17_6x50,dit_6x50}/summary.csv`、`task_success_rates.csv` |
| 各任務完整 log | `work_dirs/sanity/<run>/task_logs/task<N>_gpu0.log` |
| 各任務結果 | `work_dirs/sanity/<run>/eval_runs/<ckpt>/EVAL-*_task<N>_gpu0/summary.txt` |
| **DiT4DiT 影片（300 支）** | `work_dirs/sanity/dit_6x50/eval_runs/*/EVAL-*_task<N>_gpu0/rollouts/task<N>_trial<i>_{SUCCESS,FAIL}_<任務名>.mp4` |
| N1.7 影片 | 這次沒有存（上游 config 預設 `save_video=False`）。要看的話用下面的指令補跑 |

## 自己執行的指令

RoboCasa 是 MuJoCo 用 EGL 做 offscreen rendering，**只有 headless 模式**，沒有視窗。要看模擬過程，就看每個 episode 存下來的 mp4。

**0. 開始前確認 GPU 是空的**

會搶 GPU 的有兩種：
- dm05 pipeline 進到 LOCAL_EVAL 的時候
- 其他 Isaac Sim 或 policy server

```bash
nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv
```
```bash
python3 -c "import json;print(json.load(open('/home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot/var/pipeline_state.json'))['current'])"
```

**1. 跑 eval**

啟動腳本的參數依序是：`run_eval.sh <n17|dit> <輸出目錄> "<task ids>" <每個任務的次數>`。
- task id 0–5 就是上面那 6 個 in-distribution 任務，依 config 裡 `_TASK_NAMES` 的順序；6–23 是 18 個泛化任務。
- 環境變數 `SAVE_VIDEO=True|False` 控制要不要存影片。沒設的話，N1.7 預設不存，DiT4DiT 預設存。

GR00T N1.7，task 0 跑 5 次並存影片：
```bash
cd ~/Gits/FluxVLA && SAVE_VIDEO=True bash var_logs/run_eval.sh n17 work_dirs/sanity/n17_video "0" 5
```

DiT4DiT 跑 6 個任務 × 50 次（約 107 分鐘）：
```bash
cd ~/Gits/FluxVLA && bash var_logs/run_eval.sh dit work_dirs/sanity/dit_6x50_rerun "0 1 2 3 4 5" 50
```

README 的完整 24 個任務（每個模型約 7 小時）：
```bash
cd ~/Gits/FluxVLA && bash var_logs/run_eval.sh n17 work_dirs/sanity/n17_24x50 "$(seq -s ' ' 0 23)" 50
```

長時間的執行建議丟到背景，再用 `tail` 看進度：
```bash
cd ~/Gits/FluxVLA && nohup bash var_logs/run_eval.sh dit work_dirs/sanity/dit_bg "0 1 2 3 4 5" 50 > var_logs/eval_dit_bg.log 2>&1 &
```
```bash
tail -f ~/Gits/FluxVLA/var_logs/eval_dit_bg.log
```

**2. 看結果**
```bash
cat ~/Gits/FluxVLA/work_dirs/sanity/dit_6x50/summary.csv
```
```bash
cat ~/Gits/FluxVLA/work_dirs/sanity/dit_6x50/task_success_rates.csv
```

**3. 看影片**
```bash
ls ~/Gits/FluxVLA/work_dirs/sanity/dit_6x50/eval_runs/*/*/rollouts/ | head
```
```bash
xdg-open "$(ls ~/Gits/FluxVLA/work_dirs/sanity/dit_6x50/eval_runs/*/*task0*/rollouts/*SUCCESS*.mp4 | head -1)"
```

**4. 可以清掉的暫存**：已中斷的 DiT4DiT 下載殘檔，4.1 GB。
```bash
rm -rf ~/Gits/FluxVLA/checkpoints/.cache/huggingface/download/dit4dit_robocasa_full_data_full_finetune_bs64
```

## 備註

- `~/Gits/FluxVLA` 是這次驗證用的獨立 clone。plan 正式採用的是 repo 裡的 gitlink `engines/vla/FluxVLA`，指向同一個 commit `3fe5d10`。
- 等你把 `feature/fluxvla_integration` 切回主目錄後，plan Task 8 Step 0 會把 `fluxvla` env 改成從 gitlink 安裝。之後 `~/Gits/FluxVLA` 就只剩 RoboCasa 素材和這次的 checkpoints/結果，可以留著當 RoboCasa 的測試環境。
- 上面的 `run_eval.sh` 目前放在 `~/Gits/FluxVLA/var_logs/`，還沒收進 repo。如果之後要長期使用，可以移到 `engines/vla/fluxvla_openarm/tools/`。

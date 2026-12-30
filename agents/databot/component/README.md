# 裝進雲端平台

把 `curation/` 的檢查裝進平台的 `backend/components/quality_check_vla/`，取代同事初版的檢查。觸發方式、入口與結果格式都不變。

## 安裝

在平台的新分支上執行：

```bash
python component/install.py <平台原始碼>
```

它會做三件事，然後用 `git diff` 審查：

1. 複製 `curation/` 與 `curation_checks.py` 到元件資料夾，測試檔到 `backend/tests/pipeline/`。
2. 套用 `platform.patch`：修改平台 11 個檔案，其中 3 個是測試。
3. 平台的檔案和修改檔對不上時，什麼都不寫，並說明原因。

合併後要重新啟動 Worker，平台才會載入新的元件。

「物件與任務不符」需要 `dinov2_small.onnx`（88 MB，CPU 即可）。安裝時會一起複製到 `curation/models/`，但不進 git；部署時放進 Worker 的映像檔，或用環境變數 `CURATION_MODELS` 指定資料夾。沒有這個檔案時只有這一項不檢查，結果會寫明。第一次取得：

```bash
python offline/export_model.py facebook/dinov2-small curation/models/dinov2_small.onnx   # 需要 torch、transformers
```

## 安裝不等於切換

| 動作 | 在哪裡做 | 效果 |
|---|---|---|
| 安裝 | 合併程式 | 現有流程照舊執行原本的 10 項，結果不變 |
| 建立版本 | 品質流程頁「從檔案建立流程」，上傳 `check_process.yaml`、`thresholds.yaml` | 多一個版本，還沒有使用 |
| 試跑 | 新版本的處置都設成「提醒」，再設為預設 | 只記錄，不擋資料 |
| 切換 | 把正式的新版本設為預設 | 之後上傳的資料用新的檢查 |
| 退回 | 把原本的版本設回預設 | 立即恢復 |

由檔案建立的版本沒有「重複影片」這一項；需要時在編輯頁加上。

## 平台修改了什麼

| 檔案 | 修改 |
|---|---|
| `quality_check_vla/checks.py`、`defaults.py`、`component.yaml` | 登記 22 項檢查與門檻 |
| `quality_check_vla/component.py` | REJECT_HARD 回報 `exclude`，不等人放行；結果多一個 `curation` 欄位 |
| `pipeline/engine.py` | 把 RAW 的 `manifest.json` 交給元件 |
| `quality_check/rules.py`、`service.py` | 舊的流程版本不會多出新的檢查 |
| `pyproject.toml` | 平台的 ruff 不檢查 `curation/`，格式由本專案維護 |

## manifest.json 的宣告

放在每一包資料的最外層。平台收檔時一定要有這個檔案，檢查時自動讀取：

```json
"source": "human_retargeted",
"use": {"cameras": ["head"], "limbs": ["right_*"]},
"camera_setup": "SL_table_A"
```

- 也可以只寫 `"scenario": "human_right_arm"`，內容見 `curation/configs/scenarios.yaml`。
- 寫在 `episodes[]` 裡的欄位會蓋過整包的設定。
- 都沒有宣告時全部檢查，並提醒沒有宣告來源。
- `camera_setup` 不在 `baseline.json` 時，不檢查鏡頭接反、移動與影像延遲，結果的備註會寫明。

## 在本機執行完整的平台，含網頁

需要 docker、node、uv。平台原始碼只讀，全部只開在 127.0.0.1。

```bash
./component/local/platform.sh setup <平台原始碼> <新資料夾>   # 只做一次：複製、安裝檢查、建立資料庫與帳號
./component/local/platform.sh start <新資料夾>                # 之後開 http://localhost:5173/data/
./component/local/platform.sh stop <新資料夾>
```

1. 登入：`local_tester`，密碼是 `<新資料夾>/.env` 的 `DP_SEED_PASSWORD`。
2. 「品質規則」→「從檔案建立」，一次選 `curation/configs/` 的 `check_process.yaml` 與 `thresholds.yaml` →「設為預設」。
3. 「資料總覽」→「匯入資料」→「選擇資料夾」，選一包有 `manifest.json` 的資料，「這批資料是什麼」選「人工遙操作」→「匯入」。約 20 秒後看結果。

- 同一個資料夾名稱只會匯入一次；要重測就改資料夾名稱。
- 全部重來：先 stop，再執行 `docker compose -f component/local/compose.yml down -v` 清掉資料庫，然後用另一個新資料夾 setup。
- 改了 `curation/` 之後：`./component/local/platform.sh update <平台原始碼> <新資料夾>`，已匯入的資料會保留；檢查項目有增減時，再重做步驟 2。

## 只模擬平台後端，沒有網頁

需要 Python 3.12。第一次先建立環境：

```bash
uv venv --python 3.12 <env> && uv pip install --python <env>/bin/python -r <平台原始碼>/backend/pyproject.toml -r requirements-sim.txt
```

執行：

```bash
<env>/bin/python simulate_platform.py --platform <平台原始碼> --session <session> --episodes 0,1 --setup OpenArm_O6_Packing_Real_dataset_SL1
```

平台後端會複製到暫存資料夾，再用平台自己的 API、佇列、轉檔、流程引擎與 Worker 跑一次。資料庫與物件儲存在記憶體裡，平台原始碼與資料只讀。

| 參數 | 用途 |
|---|---|
| `--original` | 不裝新的檢查，看平台現在的行為 |
| `--stuck wrist_R`、`--swap head,wrist_R` | 製造停格、鏡頭接反 |
| `--scenario`、`--source`、`--use`、`--setup` | 改宣告 |
| `--set light_jump=5`、`--configs <資料夾>` | 改門檻或整組設定檔 |
| `--release "理由"` | 模擬審查者放行 |
| `--profile <yaml>` | 加一個轉檔設定，測試其他機器人 |

## 新增機器人、手或夾爪

1. 寫一個轉檔設定，放進平台的 `contracts/conversion-profiles/`，重新啟動 API 與 Worker。範例：`examples/gallop_o6_v1.yaml`（Gallop 加 O6，32 個關節、3 支鏡頭）。
2. 關節名稱要含 left／right（或 l、r、lh、rh），以及 joint1、thumb、gripper 這類字，才分得出手臂、手與夾爪。
3. 同一任務 30 集通過、同一種鏡頭擺放 5 集通過後，用 `offline` 掃描更新 `baseline.json`；在那之前只做單集檢查。

不需要 URDF。實測 841 集，超出 URDF 角度範圍 0.02 rad 以上的有 0 集；手指速度則幾乎每集都超過 URDF 的上限，不能當準則。

平台裝了兩個以上的機器人設定後，`manifest.json` 一定要寫 `robot_type`，不再預設成 OpenArm。

## 新增任務或物件

不用改程式。同一任務有 10 集以上通過後（20 集更穩），重新掃描並更新參考檔：

```bash
python -m offline.cli objects --scan <掃描結果> --out objects.npz   # 會印出在沒看過的錄影上測試的結果
```

參考集數的任務標籤要先由人看過；DAgger 片段不會拿來學習。確認「和標籤不同」的集數後，覆蓋 `curation/configs/objects.npz`。放置位置不是橘色盤子時，在 `offline/cards/` 的 `place` 寫上相機與顏色；沒有寫就只看手腕。

## 平台單位還要做的事

1. 匯出訓練資料時附上 `meta/modality.json`，GR00T 需要它。
2. 選用：`training_export/collect.py` 讀取結果的 `curation.drop_limbs`、`curation.drop_cameras`，不匯出那些部分。GR00T 的 modality config 本來就能選要用哪些鏡頭與關節，所以只是省空間與避免設錯。
3. 其他機器人的轉檔設定，見上一節。原本的 10 項檢查仍要求 OpenArm 的 topic 與 26 個關節；只用新檢查的流程沒有這個限制。
4. `docker-compose.yml` 的 `minio/minio`、`minio/mc` 映像檔已無法下載，新環境會裝不起來。

## 測試

```bash
cd <平台原始碼>/backend && python -m pytest tests/pipeline/test_quality_curation.py
```

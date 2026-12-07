# OpenViTac 性質辨識任務結果（ovt_weight，2026-10-18）

平台：UniVTAC-isaac45（Isaac Sim 4.5），ACT；95% 區間為 Wilson 區間；標示「未完成」的組合未達目標 episode 數，不進入判定。
注意：vision_only 的 ACT 仍接收 8 維關節狀態（qpos），因此是「視覺＋本體感覺」而非純視覺；重（密度 1e4）與輕（1e2）方塊可能透過關節追蹤的差異洩漏標籤。

## ovt_weight_classify（每組目標 100 個評估 episode）

| 變體 | 成功／總數 | 成功率 | 95% CI |
|---|---|---|---|
| vision_only | 58/100 | 58% | 48%–67% |
| tactile | 50/100 | 50% | 40%–60% |
| univtac | 52/100 | 52% | 42%–62% |

收集的示範標籤分布：heavy: 61、light: 39

### 依標籤分開的成功率

| 變體 | 標籤 | 成功／總數 | 成功率 |
|---|---|---|---|
| vision_only | heavy | 38/45 | 84% |
| vision_only | light | 20/55 | 36% |
| tactile | heavy | 35/45 | 78% |
| tactile | light | 15/55 | 27% |
| univtac | heavy | 26/45 | 58% |
| univtac | light | 26/55 | 47% |

### 判定

- 結果：**uncertain**
- tactile 0.50 vs vision_only 0.58: gap -0.08, CIs overlap
- univtac 0.52 vs vision_only 0.58: gap -0.06, CIs overlap
- tactile is 0.08 below vision_only: suspect a training/encoder/pipeline problem
- univtac is 0.06 below vision_only: suspect a training/encoder/pipeline problem

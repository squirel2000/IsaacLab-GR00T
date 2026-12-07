# OpenViTac 性質辨識任務結果（ovt_roughness，2026-10-18）

平台：UniVTAC-isaac45（Isaac Sim 4.5），ACT；95% 區間為 Wilson 區間；標示「未完成」的組合未達目標 episode 數，不進入判定。
注意：vision_only 的 ACT 仍接收 8 維關節狀態（qpos），因此是「視覺＋本體感覺」而非純視覺；重（密度 1e4）與輕（1e2）方塊可能透過關節追蹤的差異洩漏標籤。

## ovt_roughness_classify（每組目標 100 個評估 episode）

| 變體 | 成功／總數 | 成功率 | 95% CI |
|---|---|---|---|
| vision_only | 134/200 | 67% | 60%–73% |
| tactile | 95/100 | 95% | 89%–98% |
| univtac | 90/100 | 90% | 83%–94% |

收集的示範標籤分布：rough: 61、smooth: 39

### 依標籤分開的成功率

| 變體 | 標籤 | 成功／總數 | 成功率 |
|---|---|---|---|
| vision_only | rough | 102/108 | 94% |
| vision_only | smooth | 32/92 | 35% |
| tactile | rough | 43/48 | 90% |
| tactile | smooth | 52/52 | 100% |
| univtac | rough | 47/48 | 98% |
| univtac | smooth | 43/52 | 83% |

### 判定

- 結果：**invalid**
- vision_only 0.67 (95% CI 0.60-0.73) excludes 0.5: above chance: possible visual or proprioceptive (qpos) leakage; investigate before interpreting

"""Annotated report clips from the simulator episode videos (head camera | right wrist camera, 30 Hz, frame = step).

Each clip gets: a round/seed/result tag, camera labels, a phase + step line, and callouts timed by the episode's
trace events (episode_events.py). Pair clips put the head views of two runs of the same seed side by side; wrist pairs
and triptychs put wrist-camera crops side by side, aligned 1 s before the pinch closes.

Usage: python make_clips.py [name ...]      (no name = all clips in CLIPS)
Writes clips/<name>.mp4 next to this file.
"""
import re, subprocess, sys, tempfile
from pathlib import Path

from episode_events import events, graph_events

HERE = Path(__file__).resolve().parent
RUNS = HERE.parents[3] / "var/runs/packing"
OUT = HERE / "clips"
FONT = "Noto Sans CJK TC"
RED, SLATE, INK = "0xE3120B", "0x2E6F8E", "0x121212"
W, H = 960, 360

R1 = "m1_runtime/equivalence/run"
BASE = "m2_sim_prior/baseline_collection/run"
TF = "m2_sim_prior/path_translate_first/run"
DWELL = "m2_sim_prior/dwell_select/run"
CARRY = "m2_sim_prior/place_carry/run"
SWEEP = "m2_sim_prior/pick_tolerance/run"
CLOSE56 = "m2_sim_prior/pick_close056/run"
HALF56 = "m2_sim_prior/pick_half056/run"
PLANAR56 = "m2_sim_prior/pick_planar056/run"
M3A = "m3_skills/m3a_graph/round1/run"
M3AB = "m3_skills/m3b_perception/data1/run"  # R10b: the fault set again, drops at release speed
M3B1 = "m3_skills/m3b_perception/round1/run"    # R11: graph v2 on the head camera, round 1
M3B2 = "m3_skills/m3b_perception/round2/run"    # R12: fault round after the admission run
M3BC = "m3_skills/m3b_perception/confirm1/run"  # R12: the same seeds with the R12 perception fixes
P7R1 = "m3_skills/pouch_rounds/run"         # R14: SATA / tie bag S7 round 1 (graph v2 on the head camera)
P7R2 = "m3_skills/pouch_rounds/round2/run"  # R14: the round-1 failures, same seeds, after the fixes
P8R1 = "m3_skills/pouch_admission/run"         # R15: S8 admission round 1 (fresh seeds)
P8C = "m3_skills/pouch_admission/confirm/run"  # R15: the S8 round-1 failures, same seeds, after the two fixes
P8R2 = "m3_skills/pouch_admission_r2/run"      # R16: S8 admission round 2 (fresh seeds)
P8R2C = "m3_skills/pouch_admission_r2/confirm/run"  # R16: its tie-bag wrong decisions, same seeds, after the fix
P8R3 = "m3_skills/pouch_admission_r3/run"      # R16: S8 tie-bag round 3 (fresh seeds, tray memory in)
SATA1 = "m2_sim_prior/transfer_baseline/run"   # SATA / tie bag S1: the Q-Latch design as it is
SATA3 = "m2_sim_prior/sata_fix/run"            # SATA S3: hover above the pick, open t 0.30, pad-clearance gate
M4C = "m4_collect/collect/run"  # R17: M4 bulk collection; its videos are the LeRobot dataset's (spec m4=True)

# M3a graph episodes: callouts timed by the graph's node outcomes (episode_events.graph_events), e.g.
# "hold_check:missed", "pick:lifted#2", "inject", with optional [+-]n steps
GRAPH_CLIPS = {
    "r10_3200_regrasp": dict(run=M3AB, key="0_3200", tag="R10 · 種子 3200（R7 2070 的姿態誤差）· 成功", ok=True, call=[
        ("pick:lifted-70", "hold_check:missed-1", "同樣的姿態誤差：指尖從包材上方合攏", "bad"),
        ("hold_check:missed", "hold_check:missed+35", "夾持檢查：包材升高 {hold_check_rise_mm} mm → 沒夾到", "bad"),
        ("regrasp:retry+36", "regrasp:retry+105", "原地張開、重新看、重新規劃夾取", "ok"),
        ("hold_check:held", "hold_check:held+50", "第 2 次：包材升高 {hold_check_rise_mm_2} mm → 夾住", "ok"),
        ("tray_gate:in_tray", "home:done", "放進托盤：距中心 {tray_gate_cheb_mm} mm", "ok")]),
    "r10_3210_drop_table": dict(run=M3AB, key="0_3210", tag="R10 · 種子 3210（注入：搬運中鬆手）· 成功", ok=True, call=[
        ("inject-30", "inject-1", "夾住、抬起", "ok"),
        ("inject", "carry:dropped+30", "（注入）手以放開的速度鬆開，包材掉回桌面", "bad"),
        ("carry:dropped+31", "carry:dropped+70", "搬運檢查：高度差 +{carry_max_growth_mm} mm → 掉了", "bad"),
        ("carry:dropped+71", "carry:dropped+140", "看落點，從那裡重新夾取", "ok"),
        ("tray_gate:in_tray", "home:done", "放進托盤：距中心 {tray_gate_cheb_mm} mm", "ok")]),
    "r10_3220_drop_tray": dict(run=M3AB, key="0_3220", tag="R10 · 種子 3220（注入：托盤上方鬆手）· 成功", ok=True, call=[
        ("inject-30", "inject-1", "夾著包材到搬運點", "ok"),
        ("inject", "carry:dropped+30", "（注入）在搬運點鬆手", "bad"),
        ("carry:dropped+31", "carry:dropped+65", "搬運檢查：+{carry_max_growth_mm} mm → 掉了", "bad"),
        ("carry:dropped+66", "home:done", "落點在托盤內（{recover_drop_cheb_mm} mm）→ 回家", "ok")]),
    "r10_3230_place_miss": dict(run=M3AB, key="0_3230", tag="R10 · 種子 3230（注入：放置偏 15 cm）· 成功", ok=True, call=[
        ("place:released-70", "place:released", "（注入）放置目標偏離托盤 15 cm", "bad"),
        ("tray_gate:outside+1", "tray_gate:outside+45", "托盤檢查：距中心 {tray_gate_cheb_mm} mm → 托盤外", "bad"),
        ("repick:retry+46", "repick:retry+115", "從落點重新夾取", "ok"),
        ("tray_gate:in_tray", "home:done", "第 2 次放進托盤：距中心 {tray_gate_cheb_mm_2} mm", "ok")]),
    "r11_3431_hidden": dict(run=M3B1, key="0_3431", tag="R11 · 種子 3431（注入：放置偏 15 cm）· 失敗", ok=False, call=[
        ("place:released-70", "place:released", "（注入）放置目標偏離托盤 15 cm", "bad"),
        ("place:released+1", "home:done", "袋子滑進 SATA 線袋下面", "bad"),
        ("tray_gate:outside-44", "repick:lost", "每張影像都看不到它 → 結束", "bad")]),
    "r11_3420_before": dict(run=M3B1, key="0_3420", tag="R11 · 種子 3420（注入：捏空）· 誤判", ok=False, call=[
        ("hold_check:missed", "hold_check:missed+45", "夾持檢查：袋子還躺在原處 → 沒夾到", "ok"),
        ("hold_check:held-40", "hold_check:held+20", "重新規劃，第 2 次夾住", "ok"),
        ("place:released-30", "home:done", "放進托盤（距中心 {tray_gate_cheb_mm} mm），袋子被壓皺", "ok"),
        ("tray_gate:outside-44", "tray_gate:outside", "托盤檢查：皺掉的袋子不合尺寸 → 看不到", "bad"),
        ("tray_gate:outside+1", "repick:lost", "判定找不到（其實已在托盤內）", "bad")]),
    "r11_3420_after": dict(run=M3BC, key="0_3420", tag="R12 確認 · 種子 3420（同樣注入）· 成功", ok=True, call=[
        ("hold_check:missed", "hold_check:missed+45", "夾持檢查：袋子還躺在原處 → 沒夾到", "ok"),
        ("hold_check:held-40", "hold_check:held+20", "重新規劃，第 2 次夾住", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "托盤檢查：在托盤內（距中心 {tray_gate_cheb_mm} mm）", "ok")]),
    "r12_3480_lost": dict(run=M3B2, key="0_3480", tag="R12 第 2 輪 · 種子 3480（注入：放置偏 15 cm）· 失敗", ok=False, call=[
        ("place:released-70", "place:released", "（注入）放置目標偏離托盤 15 cm", "bad"),
        ("place:released+1", "home:done", "袋子一半滑到束帶袋下面", "bad"),
        ("tray_gate:outside-44", "tray_gate:outside", "露出的部分被當成束帶袋", "bad"),
        ("tray_gate:outside+1", "repick:lost", "找不到袋子 → 失敗", "bad")]),
    "r12_3480_fixed": dict(run=M3BC, key="0_3480", tag="R12 修改後 · 種子 3480（同樣注入）· 成功", ok=True, call=[
        ("place:released-70", "place:released", "（注入）放置目標偏離托盤 15 cm", "bad"),
        ("place:released+1", "home:done", "袋子一半落在束帶袋下面", "bad"),
        ("tray_gate:outside-29", "tray_gate:outside", "束帶袋另外被看到 → 這是 Q-Latch", "ok"),
        ("repick:retry", "hold_check:held#2", "從露出部分的位置重新夾取", "ok"),
        ("hold_check:held#2", "hold_check:held#2+40", "夾住：袋子升高 {hold_check_rise_mm_2} mm", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "放進托盤：距中心 {tray_gate_cheb_mm_2} mm", "ok")]),
    "r14_3650_lost": dict(run=P7R1, key="1_3650", tag="R14 · SATA 3650（放置偏 15 cm）· 失敗", ok=False, call=[
        ("place:released-70", "place:released", "（注入）放置目標偏離托盤 15 cm", "bad"),
        ("place:released+1", "home:done", "袋子落在 Q-Latch 旁邊，蓋住它一半", "bad"),
        ("tray_gate:outside-44", "tray_gate:outside", "Q-Latch 只露出一半 → SATA 被當成它", "bad"),
        ("tray_gate:outside+1", "repick:lost", "找不到袋子 → 失敗", "bad")]),
    "r14_3650_fixed": dict(run=P7R2, key="1_3650", tag="R14 修改後 · SATA 3650（同樣注入）· 成功", ok=True, call=[
        ("place:released-70", "place:released", "（注入）放置目標偏離托盤 15 cm", "bad"),
        ("place:released+1", "home:done", "袋子又落在 Q-Latch 旁邊", "bad"),
        ("tray_gate:outside-29", "tray_gate:outside", "比 Q-Latch 大 → 不是它：在托盤外", "ok"),
        ("repick:retry", "hold_check:held#2", "從看到的位置重新夾取", "ok"),
        ("hold_check:held#2", "hold_check:held#2+40", "夾住：袋子升高 {hold_check_rise_mm_2} mm", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "放進托盤：距中心 {tray_gate_cheb_mm_2} mm", "ok")]),
    "r15_9109_miss": dict(run=P8R1, key="1_9109", tag="R15 · S8 SATA 9109（名義）· 失敗", ok=False, call=[
        ("pick:lifted-80", "pick:lifted", "食指、中指落在托盤前壁上 → 沒夾到", "bad"),
        ("hold_check:held", "hold_check:held+40", "手蓋住大半個袋子 → 看不到 → 判成「夾住」", "bad"),
        ("tray_gate:outside-29", "tray_gate:outside", "托盤檢查：袋子在托盤外 → 重夾", "ok"),
        ("hold_check:held#2", "hold_check:held#2+40", "又沒夾到，仍判成「夾住」", "bad"),
        ("tray_gate:outside#2-29", "repick:exhausted", "重試次數用完 → 失敗", "bad")]),
    "r15_9109_fixed": dict(run=P8C, key="1_9109", tag="R15 修改後 · SATA 9109 · 判斷全對", ok=True, call=[
        ("pick:lifted-80", "pick:lifted", "手指一樣落在托盤前壁上 → 沒夾到", "bad"),
        ("hold_check:missed", "hold_check:missed+60", "露出的一截 = 被手蓋住的袋子 → 沒夾到", "ok"),
        ("regrasp:retry+1", "hold_check:missed#2+40", "回 home 再看、重夾：又被托盤壁擋住", "bad"),
        ("hold_check:missed#3-60", "regrasp:exhausted", "第 3 次仍沒夾到 → 次數用完（判斷都對）", "ok")]),
    "r15_9211_wall": dict(run=P8R1, key="2_9211", tag="R15 · S8 束帶袋 9211（名義）· 失敗", ok=False, call=[
        ("pick:lifted-40", "carry:carried", "搬運 32 cm：袋子在手裡轉了約 70°", "bad"),
        ("carry:carried+60", "place:released", "下降時袋子擺到托盤壁上", "bad"),
        ("tray_gate:outside-44", "tray_gate:outside", "搭在托盤壁上：中心高 19 mm、在開口外 → 找不到", "bad"),
        ("tray_gate:outside+1", "repick:lost", "找不到袋子 → 失敗", "bad")]),
    "r16_9277_drop": dict(run=P8R2, key="2_9277", tag="R16 · 束帶袋 9277 · 判斷錯、救回", ok=True, call=[
        ("hold_check:held-30", "hold_check:held+30", "夾住：袋子升高 46 mm", "ok"),
        (248, 268, "快速移向托盤時袋子從指間滑出", "bad"),
        (269, "carry:carried", "落在前臂下：之後 3 次都看不到 → 判「搬運中」", "bad"),
        ("tray_gate:outside-29", "tray_gate:outside", "托盤檢查：袋子在托盤外 → 重新撿起", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "放進托盤：距中心 6 mm", "ok")]),
    "r16_9294_tray": dict(run=P8R2, key="2_9294", tag="R16 · 束帶袋 9294 · 判斷錯", ok=False, call=[
        ("place:released-60", "place:released", "放進托盤：距中心 26 mm", "ok"),
        ("tray_gate:outside-29", "tray_gate:outside", "SAM3 沒找到托盤 → 判成「在外面」", "bad"),
        ("tray_gate:outside+1", "repick:lost", "重新規劃也沒托盤 → 找不到（袋子在托盤裡）", "bad")]),
    "r16_9277_confirm": dict(run=P8R2C, key="2_9277", tag="R16 修改後 · 束帶袋 9277 · 判斷全對", ok=True, call=[
        ("hold_check:held-30", "hold_check:held+30", "夾住：袋子升高 {hold_check_rise_mm} mm", "ok"),
        (250, 275, "同一段快速橫移：袋子在指間滑下 33 mm", "bad"),
        (276, "carry:carried", "這次仍夾住 → 搬運中（對）", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "放進托盤：距中心 {tray_gate_cheb_mm} mm", "ok")]),
    "r16_9442_r3": dict(run=P8R3, key="2_9442", tag="R16 第 3 輪 · 束帶袋 9442 · 救回、判斷全對", ok=True, call=[
        ("place:released-60", "place:released", "放下時落在托盤壁上：距中心 {tray_gate_cheb_mm} mm", "bad"),
        ("tray_gate:outside-29", "tray_gate:outside", "托盤檢查：在托盤外（對）→ 重新撿起", "ok"),
        ("hold_check:held#2-30", "hold_check:held#2+30", "重夾：夾住", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "放進托盤：距中心 {tray_gate_cheb_mm_2} mm", "ok")]),
    "r14_3701_relook": dict(run=P7R2, key="2_3701", tag="R14 修改後 · 束帶袋 3701（名義）· 成功", ok=True, call=[
        (0, 25, "第一眼：右手擋住袋子 → 找不到", "bad"),
        (26, "relook:planned+60", "回 home 再看一次：整個袋子都看得到", "ok"),
        ("pick:lifted-60", "hold_check:held+40", "夾住：袋子升高 {hold_check_rise_mm} mm", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "放進托盤：距中心 {tray_gate_cheb_mm} mm", "ok")]),
    "r17_31077_rim": dict(run=M4C, key="1_31077", m4=True, tag="R17 · M4 SATA 31077 · 失敗", ok=False, call=[
        ("place:released-60", "place:released", "放下時袋子搭在托盤左前壁上", "bad"),
        ("tray_gate:outside-29", "tray_gate:outside", "中心在開口外 {tray_gate_cheb_mm:.0f} mm → 在外面（對）", "ok"),
        ("tray_gate:outside+1", "repick:lost", "桌面上找不到（架在壁上）→ 失敗", "bad")]),
    "r17_32000_edge": dict(run=M4C, key="2_32000", m4=True, tag="R17 · M4 束帶袋 32000 · 判斷錯、救回", ok=True, call=[
        ("place:released-60", "place:released", "放下時袋子跨在托盤右壁上", "bad"),
        ("tray_gate:outside-29", "tray_gate:outside", "中心其實在托盤內（{tray_gate_cheb_mm:.0f} mm）→ 判成「在外面」", "bad"),
        ("repick:retry", "hold_check:held#2+30", "從托盤邊重新夾起", "ok"),
        ("tray_gate:in_tray-40", "tray_gate:in_tray", "重放：距中心 {tray_gate_cheb_mm_2:.0f} mm", "ok")]),
    "r17_31292_far": dict(run=M4C, key="1_31292", m4=True, tag="R17 · M4 SATA 31292 · 失敗", ok=False, call=[
        ("pick:lifted-90", "pick:lifted", "最右側：看到的位置偏 14 mm，手指落空", "bad"),
        ("hold_check:missed", "hold_check:missed+60", "沒夾到（判斷對）→ 回 home 再看", "ok"),
        ("hold_check:missed#2-90", "hold_check:missed#2+30", "再看一次仍偏同一方向 → 又沒夾到", "bad"),
        ("hold_check:missed#3-90", "regrasp:exhausted", "第 3 次也一樣 → 次數用完", "bad")]),
}


def m4_videos(key):
    """M4 episodes keep their videos only in the LeRobot dataset: head and right-wrist camera files."""
    import json
    s = json.loads((RUNS / M4C / "episodes" / f"{key}.json").read_text())["dataset"]
    root = RUNS / "m4_collect/collect/dataset" / s["dataset"] / "videos/chunk-000"
    return [root / f"observation.images.{c}/episode_{s['episode_index']:06d}.mp4" for c in ("head", "wrist_R")]

# callout = (start, end, text, kind); start/end = int step or "<event>[+-]<n>"; text may use {event fields}
CLIPS = {
    "r10_2070_r7_fail": dict(run=CLOSE56, key="0_2070", tag="R7 · 沒有檢查 · 種子 2070 · 失敗", ok=False, call=[
        ("close-25", "closed+40", "閉合從包材上方掃過：捏空", "bad"),
        ("closed+40", "release", "沒有發現，空手搬到托盤", "bad"),
        ("release", "release+80", "包材留在原地：失敗", "bad")]),
    "r1_q0_ok": dict(run=R1, key="0_0", tag="R1 · M1.4 · Q-Latch 種子 0 · 成功", ok=True, call=[
        ("close", "closed+45", "夾取點與 3.0 收集器一致（誤差 {grip_err_mm} mm）", "ok")]),
    "r1_q2_fail": dict(run=R1, key="0_2", tag="R1 · M1.4 · Q-Latch 種子 2 · 失敗", ok=False, call=[
        ("close-30", "closed+50", "joint1 撞下限：手停在目標上方 {grip_err_mm:.0f} mm", "bad"),
        ("closed+50", "release", "捏空，空手搬到托盤", "bad")]),
    "r2_1024_fail": dict(run=BASE, key="0_1024", tag="R2 · M2.1 收集器原樣 · 種子 1024 · 失敗", ok=False, call=[
        ("close-60", "close", "邊平移邊轉 107°", "bad"),
        ("close", "closed+50", "joint1 撞下限：手停在目標上方 {grip_err_mm:.0f} mm", "bad"),
        ("closed+50", "release", "捏空，空手搬到托盤", "bad")]),
    "r2_1017_fail": dict(run=BASE, key="0_1017", tag="R2 · M2.1 收集器原樣 · 種子 1017 · 失敗", ok=False, call=[
        ("close", "closed", "邊靠近邊閉合", "bad"),
        ("closed", "drop", "淺夾：閉合時偏 {grip_err_mm} mm", "bad"),
        ("drop", "release+20", "搬運中掉落", "bad")]),
    "r3_1017_fail": dict(run=TF, key="0_1017", tag="R3 · M2.3a 先平移 · 種子 1017 · 失敗", ok=False, call=[
        ("close", "closed", "路徑改了，仍邊靠近邊閉合", "bad"),
        ("closed", "lift+30", "淺夾：閉合時偏 {grip_err_mm} mm", "bad"),
        ("release-40", "release+40", "包材在手中滑動，落在托盤外 {final_cheb_mm:.0f} mm", "bad")]),
    "r3_1017_ok": dict(run=DWELL, key="0_1017", tag="R3→R4 · 停夾 · 種子 1017 · 成功", ok=True, call=[
        ("close-30", "close", "張開到位，停住", "ok"),
        ("close", "closed+30", "停住後才閉合：偏 {grip_err_mm} mm", "ok"),
        ("release", "release+60", "落點距中心 {final_cheb_mm:.0f} mm", "ok")]),
    "r4_1024_fail": dict(run=TF, key="0_1024", tag="R4 前 · M2.3a 先平移 · 種子 1024 · 失敗", ok=False, call=[
        ("close-60", "closed+50", "先平移後，下降時 joint1 仍滑到下限：停在目標上方 {grip_err_mm:.0f} mm", "bad")]),
    "r4_1024_ok": dict(run=DWELL, key="0_1024", tag="R4 · M2.3b 動作預覽 · 種子 1024 · 成功", ok=True, call=[
        ("close-90", "close", "預覽選了：先平移 + 抓取轉角 +20°", "ok"),
        ("close", "closed+40", "換到另一個 IK 分支：偏 {grip_err_mm} mm", "ok")]),
    "r4_2017_fail": dict(run=DWELL, key="0_2017", tag="R4 · M2.3b · 種子 2017 · 失敗", ok=False, call=[
        ("lift", "cross-25", "長距離搬運：手腕撞極限、停滯落後", "bad"),
        ("cross-25", "cross+15", "快速追趕、低空掃過：包材下緣擦到托盤牆", "bad"),
        ("cross+15", "release", "包材轉動、在手中滑移", "bad"),
        ("release", "release+80", "放開後翻落，距中心 {final_cheb_mm:.0f} mm（上限 60.5）", "bad")]),
    "r13_sata_1112_fail": dict(run=SATA1, key="1_1112", tag="R13 · SATA S1 Q-Latch 設計原樣 · 種子 1112 · 失敗", ok=False, call=[
        ("close-75", "close-3", "最右側、袋子轉 +22°：轉角抓取，下降時手臂落後", "bad"),
        ("close-3", "drop-16", "食指墊壓上袋子：袋子翻立，只夾到一角", "bad"),
        ("drop-15", "release", "搬運中從指間滑落", "bad"),
        ("release", "release+70", "落在托盤外，距中心 {final_cheb_mm:.0f} mm", "bad")]),
    "r5_2017_ok": dict(run=CARRY, key="0_2017", tag="R5 · M2.3c 新搬運 · 種子 2017 · 成功", ok=True, call=[
        ("lift", "cross-12", "① 抬到搬運點高度（目標上方 ≥ 8 cm）；手腕仍停滯落後", "ok"),
        ("cross-12", "arrive", "追趕發生在高處：包材離牆頂約 47 mm", "ok"),
        ("arrive", "descend", "② 在搬運點停住，手腕追上", "ok"),
        ("descend", "release", "③ 垂直下降", "ok"),
        ("release", "release+80", "落點距中心 {final_cheb_mm:.0f} mm", "ok")]),
}
PAIRS = {
    "r5_2017_pair": dict(left=dict(run=DWELL, key="0_2017", label="M2.3b 舊搬運 · 失敗", ok=False),
                         right=dict(run=CARRY, key="0_2017", label="M2.3c 新搬運 · 成功", ok=True),
                         tag="R5 · 種子 2017 同一佈局：頭部相機對照"),
}

# wrist-camera close-ups aligned at the start of closure: (run, key, label, ok)
TRIPTYCHS = {
    "r6_pinch_modes": dict(tag="R6 · 夾取擾動的三種結果（右手腕相機，從開始閉合前 1 秒對齊）", pre=30, length=210, items=[
        (SWEEP, "0_2074", "沒夾起：指尖起點離桌 18 mm", False),
        (SWEEP, "0_2064", "夾起後滑落：閉合量 −0.04", False),
        (SWEEP, "0_2071", "成功：邊緣捏在指間", True)]),
    "r7_miss_modes": dict(tag="R7 · 閉合量 0.56 後剩下的失敗（右手腕相機，從開始閉合前 1 秒對齊）", pre=30, length=210, items=[
        (CLOSE56, "0_2070", "2070 指尖起點離桌 20 mm：捏空", False),
        (CLOSE56, "0_2074", "2074 指尖起點離桌 18 mm：捏空", False),
        (CLOSE56, "0_2085", "2085 起點偏低：只捏到一部分", False)]),
}

# same seed and pose perturbation, two runs, wrist camera side by side from 1 s before closure; callouts per side
WRIST_PAIRS = {
    "r7_2064_pair": dict(tag="R6 → R7 · 種子 2064 同一姿態擾動（右手腕相機）", pre=30, length=210,
                         left=dict(run=SWEEP, key="0_2064", label="R6 閉合 0.49 · 滑落", ok=False,
                                   call=[("drop-12", "drop+45", "抬起後從指間滑出", "bad")]),
                         right=dict(run=CLOSE56, key="0_2064", label="R7 閉合 0.56 · 成功", ok=True,
                                    call=[("lift", "lift+90", "夾穩、抬起", "ok")])),
    "r7_2073_pair": dict(tag="R6 → R7 · 種子 2073 同一姿態擾動（右手腕相機）", pre=30, length=210,
                         left=dict(run=SWEEP, key="0_2073", label="R6 閉合 0.48 · 抬起 7 mm 就滑出", ok=False,
                                   call=[("closed+5", "closed+60", "有捏到，一抬就滑出", "bad")]),
                         right=dict(run=CLOSE56, key="0_2073", label="R7 閉合 0.56 · 成功", ok=True,
                                    call=[("lift", "lift+90", "夾穩、抬起", "ok")])),
    "r7_2074_pair": dict(tag="R6 → R7 · 種子 2074 同一姿態擾動（右手腕相機）", pre=30, length=210,
                         left=dict(run=SWEEP, key="0_2074", label="R6 閉合 0.53 · 捏空", ok=False,
                                   call=[("close-25", "closed+40", "指尖起點太高，從包材上方掃過", "bad")]),
                         right=dict(run=CLOSE56, key="0_2074", label="R7 閉合 0.56 · 仍捏空", ok=False,
                                    call=[("close-25", "closed+40", "閉合量加大也沒用", "bad")])),
    "r8_2070_pair": dict(tag="R7 → R8 · 種子 2070：全幅 → 半幅姿態擾動（右手腕相機）", pre=30, length=210,
                         left=dict(run=CLOSE56, key="0_2070", label="R7 全幅 · 指尖起點離桌 20 mm", ok=False,
                                   call=[("close-25", "closed+40", "閉合從包材上方掃過：捏空", "bad")]),
                         right=dict(run=HALF56, key="0_2070", label="R8 半幅 · 離桌 7 mm · 成功", ok=True,
                                    call=[("close-25", "closed", "指尖貼著包材閉合", "ok"), ("lift", "lift+90", "夾穩、抬起", "ok")])),
    "r8_2074_pair": dict(tag="R7 → R8 · 種子 2074：全幅 → 半幅姿態擾動（右手腕相機）", pre=30, length=210,
                         left=dict(run=CLOSE56, key="0_2074", label="R7 全幅 · 指尖起點離桌 18 mm", ok=False,
                                   call=[("close-25", "closed+40", "閉合從包材上方掃過：捏空", "bad")]),
                         right=dict(run=HALF56, key="0_2074", label="R8 半幅 · 離桌 4 mm · 成功", ok=True,
                                    call=[("close-25", "closed", "指尖貼著包材閉合", "ok"), ("lift", "lift+90", "夾穩、抬起", "ok")])),
    "r8_2085_pair": dict(tag="R7 → R8 · 種子 2085：全幅 → 半幅姿態擾動（右手腕相機）", pre=30, length=210,
                         left=dict(run=CLOSE56, key="0_2085", label="R7 全幅 · 起點偏低", ok=False,
                                   call=[("closed+5", "closed+80", "只捏到一部分，抬起 13 mm 就滑出", "bad")]),
                         right=dict(run=HALF56, key="0_2085", label="R8 半幅 · 成功", ok=True,
                                    call=[("lift", "lift+90", "夾穩、抬起", "ok")])),
    "r9_2070_pair": dict(tag="R7 → R9 · 種子 2070：繞手軸的六軸擾動 → 包材平面誤差（同 dx、dy、yaw；右手腕相機）", pre=30, length=210,
                         left=dict(run=CLOSE56, key="0_2070", label="R7 繞手軸 · 指尖起點離桌 20 mm", ok=False,
                                   call=[("close-25", "closed+40", "閉合從包材上方掃過：捏空", "bad")]),
                         right=dict(run=PLANAR56, key="0_2070", label="R9 平面誤差 · 離桌 3 mm · 成功", ok=True,
                                    call=[("close-25", "closed", "指尖貼著包材閉合", "ok"), ("lift", "lift+90", "夾穩、抬起", "ok")])),
    "r9_2098_pair": dict(tag="R7 → R9 · 種子 2098：繞手軸的六軸擾動 → 包材平面誤差（同 dx、dy、yaw；右手腕相機）", pre=30, length=210,
                         left=dict(run=CLOSE56, key="0_2098", label="R7 繞手軸 · 指尖起點離桌 27 mm", ok=False,
                                   call=[("close-25", "closed+40", "閉合從包材上方掃過：捏空", "bad")]),
                         right=dict(run=PLANAR56, key="0_2098", label="R9 平面誤差 · 離桌 4 mm · 成功", ok=True,
                                    call=[("close-25", "closed", "指尖貼著包材閉合", "ok"), ("lift", "lift+90", "夾穩、抬起", "ok")])),
    "r13_sata_1112_pair": dict(tag="R13 · SATA S1 → S3 · 種子 1112：最右側、袋子轉 +22°（右手腕相機）", pre=90, length=240,
                              foot="從開始閉合前 3 秒起 · +%{frame_num} 步",
                              left=dict(run=SATA1, key="1_1112", label="S1 Q-Latch 設計原樣 · 失敗", ok=False,
                                        call=[("close-90", "close-3", "下降時手臂落後：食指墊落到袋子上", "bad"),
                                              ("close-3", "drop-16", "袋子被壓得翻立，只夾到一角", "bad"),
                                              ("drop-15", "drop+25", "搬運中從指間滑落", "bad")]),
                              right=dict(run=SATA3, key="1_1112", label="S3 懸停 + 張開 0.30 · 成功", ok=True,
                                         call=[("close-90", "close-3", "上方 3 cm 停住再垂直下降：指墊離袋邊 11 mm", "ok"),
                                               ("close-3", "lift+60", "從兩側夾住，袋子平著被抬起", "ok")])),
}


def esc_path(p):
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def at(expr, ev):
    if isinstance(expr, int):
        return expr
    m = re.fullmatch(r"(\w+)([+-]\d+)?", expr)
    return int(ev[m.group(1)]) + int(m.group(2) or 0)


class Text:
    def __init__(self, tmp):
        self.tmp, self.n = Path(tmp), 0

    def __call__(self, text, x, y, size, color="white", box=None, enable=None):
        self.n += 1
        f = self.tmp / f"t{self.n}.txt"; f.write_text(text, encoding="utf-8")
        s = f"drawtext=font='{FONT}':textfile='{esc_path(f)}':x={x}:y={y}:fontsize={size}:fontcolor={color}"
        if box:
            s += f":box=1:boxcolor={box}:boxborderw=7"
        if enable:
            s += f":enable='between(n\\,{enable[0]}\\,{enable[1]})'"
        return s


def gat(expr, ev):
    if isinstance(expr, int):
        return expr
    m = re.fullmatch(r"(.+?)([+-]\d+)?", expr)
    return int(ev[m.group(1)]) + int(m.group(2) or 0)


def gclip(name, spec, tmp):
    """Head | wrist clip of a graph episode: phase line from the graph nodes, callouts on node outcomes."""
    ev = graph_events(RUNS / spec["run"], spec["key"]); T = Text(tmp)
    f = [f"scale={W}:{H}"]
    f.append(T(spec["tag"], 10, 10, 22, box=(SLATE if spec["ok"] else RED) + "@0.92"))
    f.append(T("頭部相機", 10, H - 30, 17, box=INK + "@0.55"))
    f.append(T("右手腕相機", W // 2 + 10, 10, 17, box=INK + "@0.55"))
    for a, b, p in ev["phases"]:
        if b >= a:
            f.append(T(f"{p} · step %{{frame_num}}", W // 2 + 10, H - 30, 17, box=INK + "@0.55", enable=(a, b)))
    for a, b, text, kind in spec["call"]:
        a, b = gat(a, ev), gat(b, ev)
        f.append(T(text.format(**{k.replace(":", "_").replace("#", "_"): v for k, v in ev.items()}),
                   f"({W // 2}-text_w)/2", 52, 21, box=(SLATE if kind == "ok" else RED) + "@0.92", enable=(a, b)))
    if spec.get("m4"):  # head | right wrist from the dataset's two 640x480 camera files
        src = f"[0:v]scale={W // 2}:{H}[h];[1:v]scale={W // 2}:{H}[w];[h][w]hstack=inputs=2,"
        encode(m4_videos(spec["key"]), src + ",".join(f) + "[v]", OUT / f"{name}.mp4")
    else:
        encode([video(spec["run"], spec["key"])], "[0:v]" + ",".join(f) + "[v]", OUT / f"{name}.mp4")
    return {k: v for k, v in ev.items() if k != "phases"}


def phases(ev):
    n = ev["steps"]; close = ev.get("close", n); lift = ev.get("lift", ev.get("release", n)); rel = ev.get("release", n)
    return [(0, close - 1, "接近"), (close, lift - 1, "夾取"), (lift, rel - 1, "搬運"),
            (rel, min(rel + 30, n) - 1, "放開"), (rel + 30, n, "回家")]


def encode(inputs, graph, out):
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for i in inputs:
        cmd += ["-i", str(i)]
    cmd += ["-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "26",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)


def video(run, key):
    return RUNS / run / "videos" / f"{key}.mp4"


def clip(name, spec, tmp):
    ev = events(RUNS / spec["run"], spec["key"]); T = Text(tmp)
    f = [f"scale={W}:{H}"]
    f.append(T(spec["tag"], 10, 10, 22, box=(SLATE if spec["ok"] else RED) + "@0.92"))
    f.append(T("頭部相機", 10, H - 30, 17, box=INK + "@0.55"))
    f.append(T("右手腕相機", W // 2 + 10, 10, 17, box=INK + "@0.55"))
    for a, b, p in phases(ev):
        if b >= a:
            f.append(T(f"{p} · step %{{frame_num}}", W // 2 + 10, H - 30, 17, box=INK + "@0.55", enable=(a, b)))
    for a, b, text, kind in spec["call"]:
        a, b = at(a, ev), at(b, ev)
        f.append(T(text.format(**ev), f"({W // 2}-text_w)/2", 52, 21,
                   box=(SLATE if kind == "ok" else RED) + "@0.92", enable=(a, b)))
    encode([video(spec["run"], spec["key"])], "[0:v]" + ",".join(f) + "[v]", OUT / f"{name}.mp4")
    return ev


def pair(name, spec, tmp):
    T = Text(tmp); L, R = spec["left"], spec["right"]
    evl, evr = events(RUNS / L["run"], L["key"]), events(RUNS / R["run"], R["key"])
    n = max(evl["steps"], evr["steps"])
    g = [f"[0:v]crop=640:480:0:0,tpad=stop_mode=clone:stop={n - evl['steps']}[a]",
         f"[1:v]crop=640:480:0:0,tpad=stop_mode=clone:stop={n - evr['steps']}[b]"]
    f = [f"scale={W}:{H}", T(spec["tag"], 10, 10, 22, box=INK + "@0.75"),
         T(L["label"], 10, 48, 20, box=(SLATE if L["ok"] else RED) + "@0.92"),
         T(R["label"], W // 2 + 10, 48, 20, box=(SLATE if R["ok"] else RED) + "@0.92"),
         T("step %{frame_num}", 10, H - 30, 17, box=INK + "@0.55")]
    for side, ev, x0 in ((L, evl, 0), (R, evr, W // 2)):
        if "cross" in ev:
            f.append(T("越過托盤牆", x0 + 10, 84, 19, box=(SLATE if side["ok"] else RED) + "@0.92",
                       enable=(ev["cross"] - 20, ev["cross"] + 20)))
        if "release" in ev:
            f.append(T(f"放開 → 距中心 {ev['final_cheb_mm']:.0f} mm", x0 + 10, 84, 19,
                       box=(SLATE if side["ok"] else RED) + "@0.92", enable=(ev["release"], n)))
    g.append("[a][b]hstack," + ",".join(f) + "[v]")
    encode([video(L["run"], L["key"]), video(R["run"], R["key"])], ";".join(g), OUT / f"{name}.mp4")


def triptych(name, spec, tmp):
    T = Text(tmp); n = len(spec["items"]); w = W // n; h = w * 3 // 4
    g = []
    for i, (run, key, label, ok) in enumerate(spec["items"]):
        ev = events(RUNS / run, key); a = max(0, ev["close"] - spec["pre"])
        g.append(f"[{i}:v]trim=start_frame={a}:end_frame={a + spec['length']},setpts=PTS-STARTPTS,"
                 f"crop=640:480:640:0,scale={w}:{h},pad={w}:{h + 40}:0:40:color=black[v{i}]")
    lab = [T(spec["tag"], 8, 8, 18, color="white")]
    for i, (_, _, label, ok) in enumerate(spec["items"]):
        lab.append(T(label, i * w + 8, 48, 17, box=(SLATE if ok else RED) + "@0.92"))
    lab.append(T("step +%{frame_num}", 8, h + 10, 15, box=INK + "@0.55"))
    g.append("".join(f"[v{i}]" for i in range(n)) + f"hstack=inputs={n}," + ",".join(lab) + "[v]")
    encode([video(r, k) for r, k, _, _ in spec["items"]], ";".join(g), OUT / f"{name}.mp4")


def wrist_pair(name, spec, tmp):
    T = Text(tmp); w = W // 2; g, f = [], [T(spec["tag"], 10, 10, 20, box=INK + "@0.75")]
    for i, (side, x0) in enumerate(((spec["left"], 0), (spec["right"], w))):
        ev = events(RUNS / side["run"], side["key"]); a = max(0, ev["close"] - spec["pre"])
        g.append(f"[{i}:v]trim=start_frame={a}:end_frame={a + spec['length']},setpts=PTS-STARTPTS,"
                 f"crop=640:480:640:0,scale={w}:{H}[v{i}]")
        f.append(T(side["label"], x0 + 10, 46, 19, box=(SLATE if side["ok"] else RED) + "@0.92"))
        for s0, s1, text, kind in side["call"]:
            f.append(T(text.format(**ev), x0 + 10, 82, 19, box=(SLATE if kind == "ok" else RED) + "@0.92",
                       enable=(at(s0, ev) - a, at(s1, ev) - a)))
    f.append(T(spec.get("foot", "從開始閉合前 1 秒起 · +%{frame_num} 步"), 10, H - 30, 16, box=INK + "@0.55"))
    g.append("[v0][v1]hstack=inputs=2," + ",".join(f) + "[v]")
    encode([video(spec["left"]["run"], spec["left"]["key"]), video(spec["right"]["run"], spec["right"]["key"])],
           ";".join(g), OUT / f"{name}.mp4")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    want = set(sys.argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        for name, spec in CLIPS.items():
            if not want or name in want:
                print(name, clip(name, spec, tmp))
        for name, spec in PAIRS.items():
            if not want or name in want:
                pair(name, spec, tmp); print(name)
        for name, spec in TRIPTYCHS.items():
            if not want or name in want:
                triptych(name, spec, tmp); print(name)
        for name, spec in WRIST_PAIRS.items():
            if not want or name in want:
                wrist_pair(name, spec, tmp); print(name)
        for name, spec in GRAPH_CLIPS.items():
            if not want or name in want:
                print(name, gclip(name, spec, tmp))
    for p in sorted(OUT.glob("*.mp4")):
        print(f"{p.name:24s} {p.stat().st_size / 1e6:5.2f} MB")

"""Render saved RGB + synchronized trace only; no simulator dependencies.

Usage: python hdmi_gates/skill_video_compliant.py ATTEMPT OUT.mp4
Merges saved episode and withdrawal video by step, restricted to
trace coverage. Missing trace intervals are rejected rather than extrapolated.
"""
import argparse
import json
from pathlib import Path
import subprocess

import cv2
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

import compliant_insert as CI

FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'


def phase_label(row):
    phase = row['phase']
    event = row.get('compliant', {}).get('event') or row.get('skill_event')
    if 'withdraw' in phase:
        return 'withdraw / 撤出'
    if event in ('saturation_unload', 'saturated_misalign'):
        return 'saturation_unload / 飽和卸力'
    if event == 'rim_edge':
        return 'rim_edge / 孔緣交接'
    if 'seat_confirm' in phase:
        return 'seat_confirm / 到底確認'
    if any(s in phase for s in ('face_', 'rotate', 'relief', 'correction')):
        return 'correction / 姿態修正'
    if phase == 'push':
        return 'push / 推進'
    return phase + ' / 準備或卸力'


def trace_series(episode):
    rows = [dict(r) for r in episode['trace']]
    # Different schema versions put withdrawal rows in a separate dictionary.
    withdrawal = episode.get('withdraw', {})
    if isinstance(withdrawal, dict):
        rows += [r for r in withdrawal.get('trace', []) if r['step'] > rows[-1]['step']]
    last_command = None
    for row in rows:
        if row['phase'] != 'push':
            last_command = None
        elif row.get('compliant'):
            last_command = row['compliant']
        elif last_command is not None:
            row['compliant'] = last_command  # zero-order hold between control updates
    steps = np.array([r['step'] for r in rows])
    ts = np.array([r['time_s'] for r in rows]); ts -= ts[0]
    if len(rows) < 2 or np.any(np.diff(steps) <= 0) or np.any(np.diff(ts) <= 0):
        raise ValueError('trace steps/time must increase')
    # Raw summed attachment wrench moved to actual tip, in world/hole XY.
    # The hole is world-aligned in hdmi_lab. This is diagnostic truth geometry,
    # not the controller estimated/tared/filtered moment.
    from skill_s1c_diagnose import tip
    moments = []
    for row in rows:
        _, moment = CI.wrench_at_tip([row['Fw_'+s] for s in ('left', 'right')],
                                    [row['Tw_'+s] for s in ('left', 'right')],
                                    [row['gel_'+s][:3] for s in ('left', 'right')], tip(row), np.eye(3))
        moments.append(np.linalg.norm(moment[:2]))
    R = Rotation.from_rotvec(np.array([r['truth_inhand_rotvec_deg'] for r in rows]), degrees=True)
    angles = (R[0].inv()*R).magnitude()*180/np.pi
    values = [np.array([r['truth_force_N'] for r in rows]), np.array(moments),
              np.array([r['truth_min_tip_depth_mm'] for r in rows]), angles]
    return rows, steps, ts, values


def decode_rgb(buf, size):
    im = cv2.imdecode(np.asarray(buf, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError('invalid saved camera JPEG')
    h, w = im.shape[:2]
    scale = min(size[0]/w, size[1]/h)
    im = cv2.resize(im, (round(w*scale), round(h*scale)), interpolation=cv2.INTER_AREA)
    out = np.full((size[1], size[0], 3), 245, np.uint8)
    y, x = (size[1]-im.shape[0])//2, (size[0]-im.shape[1])//2
    out[y:y+im.shape[0], x:x+im.shape[1]] = cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('recording', type=Path)
    ap.add_argument('out', type=Path)
    a = ap.parse_args()
    selection = a.recording / 'selected_attempt.json'
    if selection.exists():
        attempt = int(json.loads(selection.read_text())['attempt'])
        a.recording = a.recording / f'attempt{attempt}'
    paths = sorted(a.recording.glob('skill_recording_*.npy')) or sorted(a.recording.glob('g2b_*.npy'))
    if len(paths) != 1:
        raise ValueError('expected one episode recording')
    e = np.load(paths[0], allow_pickle=True)[0]
    rows, steps, ts, values = trace_series(e)
    videos = sorted(a.recording.glob('video_*.npy'))
    if not videos:
        raise ValueError('no saved camera video')
    by_step = {}
    for video in videos:
        saved = list(np.load(video, allow_pickle=True))
        saved_steps = [f['step'] for f in saved]
        if np.any(np.diff(saved_steps) <= 0):
            raise ValueError(f'video steps must increase: {video}')
        for f in saved:
            if steps[0] <= f['step'] <= steps[-1]:
                by_step.setdefault(f['step'], f)
    frames = [by_step[s] for s in sorted(by_step)]
    if not frames:
        raise ValueError('no frames overlap trace')
    fsteps = np.array([f['step'] for f in frames])
    if len(fsteps) < 2 or np.max(np.diff(fsteps)) > 2*np.median(np.diff(fsteps)):
        raise ValueError('missing video interval: refuse to hold stale RGB across a gap')
    font_manager.fontManager.addfont(FONT)
    plt.rcParams.update({'font.family': 'Noto Sans CJK JP', 'axes.unicode_minus': False, 'font.size': 10})
    fig, axes = plt.subplots(4, 1, figsize=(6.4, 6.4), dpi=100, sharex=True)
    fig.subplots_adjust(left=.16, right=.98, top=.98, bottom=.08, hspace=.23)
    for ax, y, label in zip(axes, values, ['接觸合力 (N)', '尖端力矩 |M_xy| (N.mm)', '最深尖端深度 (mm)', '手內轉角變化 (deg)']):
        ax.plot(ts, y, lw=1.2); ax.set_ylabel(label); ax.grid(alpha=.2); ax.set_xlim(0, ts[-1])
    axes[2].axhline(9.26, color='#2d8359', ls='--', label='到底 9.26 mm'); axes[2].legend(fontsize=8)
    axes[-1].set_xlabel('模擬時間 (s)')
    fig.canvas.draw(); chart = np.array(fig.canvas.buffer_rgba())[:, :, :3].copy()
    boxes = [ax.get_position() for ax in axes]; plt.close(fig)
    fps, speed, W, H = 12, .5, 1120, 720
    target = np.arange(ts[0], ts[-1]+1e-8, speed/fps)
    target = target[(target >= np.interp(fsteps[0], steps, ts)) & (target <= np.interp(fsteps[-1], steps, ts))]
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(fps), '-i', '-', '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '28',
           '-preset', 'medium', '-threads', '4', '-movflags', '+faststart', str(a.out)]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    font = ImageFont.truetype(FONT, 18)
    errors = []
    try:
        for k, t in enumerate(target):
            step = np.interp(t, ts, steps)
            fi = int(np.argmin(abs(fsteps-step)))
            f = frames[fi]; i = int(np.argmin(abs(steps-f['step'])))
            # Cursor, values and event all use the displayed camera's saved step.
            t = ts[i]; errors.append(abs(int(f['step'])-int(steps[i])))
            canvas = Image.new('RGB', (W, H), 'white')
            canvas.paste(Image.fromarray(decode_rgb(f['cam_head'], (480, 270))), (0, 50))
            canvas.paste(Image.fromarray(decode_rgb(f['cam_wrist'], (480, 270))), (0, 370))
            moving = chart.copy()
            for bb in boxes:
                x = round(640*(bb.x0+(bb.x1-bb.x0)*t/ts[-1]))
                cv2.line(moving, (x, round(640*(1-bb.y1))), (x, round(640*(1-bb.y0))), (30, 30, 30), 1)
            canvas.paste(Image.fromarray(moving), (480, 50))
            draw = ImageDraw.Draw(canvas)
            draw.text((8, 8), f'模擬 {t:.2f} s | 0.5 倍速 | '+phase_label(rows[i]), font=font, fill='#222222')
            draw.text((8, 325), '頭部相機 RGB（完整視野）', font=font, fill='#333333')
            draw.text((8, 645), '手腕相機 RGB（完整視野）', font=font, fill='#333333')
            draw.text((8, 690), '力矩：原始附件扳手移至真值尖端；轉角：相對 trace 首列。離線診斷。', font=font, fill='#555555')
            proc.stdin.write(np.asarray(canvas).tobytes())
            if k == len(target)//2:
                canvas.save(a.out.with_suffix('.png'))
    finally:
        proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError('ffmpeg failed')
    # Enforce the budget even for long runs: transcode with a duration-derived bitrate.
    if a.out.stat().st_size > 8_000_000:
        tmp = a.out.with_name(a.out.stem+'.budget.mp4')
        bitrate = max(1, int(7_500_000*8/(len(target)/fps)))
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(a.out), '-an', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-b:v', str(bitrate), '-maxrate', str(bitrate),
                        '-bufsize', str(bitrate*2), '-threads', '4', '-movflags', '+faststart', str(tmp)], check=True)
        tmp.replace(a.out)
    if a.out.stat().st_size > 8_000_000:
        raise RuntimeError('video exceeds 8 MB')
    meta = dict(recording=str(paths[0]), video=[str(p) for p in videos], command=cmd, fps=fps, playback_speed=speed,
                frames=len(target), duration_s=len(target)/fps, size_bytes=a.out.stat().st_size,
                max_alignment_error_steps=max(errors), trace_end_s=float(ts[-1]),
                note='Saved RGB only; withdrawal shown only where trace exists. Raw moment uses diagnostic truth tip; no tare/filter.')
    a.out.with_suffix('.json').write_text(json.dumps(meta, indent=2)+'\n')
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    main()

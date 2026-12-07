"""Encode a 2× simulation-time, four-view RGB composite on CPU."""
import subprocess

import cv2
import h5py
import numpy as np

from . import SIDES
from .capture import IMAGE_KEYS
from .video import CAMERA_NAMES, SAMPLE_HZ, SOURCE_KEYS

WIDTH, HEIGHT = 960, 600
STALE_AGE_S = 0.25
WARMUP_S = 0.5
STALE_LIMIT = 0.05
EPSILON = 1e-8
IMPRINT_MIN_DN = 1.0
IMPRINT_MIN_FRAMES = 3


def freshness(output_times, source_times):
    ages = output_times[:, None] - source_times
    known = np.isfinite(ages) & (ages >= -EPSILON)
    stale = ~known | (ages > STALE_AGE_S + EPSILON)
    eligible = output_times - output_times[0] >= WARMUP_S - EPSILON
    all_fractions = stale.mean(axis=0)
    fractions = stale[eligible].mean(axis=0) if eligible.any() else np.zeros(len(CAMERA_NAMES))
    cameras = {}
    for i, camera in enumerate(CAMERA_NAMES):
        valid_ages = ages[known[:, i], i]
        cameras[camera] = dict(
            stale_fraction=float(fractions[i]), stale_fraction_all_frames=float(all_fractions[i]),
            max_age_s=max(0., float(valid_ages.max())) if valid_ages.size else None,
        )
    return stale, dict(record_ok=bool((fractions <= STALE_LIMIT).all()), frames=len(ages),
                       frames_after_warmup=int(eligible.sum()), cameras=cameras)


def composite(images, phase, sim_time, source_times, stale):
    board = np.full((HEIGHT, WIDTH, 3), 18, dtype=np.uint8)
    titles = ("Head", "Wrist", "Tactile L", "Tactile R")
    for i, (rgb, title, source, old) in enumerate(zip(images, titles, source_times, stale, strict=True)):
        x, y = (i % 2) * 480, (i // 2) * 280
        scale = min(468 / rgb.shape[1], 244 / rgb.shape[0])
        panel = cv2.resize(rgb, (round(rgb.shape[1] * scale), round(rgb.shape[0] * scale)))
        left, top = x + (480 - panel.shape[1]) // 2, y + 27
        board[top:top + panel.shape[0], left:left + panel.shape[1]] = panel
        stamp = f"{source:.3f} s" if np.isfinite(source) else "unknown"
        cv2.putText(board, f"{title}  |  source {stamp}", (x + 12, y + 21),
                    cv2.FONT_HERSHEY_SIMPLEX, .6, (230, 230, 230), 1, cv2.LINE_AA)
        if old:
            cv2.rectangle(board, (x + 10, y + 30), (x + 206, y + 56), (120, 20, 20), -1)
            cv2.putText(board, "camera not updated", (x + 17, y + 49),
                        cv2.FONT_HERSHEY_SIMPLEX, .54, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(board, f"{phase}    sim {sim_time:.3f} s", (12, 586),
                cv2.FONT_HERSHEY_SIMPLEX, .65, (230, 230, 230), 1, cv2.LINE_AA)
    return board


def encode(frames, out, fps=2 * SAMPLE_HZ):
    temp = out.with_suffix(".tmp.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
               "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate",
               str(fps), "-i", "-", "-an", "-c:v", "libx264", "-threads", "2",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temp)]
    count = 0
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            for frame in frames:
                encoder.stdin.write(composite(*frame).tobytes())
                count += 1
            encoder.stdin.close()
            if encoder.wait() or not count:
                raise RuntimeError("video encoder failed or received no frames")
        temp.replace(out)
    finally:
        temp.unlink(missing_ok=True)


def collection_source_times(times, sensor_times):
    # Passive collection logged sensor-local clocks. Locate each publication on
    # the diagnostic clock at the first sample observing the new sensor time.
    # The initial cached image may predate capture by an unknown interval.
    updates = np.r_[False, np.diff(sensor_times) > 0]
    return np.maximum.accumulate(np.where(updates, times, -np.inf))


def imprint_stats(differences):
    """Require change in the displayed tile and in the unmarked optics."""
    sides = {}
    for i, side in enumerate(SIDES):
        samples = differences[:, i, :]
        valid = samples[np.isfinite(samples).all(axis=1)]
        changed = int(np.count_nonzero((valid > IMPRINT_MIN_DN).all(axis=1)))
        sides[side] = dict(contact_frames=len(valid), changed_frames=changed,
                           max_tile_difference_dn=float(valid[:, 0].max()) if len(valid) else None,
                           max_optical_difference_dn=float(valid[:, 1].max()) if len(valid) else None)
    return dict(passed=all(pad["changed_frames"] >= IMPRINT_MIN_FRAMES for pad in sides.values()),
                min_difference_dn=IMPRINT_MIN_DN, min_frames=IMPRINT_MIN_FRAMES, sides=sides)


def encode_hdf5(source, out, *, collection=True):
    with h5py.File(source, "r") as file:
        if not file.attrs.get("complete"):
            error = file.attrs.get("capture_error")
            raise RuntimeError(f"video capture incomplete ({error or 'missing frames'})")
        times = file["time_s"][:]
        if len(times) < 2 or not np.all(np.diff(times) > 0):
            raise ValueError("invalid video sample clock")
        if collection:
            clock = np.r_[np.arange(times[0], times[-1], 1 / SAMPLE_HZ), times[-1]]
            indices = np.searchsorted(times, clock, side="right") - 1
        else:
            clock, indices = times, np.arange(len(times))
        stamps = [file[key][:] if key in file else np.full(len(times), np.nan) for key in SOURCE_KEYS]
        if collection:
            stamps = [values if key.removesuffix("source_time_s") + "source_tick" in file
                      else collection_source_times(times, values)
                      for key, values in zip(SOURCE_KEYS, stamps, strict=True)]
        source_times = np.column_stack(stamps)[indices]
        stale, stats = freshness(clock, source_times)
        stats["source_clock"] = (dict(cameras="first_collection_sample_after_sensor_update",
                                     tactile="simulation_tick" if "tactile/left_tactile/source_tick" in file
                                     else "first_collection_sample_after_sensor_update")
                                 if collection else "simulation_tick")
        if "tactile/imprint_difference_dn" in file:
            stats["tactile_imprint"] = imprint_stats(file["tactile/imprint_difference_dn"][:])

        def frames():
            for i, sim_time, stamps, old in zip(indices, clock, source_times, stale, strict=True):
                images = [cv2.imdecode(file[key][i], cv2.IMREAD_COLOR) for key in IMAGE_KEYS]
                if any(image is None for image in images):
                    raise ValueError("invalid video JPEG")
                yield images, file["phase"][i].decode(), sim_time, stamps, old

        encode(frames(), out)
        return stats

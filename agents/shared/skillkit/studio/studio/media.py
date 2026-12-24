"""Prepare browser-compatible media without modifying the source dataset."""
import hashlib
import subprocess
import tempfile
import threading
import zipfile
import zlib
from pathlib import Path


class MediaError(Exception):
    pass


class MediaCache:
    def __init__(self, state_dir, config):
        config = config or {}
        if not isinstance(config, dict):
            raise ValueError(f"studio config > media: expected a mapping, got {type(config).__name__}")
        self.directory = Path(state_dir) / "media-cache"
        self.ffmpeg = self._text(config, "ffmpeg")
        self.ffprobe = self._text(config, "ffprobe")
        self.probe_timeout = self._seconds(config, "ffprobe_timeout", 10)
        self.encode_timeout = self._seconds(config, "ffmpeg_timeout", 300)
        self.guard = threading.Lock()
        self.locks = {}
        self.playable = set()

    @staticmethod
    def _text(config, key):
        value = config.get(key) or key
        if not isinstance(value, str):
            raise ValueError(f"studio config > media.{key}: expected a command name or path, got {value!r}")
        return value

    @staticmethod
    def _seconds(config, key, default):
        value = config.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"studio config > media.{key}: expected a positive number of seconds, got {value!r}")
        return value

    def prepare(self, source):
        try:
            stat = source.stat()
        except OSError as exc:
            raise MediaError(f"cannot probe {source}: {exc.strerror}") from exc
        key = hashlib.sha1(f"{source}:{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()
        target = self.directory / (key + ".webm")
        with self.guard:
            lock = self.locks.setdefault(key, threading.Lock())
        with lock:
            if target.is_file():
                return target
            if key in self.playable:
                return source
            codec = "unknown"
            try:
                probe = subprocess.run(
                    [self.ffprobe, "-v", "error", "-select_streams", "v:0",
                     "-show_entries", "stream=codec_name", "-of", "default=nw=1:nk=1", str(source)],
                    capture_output=True, text=True, check=True,
                    stdin=subprocess.DEVNULL, timeout=self.probe_timeout)
                codec = probe.stdout.strip() or "unknown"
            except subprocess.TimeoutExpired as exc:
                raise MediaError(f"cannot probe {source}: media tool timed out after {exc.timeout} s") from exc
            except subprocess.CalledProcessError as exc:
                lines = (exc.stderr or "").strip().splitlines()
                detail = lines[-1] if lines else f"media tool exited with status {exc.returncode}"
                raise MediaError(f"cannot probe {source}: {detail}") from exc
            except OSError:
                if source.suffix.lower() in {".mp4", ".webm"}:
                    return source  # no ffprobe: let the browser try the file as it is
                raise MediaError(f"cannot play codec {codec}; install ffmpeg or configure media.ffmpeg")
            try:
                if codec in {"h264", "vp8", "vp9", "av1"} and source.suffix.lower() in {".mp4", ".webm"}:
                    self.playable.add(key)
                    return source
                self.directory.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=self.directory) as temp:
                    output = Path(temp) / "video.webm"
                    try:
                        subprocess.run([self.ffmpeg, "-nostdin", "-y", "-i", str(source), "-c:v", "libvpx-vp9",
                                        "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1",
                                        "-b:v", "1M", "-g", "15", "-an", str(output)],
                                       capture_output=True, text=True, errors="replace", check=True,
                                       stdin=subprocess.DEVNULL, timeout=self.encode_timeout)
                    except OSError as exc:
                        raise MediaError(f"cannot play codec {codec}; install ffmpeg or configure media.ffmpeg") from exc
                    output.replace(target)
                return target
            except subprocess.TimeoutExpired as exc:
                raise MediaError(f"cannot prepare codec {codec}: media tool timed out after {exc.timeout} s") from exc
            except subprocess.CalledProcessError as exc:
                lines = (exc.stderr or "").strip().splitlines()
                detail = lines[-1] if lines else f"media tool exited with status {exc.returncode}"
                raise MediaError(f"cannot transcode codec {codec}: {detail}") from exc
            except OSError as exc:
                raise MediaError(f"cannot write media cache {self.directory}: {exc.strerror}") from exc

    def prepare_still(self, source, second):
        """Extract a single video frame using the same atomic cache discipline."""
        import math
        if type(second) not in (int, float) or not math.isfinite(second) or second < 0:
            raise MediaError("Invalid frame time")
        try:
            stat = source.stat()
            key = hashlib.sha256(f"{source}:{stat.st_size}:{stat.st_mtime_ns}:still:{second}".encode()).hexdigest()
            target = self.directory / (key + ".jpg")
            with self.guard:
                lock = self.locks.setdefault(key, threading.Lock())
            with lock:
                if target.is_file():
                    return target
                self.directory.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=self.directory) as temp:
                    output = Path(temp) / "still.jpg"
                    subprocess.run([self.ffmpeg, "-nostdin", "-y", "-ss", str(second), "-i", str(source),
                                    "-frames:v", "1", str(output)], capture_output=True, check=True,
                                   stdin=subprocess.DEVNULL, timeout=self.encode_timeout)
                    output.replace(target)
                return target
        except (OSError, subprocess.SubprocessError) as exc:
            raise MediaError(f"Cannot extract still from {source}: {exc}") from exc

    def prepare_frame(self, source, array="left_rgb", index=None, file=None):
        import numpy as np
        from PIL import Image
        from .adapter import InvalidDocument

        stat = source.stat()
        key = hashlib.sha256(f"{source}:{stat.st_size}:{stat.st_mtime_ns}:{array}:{index}".encode()).hexdigest()
        target = self.directory / (key + ".jpg")
        with self.guard:
            lock = self.locks.setdefault(key, threading.Lock())
        with lock:
            if target.is_file():
                return target
            try:
                with source.open("rb") as stream, np.load(stream, allow_pickle=False) as data:
                    pixels = data[array]
                    if index is not None:
                        pixels = pixels[index]
                    if pixels.dtype != np.uint8 or pixels.ndim != 3 or pixels.shape[2] != 3 or not pixels.size:
                        raise ValueError("Expected non-empty HxWx3 uint8 image")
                    image = Image.fromarray(pixels)
            except (ValueError, OSError, KeyError, IndexError, TypeError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
                raise InvalidDocument(file or str(source), array, str(exc)) from exc
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.directory) as temp:
                output = Path(temp) / "frame.jpg"
                image.save(output, format="JPEG")
                output.replace(target)
            return target

import pytest
import fetch_univtac as f


def test_select_first_n_by_numeric_stem():
    paths = ["isaac51/t/hdf5/10.hdf5", "isaac51/t/hdf5/2.hdf5", "isaac51/t/hdf5/1.hdf5",
             "isaac51/t/metadata.json"]
    assert f.select_episode_files(paths, 2) == ["isaac51/t/hdf5/1.hdf5", "isaac51/t/hdf5/2.hdf5"]


def test_select_more_than_available_raises():
    with pytest.raises(ValueError):
        f.select_episode_files(["a/hdf5/1.hdf5"], 2)


def test_check_disk_raises_when_low(monkeypatch, tmp_path):
    monkeypatch.setattr(f.shutil, "disk_usage", lambda p: (0, 0, 10 * 1024**3))
    with pytest.raises(RuntimeError, match="10.0 GB free"):
        f.check_disk(tmp_path, 80)


def test_check_disk_ok(monkeypatch, tmp_path):
    monkeypatch.setattr(f.shutil, "disk_usage", lambda p: (0, 0, 500 * 1024**3))
    f.check_disk(tmp_path, 80)


def test_download_retries_then_succeeds():
    calls = []

    def flaky(rel):
        calls.append(rel)
        if len(calls) < 3:
            raise TimeoutError("stalled")
        return "ok"

    assert f.download_with_retry(flaky, "x.hdf5", attempts=5, wait=0) == "ok"
    assert len(calls) == 3


def test_download_gives_up_after_attempts():
    def dead(rel):
        raise TimeoutError("stalled")

    with pytest.raises(TimeoutError):
        f.download_with_retry(dead, "x.hdf5", attempts=2, wait=0)


def test_main_configures_plain_https_transport(monkeypatch):
    import os
    import sys
    import types

    for k in ("HF_HUB_DISABLE_XET", "HF_HUB_DOWNLOAD_TIMEOUT"):
        monkeypatch.delenv(k, raising=False)
    api = types.SimpleNamespace(list_repo_files=lambda *a, **k: [])
    hub = types.SimpleNamespace(HfApi=lambda: api, hf_hub_download=lambda *a, **k: None)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    monkeypatch.setattr(sys, "argv", ["f", "--tasks", "t", "--no-data", "--dest", "/tmp/x_fetch_test"])
    f.main()
    assert os.environ["HF_HUB_DISABLE_XET"] == "1" and os.environ["HF_HUB_DOWNLOAD_TIMEOUT"] == "60"

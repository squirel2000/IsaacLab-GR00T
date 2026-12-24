"""Unit tests for the DOWNLOADING stage's local-extract behavior (no network)."""
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "agents" / "shared" / "tools" / "common"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))

import downloader


class ExtractToCheckpointDirTests(unittest.TestCase):
    def test_extracts_zip_into_checkpoint_output_dir(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            # build a fake downloaded zip containing one run directory
            run_dir = td / "src" / "my_run"
            run_dir.mkdir(parents=True)
            (run_dir / "config.json").write_text("{}")
            zip_path = td / "my_run.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.write(run_dir / "config.json", "my_run/config.json")

            dest_root = td / "artifacts" / "checkpoints" / "gr00t"
            got = downloader.extract_to_checkpoint_dir(zip_path, str(dest_root) + "/")

            self.assertEqual(got, dest_root / "my_run")
            self.assertTrue((got / "config.json").exists())

    def test_relative_checkpoint_output_dir_resolves_against_repo_root_not_cwd(self):
        # Real bug found live (2026-09-19): the orchestrator is launched from
        # agents/vla-trainbot/ (its own cwd), but plugins' checkpoint_output_dir is a
        # workspace-relative string like "artifacts/checkpoints/gr00t/" -- Path(...) alone
        # resolves that against whatever the CURRENT PROCESS's cwd happens to be at the
        # time, silently extracting one level too deep (agents/vla-trainbot/artifacts/...)
        # instead of the repo root, and nothing downstream (state.json, the eval config)
        # ever re-validates it. It must always resolve against REPO_ROOT regardless of cwd.
        with tempfile.TemporaryDirectory() as fake_repo_root, \
             tempfile.TemporaryDirectory() as other_cwd, \
             tempfile.TemporaryDirectory() as src:
            fake_repo_root = Path(fake_repo_root)
            run_dir = Path(src) / "my_run"
            run_dir.mkdir(parents=True)
            (run_dir / "config.json").write_text("{}")
            zip_path = Path(src) / "my_run.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.write(run_dir / "config.json", "my_run/config.json")

            orig_cwd = Path.cwd()
            try:
                with mock.patch.object(downloader, "REPO_ROOT", fake_repo_root):
                    import os
                    os.chdir(other_cwd)                       # simulate launching from elsewhere
                    got = downloader.extract_to_checkpoint_dir(
                        zip_path, "artifacts/checkpoints/gr00t/")
            finally:
                import os
                os.chdir(orig_cwd)

            self.assertEqual(got, fake_repo_root / "artifacts" / "checkpoints" / "gr00t" / "my_run")
            self.assertFalse((Path(other_cwd) / "artifacts").exists())   # nothing leaked into cwd

    def test_backfills_weight_symlinks_into_checkpoint_subdir(self):
        # Real bug found live (2026-09-19): gr00t_n17's package_checkpoint deliberately
        # excludes model-*.safetensors from checkpoint-<N>/ to avoid shipping the ~9GB
        # weights twice in the zip (they already live at the run dir's top level) -- but
        # agents/evalbot/harness/run_eval.py's shared resolve_checkpoint() auto-descends
        # into any checkpoint-* subdirectory it finds, assuming it's self-contained, and
        # loads a model with no weight files. Symlinking the top-level weights into
        # checkpoint-<N>/ post-extraction (not in the zip) fixes this without re-adding
        # the duplicate transfer cost the exclusion was there to avoid.
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            run_dir = td / "src" / "my_run"
            ckpt_dir = run_dir / "checkpoint-100"
            ckpt_dir.mkdir(parents=True)
            (run_dir / "model-00001-of-00002.safetensors").write_bytes(b"w1")
            (run_dir / "model-00002-of-00002.safetensors").write_bytes(b"w2")
            (run_dir / "config.json").write_text("{}")
            (ckpt_dir / "trainer_state.json").write_text("{}")
            (ckpt_dir / "model.safetensors.index.json").write_text("{}")  # metadata only, no weights

            zip_path = td / "my_run.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                for f in run_dir.rglob("*"):
                    if f.is_file():
                        zf.write(f, str(f.relative_to(run_dir.parent)))

            dest_root = td / "artifacts" / "checkpoints" / "gr00t"
            got = downloader.extract_to_checkpoint_dir(zip_path, str(dest_root))

            linked_ckpt = got / "checkpoint-100"
            for name in ("model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors"):
                link = linked_ckpt / name
                self.assertTrue(link.is_symlink(), f"{name} should be a symlink, not missing/copied")
                self.assertEqual(link.read_bytes(), (got / name).read_bytes())
            # untouched files stay as they were
            self.assertTrue((linked_ckpt / "trainer_state.json").exists())


if __name__ == "__main__":
    unittest.main()

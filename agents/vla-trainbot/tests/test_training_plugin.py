"""Unit tests for the TrainingPlugin protocol and the plugin loader."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import training_plugin as tp


class FakePlugin(tp.TrainingPlugin):
    name = "fake_model"
    checkpoint_output_dir = "artifacts/checkpoints/fake/"

    def prepare_dataset(self, dataset_key, cfg, s=None):
        return Path("/tmp/fake-dataset")

    def build_train_command(self, cfg, dataset_path):
        return "echo fake-train"

    def parse_progress_line(self, line):
        return None

    def resolve_best_checkpoint(self, run_dir):
        return run_dir

    def package_checkpoint(self, checkpoint_dir, dest_tar):
        pass

    def eval_client_config(self):
        return Path("fake_eval.json")


class TrainingPluginProtocolTests(unittest.TestCase):
    def test_concrete_subclass_instantiates(self):
        plugin = FakePlugin()
        self.assertEqual(plugin.name, "fake_model")
        self.assertEqual(plugin.build_train_command({}, Path("/tmp")), "echo fake-train")

    def test_abstract_class_cannot_be_instantiated(self):
        with self.assertRaises(TypeError):
            tp.TrainingPlugin()

    def test_incomplete_subclass_cannot_be_instantiated(self):
        class Incomplete(tp.TrainingPlugin):
            name = "incomplete"
            checkpoint_output_dir = "x/"
            # missing every abstract method

        with self.assertRaises(TypeError):
            Incomplete()


class LoadPluginTests(unittest.TestCase):
    def test_load_plugin_unknown_name_raises(self):
        with self.assertRaises(SystemExit):
            tp.load_plugin("no_such_model")

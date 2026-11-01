#!/usr/bin/env bash
# Pegasus: apply patch 0001 (paths) to the official clone, set the Pegasus base_model_path, run the official tactile tests.
set -euo pipefail
export PATH=/home/gallop/.local/bin:$PATH
B=/data/VLA/tingying/b2d
cd $B/Bench2Dex
if git diff --quiet; then
  git apply --check $B/patches/0001-local-paths.patch
  git apply $B/patches/0001-local-paths.patch
fi
sed -i -E "s#^base_model_path: .*#base_model_path: $B/.cache/GR00T-N1.5-3B#" policy/GR00T_n15_Tactile_Cross/deploy_policy.yml
git diff --stat
grep -n "^base_model_path" policy/GR00T_n15_Tactile_Cross/deploy_policy.yml
source $B/venv_b2d_gr00t/bin/activate
python -c "import pytest" 2>/dev/null || uv pip install pytest==9.0.3
export PYTHONPATH=$B/Bench2Dex/policy/GR00T_n15_Tactile_Cross/src:$B/Bench2Dex
python -m pytest policy/GR00T_n15_Tactile_Cross/tests/test_tactile_io.py policy/GR00T_n15_Tactile_Cross/tests/test_tactile_checkpoint_contract.py policy/GR00T_n15_Tactile_Cross/tests/test_cross_integration_wiring.py policy/GR00T_n15_Tactile_Cross/tests/test_tactile_training_defaults.py -q -p no:cacheprovider
python -m pytest policy/GR00T_n15_Tactile_Cross/tests -q -p no:cacheprovider
echo PEGASUS_TESTS_DONE

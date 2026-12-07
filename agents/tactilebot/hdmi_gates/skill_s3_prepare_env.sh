#!/usr/bin/env bash
# CPU-only dependency overlay. Never installs into the simulator base environment.
set -euo pipefail
S3_BASE_PYTHON=${1:?base simulator python path}
S3_ENV=${2:?new readout overlay directory}
S3_UV=$(command -v uv || true)
if [ -z "$S3_UV" ]; then S3_UV="$HOME/.local/bin/uv"; fi
export OMP_NUM_THREADS=4 CUDA_VISIBLE_DEVICES=''
S3_BASE_SITE=$("$S3_BASE_PYTHON" -c 'import sysconfig;print(sysconfig.get_path("purelib"))')
if [ ! -e "$S3_ENV" ]; then "$S3_BASE_PYTHON" -m venv --without-pip "$S3_ENV"; fi
"$S3_ENV/bin/python" - "$S3_BASE_SITE" <<'PY'
import pathlib,sys,sysconfig
base=pathlib.Path(sys.argv[1]).resolve();site=pathlib.Path(sysconfig.get_path('purelib')).resolve()
assert site!=base and not site.is_relative_to(base), 'refusing to modify base simulator env'
p=site/'simulator_readonly.pth';value=str(base)+'\n'
if p.exists():assert p.read_text()==value
else:p.write_text(value)
PY
"$S3_UV" pip install --python "$S3_ENV/bin/python" --no-deps scikit-learn==1.7.2 joblib==1.5.2 threadpoolctl==3.6.0
"$S3_ENV/bin/python" -c 'import torch,sklearn,joblib;print(torch.__version__,sklearn.__version__,joblib.__version__,"CUDA initialized:",torch.cuda.is_initialized())'

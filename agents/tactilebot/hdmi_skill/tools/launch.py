"""Bootstrap the package in Python isolated mode."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

if sys.argv[1:2] == ["_worker"]:
    from hdmi_skill.sim import main

    main(sys.argv[2])
else:
    from hdmi_skill.__main__ import main

    raise SystemExit(main())

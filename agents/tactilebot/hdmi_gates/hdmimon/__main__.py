"""python -m hdmi_gates.hdmimon [serve|export] ...   (run from the tactilebot root)

  serve (default)  start the read-only web monitor   (--host, --port 8765, --root, --batch, --warm)
  export           write fhmon episode.json / action_NN.json under var/hdmi_gates/monitor/exports
"""
import sys

from . import exporter, server


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "export":
        return exporter.main(argv[1:])
    if argv and argv[0] == "serve":
        argv = argv[1:]
    return server.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())

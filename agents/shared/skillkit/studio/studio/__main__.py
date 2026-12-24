import argparse
import ipaddress
import os
import secrets
from pathlib import Path
from .yamledit import safe_load
from .adapters import ADAPTERS
from .workspace import Workspace
from .service import StudioService

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["serve", "mcp", "adapters"])
    parser.add_argument("--adapter", choices=ADAPTERS, default=next(iter(ADAPTERS)))
    parser.add_argument("--config", type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.mode == "adapters":
        print("\n".join(ADAPTERS))
        return
    if args.mode == "serve":
        try:
            valid = args.host == "localhost" or ipaddress.ip_address(args.host).is_loopback
        except ValueError:
            valid = False
        if not valid:
            parser.error("Only loopback hosts are allowed")
    ws = Workspace()
    config = safe_load(args.config.read_text()) or {} if args.config else {}
    if args.config:
        config["config_path"] = str(args.config.resolve())
    adapter_config = config.get(args.adapter, {})
    if args.config and args.config.resolve().is_relative_to(ws.root):
        analysis = adapter_config.get("analysis") if isinstance(adapter_config, dict) else None
        # Malformed entries stay as they are: the adapter reports them with file and field.
        for options in analysis.values() if isinstance(analysis, dict) else ():
            if isinstance(options, dict):
                options.setdefault("config_source", str(args.config.resolve().relative_to(ws.root)))
    service = StudioService(ADAPTERS[args.adapter](ws, adapter_config),
                            Path(os.environ.get("STUDIO_STATE_DIR", ws.resolve("skillkit") / "var/studio")),
                            ws.root, config)
    if args.mode == "mcp":
        from .mcp_server import serve
        serve(service)
    else:
        import uvicorn
        from .http_app import create_app
        uvicorn.run(create_app(service, secrets.token_hex(32), Path(__file__).resolve().parents[1] / "web"),
                    host=args.host, port=args.port)

if __name__ == "__main__":
    main()

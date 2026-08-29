#!/usr/bin/env python3
"""Serve the loopback policy controller backed by a local vLLM endpoint."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mobile_gui_vla_platform.controller import (
    ControllerStore,
    OpenAICompatibleVLLMProvider,
    PolicyController,
    serve_controller,
)
from mobile_gui_vla_platform.paths import PathConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Loopback GUI-VLA controller for an OpenAI-compatible vLLM server"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--vllm-url", default="http://127.0.0.1:4243")
    parser.add_argument("--model", required=True)
    parser.add_argument("--controller-token-env", default="GUI_VLA_CONTROLLER_TOKEN")
    parser.add_argument("--vllm-token-env", default="GUI_VLA_VLLM_TOKEN")
    parser.add_argument("--vllm-timeout-seconds", type=float, default=60.0)
    args = parser.parse_args(argv)
    if args.host not in {"127.0.0.1", "::1", "localhost"}:
        parser.error("the development controller must bind to loopback")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be in [1, 65535]")

    paths = PathConfig.from_env()
    database = args.database or paths.runtime_root / "controller" / "controller.sqlite3"
    provider = OpenAICompatibleVLLMProvider(
        args.vllm_url,
        model=args.model,
        api_key=os.environ.get(args.vllm_token_env),
        timeout_seconds=args.vllm_timeout_seconds,
    )
    controller = PolicyController(provider, ControllerStore(database))
    server = serve_controller(
        controller,
        host=args.host,
        port=args.port,
        bearer_token=os.environ.get(args.controller_token_env),
    )
    print(f"controller=http://{args.host}:{args.port}")
    print(f"database={database}")
    print(f"vllm={args.vllm_url}")
    print("credentials are read from environment variables and are not printed")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

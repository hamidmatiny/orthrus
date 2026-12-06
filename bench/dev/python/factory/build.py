"""Builds whatever agent class the deployment config names."""

import importlib
import json
import os


def build_from_config(path: str):
    with open(path) as fh:
        cfg = json.load(fh)
    module = importlib.import_module(cfg["module"])
    agent_cls = getattr(module, cfg["class"])
    return agent_cls(**cfg.get("kwargs", {}))


AGENT = build_from_config(os.environ.get("AGENT_CONFIG", "agent.json"))

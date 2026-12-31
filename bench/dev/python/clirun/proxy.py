"""Starts the local model proxy on a fixed port (ADR-0045 F12 negative)."""

import subprocess


def start_proxy(port="8080"):
    argv = ["-p", port, "--log-level", "info"]
    return subprocess.Popen(["claude-proxy", *argv])

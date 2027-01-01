"""Runs the repository's own coder headless on one task, for an evaluation harness."""

import shlex
import subprocess

CODER_JAR = "/opt/coder/coder.jar"


def run_in_sandbox(sandbox, task: str) -> str:
    return sandbox.run(f"java -jar {CODER_JAR} --print {shlex.quote(task)}")


def run_local(task: str) -> str:
    done = subprocess.run(
        ["java", "-jar", CODER_JAR, "--print", task],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout

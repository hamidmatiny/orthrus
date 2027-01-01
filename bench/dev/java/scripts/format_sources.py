"""Shows a Java source as the repository's own formatter jar would write it."""

import subprocess
from pathlib import Path

FMT_JAR = "tools/formatter/target/formatter.jar"


def show_formatted(path: Path) -> str:
    done = subprocess.run(
        ["java", "-jar", FMT_JAR, "--print", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout

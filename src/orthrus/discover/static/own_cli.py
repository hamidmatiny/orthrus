"""ADR-0049 F16: a repository's own agent CLI, launched headless with ``java -jar``.

The scanned repository's build manifests must name exactly one executable entry point class:
Maven ``<mainClass>`` in a ``maven-jar-plugin`` manifest or a ``maven-shade-plugin``
``ManifestResourceTransformer`` (or ``<Main-Class>`` in its ``<manifestEntries>``), and Gradle's
``application { mainClass }``. That class's own source must compare an argument with one of the
agent-CLI flag modes of ``agent_clis.yaml``, and some source file of the manifest's module must
import a Java package listed in ``raw_sdks.yaml`` or ``frameworks.yaml``. The result is one more
agent CLI, ``java``, whose modes are the flags the entry point reads and which needs ``-jar``;
the existing launch readers then find its launches. Regular expressions only: nothing is
evaluated, and no build tool is run.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from orthrus.discover.static.agent_cli import AgentCli
from orthrus.discover.static.ir import under
from orthrus.safety.paths import WalkEntry

ID = "repo-own-cli"
EXECUTABLE = "java"
MAVEN = "pom.xml"
GRADLE = ("build.gradle", "build.gradle.kts")
SOURCES = (("src/main/java", ".java"), ("src/main/kotlin", ".kt"))
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_PLUGIN = re.compile(r"<plugin>(.*?)</plugin>", re.S)
_ARTIFACT = re.compile(r"<artifactId>\s*([\w.\-]+)\s*</artifactId>")
_MANIFEST = re.compile(r"<manifest>(.*?)</manifest>", re.S)
_TRANSFORMER = re.compile(
    r"<transformer[^>]*ManifestResourceTransformer[^>]*>(.*?)</transformer>", re.S
)
_MAIN = re.compile(r"<(mainClass|Main-Class)>\s*([^<]*?)\s*</\1>")
_PROPERTIES = re.compile(r"<properties>(.*?)</properties>", re.S)
_PROPERTY = re.compile(r"<([\w.\-]+)>\s*([^<]*?)\s*</\1>")
_REF = re.compile(r"\$\{([\w.\-]+)\}")
_APPLICATION = re.compile(r"\bapplication\s*\{([^{}]*)\}", re.S)
_GRADLE_MAIN = re.compile(r"\bmainClass\s*(?:=|\.set\s*\()\s*[\"']([\w.$]+)[\"']")
_CLASS = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")
_IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)", re.M)


@dataclass(frozen=True)
class Library:
    """A Java package the policy lists as a model SDK or an agent framework."""

    id: str
    provider: str
    imports: tuple[str, ...]


def _resolve(value: str, props: dict[str, str]) -> str | None:
    value = _REF.sub(lambda m: props.get(m.group(1), m.group(0)), value).strip()
    return value if _CLASS.fullmatch(value) else None


def maven_main_classes(text: str) -> list[str]:
    """Entry point classes a ``pom.xml`` names in its jar or shade plugin manifest."""
    text = _COMMENT.sub("", text)
    props = {
        m.group(1): m.group(2)
        for block in _PROPERTIES.findall(text)
        for m in _PROPERTY.finditer(block)
    }
    found: list[str] = []
    for plugin in _PLUGIN.findall(text):
        artifact = _ARTIFACT.search(plugin)
        name = artifact.group(1) if artifact else ""
        if name == "maven-jar-plugin":
            blocks = _MANIFEST.findall(plugin)
        elif name == "maven-shade-plugin":
            blocks = _TRANSFORMER.findall(plugin)
        else:
            continue
        for block in blocks:
            for m in _MAIN.finditer(block):
                cls = _resolve(m.group(2), props)
                if cls is not None:
                    found.append(cls)
    return found


def gradle_main_classes(text: str) -> list[str]:
    """Entry point classes in a Gradle ``application { mainClass … }`` block."""
    return [
        m.group(1) for block in _APPLICATION.findall(text) for m in _GRADLE_MAIN.finditer(block)
    ]


def flags_read(source: str, flags: Iterable[str]) -> tuple[str, ...]:
    """The flags the entry point's source compares an argument with: a ``case`` label or an
    ``equals`` call with the exact literal."""
    out = []
    for flag in flags:
        lit = re.escape(f'"{flag}"')
        case = rf'\bcase\s+(?:"[^"\n]*"\s*,\s*)*{lit}'
        equals = rf"{lit}\s*\.\s*equals\s*\(|\.\s*equals\s*\(\s*{lit}\s*\)"
        if re.search(f"{case}|{equals}", source):
            out.append(flag)
    return tuple(out)


def _module(rel: str) -> str:
    parent = PurePosixPath(rel).parent.as_posix()
    return "" if parent == "." else parent


def _inside(rel: str, module: str) -> bool:
    return not module or rel.startswith(module + "/")


def _text(entry: WalkEntry) -> str | None:
    try:
        return entry.path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def own_cli(
    entries: Sequence[WalkEntry],
    skip: Callable[[str], bool],
    clis: Sequence[AgentCli],
    libraries: Sequence[Library],
) -> AgentCli | None:
    """The repository's own agent CLI, or None. ``skip(rel)`` is true for vendored and test
    paths, which are not read."""
    keep = [e for e in entries if not skip(e.relpath)]
    by_rel = {e.relpath: e for e in keep}
    mains: dict[str, set[str]] = {}
    for e in keep:
        name = PurePosixPath(e.relpath).name
        if name != MAVEN and name not in GRADLE:
            continue
        text = _text(e)
        if text is None:
            continue
        found = maven_main_classes(text) if name == MAVEN else gradle_main_classes(text)
        for cls in found:
            mains.setdefault(cls, set()).add(_module(e.relpath))
    if len(mains) != 1:  # none, or ambiguous
        return None
    [(cls, modules)] = mains.items()
    flags = sorted({m for c in clis for m in c.modes if m.startswith("-")})
    for module in sorted(modules):
        path = cls.split("$", 1)[0].replace(".", "/")
        source = next(
            (
                by_rel[rel]
                for root, suffix in SOURCES
                for rel in [f"{module}/{root}/{path}{suffix}".lstrip("/")]
                if rel in by_rel
            ),
            None,
        )
        text = _text(source) if source is not None else None
        read = flags_read(text, flags) if text is not None else ()
        if not read:
            continue
        lib = _library(keep, module, libraries)
        if lib is None:
            continue
        return AgentCli(
            id=ID,
            executable=EXECUTABLE,
            modes=read,
            piped_stdin=False,
            tools_off=(),
            framework="custom",
            provider=lib.provider,
            requires=("-jar",),
        )
    return None


def _library(
    entries: Sequence[WalkEntry], module: str, libraries: Sequence[Library]
) -> Library | None:
    """The first library (by id) that a source file of the module imports."""
    imported: set[str] = set()
    for e in entries:
        if _inside(e.relpath, module) and e.relpath.endswith((".java", ".kt")):
            text = _text(e)
            if text is not None:
                imported.update(_IMPORT.findall(text))
    for lib in sorted(libraries, key=lambda x: x.id):
        if any(m == p or under(m, p) for m in imported for p in lib.imports):
            return lib
    return None

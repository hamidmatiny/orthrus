"""K4 Kubernetes workload detector (ADR-0010 O5).

A workload is an agent only when its container runs a file that has a K1 finding (or, once
verified entries exist, a known agent-runtime image). Holding an LLM key is never enough.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from orthrus.discover.static.finding import CredentialRef, StaticFinding, anchor_text
from orthrus.identity.fragments import digest
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import Limits, load_yaml_documents_with_lines

_CODE = re.compile(r"[\w./-]+\.(?:py|ts|js|mjs|go|java|cs)$")


def load_k8s(policy: PolicySet) -> tuple[frozenset[str], tuple[tuple[str, str], ...], bool]:
    entries = policy.get("surfaces/k8s.yaml").entries
    kinds = frozenset(k for e in entries if e["type"] == "workload_kinds" for k in e["kinds"])
    images = tuple(
        (e["image_prefix"], e.get("framework", "custom")) for e in entries if e["type"] == "image"
    )
    links = any(e["type"] == "command_links_k1" for e in entries)
    return kinds, images, links


def pod_spec(doc: Mapping[str, Any]) -> Mapping[str, Any] | None:
    spec = doc.get("spec")
    if not isinstance(spec, Mapping):
        return None
    if doc.get("kind") == "CronJob":
        spec = (spec.get("jobTemplate") or {}).get("spec") or {}
    template = spec.get("template") if isinstance(spec, Mapping) else None
    inner = template.get("spec") if isinstance(template, Mapping) else None
    return inner if isinstance(inner, Mapping) else None


def referenced_files(container: Mapping[str, Any]) -> list[str]:
    tokens: list[str] = []
    for key in ("command", "args"):
        v = container.get(key)
        items = v if isinstance(v, list) else ([v] if isinstance(v, str) else [])
        for item in items:
            if isinstance(item, str):
                try:
                    tokens += shlex.split(item)
                except ValueError:
                    tokens += item.split()
    files = [t for t in tokens if _CODE.search(t)]
    for i, t in enumerate(tokens[:-1]):
        if t == "-m":  # python -m pkg.module
            mod = tokens[i + 1].replace(".", "/")
            files += [f"{mod}.py", f"{mod}/__main__.py"]
    return files


def _link(token: str, k1: Mapping[str, StaticFinding]) -> StaticFinding | None:
    t = token.lstrip("./")
    for path in sorted(k1):
        if path == t or path.endswith("/" + t):
            return k1[path]
    return None


def _secret_refs(spec: Mapping[str, Any]) -> tuple[CredentialRef, ...]:
    names: set[str] = set()
    for c in list(spec.get("containers") or []) + list(spec.get("initContainers") or []):
        if not isinstance(c, Mapping):
            continue
        for env in c.get("env") or []:
            ref = (
                ((env.get("valueFrom") or {}).get("secretKeyRef") or {})
                if isinstance(env, Mapping)
                else {}
            )
            if isinstance(ref, Mapping) and isinstance(env.get("name"), str) and ref.get("name"):
                names.add(str(env["name"]))
        for src in c.get("envFrom") or []:
            ref = src.get("secretRef") if isinstance(src, Mapping) else None
            if isinstance(ref, Mapping) and ref.get("name"):
                names.add(f"secret.{ref['name']}")
    return tuple(CredentialRef(n, "k8s_secret") for n in sorted(names))


def detect_k8s(
    relpath: str,
    data: bytes,
    kinds: frozenset[str],
    images: Sequence[tuple[str, str]],
    links: bool,
    k1_by_file: Mapping[str, StaticFinding],
    limits: Limits,
    *,
    cred: Callable[[str], bool],
) -> list[StaticFinding]:
    docs = load_yaml_documents_with_lines(data, limits)
    src = data.decode("utf-8").split("\n")
    out: list[StaticFinding] = []
    for doc in docs:
        if not isinstance(doc, Mapping) or doc.get("kind") not in kinds:
            continue
        spec = pod_spec(doc)
        meta = doc.get("metadata")
        if spec is None or not isinstance(meta, Mapping) or not isinstance(meta.get("name"), str):
            continue
        linked: StaticFinding | None = None
        framework = None
        for c in spec.get("containers") or []:
            if not isinstance(c, Mapping):
                continue
            image = str(c.get("image", ""))
            for prefix, fw in images:
                if image.startswith(prefix):
                    framework = fw
            if links and linked is None:
                for token in referenced_files(c):
                    linked = _link(token, k1_by_file)
                    if linked is not None:
                        break
        if linked is None and framework is None:
            continue
        try:
            line = int(meta.lc.value("name")[0]) + 1  # type: ignore[attr-defined]
        except (AttributeError, KeyError, TypeError):
            line = 1
        notes = [f"service account: {spec.get('serviceAccountName', 'default')}"]
        if linked is not None:
            notes.append(f"runs {linked.file}")
        out.append(
            StaticFinding(
                kind="k8s_workload",
                file=relpath,
                line_start=line,
                line_end=line,
                anchor=anchor_text(src, line, str(meta["name"])),
                declared_name=str(meta["name"]),
                framework=linked.framework if linked is not None else framework,
                provider=linked.provider if linked is not None else "unknown",
                model_id=linked.model_id if linked is not None else "unknown",
                tools=linked.tools if linked is not None else (),
                credentials=_secret_refs(spec),
                autonomy="continuous" if doc.get("kind") != "Job" else "triggered",
                signature="command-links-k1" if linked is not None else "image",
                notes=tuple(notes),
                config_sha256=digest("k8s_workload", doc, cred),
            )
        )
    return out

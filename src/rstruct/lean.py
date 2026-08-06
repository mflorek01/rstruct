"""Lean 4 adapter: import a Lean file as structured research objects.

Today's paradigm is "Lean files in a Git repository", which works but leaves
the epistemically important facts implicit: which declarations the kernel
actually accepted, which ones are still admitted by ``sorry``, which toolchain
and library revisions produced that result, and how a theorem relates to the
research question it serves.

This adapter takes those few steps further. Each declaration becomes a
profiled node, the proof becomes a formal derivation naming its kernel, the
source becomes a digest-pinned artifact (through the git connector when the
file is committed), and the kernel outcome becomes a ``formal_kernel``
attestation pinned to the exact claim version. A theorem whose proof contains
``sorry`` is never recorded as verified.

The kernel check is optional: without a Lean toolchain the declarations still
import, but every attestation is ``inconclusive`` and says so.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .profiles import MATH_PROFILE

ACTOR = "rstruct-lean-adapter"
KERNEL = "lean4"

# Top-level Lean 4 declarations start at column zero. Matching only there is
# far more reliable than trying to parse nested terms with a regular
# expression, and it is what a file laid out conventionally always satisfies.
DECL_RE = re.compile(
    r"^(?P<mods>(?:private|protected|noncomputable|partial|unsafe|scoped)\s+)*"
    r"(?P<kw>theorem|lemma|def|abbrev|structure|inductive|instance|axiom|opaque|example)"
    r"(?:\s+(?P<name>[^\s:({\[⦃]+))?",
    re.MULTILINE,
)
DOC_RE = re.compile(r"/--(?P<text>.*?)-/\s*\Z", re.DOTALL)
SORRY_RE = re.compile(r"(?<![A-Za-z0-9_'])(sorry|sorryAx|admit)(?![A-Za-z0-9_'])")
LEAN_MESSAGE_RE = re.compile(r"^(?P<file>.*?):(?P<line>\d+):(?P<col>\d+):\s*(?P<level>error|warning|info):\s*(?P<text>.*)$", re.MULTILINE)

CLAIM_KEYWORDS = {"theorem", "lemma"}
DEFINITION_KEYWORDS = {"def", "abbrev", "structure", "inductive", "instance", "opaque"}
ASSUMPTION_KEYWORDS = {"axiom"}


class LeanError(ValueError):
    """A Lean adapter failure the caller can act on."""


# ------------------------------------------------------------------- parsing

class Declaration:
    """One top-level Lean declaration extracted from a source file."""

    def __init__(self, keyword: str, name: str, signature: str, body: str, doc: str | None, line: int):
        self.keyword = keyword
        self.name = name
        self.signature = signature.strip()
        self.body = body.strip()
        self.doc = (doc or "").strip() or None
        self.line = line

    @property
    def node_kind(self) -> str:
        if self.keyword in CLAIM_KEYWORDS:
            return "claim"
        if self.keyword in ASSUMPTION_KEYWORDS:
            return "assumption"
        return "definition"

    @property
    def uses_sorry(self) -> bool:
        return bool(SORRY_RE.search(self.body))

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Declaration {self.keyword} {self.name!r} line={self.line}>"


def _split_signature(text: str, keyword: str) -> tuple[str, str]:
    """Separate a declaration's statement from its proof or definition body.

    Lean writes ``theorem name : Type := proof`` and
    ``structure name where fields``. Splitting on the first top-level ``:=``
    (or ``where``) is correct for conventional code; a default value
    containing ``:=`` inside the signature would confuse it, which is why the
    emitted node keeps the full source too.
    """
    depth = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char in "([{⦃":
            depth += 1
        elif char in ")]}⦄":
            depth -= 1
        elif depth == 0 and text.startswith(":=", index):
            return text[:index], text[index + 2:]
        elif depth == 0 and keyword in {"structure", "inductive"} and re.match(r"\bwhere\b", text[index:]):
            return text[:index], text[index:]
        index += 1
    return text, ""


def parse_source(text: str) -> list[Declaration]:
    """Extract top-level declarations from Lean 4 source text."""
    matches = list(DECL_RE.finditer(text))
    declarations: list[Declaration] = []
    for position, match in enumerate(matches):
        name = match.group("name")
        if match.group("kw") == "example" or not name:
            continue  # anonymous: no stable identity to publish
        start = match.start()
        end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
        chunk = text[match.end():end]
        signature, body = _split_signature(chunk, match.group("kw"))
        doc_match = DOC_RE.search(text[:start])
        declarations.append(Declaration(
            keyword=match.group("kw"),
            name=name.strip(),
            signature=f"{name.strip()} {signature.strip()}",
            body=body,
            doc=doc_match.group("text") if doc_match else None,
            line=text.count("\n", 0, start) + 1,
        ))
    return declarations


def module_name(path: Path, root: Path | None = None) -> str:
    """Lean module path for a file, e.g. Foo/Bar.lean -> Foo.Bar."""
    path = Path(path)
    try:
        relative = path.resolve().relative_to(Path(root).resolve()) if root else Path(path.name)
    except ValueError:
        relative = Path(path.name)
    return ".".join([*relative.parts[:-1], relative.stem])


# ------------------------------------------------------------ toolchain facts

def toolchain(directory: Path) -> dict[str, Any]:
    """Read the Lean toolchain and library revisions governing a file.

    These are what make a kernel result reproducible: 'checked by Lean' means
    little without the exact compiler and Mathlib revision that checked it.
    """
    directory = Path(directory).resolve()
    facts: dict[str, Any] = {}
    for parent in [directory, *directory.parents]:
        pin = parent / "lean-toolchain"
        if pin.is_file():
            facts["lean_toolchain"] = pin.read_text(encoding="utf-8").strip()
            facts["project_root"] = parent.as_posix()
            manifest = parent / "lake-manifest.json"
            if manifest.is_file():
                try:
                    data = json.loads(manifest.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    data = {}
                packages = {}
                for package in data.get("packages", []):
                    name = package.get("name")
                    revision = package.get("rev") or package.get("inputRev")
                    if name and revision:
                        packages[str(name)] = str(revision)
                if packages:
                    facts["dependencies"] = packages
            break
    return facts


def _tool_version(command: list[str]) -> str | None:
    try:
        result = subprocess.run(command, capture_output=True, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace").strip().splitlines()[0] if result.stdout.strip() else None


def check_file(path: str | Path, project_root: str | Path | None = None, timeout: int = 900) -> dict[str, Any]:
    """Run the Lean kernel over a file and report what it actually established.

    Returns ``available`` False when no toolchain is present; callers must
    then record an inconclusive attestation rather than assuming success.
    ``sorry_lines`` comes from the compiler's own warnings, which is
    authoritative where a textual search is only a heuristic.
    """
    path = Path(path).resolve()
    root = Path(project_root).resolve() if project_root else None
    lake_project = bool(root and ((root / "lakefile.lean").is_file() or (root / "lakefile.toml").is_file()))
    version = _tool_version(["lake", "--version"]) if lake_project else None
    command = ["lake", "env", "lean", str(path)] if (lake_project and version) else ["lean", str(path)]
    if command[0] == "lean":
        version = _tool_version(["lean", "--version"])
        if version is None:
            return {"available": False, "reason": "no Lean toolchain on PATH", "command": " ".join(command)}
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout, cwd=str(root) if root else None)
    except FileNotFoundError:
        return {"available": False, "reason": f"{command[0]} is not installed", "command": " ".join(command)}
    except subprocess.TimeoutExpired:
        return {"available": False, "reason": f"kernel check timed out after {timeout}s", "command": " ".join(command)}
    output = (result.stdout + result.stderr).decode("utf-8", "replace")
    errors: list[str] = []
    sorry_lines: set[int] = set()
    for message in LEAN_MESSAGE_RE.finditer(output):
        if message.group("level") == "error":
            errors.append(f"line {message.group('line')}: {message.group('text').strip()}")
        elif "sorry" in message.group("text"):
            sorry_lines.add(int(message.group("line")))
    return {
        "available": True,
        "ok": result.returncode == 0 and not errors,
        "command": " ".join(command),
        "tool_version": version,
        "errors": errors[:20],
        "sorry_lines": sorry_lines,
        "output": output[-4000:],
    }


# ------------------------------------------------------------------ emission

def _slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._~-]+", "-", text).strip("-.").lower()
    return cleaned[:120] or "unnamed"


def _natural(declaration: Declaration) -> str:
    """Every profiled claim needs a natural-language statement. A doc comment
    is the author's own; otherwise say plainly that none was written rather
    than inventing mathematics the source does not contain."""
    if declaration.doc:
        return " ".join(declaration.doc.split())
    signature = " ".join(declaration.signature.split())
    return f"Lean {declaration.keyword} `{declaration.name}` (no doc comment in source): {signature}"


def _git_root(path: Path) -> Path | None:
    try:
        result = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"], capture_output=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    return Path(result.stdout.decode("utf-8").strip())


def _source_artifact(store: Any, path: Path, digest: str, facts: dict[str, Any], actor: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Freeze the Lean source. A committed file goes through the git connector
    and gains an exact commit plus a fetch attestation; an uncommitted file
    gets a plain digest artifact that says so."""
    root = _git_root(path)
    if root:
        from .gitconn import ConnectorError, freeze
        try:
            relative = path.resolve().relative_to(root.resolve()).as_posix()
            frozen = freeze(store, root, relative, actor=actor)
            return frozen["artifact"], frozen["attestation"]
        except (ConnectorError, ValueError):
            pass  # uncommitted, or outside the work tree: fall through
    node = {
        "object": "node",
        "logical_id": f"rstruct:artifact:lean-source-{_slug(path.stem)}-{digest[:12]}",
        "kind": "artifact",
        "title": f"Lean source: {path.name}",
        "content": {
            "system": "lean",
            "path": path.as_posix(),
            "digest": {"algorithm": "sha256", "value": digest},
            "uncommitted": True,
            **facts,
        },
        "tags": ["lean", "source"],
    }
    return store.append(node, actor=actor)["payload"], None


def import_file(
    store: Any,
    path: str | Path,
    question: str | None = None,
    check: bool = True,
    actor: str = ACTOR,
) -> dict[str, Any]:
    """Import one Lean file as research objects and return what was created."""
    path = Path(path)
    if not path.is_file():
        raise LeanError(f"no such Lean file: {path}")
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    declarations = parse_source(text)
    if not declarations:
        raise LeanError(f"no named top-level declarations found in {path}")

    facts = toolchain(path.parent)
    project_root = facts.get("project_root")
    result = check_file(path, project_root) if check else {"available": False, "reason": "kernel check disabled with --no-check"}

    artifact, fetch_attestation = _source_artifact(store, path, digest, facts, actor)
    module = module_name(path, Path(project_root) if project_root else None)
    artifact_ref = artifact["logical_id"]

    # Compiler warnings are authoritative about sorry; the textual scan covers
    # the case where no kernel ran at all.
    sorry_lines: set[int] = result.get("sorry_lines", set()) if result.get("available") else set()
    by_name = {declaration.name: declaration for declaration in declarations}
    bundle: list[dict[str, Any]] = []
    created: dict[str, list[str]] = {"claims": [], "definitions": [], "assumptions": [], "derivations": []}
    verdicts: dict[str, str] = {}

    for declaration in declarations:
        kind = declaration.node_kind
        logical_id = f"rstruct:{kind}:lean-{_slug(module)}-{_slug(declaration.name)}"
        admitted = declaration.uses_sorry or any(declaration.line <= line <= declaration.line + declaration.body.count("\n") + 1 for line in sorry_lines)
        verified = bool(result.get("available") and result.get("ok") and not admitted)
        common = {
            "object": "node",
            "logical_id": logical_id,
            "kind": kind,
            "title": f"{declaration.keyword} {declaration.name}",
            "metadata": {
                "profile": MATH_PROFILE,
                "generated_by": actor,
                "lean": {"module": module, "declaration": declaration.name, "keyword": declaration.keyword, "line": declaration.line},
            },
            "tags": ["lean", declaration.keyword],
        }
        if kind == "claim":
            common["content"] = {
                "statement": {
                    "natural": _natural(declaration),
                    "formal": {"language": KERNEL, "code": " ".join(declaration.signature.split()), "artifact": artifact_ref},
                },
                "status": "derived" if verified else "conjectured",
            }
            created["claims"].append(logical_id)
        elif kind == "assumption":
            common["content"] = {"assumption": _natural(declaration), "formal": " ".join(declaration.signature.split())}
            created["assumptions"].append(logical_id)
        else:
            common["content"] = {"definition": _natural(declaration), "formal": " ".join(declaration.signature.split())}
            created["definitions"].append(logical_id)
        bundle.append(common)
        verdicts[logical_id] = "verified" if verified else ("admitted" if admitted else "unverified")

        if kind == "claim" and declaration.body:
            derivation_id = f"rstruct:derivation:lean-{_slug(module)}-{_slug(declaration.name)}"
            bundle.append({
                "object": "node",
                "logical_id": derivation_id,
                "kind": "derivation",
                "title": f"Lean proof of {declaration.name}",
                "metadata": {"profile": MATH_PROFILE, "generated_by": actor, "uses_sorry": admitted},
                "content": {
                    "level": "formal",
                    "kernel": KERNEL,
                    "artifact": artifact_ref,
                    "declaration": declaration.name,
                    "proof": declaration.body,
                },
                "tags": ["lean", "proof"],
            })
            created["derivations"].append(derivation_id)
            bundle.append({"object": "relation", "source": derivation_id, "predicate": "derives", "target": logical_id, "metadata": {"generated_by": actor}})
            bundle.append({"object": "relation", "source": derivation_id, "predicate": "reuses_artifact", "target": artifact_ref, "metadata": {"generated_by": actor}})

        # In-file dependencies only: cross-module resolution needs the
        # compiler's environment, so nothing is claimed about imports. Both
        # the statement and the proof count, since a theorem about a
        # definition depends on it even when the proof never unfolds it.
        haystack = f"{declaration.signature}\n{declaration.body}"
        referenced = {name for name in by_name if name != declaration.name and re.search(rf"(?<![A-Za-z0-9_'.]){re.escape(name)}(?![A-Za-z0-9_'])", haystack)}
        for name in sorted(referenced):
            other = by_name[name]
            predicate = {"claim": "depends_on", "assumption": "assumes"}.get(other.node_kind, "uses_definition")
            bundle.append({
                "object": "relation",
                "source": logical_id,
                "predicate": predicate,
                "target": f"rstruct:{other.node_kind}:lean-{_slug(module)}-{_slug(name)}",
                "metadata": {"generated_by": actor, "basis": "in-file name reference"},
            })

        if kind == "claim" and question:
            bundle.append({"object": "relation", "source": logical_id, "predicate": "supports", "target": question, "metadata": {"generated_by": actor}})

    events = store.ingest_bundle(bundle, actor=actor)

    # Attestations are appended after the nodes exist so each one pins the
    # exact version it actually describes.
    attestations: list[dict[str, Any]] = []
    for logical_id, state in verdicts.items():
        if state == "verified":
            verdict, rationale = "passes", f"{result.get('command')} accepted {logical_id.rsplit(':', 1)[-1]} with no errors and no admitted goals"
        elif state == "admitted":
            verdict, rationale = "inconclusive", "the proof is admitted by 'sorry': the kernel neither established nor refuted this statement"
        elif result.get("available"):
            verdict, rationale = "fails", "the Lean kernel reported errors for this file: " + "; ".join(result.get("errors", [])[:3])
        else:
            verdict, rationale = "inconclusive", f"imported without kernel verification ({result.get('reason', 'no kernel run')})"
        attestation = {
            "object": "attestation",
            "subject": logical_id,
            "kind": "formal_kernel",
            "verdict": verdict,
            "actor": actor,
            "artifact": artifact_ref,
            "rationale": rationale,
            "metadata": {
                "kernel": KERNEL,
                "source_digest": digest,
                "kernel_available": bool(result.get("available")),
                "uses_sorry": state == "admitted",
                **({"command": result["command"]} if result.get("command") else {}),
                **({"tool_version": result["tool_version"]} if result.get("tool_version") else {}),
                **facts,
            },
        }
        attestations.append(store.append(attestation, actor=actor)["payload"])

    return {
        "module": module,
        "artifact": artifact,
        "fetch_attestation": fetch_attestation,
        "kernel": {key: value for key, value in result.items() if key != "sorry_lines"},
        "declarations": len(declarations),
        "created": created,
        "events": len(events) + len(attestations),
        "attestations": attestations,
        "verdicts": {
            "passes": sum(1 for a in attestations if a["verdict"] == "passes"),
            "inconclusive": sum(1 for a in attestations if a["verdict"] == "inconclusive"),
            "fails": sum(1 for a in attestations if a["verdict"] == "fails"),
        },
    }

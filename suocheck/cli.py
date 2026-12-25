"""Project consistency checks and manifest command dispatch."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from typing import Any

from . import __version__

MAX_BYTES = 2 * 1024 * 1024
MAX_RULES = 1000


class CheckError(Exception):
    """Invalid configuration or operational failure."""


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise CheckError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def git(root: Path, *args: str, allow_failure=False) -> bytes | None:
    env = os.environ.copy()
    # Never let caller-provided repository/index overrides alter the root.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS",
                "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS"):
        env.pop(key, None)
    env["GIT_LITERAL_PATHSPECS"] = "1"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        p = subprocess.run(["git", "-C", str(root), *args], env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CheckError(f"could not run git {args[0]}: {type(exc).__name__}") from exc
    if p.returncode != 0:
        if allow_failure:
            return None
        # Avoid echoing repository/config content or terminal control characters.
        raise CheckError(f"git {args[0]} failed (exit {p.returncode})")
    return p.stdout


def repository_root(path: Path) -> Path:
    if not path.is_dir():
        raise CheckError("root must be an existing directory")
    raw = git(path.resolve(), "rev-parse", "--show-toplevel")
    return Path(os.fsdecode(raw.rstrip(b"\r\n"))).resolve()


def revision(root: Path, ref: str) -> str:
    # Resolve untrusted refs to object IDs before feeding other commands.
    raw = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    value = raw.decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value):
        raise CheckError("unexpected Git object ID")
    return value


def path_value(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise CheckError("file/path must be a nonempty repository-relative string")
    if "\\" in value or ":" in value or any(ord(c) < 32 for c in value):
        raise CheckError(f"invalid repository-relative path: {value!r}")
    # Reject windows drives, absolute paths, normalization ambiguity and escape.
    parts = value.split("/")
    if any(p in {"", ".", ".."} or p.casefold() == ".git" for p in parts):
        raise CheckError(f"invalid repository-relative path: {value!r}")
    return value


def worktree_path(root: Path, value: str) -> Path | None:
    p = root
    for segment in value.split("/"):
        p = p / segment
        try:
            mode = p.lstat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as exc:
            raise CheckError(f"could not inspect {value!r}") from exc
        if stat.S_ISLNK(mode):
            raise CheckError(f"symlink paths are not supported: {value!r}")
    if not stat.S_ISREG(mode) and not stat.S_ISDIR(mode):
        raise CheckError(f"special files are not supported: {value!r}")
    return p


def open_worktree_file(root: Path, name: str) -> int:
    """Open through directory descriptors where supported; no parent symlink races."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    if os.open in os.supports_dir_fd and hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW"):
        dirs = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open(root, dirs)
        try:
            parts = name.split("/")
            for part in parts[:-1]:
                child = os.open(part, dirs, dir_fd=fd)
                os.close(fd)
                fd = child
            return os.open(parts[-1], flags, dir_fd=fd)
        finally:
            os.close(fd)
    # Fallback for Windows etc. Existing path checks reject symlinks; a
    # concurrently modified checkout is outside the supported security model.
    p = worktree_path(root, name)
    if p is None:
        raise CheckError(f"file disappeared while reading: {name!r}")
    return os.open(p, flags)


@dataclass
class Snapshot:
    root: Path
    kind: str           # worktree, index, commit
    commit: str | None = None

    def entry(self, name: str) -> tuple[str, str] | None:
        """Return regular file or directory type and object ID/path."""
        name = path_value(name)
        if self.kind == "worktree":
            p = worktree_path(self.root, name)
            if p is None:
                return None
            return ("dir" if p.is_dir() else "file", str(p))
        if self.kind == "index":
            raw = git(self.root, "ls-files", "--stage", "-z", "--", name)
            exact = []
            directory = False
            for item in raw.split(b"\0"):
                if not item:
                    continue
                meta, path = item.split(b"\t", 1)
                if os.fsdecode(path) == name:
                    exact.append(meta.decode("ascii").split())
                else:
                    directory |= os.fsdecode(path).startswith(name + "/")
            if not exact:
                return ("dir", "") if directory else None
            if len(exact) != 1 or exact[0][2] != "0":
                raise CheckError(f"unmerged index entry: {name!r}")
            mode, oid, _ = exact[0]
        else:
            raw = git(self.root, "ls-tree", "-z", self.commit, "--", name)
            if not raw:
                return None
            results = []
            for item in raw.split(b"\0"):
                if not item:
                    continue
                meta, path = item.split(b"\t", 1)
                if os.fsdecode(path) == name:
                    results.append(meta.decode("ascii").split())
            if not results:
                return None
            mode, _, oid = results[0]
        if mode == "040000":
            return ("dir", oid)
        if mode in {"100644", "100755"}:
            return ("file", oid)
        raise CheckError(f"non-regular Git entry is not supported: {name!r}")

    def read_text(self, name: str) -> str | None:
        entry = self.entry(name)
        if entry is None or entry[0] != "file":
            return None
        try:
            if self.kind == "worktree":
                fd = open_worktree_file(self.root, name)
                with os.fdopen(fd, "rb") as handle:
                    info = os.fstat(handle.fileno())
                    if not stat.S_ISREG(info.st_mode):
                        raise CheckError(f"not a regular file: {name!r}")
                    data = handle.read(MAX_BYTES + 1)
            else:
                oid = entry[1]
                size = int(git(self.root, "cat-file", "-s", oid))
                if size > MAX_BYTES:
                    raise CheckError(f"file exceeds {MAX_BYTES} bytes: {name!r}")
                data = git(self.root, "cat-file", "blob", oid)
        except OSError as exc:
            raise CheckError(f"could not read {name!r}") from exc
        if len(data) > MAX_BYTES:
            raise CheckError(f"file exceeds {MAX_BYTES} bytes: {name!r}")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CheckError(f"file must be valid UTF-8: {name!r}") from exc


def changed_paths(root: Path, snapshot: Snapshot, base: str) -> list[str]:
    args = ["diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "--no-textconv"]
    if snapshot.kind == "index":
        args += ["--cached", base]
    elif snapshot.kind == "commit":
        args += [base, snapshot.commit]
    else:
        args += [base]
    args += ["--"]
    names = git(root, *args)
    if snapshot.kind == "worktree":
        names += git(root, "ls-files", "--others", "--exclude-standard", "-z", "--")
    return sorted(set(os.fsdecode(item) for item in names.split(b"\0") if item))


def glob_regex(value: Any) -> re.Pattern:
    p = path_value(value)
    # Relative POSIX globs: * and ? do not traverse '/', ** does.
    esc = []
    i = 0
    while i < len(p):
        c = p[i]
        if p[i:i+3] == "**/":
            esc.append("(?:[^/]+/)*")
            i += 3
            continue
        if p[i:i+2] == "**":
            esc.append(".*")
            i += 2
            continue
        if c == "*":
            esc.append("[^/]*")
        elif c == "?":
            esc.append("[^/]")
        else:
            esc.append(re.escape(c))
        i += 1
    return re.compile("".join(esc))


def expected_keys(obj: Any, required: set[str], optional: set[str] | None = None) -> None:
    optional = optional or set()
    if not isinstance(obj, dict) or not required <= set(obj) or set(obj) - required - optional:
        raise CheckError(f"expected fields {', '.join(sorted(required))}; optional: {', '.join(sorted(optional)) or 'none'}")


def array(obj: Any, key: str, *, nonempty: bool = False) -> list:
    if not isinstance(obj, list) or len(obj) > MAX_RULES or (nonempty and not obj):
        raise CheckError(f"{key} must be {'a nonempty ' if nonempty else 'an '}array of at most {MAX_RULES} items")
    return obj


def extractor(obj: Any) -> dict:
    expected_keys(obj, {"file", "pattern"})
    name = path_value(obj["file"])
    p = obj["pattern"]
    if not isinstance(p, str) or not p or len(p) > 1024:
        raise CheckError("extractor pattern must be a nonempty regex of at most 1024 characters")
    try:
        pattern = re.compile(p, re.MULTILINE)
    except re.error as exc:
        raise CheckError(f"invalid extractor regex for {name!r}") from exc
    if pattern.groups != 1:
        raise CheckError(f"extractor must contain exactly one capture group: {name!r}")
    return {"file": name, "pattern": pattern}


def parse_config(text: str) -> dict:
    try:
        doc = json.loads(text, object_pairs_hook=unique_object)
    except (ValueError, RecursionError) as exc:
        raise CheckError("invalid JSON configuration") from exc
    expected_keys(doc, {"version"}, {"impact", "equal", "exists"})
    if type(doc["version"]) is not int or doc["version"] != 1:
        raise CheckError("configuration version must be 1")
    seen = set()
    out = {"impact": [], "equal": [], "exists": []}
    for kind in out:
        for rule in array(doc.get(kind, []), kind):
            expected_keys(rule, {
                "impact": {"id", "watch", "require", "message"},
                "equal": {"id", "left", "right"},
                "exists": {"id", "path"},
            }[kind])
            rid = rule["id"]
            if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", rid) or rid in seen:
                raise CheckError("rule IDs must be unique, nonempty ASCII identifiers")
            seen.add(rid)
            if kind == "impact":
                watch = [(p, glob_regex(p)) for p in array(rule["watch"], "watch", nonempty=True)]
                require = [(p, glob_regex(p)) for p in array(rule["require"], "require", nonempty=True)]
                msg = rule["message"]
                if not isinstance(msg, str) or not msg or len(msg) > 1024 or any(ord(c) < 32 for c in msg):
                    raise CheckError("impact message must be a single nonempty line")
                out[kind].append({"id": rid, "watch": watch, "require": require, "message": msg})
            elif kind == "equal":
                out[kind].append({"id": rid, "left": extractor(rule["left"]), "right": extractor(rule["right"])})
            else:
                out[kind].append({"id": rid, "path": path_value(rule["path"])})
    return out


@dataclass
class Finding:
    status: str
    rule_id: str
    message: str
    evidence: dict


def extract(snapshot: Snapshot, source: dict) -> tuple[str | None, dict, str | None]:
    file = source["file"]
    text = snapshot.read_text(file)
    evidence = {"file": file}
    if text is None:
        return None, evidence, "file missing or not a regular file"
    matches = source["pattern"].finditer(text)
    first = next(matches, None)
    if first is None or next(matches, None) is not None or first.group(1) is None:
        return None, evidence, "extractor must match exactly once with a participating capture group"
    evidence["line"] = text.count("\n", 0, first.start(1)) + 1
    return first.group(1), evidence, None


def evaluate(snapshot: Snapshot, changed: list[str], config: dict) -> list[Finding]:
    findings = []
    for rule in config["impact"]:
        triggered = [f for f in changed if any(p.fullmatch(f) for _, p in rule["watch"])]
        if not triggered:
            continue
        missing = []
        for glob, compiled in rule["require"]:
            matches = [f for f in changed if compiled.fullmatch(f)]
            # A deleted target has not been synchronized. Reject symlink paths.
            if not any(snapshot.entry(f) is not None for f in matches):
                missing.append(glob)
        if missing:
            findings.append(Finding("needs_review", rule["id"], rule["message"],
                                    {"changed_watch": triggered, "missing_companion_changes": missing}))
    for rule in config["equal"]:
        left, le, lerr = extract(snapshot, rule["left"])
        right, re_, rerr = extract(snapshot, rule["right"])
        evidence = {"left": le, "right": re_}
        # An extractor that can't establish a definite value is not a value mismatch.
        if lerr or rerr:
            evidence["left_issue"], evidence["right_issue"] = lerr, rerr
            findings.append(Finding("needs_review", rule["id"], "could not evaluate declared equality", evidence))
        elif left != right:
            # Never print captured strings: config might target nonpublic contents.
            findings.append(Finding("mismatch", rule["id"], "declared values differ", evidence))
    for rule in config["exists"]:
        if snapshot.entry(rule["path"]) is None:
            findings.append(Finding("mismatch", rule["id"], "required path not found", {"path": rule["path"]}))
    return findings


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Review potential project-sync drift and check explicit invariants.",
        epilog="Use 'suocheck manifest --help' for SHA-256 file manifests (scan, verify, compare).",
    )
    p.add_argument("--root", type=Path, default=Path.cwd(), help="any directory inside the target Git repository")
    p.add_argument("--config", default="suocheck.json", help="repository-relative JSON rule file")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--staged", action="store_true", help="compare Git index to HEAD; read index contents")
    g.add_argument("--base", help="compare base commit to working tree or --head")
    p.add_argument("--head", help="target commit (requires --base); read committed snapshot")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--strict", action="store_true", help="fail on needs_review as well as confirmed mismatches")
    p.add_argument("--version", action="version", version=f"SuoCheck {__version__}")
    args = p.parse_args(argv)
    if args.head and not args.base:
        p.error("--head requires --base")
    return args


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "manifest":
        # Keep the existing consistency CLI grammar unchanged. The manifest
        # subcommand delegates to the exact same implementation as the
        # historical standalone suopack compatibility entry point.
        from suopack.cli import main as manifest_main
        return manifest_main(argv[1:], prog="suocheck manifest")
    args = parse_args(argv)
    try:
        root = repository_root(args.root)
        if args.staged and os.environ.get("GIT_INDEX_FILE"):
            # Git can provide an alternate index for pathspec/partial commits.
            # Our git helper intentionally strips overrides. Reject nonstandard
            # indexes rather than letting a hook silently inspect the wrong one.
            canonical = root / os.fsdecode(git(root, "rev-parse", "--git-path", "index").rstrip(b"\r\n"))
            supplied = Path(os.environ["GIT_INDEX_FILE"])
            normalize = lambda p: os.path.normcase(os.path.abspath(p))
            if normalize(supplied) != normalize(canonical):
                raise CheckError("alternate Git index is unsupported; stage changes explicitly and commit without pathspecs")
        base = revision(root, args.base or "HEAD")
        snapshot = Snapshot(root, "index" if args.staged else "commit" if args.head else "worktree",
                            revision(root, args.head) if args.head else None)
        config_text = snapshot.read_text(args.config)
        if config_text is None:
            raise CheckError(f"configuration not found in selected snapshot: {args.config!r}")
        config = parse_config(config_text)
        changed = changed_paths(root, snapshot, base)
        findings = evaluate(snapshot, changed, config)
    except (CheckError, UnicodeError, ValueError, OverflowError, RecursionError) as exc:
        if args.format == "json":
            print(json.dumps({"version": 1, "error": str(exc)}, ensure_ascii=True))
        else:
            print(f"SuoCheck error: {exc}", file=sys.stderr)
        return 2

    mismatches = sum(f.status == "mismatch" for f in findings)
    reviews = len(findings) - mismatches
    if args.format == "json":
        print(json.dumps({
            "version": 1, "snapshot": snapshot.kind, "base": base,
            "head": snapshot.commit, "changed": changed,
            "summary": {"mismatch": mismatches, "needs_review": reviews},
            "findings": [asdict(f) for f in findings],
        }, ensure_ascii=True, sort_keys=True))
    else:
        for f in findings:
            label = "MISMATCH" if f.status == "mismatch" else "REVIEW"
            print(f"{label} [{f.rule_id}] {f.message}")
            print("  evidence: " + json.dumps(f.evidence, ensure_ascii=True, sort_keys=True))
        print(f"SuoCheck: {len(changed)} changed paths, {mismatches} mismatch(es), {reviews} review item(s)")
    return 1 if mismatches or (args.strict and reviews) else 0

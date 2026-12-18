"""Read a bounded pair of local Git snapshots without touching the index or checkout."""
import os
from pathlib import Path
import re
import subprocess


MAX_FILE = 1 << 20
MAX_TOTAL = 4 << 20


class GitError(ValueError):
    """Only fixed diagnostics may cross the reporting boundary."""


def _git(repo, *args, error="Cannot read the selected local Git repository"):
    # Do not inherit Git directory, index, config, tracing or transport overrides.
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    try:
        proc = subprocess.run(
            ["git", "--no-replace-objects", "-c", "core.warnAmbiguousRefs=true",
             "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", *args],
            cwd=repo, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise GitError(error) from None
    # rev-parse can exit successfully with a warning for ambiguous refs.
    if proc.returncode or proc.stderr:
        raise GitError(error)
    return proc.stdout


def _commit(repo, revision):
    error = "Use an unambiguous local commit revision"
    if (type(revision) is not str or len(revision) > 256 or ".." in revision
            or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*(?:[~^][0-9]*)*", revision)):
        raise GitError(error)
    oid = _git(repo, "rev-parse", "--verify", "--end-of-options",
               revision + "^{commit}", error=error).strip()
    if not re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid):
        raise GitError(error)
    return oid.decode("ascii")


def _files(repo, commit, paths):
    entries = _git(repo, "--literal-pathspecs", "ls-tree", "-z", "-l", "--full-tree",
                   commit, "--", *paths)
    modes, files = {}, {}
    total = 0
    for entry in entries.split(b"\0")[:-1]:
        metadata, _, raw = entry.partition(b"\t")
        mode, kind, oid, size = metadata.split()
        if mode not in (b"100644", b"100755") or kind != b"blob" or not size.isdigit():
            raise GitError("Select regular files in both commits")
        total += int(size)
        if int(size) > MAX_FILE or total > MAX_TOTAL:
            raise GitError("Limit review to 1 MiB per file and 4 MiB per commit")
        path = raw.decode("ascii")
        modes[path] = mode
        files[path] = _git(repo, "cat-file", "blob", oid.decode("ascii"))
        if len(files[path]) != int(size):
            raise GitError("Git blob size differs from the tree listing")
    if set(files) != set(paths):
        raise GitError("Every selected file must exist in both commits")
    return modes, files


def snapshot(repo: Path, base: str, candidate: str, paths: list[str]) -> dict:
    """Read only committed regular files. Reject unrelated and out-of-scope changes."""
    if (not paths or len(paths) > 128
            or any(type(p) is not str or len(p) > 256
                   or any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part)
                          or part.lower() in (".", "..", ".git") for part in p.split("/"))
                   for p in paths)
            or len(set(paths)) != len(paths)):
        raise GitError("Select unique, simple repository-relative paths")
    if _git(repo, "rev-parse", "--show-prefix").strip():
        raise GitError("Select the root of the Git repository")
    first, last = _commit(repo, base), _commit(repo, candidate)
    if first == last:
        raise GitError("Select two distinct commits")
    _git(repo, "merge-base", "--is-ancestor", first, last,
         error="The base must be an ancestor of the candidate")
    # Exclude only the selected literal paths. This also bounds the output for
    # a candidate with arbitrarily many unexpected changes.
    _git(repo, "diff-tree", "-r", "--quiet", "--no-renames", "--no-ext-diff",
         "--no-textconv", "--ignore-submodules=none", first, last, "--",
         *(":(exclude,literal)" + p for p in paths),
         error="Changes outside the selected files require a separate review")
    modes, before = _files(repo, first, paths)
    updated, after = _files(repo, last, paths)
    if modes != updated:
        raise GitError("File mode changes require a separate review")
    changed = sorted(p for p in paths if before[p] != after[p])
    if not changed:
        raise GitError("No committed file changes to review")
    if (_commit(repo, base), _commit(repo, candidate)) != (first, last):
        raise GitError("Git revisions moved during review. Rerun verification")
    return dict(base=first, candidate=last, changed_files=changed, before=before, after=after)

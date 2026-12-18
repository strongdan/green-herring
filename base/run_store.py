"""Local, single-dispatch storage for paired requests on a POSIX filesystem."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile

import challenge
import experiment as exp
import green_herring as replay


class StoreError(Exception):
    """Fixed diagnostics suitable for the terminal."""


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic(path, text, *, replace=False):
    """Only replace our private checkpoint. Never replace an existing capture."""
    with NamedTemporaryFile(dir=path.parent, prefix=".gh-", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(text.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
            f.close()
            if replace:
                os.replace(temp, path)
            else:
                os.link(temp, path)
            _sync(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def _read(path, snapshots):
    if path.is_symlink():
        raise StoreError("Expected a regular run file")
    text = replay._input_text(path, 65536, snapshots)
    return json.loads(text, object_pairs_hook=challenge._unique)


def _digest(value):
    return exp.sha(exp.encode(value))


class Attempt:
    def __init__(self, target):
        self.original_parent = target.parent.absolute()
        self.target = self.original_parent.resolve(strict=True) / target.name
        self.folder = self.target.with_name(self.target.name + ".run")
        self.request = self.folder / "request.json"
        self.checkpoint = self.folder / "checkpoint.json"
        self.snapshots = {}

    def check_unused(self):
        if not self.target.parent.is_dir() or any(
                os.path.lexists(path) for path in (self.target, self.folder)):
            raise StoreError("Capture or reservation already exists. Use --resume for an interrupted run")

    @contextmanager
    def locked(self, *, resume):
        # The exclusive directory is permanent. The advisory lock ends on crash.
        import fcntl
        if not resume:
            self.check_unused()
            try:
                self.folder.mkdir(mode=0o700)
            except FileExistsError:
                raise StoreError("Run already reserved") from None
            _sync(self.folder.parent)
        if self.folder.is_symlink() or not self.folder.is_dir():
            raise StoreError("No local run directory to resume")
        fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise StoreError("Run is still in progress") from None
            self.fd = fd
            self.check()
            if not resume and os.path.lexists(self.target):
                raise StoreError("Capture appeared before dispatch")
            yield self
        finally:
            os.close(fd)

    def check(self):
        if self.original_parent.resolve(strict=True) != self.target.parent:
            raise StoreError("Capture directory changed")
        if not os.path.samestat(os.fstat(self.fd), self.folder.lstat()):
            raise StoreError("Run directory changed")
        replay._check_inputs(self.snapshots)

    def describe(self, context, lock, against, nonce):
        return dict(version=1, attempt=nonce, workflow_sha256=lock, against_sha256=against,
                    target_sha256=hashlib.sha256(os.fsencode(self.target)).hexdigest(),
                    archive=context["identity"], requests=context["meta"])

    def begin(self, context, lock, against):
        self.job = self.describe(context, lock, against, secrets.token_hex(16))
        _atomic(self.request, exp.encode(self.job) + "\n")
        if _digest(_read(self.request, self.snapshots)) != _digest(self.job):
            raise StoreError("Request identity changed")
        self.check()

    def load_request(self):
        self.job = _read(self.request, self.snapshots)
        return self.job["archive"]["seed"], self.job["archive"]["switched"]

    def save(self, record):
        self.check()
        body = dict(request_sha256=_digest(self.job), record=record)
        _atomic(self.checkpoint, exp.encode(dict(body, sha256=_digest(body))) + "\n", replace=True)

    def load(self, context, lock, against):
        if _digest(self.job) != _digest(self.describe(context, lock, against, self.job["attempt"])):
            raise StoreError("Run binding changed. Use the original worker, path and handoff input")
        if not self.checkpoint.exists():
            raise StoreError("No completed Savant checkpoint. Request outcome unknown. No retry sent")
        data = _read(self.checkpoint, self.snapshots)
        challenge._fields(data, ("sha256", "request_sha256", "record"))
        digest = data.pop("sha256")
        if data["request_sha256"] != _digest(self.job) or digest != _digest(data):
            raise StoreError("Checkpoint does not match this run")
        self.check()
        return data["record"]

    def publish(self, record, *, resume):
        self.check()
        text = exp.encode(record) + "\n"
        if not (resume and os.path.lexists(self.target)):
            _atomic(self.target, text)
        if self.target.is_symlink() or replay._input_text(self.target, 65536, self.snapshots) != text:
            raise StoreError("Capture differs from the checkpoint")
        self.check()
        return self.snapshots[self.target].digest

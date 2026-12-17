# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Verify the finite reader and compare a fresh calculation with frozen claims."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path

MANIFEST: str = "MANIFEST.json"
PRODUCER: tuple[str, ...] = ("cue_loss.py", "cue_counts.csv")
COMPARATOR: str = "frozen_claims.json"
WORKFLOW: str = ".github/workflows/reader.yml"
MEMBERS: frozenset[str] = frozenset(
    (*PRODUCER, COMPARATOR, "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "LICENSE", "README.md", "test_replay.py")
)
MAX_BYTES: int = 65536


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def document(data: object) -> bytes:
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode(
        "ascii"
    )


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_member(path: Path, parent: int | None = None) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_IMODE(info.st_mode) != 0o644
            or info.st_nlink != 1
            or not 0 < info.st_size <= MAX_BYTES
        ):
            raise ValueError(f"wrong file type, mode, link count or size: {path.name}")
        data = stream.read(MAX_BYTES + 1)
        if len(data) != info.st_size:
            raise ValueError(f"unstable file size: {path.name}")
        return data


@contextmanager
def checked_directory(name: str, parent: int, members: set[str]) -> Iterator[int]:
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if stat.S_IMODE(os.fstat(fd).st_mode) != 0o755 or set(os.listdir(fd)) != members:
            raise ValueError(f"unexpected workflow directory inventory or mode: {name}")
        yield fd
    finally:
        os.close(fd)


def read_workflow(root: Path) -> bytes:
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with checked_directory(".github", fd, {"workflows"}) as github:
            with checked_directory("workflows", github, {"reader.yml"}) as workflows:
                return read_member(Path("reader.yml"), workflows)
    finally:
        os.close(fd)


def verify(root: Path, pin: str) -> dict[str, bytes]:
    files = MEMBERS | {"replay.py"}
    members = files | {WORKFLOW}
    if {p.name for p in root.iterdir()} != files | {MANIFEST, ".github"}:
        raise ValueError("unexpected or missing package member")
    raw = read_member(root / MANIFEST)
    if sha(raw) != pin:
        raise ValueError("manifest SHA-256 mismatch")
    entries = json.loads(raw, object_pairs_hook=unique)
    if (
        not isinstance(entries, dict)
        or entries.keys() != members
        or document(entries) != raw
    ):
        raise ValueError("invalid manifest inventory or encoding")
    result = {name: read_member(root / name) for name in sorted(files)}
    result[WORKFLOW] = read_workflow(root)
    for name, data in result.items():
        expected = {
            "bytes": len(data),
            "mode": "0644",
            "sha256": sha(data),
            "type": "file",
        }
        if document(entries[name]) != document(expected):
            raise ValueError(f"manifest entry mismatch: {name}")
    return result


def replay(contents: dict[str, bytes]) -> bytes:
    with tempfile.TemporaryDirectory(prefix="table-cue-loss-") as directory:
        work = Path(directory)
        for name in PRODUCER:
            (work / name).write_bytes(contents[name])
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", PRODUCER[0], PRODUCER[1]],
            cwd=work,
            env={},
            capture_output=True,
            timeout=15,
            check=False,
        )
        if result.returncode or not 0 < len(result.stdout) <= MAX_BYTES:
            raise ValueError(
                f"producer failed: {result.stderr.decode('utf-8', 'replace').strip()}"
            )
        if {p.name for p in work.iterdir()} != set(PRODUCER) or any(
            (work / name).read_bytes() != contents[name] for name in PRODUCER
        ):
            raise ValueError("producer changed its input inventory")
    derived = document(json.loads(result.stdout, object_pairs_hook=unique))
    frozen = document(json.loads(contents[COMPARATOR], object_pairs_hook=unique))
    if derived != frozen:
        raise ValueError("frozen claim comparison mismatch")
    return derived


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("command", choices=("verify", "replay"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    try:
        contents = verify(root, args.manifest_sha256)
        if args.command == "verify":
            print(f"Verified {len(contents)} files plus the pinned manifest")
        else:
            result = replay(contents)
            if verify(root, args.manifest_sha256) != contents:
                raise ValueError("package changed during replay")
            sys.stdout.buffer.write(result)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

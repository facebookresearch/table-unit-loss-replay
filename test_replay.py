# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Exercise the same reader entry point used for offline replay."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def encode(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("ascii")


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class ReaderTest(unittest.TestCase):
    pin: str

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        src = Path(__file__).resolve().parent
        for member in (
            ".github/workflows/reader.yml",
            "CODE_OF_CONDUCT.md",
            "CONTRIBUTING.md",
            "LICENSE",
            "MANIFEST.json",
            "README.md",
            "cue_counts.csv",
            "cue_loss.py",
            "frozen_claims.json",
            "replay.py",
            "test_replay.py",
        ):
            target = self.root / member
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / member, target).chmod(0o644)

    def invoke(
        self, command: str = "replay", pin: str | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                "replay.py",
                "--manifest-sha256",
                pin or self.pin,
                command,
            ],
            cwd=self.root,
            env={},
            capture_output=True,
            timeout=25,
            check=False,
        )

    def pin_manifest(self, raw: bytes) -> str:
        (self.root / "MANIFEST.json").write_bytes(raw)
        return sha(raw)

    def replace(self, member: str, content: bytes) -> str:
        (self.root / member).write_bytes(content)
        manifest = json.loads((self.root / "MANIFEST.json").read_bytes())
        manifest[member].update(bytes=len(content), sha256=sha(content))
        return self.pin_manifest(encode(manifest))

    def blocked(self, message: bytes, pin: str | None = None) -> None:
        actual = self.invoke(pin=pin)
        self.assertEqual(actual.returncode, 1, actual.stderr)
        self.assertTrue(actual.stderr.startswith(b"BLOCKED: "), actual.stderr)
        self.assertIn(message, actual.stderr)
        self.assertEqual(actual.stdout, b"")

    def test_baseline_and_repeat(self) -> None:
        expected = (self.root / "frozen_claims.json").read_bytes()
        for command in ("verify", "replay", "replay", "verify"):
            actual = self.invoke(command)
            self.assertEqual(actual.returncode, 0, actual.stderr)
            self.assertEqual(actual.stderr, b"")
            if command == "replay":
                self.assertEqual(actual.stdout, expected)

    def test_external_manifest_pin(self) -> None:
        self.blocked(b"manifest SHA-256 mismatch", "0" * 64)

    def test_duplicate_manifest_key(self) -> None:
        manifest = self.root / "MANIFEST.json"
        raw = b'{"README.md": {},' + manifest.read_bytes()[1:]
        self.blocked(b"duplicate JSON key: README.md", self.pin_manifest(raw))

    def test_empty_manifest(self) -> None:
        self.blocked(b"invalid manifest inventory", self.pin_manifest(b"{}\n"))

    def test_tamper(self) -> None:
        (self.root / "cue_counts.csv").write_bytes(b"changed\n")
        self.blocked(b"manifest entry mismatch: cue_counts.csv")

    def test_missing_input(self) -> None:
        (self.root / "cue_counts.csv").unlink()
        self.blocked(b"unexpected or missing package member")

    def test_extra_directory_and_stale_output(self) -> None:
        cache = self.root / "__pycache__"
        cache.mkdir()
        self.blocked(b"unexpected or missing package member")
        cache.rmdir()
        (self.root / "output.json").write_bytes(b"{}\n")
        self.blocked(b"unexpected or missing package member")

    def test_workflow_directory_is_closed(self) -> None:
        workflows = self.root / ".github/workflows"
        extra = workflows / "other.yml"
        extra.touch()
        self.blocked(b"unexpected workflow directory inventory or mode")
        extra.unlink()
        (workflows / "reader.yml").unlink()
        workflows.rmdir()
        packaged_workflows = Path(__file__).resolve().parent / ".github/workflows"
        workflows.symlink_to(packaged_workflows, target_is_directory=True)
        self.blocked(b"Not a directory")

    def test_link_and_mode(self) -> None:
        source = self.root / "cue_counts.csv"
        data = source.read_bytes()
        source.unlink()
        source.symlink_to(self.root / "README.md")
        self.blocked(b"Too many levels of symbolic links")
        source.unlink()
        os.link(self.root / "README.md", source)
        self.blocked(b"wrong file type, mode, link count or size")
        source.unlink()
        source.write_bytes(data)
        source.chmod(0o600)
        self.blocked(b"wrong file type, mode, link count or size: cue_counts.csv")

    def test_rehashed_changed_denominator(self) -> None:
        counts = (self.root / "cue_counts.csv").read_bytes()
        mutated = counts.replace(b",4359,480,", b",4360,480,", 1)
        self.assertNotEqual(mutated, counts)
        pin = self.replace("cue_counts.csv", mutated)
        self.assertEqual(self.invoke("verify", pin).returncode, 0)
        self.blocked(b"frozen claim comparison mismatch", pin)

    def test_duplicate_condition(self) -> None:
        counts = (self.root / "cue_counts.csv").read_bytes()
        self.blocked(
            b"unexpected or duplicate condition",
            self.replace(
                "cue_counts.csv", counts + counts.splitlines(keepends=True)[-1]
            ),
        )

    def test_missing_condition(self) -> None:
        counts = (self.root / "cue_counts.csv").read_bytes()
        self.blocked(
            b"missing condition",
            self.replace(
                "cue_counts.csv", b"".join(counts.splitlines(keepends=True)[:-1])
            ),
        )

    def test_no_comparator_in_producer_scratch(self) -> None:
        producer = (self.root / "cue_loss.py").read_bytes()
        updated = (
            producer
            + b'\nassert set(p.name for p in Path.cwd().iterdir()) == {"cue_loss.py", "cue_counts.csv"}\n'
        )
        actual = self.invoke(pin=self.replace("cue_loss.py", updated))
        self.assertEqual(actual.returncode, 0, actual.stderr)

    def test_no_producer_stdout(self) -> None:
        self.blocked(b"producer failed", self.replace("cue_loss.py", b"# no output\n"))


def main(pin: str) -> int:
    ReaderTest.pin = pin
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReaderTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return int(
        not result.wasSuccessful() or bool(result.skipped) or result.testsRun != 14
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

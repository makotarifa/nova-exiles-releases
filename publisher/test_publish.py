"""Use local signed fixtures. No release credentials or network access required."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import github_release as github
import publish
from release import InvalidRelease, MANIFEST, Release, digest
import staging


class PublicationTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = folder = Path(work.name)
        self.build = build = Release("123456abcdef")
        key = folder / "test.key"
        public = folder / "test.pub"
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                        "rsa_keygen_bits:2048", "-out", key], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", public], check=True)
        self.enterContext(patch("release.PUBLIC_KEY", public))

        def sign(name):
            subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, "-out",
                            folder / (name + ".sig"), folder / name], check=True)

        (folder / build.apk).write_bytes(b"android fixture")
        (folder / build.exe).write_bytes(b"windows fixture")
        sign(build.exe)
        with ZipFile(folder / build.zip, "w") as archive:
            for name in (build.exe, build.exe + ".sig"):
                archive.write(folder / name, name)
        sign(build.zip)
        (folder / MANIFEST).write_bytes("".join(
            f"{digest(folder / name)}  {name}\n" for name in (build.zip, build.apk)).encode())
        sign(MANIFEST)
        self.info = {"isDraft": False, "tagName": build.tag, "assets": [
            {"name": name, "digest": "sha256:" + digest(folder / name),
             "state": "uploaded", "size": (folder / name).stat().st_size} for name in build.files]}
        self.current = self.enterContext(patch.object(staging, "current", return_value=build))
        self.fetch = self.enterContext(patch.object(staging, "fetch", side_effect=self.copy_staged))
        self.view = self.enterContext(patch.object(github, "view", return_value=self.info))
        self.create = self.enterContext(patch.object(github, "create_draft"))
        self.edit = self.enterContext(patch.object(github, "publish_draft"))
        cli = self.enterContext(patch.object(github, "subprocess"))
        cli.run.side_effect = self.copy_metadata

    def copy_staged(self, key, destination, limit):
        self.assertEqual(key, f"{self.build.revision}/{destination.name}")
        shutil.copyfile(self.folder / destination.name, destination)

    def copy_metadata(self, args, check):
        self.assertEqual(args[:4], ["gh", "release", "download", self.build.tag])
        destination = Path(args[args.index("--dir") + 1])
        self.assertEqual(args[7::2], self.build.metadata)
        for name in self.build.metadata:
            shutil.copyfile(self.folder / name, destination / name)

    def test_push_after_cleanup_does_not_consult_staging(self):
        with patch.dict(os.environ, {"INCOMING_SUBJECT": "Verify signed build 123456abcdef",
                                     "VERIFY_REVISION": ""}):
            publish.main()
        self.current.assert_not_called()
        self.fetch.assert_not_called()
        self.create.assert_not_called()
        self.edit.assert_not_called()

    def test_two_publishers_start_together_one_upload_one_edit(self):
        start = threading.Barrier(2, timeout=15)
        published = threading.Event()
        worker = threading.local()

        def view(build):
            if not hasattr(worker, "seen"):
                worker.seen = True
                worker.second = start.wait() == 1
                return None
            if getattr(worker, "owns_draft", False):
                return dict(self.info, isDraft=True)
            return self.info if published.is_set() else None

        def fetch(key, destination, limit):
            if key.endswith(MANIFEST + ".sig"):
                # Both runners have observed a pending revision. Pause the
                # second until the first has published and the VPS has cleaned up.
                if worker.second:
                    self.assertTrue(published.wait(15))
                    raise OSError("VPS removed temporary files")
            self.copy_staged(key, destination, limit)

        self.fetch.side_effect = fetch
        self.view.side_effect = view
        self.create.side_effect = lambda *_: setattr(worker, "owns_draft", True)
        self.edit.side_effect = lambda *_: published.set()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(publish.publish, self.build) for _ in range(2)]
            for job in jobs:
                job.result(timeout=30)
        self.assertEqual(self.create.call_count, 1)
        self.edit.assert_called_once_with(self.build)

    def test_duplicate_create_checks_winner(self):
        self.view.side_effect = [None, None, self.info]
        self.create.side_effect = subprocess.CalledProcessError(1, "gh release create")
        publish.publish(self.build)
        self.edit.assert_not_called()

    def test_conflict_with_other_manifest_is_not_success(self):
        self.view.side_effect = [None, None, self.info]
        self.create.side_effect = subprocess.CalledProcessError(1, "gh release create")
        manifest = next(a for a in self.info["assets"] if a["name"] == MANIFEST)
        manifest["digest"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(InvalidRelease, "different signed manifest"):
            publish.publish(self.build)
        self.edit.assert_not_called()

    def test_staged_bad_signature_never_creates_a_draft(self):
        self.view.return_value = None
        (self.folder / (self.build.zip + ".sig")).write_bytes(b"bad")
        with self.assertRaisesRegex(InvalidRelease, "Invalid signature"):
            publish.publish(self.build)
        self.create.assert_not_called()

    def test_tampered_windows_installer_fails(self):
        self.info["assets"][-1]["digest"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(InvalidRelease, "Invalid signature"):
            publish.publish(self.build)

    def test_queue_changed_while_downloading(self):
        self.view.return_value = None
        self.current.side_effect = [self.build, Release("abcdef123456")]
        with self.assertRaisesRegex(OSError, "pointer changed"):
            publish.publish(self.build)
        self.create.assert_not_called()

    def test_invalid_signature_even_with_matching_metadata_digest(self):
        signature = MANIFEST + ".sig"
        (self.folder / signature).write_bytes(b"invalid")
        asset = next(a for a in self.info["assets"] if a["name"] == signature)
        asset["digest"] = "sha256:" + digest(self.folder / signature)
        asset["size"] = len(b"invalid")
        with self.assertRaisesRegex(InvalidRelease, "Invalid signature"):
            publish.publish(self.build)
        self.fetch.assert_not_called()

    def test_missing_installer_is_not_a_legacy_build(self):
        self.info["assets"].pop()
        with self.assertRaisesRegex(InvalidRelease, "Missing GitHub assets"):
            publish.publish(self.build)
        self.create.assert_not_called()

    def test_invalid_apk_is_not_accepted(self):
        self.info["assets"][1]["digest"] = "sha256:" + "a" * 64
        with self.assertRaisesRegex(InvalidRelease, "manifest"):
            publish.publish(self.build)

    def test_lost_handoff_without_successful_publisher_fails(self):
        self.view.return_value = None
        self.fetch.side_effect = OSError("missing")
        with self.assertRaises(OSError):
            publish.publish(self.build)

    def test_only_a_complete_matching_draft_can_be_resumed(self):
        self.view.return_value = dict(self.info, isDraft=True)
        publish.publish(self.build)
        self.create.assert_not_called()
        self.edit.assert_called_once_with(self.build)
        self.edit.reset_mock()
        self.info["assets"].clear()
        with self.assertRaises(InvalidRelease):
            publish.publish(self.build)
        self.edit.assert_not_called()

    def test_verification_never_creates_a_release(self):
        self.view.return_value = None
        with self.assertRaises(InvalidRelease):
            publish.publish(self.build, verify_only=True)
        self.current.assert_not_called()
        self.create.assert_not_called()

"""Idempotent publishing shared by push, cron and manual runs."""
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import github_release as github
from release import InvalidRelease, Release
import staging


def already_published(release, expected=None):
    info = github.view(release)
    if not info or info["isDraft"]:
        return False
    github.verify(release, info, expected)
    print(f"{release.tag} already published and verified. No changes.")
    return True


def publish(release, verify_only=False):
    if already_published(release):
        return
    if verify_only:
        raise InvalidRelease(f"{release.tag} is not published")

    expected = None
    try:
        # A delayed notification must never publish a different queue entry.
        if staging.current() != release:
            raise OSError("Requested build is no longer staged")
        with TemporaryDirectory() as work:
            folder = Path(work)
            expected = staging.download(release, folder)
            if staging.current() != release:
                raise OSError("Distribution pointer changed during download")
            info = github.view(release)
            if info is None:
                github.create_draft(release, folder)
                info = github.view(release)
            if info is None:
                raise InvalidRelease("New draft is not visible on GitHub")
            # A previously interrupted upload may have left an incomplete draft.
            # Only finish it when all files match the signed handoff.
            github.verify(release, info, expected)
            if info["isDraft"]:
                github.publish_draft(release)
                print(f"Published {release.tag}")
            else:
                print(f"Another run published {release.tag}. Verified.")
    except (OSError, subprocess.CalledProcessError):
        # Cleanup, a competing create or a lost response after a successful edit.
        # Signature failures and mismatched manifests never enter this fallback.
        if not already_published(release, expected):
            raise


def main():
    requested = os.getenv("VERIFY_REVISION", "")
    if requested:
        publish(Release(requested), verify_only=True)
        return
    notification = re.fullmatch(r"Verify signed build ([a-f0-9]{12})",
                                os.getenv("INCOMING_SUBJECT", "").strip())
    release = Release(notification[1]) if notification else staging.current()
    if release is None:
        print("No signed clients pending publication.")
        return
    publish(release)


if __name__ == "__main__":
    main()

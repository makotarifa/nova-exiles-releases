"""GitHub Releases access. Missing, draft and invalid releases are distinct states."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from release import InvalidRelease, MANIFEST, digest


def view(release):
    result = subprocess.run(
        ["gh", "release", "view", release.tag, "--json", "tagName,isDraft,assets"],
        text=True, capture_output=True,
    )
    if result.returncode:
        # Never interpret an API outage or an authorization error as a free tag.
        if result.stderr.strip() == "release not found":
            return None
        raise RuntimeError(f"GitHub could not check {release.tag}: {result.stderr.strip()}")
    info = json.loads(result.stdout)
    if info["tagName"] != release.tag:
        raise InvalidRelease("Unexpected GitHub release")
    return info


def verify(release, info, expected=None):
    hashes = release.published_hashes(info["assets"])
    if expected is not None and hashes[MANIFEST] != expected:
        raise InvalidRelease("Tag already exists with a different signed manifest")
    with TemporaryDirectory() as work:
        folder = Path(work)
        patterns = [arg for name in release.metadata for arg in ("--pattern", name)]
        subprocess.run(["gh", "release", "download", release.tag, "--dir", folder, *patterns], check=True)
        for name in release.metadata:
            if digest(folder / name) != hashes[name]:
                raise InvalidRelease(f"GitHub metadata changed during verification: {name}")
        release.check_manifest(folder, hashes)


def create_draft(release, folder):
    subprocess.run(
        ["gh", "release", "create", release.tag, "--draft", "--prerelease",
         "--title", f"Nova Exiles · {release.revision}",
         "--notes", "Windows x64 · Android ARM64 · https://novaexiles.com/",
         *(folder / name for name in release.files)], check=True,
    )


def publish_draft(release):
    subprocess.run(["gh", "release", "edit", release.tag, "--draft=false"], check=True)

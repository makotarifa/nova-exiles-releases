"""Shared contract for the VPS bundle and the files published on GitHub."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import subprocess

PUBLIC_KEY = Path(__file__).resolve().parents[1] / "windows-release.pub"
MANIFEST = "SHA256SUMS"
MAX_METADATA_BYTES = 4096
MAX_CLIENT_BYTES = 1 << 30
# Before the installer was added, these releases shipped only a portable ZIP.
PORTABLE_ONLY = {"fd1051e64ebc", "a0c1aa3aa2be", "46de02d34025"}


class InvalidRelease(Exception):
    pass


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_signature(signature, sha256):
    # The signing runner uses openssl dgst -sha256. Verify the SHA-256 digest
    # directly, so repeated deliveries need only the small signature files.
    result = subprocess.run(
        ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", PUBLIC_KEY,
         "-pkeyopt", "digest:sha256", "-sigfile", signature],
        input=bytes.fromhex(sha256), capture_output=True,
    )
    if result.returncode:
        raise InvalidRelease(f"Invalid signature: {signature.name}")


@dataclass(frozen=True)
class Release:
    revision: str

    def __post_init__(self):
        if not re.fullmatch(r"[a-f0-9]{12}", self.revision):
            raise InvalidRelease("Expected a 12-character lowercase Git revision")

    @property
    def tag(self):
        return f"build-{self.revision}"

    @property
    def zip(self):
        return f"NovaExiles-pc-{self.revision}.zip"

    @property
    def apk(self):
        return f"NovaExiles-android-{self.revision}.apk"

    @property
    def exe(self):
        return f"NovaExiles-pc-{self.revision}.exe"

    @property
    def installer(self):
        return self.revision not in PORTABLE_ONLY

    @property
    def metadata(self):
        names = [MANIFEST, MANIFEST + ".sig", self.zip + ".sig"]
        if self.installer:
            names.append(self.exe + ".sig")
        return names

    @property
    def files(self):
        return [self.zip, self.apk, *self.metadata] + ([self.exe] if self.installer else [])

    def check_manifest(self, folder, hashes):
        verify_signature(folder / (MANIFEST + ".sig"), hashes[MANIFEST])
        expected = "".join(f"{hashes[name]}  {name}\n" for name in (self.zip, self.apk))
        if (folder / MANIFEST).read_bytes() != expected.encode():
            raise InvalidRelease("Signed manifest differs from the Windows or Android digest")
        verify_signature(folder / (self.zip + ".sig"), hashes[self.zip])
        if self.installer:
            verify_signature(folder / (self.exe + ".sig"), hashes[self.exe])

    def published_hashes(self, assets):
        hashes = {}
        for asset in assets:
            name = asset["name"]
            if name not in self.files:
                continue
            limit = MAX_METADATA_BYTES if name in self.metadata else MAX_CLIENT_BYTES
            if (name in hashes or asset["state"] != "uploaded" or not 0 < asset["size"] <= limit
                    or not re.fullmatch(r"sha256:[a-f0-9]{64}", asset.get("digest") or "")):
                raise InvalidRelease(f"Invalid or duplicate GitHub asset: {name}")
            hashes[name] = asset["digest"].removeprefix("sha256:")
        missing = set(self.files) - hashes.keys()
        if missing:
            raise InvalidRelease(f"Missing GitHub assets: {sorted(missing)}")
        return hashes

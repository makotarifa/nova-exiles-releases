"""Read the signed handoff from the VPS without modifying the queue."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from release import (InvalidRelease, MANIFEST, MAX_CLIENT_BYTES, MAX_METADATA_BYTES,
                     Release, digest, verify_signature)

HOSTS = ("voidfrontier-test.angelmorando.es", "api.novaexiles.com", "novaexiles.com")
POINTER = "current"
POINTER_BYTES = 64


def fetch(key, destination, limit, optional=False):
    for host in HOSTS:
        result = subprocess.run(
            ["curl", "-sS", "--retry", "2", "--max-time", "30" if optional else "300",
             "--max-filesize", str(limit), "-w", "%{http_code}", "-o", destination,
             f"https://{host}/distribution/{key}"], stdout=subprocess.PIPE, text=True,
        )
        if result.returncode:
            continue
        if result.stdout == "404" and optional and host == HOSTS[0]:
            return False
        if result.stdout == "200" and 0 < destination.stat().st_size <= limit:
            return True
    raise OSError(f"Cannot fetch {key} from the distribution hosts")


def current():
    with TemporaryDirectory() as work:
        path = Path(work) / POINTER
        if not fetch(POINTER, path, POINTER_BYTES, optional=True):
            return None
        return Release(path.read_text(encoding="ascii").rstrip("\n"))


def extract_installer(release, folder):
    with ZipFile(folder / release.zip) as archive:
        for name, limit in ((release.exe, MAX_CLIENT_BYTES), (release.exe + ".sig", MAX_METADATA_BYTES)):
            matches = [entry for entry in archive.infolist() if entry.filename == name]
            if len(matches) != 1 or not 0 < matches[0].file_size <= limit:
                raise InvalidRelease(f"Missing, duplicate or invalid installer member: {name}")
            with archive.open(matches[0]) as source, (folder / name).open("xb") as target:
                shutil.copyfileobj(source, target)


def download(release, folder):
    hashes = {}
    for name in (MANIFEST + ".sig", MANIFEST, release.zip + ".sig", release.zip, release.apk):
        limit = MAX_METADATA_BYTES if name in release.metadata else MAX_CLIENT_BYTES
        fetch(f"{release.revision}/{name}", folder / name, limit)
        hashes[name] = digest(folder / name)
        if name in (MANIFEST, release.zip):
            verify_signature(folder / (name + ".sig"), hashes[name])
    if release.installer:
        extract_installer(release, folder)
        hashes[release.exe] = digest(folder / release.exe)
    release.check_manifest(folder, hashes)
    return hashes[MANIFEST]

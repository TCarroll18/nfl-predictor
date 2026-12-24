"""Load the website's saved data from GitHub, so it never depends on a reboot.

One download holds every file from a single commit, so files from different commits are
never mixed. The repo is public, so this uses no key. Asking again when nothing has
changed costs almost nothing, because GitHub just says so.
"""

import io
import tarfile
import threading
from dataclasses import dataclass

import pandas as pd
import requests

URL = "https://codeload.github.com/TCarroll18/nfl-predictor/tar.gz/refs/heads/main"
# Only what automatic runs change, and the update times. The rest goes with the code.
DATA = ("predictions/", ".github/workflows/update.yml")
REFRESH = pd.Timedelta(minutes=5)
RETRY = pd.Timedelta(minutes=1)  # after a failure


@dataclass(frozen=True)
class Snapshot:
    commit: str
    tag: str  # GitHub's name for this exact download
    files: dict  # path -> its contents


def unpack(data, tag=""):
    """Read the files into memory. Nothing is written to disk."""
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            path = member.name.partition("/")[2]  # drop the folder named after the branch
            if member.isfile() and path.startswith(DATA):
                files[path] = archive.extractfile(member).read()
        commit = archive.pax_headers.get("comment", "")
    if "predictions/live_log.csv" not in files:
        raise ValueError("The download has no predictions.")
    return Snapshot(commit, tag, files)


def download(previous):
    """Return main's files, or `previous` if nothing has changed since."""
    headers = {"If-None-Match": previous.tag} if previous and previous.tag else {}
    answer = requests.get(URL, headers=headers, timeout=10)
    if answer.status_code == 304 and previous:
        return previous
    answer.raise_for_status()
    return unpack(answer.content, answer.headers.get("ETag", ""))


class Store:
    """The latest download, shared by every visitor."""

    def __init__(self):
        self.latest, self.tried, self.failed = None, None, False
        self.lock = threading.Lock()

    def get(self, now):
        """Return (the newest snapshot or None, whether GitHub couldn't be reached).

        After a failure the last download is kept, because it is newer than, or the same
        as, the copy that came with the app.
        """
        with self.lock:
            wait = RETRY if self.failed else REFRESH
            if self.tried is None or now - self.tried >= wait:
                try:
                    self.latest, self.failed = download(self.latest), False
                except Exception:  # offline, a broken download, or GitHub is down
                    self.failed = True
                self.tried = now
            return self.latest, self.failed

"""Copy the main branch of a repository, and its latest release, to the dataset of the same name on Hugging Face.

    python mirror.py openislamicrepo/openislamicrepo

GitHub stays the place where everything happens; the copy is there for the day GitHub cannot be reached. Only what
changed is sent. FILES.tsv on Hugging Face lists every file with its checksum and grows with every commit, so a run
that was interrupted continues where it stopped.
"""
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx2
from huggingface_hub import CommitOperationAdd, CommitOperationDelete, HfApi, hf_hub_url
from huggingface_hub.errors import HfHubHTTPError
from huggingface_hub.utils import disable_progress_bars

REPOSITORY = sys.argv[1]
SOURCE = os.environ.get("MIRROR_SOURCE", f"https://github.com/{REPOSITORY}")
FILES_PER_COMMIT = 1000
BYTES_PER_COMMIT = 400_000_000
PLAIN_BYTES = 40_000_000  # of files that travel inside the commit itself, because Hugging Face keeps them in git
SECONDS = 5 * 3600  # a run stops by itself after this and leaves the rest to the next one
LIST = "FILES.tsv"
OWN = {".gitattributes", LIST}  # made here
LEFT_OUT = {".gitattributes", ".gitignore"}  # rules for git on GitHub; the second would make Hugging Face refuse files
RELEASE = ("index.json", "sources.json", "catalog.sqlite", "SHA256SUMS")
LARGE = "filter=lfs diff=lfs merge=lfs -text"
ATTRIBUTES = f"""# Stored byte for byte, so that checksums stay valid
* text=auto eol=lf
text/** {LARGE}
media/** {LARGE}
release/** {LARGE}
{LIST} {LARGE}

"""
CARDS = {
    "openislamicrepo/openislamicrepo": {
        "name": "Open Islamic Repo", "tags": ["islamic-studies", "arabic", "persian", "quran", "hadith"], "licence": "other"},
    "openworldrepo/openworldrepo": {
        "name": "Open World Repo", "tags": ["classics", "greek", "latin", "sanskrit", "literature"], "licence": "other"},
    "openworldrepo/text-east-asia": {
        "name": "Open World Repo: texts of East Asia", "tags": ["classical-chinese", "sinology"], "licence": "cc-by-sa-4.0",
        "languages": ["lzh"]},
}

api = HfApi()
started = time.monotonic()


def git(*args, cwd, stdin=None):
    done = subprocess.run(["git", *args], cwd=cwd, input=stdin, text=True, capture_output=True)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)[:200]}\n{done.stderr.strip()[-1000:]}")
    return done.stdout


def patiently(work, *args, **options):
    """Try again when the network, GitHub or Hugging Face has a bad moment, or asks to wait."""
    for attempt in range(1, 9):
        try:
            return work(*args, **options)
        except (OSError, RuntimeError, httpx2.HTTPError, HfHubHTTPError) as error:
            answer = getattr(error, "response", None)
            status = getattr(answer, "status_code", None)
            if attempt == 8 or status in (400, 401, 403, 404):
                raise
            pause = 600 if status == 429 else 15 * attempt
            print(f"{type(error).__name__}, again in {pause} s: {str(error).strip()[-300:]}", flush=True)
            time.sleep(pause)


def blob_id(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def fetch(address):
    with urllib.request.urlopen(address, timeout=300) as answer:
        return answer.read()


def fetch_from_mirror(path):
    answer = httpx2.get(hf_hub_url(REPOSITORY, path, repo_type="dataset"), headers=api._build_hf_headers(),
                       follow_redirects=True, timeout=300)
    answer.raise_for_status()
    return answer.content


def card(readme, works):
    """The README with the fields that Hugging Face reads, and a line that says where the original is."""
    about = CARDS[REPOSITORY]
    languages = about.get("languages") or [code for code, _ in Counter(
        s["language"] for w in works for s in w["sources"] if s.get("path")).most_common()]
    licence = [f"license: {about['licence']}"]
    if about["licence"] == "other":
        licence += ["license_name: per-text", f"license_link: https://huggingface.co/datasets/{REPOSITORY}#licence"]
    fields = "\n".join([
        "---", f'pretty_name: "{about["name"]}"', *licence,
        "language:", *(f'- "{code}"' for code in languages if re.fullmatch("[a-z]{2,3}", code)),
        "tags:", *(f"- {tag}" for tag in ["digital-humanities", *about["tags"]]),
        "viewer: false", "---", ""])
    title, rest = readme.split("\n", 1)
    return f"""{fields}
{title}

> This is a complete copy of [{REPOSITORY}](https://github.com/{REPOSITORY}) on GitHub, brought up to date after every release. Please send corrections there. `{LIST}` lists every file with its SHA-256 checksum{", and `release/` holds the files of the latest release" if works else ""}.
>
> To take one folder: `hf download {REPOSITORY} --repo-type dataset --include "text/<folder>/*"`
{rest}"""


class Source:
    """Main as it is now, and the files that are made or taken from elsewhere."""

    def __init__(self, folder):
        self.folder = folder
        git("init", "-q", "--bare", folder, cwd=folder)
        patiently(git, "fetch", "-q", "--depth=1", "--no-tags", "--filter=blob:none", SOURCE, "refs/heads/main:refs/heads/main", cwd=folder)
        self.files, self.made = {}, {}
        for line in git("-c", "core.quotePath=false", "ls-tree", "-r", "main", cwd=folder).splitlines():
            meta, path = line.split("\t", 1)
            if path not in LEFT_OUT:
                self.files[path] = meta.split()[2]
        self.version = self.read([self.files["VERSION"]])[self.files["VERSION"]].decode().strip()
        works = []
        if "catalog/sources.json" in self.files:
            for name in RELEASE:
                self.make(f"release/{name}", patiently(fetch, f"{SOURCE}/releases/latest/download/{name}"))
            sums = dict(line.split()[::-1] for line in self.made["release/SHA256SUMS"].decode().splitlines())
            for name in RELEASE[:-1]:
                if hashlib.sha256(self.made[f"release/{name}"]).hexdigest() != sums[name]:
                    raise SystemExit(f"{name} of the release does not match SHA256SUMS")
            works = json.loads(self.made["release/index.json"])
        readme = self.read([self.files["README.md"]])[self.files["README.md"]].decode()
        self.make("README.md", card(readme, works).encode())
        self.checksums = {s["path"]: s["checksum_sha256"] for w in works for s in w["sources"]
                          if s.get("path") and not s.get("parts") and s.get("repository", REPOSITORY) == REPOSITORY}

    def make(self, path, data):
        self.made[path] = data
        self.files[path] = blob_id(data)

    def read(self, blobs):
        """The contents of blobs. They come in a repository of their own that is deleted at once."""
        with tempfile.TemporaryDirectory(prefix="blobs-") as own:
            git("init", "-q", "--bare", own, cwd=own)
            wanted = "".join(f"{blob}\n" for blob in dict.fromkeys(blobs))
            patiently(git, "-c", "fetch.negotiationAlgorithm=noop", "-c", "maintenance.auto=false", "-c", "fetch.unpackLimit=1",
                      "fetch", "-q", SOURCE, "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "--stdin", cwd=own, stdin=wanted)
            out = subprocess.run(["git", "cat-file", "--batch", "--buffer"], cwd=own, input=wanted.encode(), capture_output=True, check=True).stdout
        found, at = {}, 0
        for blob in dict.fromkeys(blobs):
            end = out.index(b"\n", at)
            name, kind, size = out[at:end].split()
            assert name.decode() == blob and kind == b"blob"
            found[blob] = out[end + 1:end + 1 + int(size)]
            at = end + 2 + int(size)
        return found

    def sizes(self, paths):
        """Sizes are known to GitHub only, and asking for them would download everything: the catalog has most of them."""
        works = json.loads(self.made["release/index.json"]) if "release/index.json" in self.made else []
        known = {s["path"]: s["size_bytes"] for w in works for s in w["sources"] if s.get("path") and not s.get("parts")}
        return {path: len(self.made[path]) if path in self.made else known.get(path, 100_000) for path in paths}


def order(path):
    """Texts come before the catalog that names them, and the release and its number come last."""
    if path in ("README.md", "LICENSE"):
        return 0, path
    if path.startswith(("text/", "media/")):
        return 1, path
    return 3 if path.startswith("release/") or path == "VERSION" else 2, path


def batches(paths, sizes):
    batch, size = [], 0
    for path in sorted(paths, key=order):
        if batch and (len(batch) == FILES_PER_COMMIT or size + sizes[path] > BYTES_PER_COMMIT):
            yield batch
            batch, size = [], 0
        batch.append(path)
        size += sizes[path]
    if batch:
        yield batch


def on_mirror():
    return {item.path: item for item in api.list_repo_tree(REPOSITORY, recursive=True, repo_type="dataset") if hasattr(item, "blob_id")}


def commit(operations, message):
    patiently(api.create_commit, REPOSITORY, operations, commit_message=message, repo_type="dataset")


def listing(held):
    rows = "".join(f"{sha}\t{blob}\t{size}\t{path}\n" for path, (sha, blob, size) in sorted(held.items()))
    return CommitOperationAdd(LIST, f"sha256\tgit\tbytes\tpath\n{rows}".encode())


def send(source, there):
    """Bring the mirror up to date. Returns the list of its files and how many had to be changed."""
    held = {}
    if LIST in there:
        for line in patiently(fetch_from_mirror, LIST).decode().splitlines()[1:]:
            sha, blob, size, path = line.split("\t", 3)
            item = there.get(path)
            # A file counts only if Hugging Face has it as the list says.
            if item and item.size == int(size) and (not large_sha(item) or large_sha(item) == sha):
                held[path] = sha, blob, int(size)
    todo = [path for path, blob in source.files.items() if held.get(path, ("", ""))[1] != blob]
    gone = [path for path in there if path not in source.files and path not in OWN]
    held = {path: row for path, row in held.items() if path in source.files}
    print(f"{len(source.files)} files, {len(todo)} to send, {len(gone)} to delete", flush=True)

    parts = list(batches(todo, source.sizes(todo)))
    with ThreadPoolExecutor(1) as ahead:  # the next batch is read while this one is sent
        def contents(batch):
            read = source.read([source.files[path] for path in batch if path not in source.made])
            return {path: source.made[path] if path in source.made else read[source.files[path]] for path in batch}
        coming = ahead.submit(contents, parts[0]) if parts else None
        for number, batch in enumerate(parts, 1):
            data = coming.result()
            if time.monotonic() - started > SECONDS:
                raise SystemExit(f"time is up after {number - 1} of {len(parts)} parts; the next run continues from here")
            coming = ahead.submit(contents, parts[number]) if number < len(parts) else None
            additions = [CommitOperationAdd(path, data[path]) for path in batch]
            patiently(api.preupload_lfs_files, REPOSITORY, additions, repo_type="dataset")
            group, size = [], 0
            for addition in [*additions, None]:
                plain = addition.upload_info.size if addition and addition._upload_mode == "regular" else 0
                if group and (addition is None or size + plain > PLAIN_BYTES):
                    for sent in group:
                        content = data[sent.path_in_repo]
                        held[sent.path_in_repo] = hashlib.sha256(content).hexdigest(), source.files[sent.path_in_repo], len(content)
                    commit([*group, listing(held)], f"v{source.version}: {len(group)} files ({number} of {len(parts)})")
                    group, size = [], 0
                if addition:
                    group.append(addition)
                    size += plain
            print(f"{number}/{len(parts)}: {len(batch)} files, {sum(map(len, data.values())) / 1e6:.0f} MB, "
                  f"{(time.monotonic() - started) / 60:.0f} min", flush=True)
    for start in range(0, len(gone), FILES_PER_COMMIT):
        commit([*(CommitOperationDelete(path) for path in gone[start:start + FILES_PER_COMMIT]), listing(held)],
               f"v{source.version}: files that GitHub no longer has")
    return held, len(todo) + len(gone)


def large_sha(item):
    """The SHA-256 that Hugging Face keeps for a large file. Its newest kind of storage keeps another checksum there."""
    known = item.lfs and item.lfs.sha256 != item.xet_hash and re.fullmatch("[0-9a-f]{64}", item.lfs.sha256)
    return item.lfs.sha256 if known else None


def check(source, held):
    """Compare with the catalog, and read some files back from Hugging Face."""
    wrong = [path for path, sha in source.checksums.items() if held[path][0] != sha]
    if wrong:
        raise SystemExit(f"{len(wrong)} files differ from the catalog, first: {wrong[0]}")
    if source.checksums:
        print(f"{len(source.checksums)} texts have the SHA-256 of the catalog")
    small = [path for path, row in held.items() if row[2] < 5_000_000]
    some = [path for path in ("README.md", "VERSION", "release/index.json") if path in held] + random.sample(small, min(60, len(small)))
    for path in some:
        if hashlib.sha256(patiently(fetch_from_mirror, path)).hexdigest() != held[path][0]:
            raise SystemExit(f"not the same on Hugging Face: {path}")
    print(f"{len(some)} files read back from Hugging Face are the same")


def main():
    disable_progress_bars()
    there = patiently(on_mirror)
    rules = patiently(fetch_from_mirror, ".gitattributes").decode() if ".gitattributes" in there else ""
    if not rules.startswith(ATTRIBUTES):
        commit([CommitOperationAdd(".gitattributes", (ATTRIBUTES + rules).encode())], "Rules for storing the files")
    with tempfile.TemporaryDirectory(prefix="mirror-") as folder:
        source = Source(folder)
        for _ in range(3):
            held, changed = send(source, patiently(on_mirror))
            if not changed:
                break
        else:
            raise SystemExit("Hugging Face does not hold what was sent, see above")
        check(source, held)
    print(f"https://huggingface.co/datasets/{REPOSITORY} is a complete copy of v{source.version}, {len(held)} files")


if __name__ == "__main__":
    main()

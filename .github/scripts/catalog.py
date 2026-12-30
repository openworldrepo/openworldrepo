"""Validate the catalog, build the release files and copy the texts into the repository."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "catalog"
RELEASES = os.environ.get("RELEASES", "https://github.com/openworldrepo/openworldrepo/releases/latest/download")
HOME = "openworldrepo/openworldrepo"  # holds the texts of editions that name no other repository
STORE = os.environ.get("STORE_REPOSITORY", HOME)  # the repository that `store` fills
TEXTS = Path(os.environ.get("STORE_ROOT", ROOT)).resolve()  # its checkout
SEPARATOR = b"\n\x1e\n"  # stands between the files of an edition when their common size and checksum are taken
BATCH = 1_600_000_000  # bytes of text in one push, about 400 MB compressed; GitHub refuses more than 2 GB
FILE_LIMIT = 95_000_000  # GitHub refuses files over 100 MB
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
FOLD = str.maketrans({"ς": "σ", "ı": "i", "æ": "ae", "œ": "oe", "ß": "ss", "ʿ": None, "ʾ": None, "’": None, "'": None})


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fold(text):
    """Search form only: catalog values are never changed."""
    text = text.replace("İ", "i").lower().translate(FOLD)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args, stdin=None, cwd=TEXTS, **env):
    """Run git and return its output. Extra keyword arguments become environment variables."""
    done = subprocess.run(["git", *args], cwd=cwd, input=stdin, text=True, capture_output=True,
                          env={**os.environ, **{k: str(v) for k, v in env.items()}})
    if done.returncode:
        sys.exit(f"git {' '.join(args)[:200]}\n{done.stderr.strip()[-2000:]}")
    return done.stdout


def tree(commit, folder=None, cwd=TEXTS):
    """Path -> blob ID for every file of a commit, or of one of its folders."""
    where = ["--", folder] if folder else []
    lines = git("-c", "core.quotePath=false", "ls-tree", "-r", commit, *where, cwd=cwd).splitlines()
    return {path: meta.split()[2] for meta, path in (line.split("\t", 1) for line in lines)}


def edition_id(work, language):
    """The next free ID for an edition of a work: owr-000001.en.3 after owr-000001.en.2."""
    start = f"{work['id']}.{language}."
    taken = [int(s["id"].removeprefix(start)) for s in work["sources"] if s["id"].startswith(start)]
    return f"{start}{max(taken, default=0) + 1}"


def origin(src):
    """Repository, commit or tag, and path of an edition at its archive."""
    owner, name, _, ref, *path = src["upstream_url"].removeprefix("https://github.com/").split("/", 4)
    return f"https://github.com/{owner}/{name}", ref, unquote(path[0]) if path else ""


def places(src):
    """The files of a hosted edition in the repository that holds it."""
    return [f"{src['path']}/{part}" for part in src["parts"]] if src.get("parts") else [src["path"]]


def main_tip():
    """The latest commit of the main branch and the branch's name. The commit is fetched only if this
    run did not make it itself: git refuses to fetch on top of commits whose texts it does not hold."""
    main = os.environ.get("STORE_BRANCH", "main")
    tip = git("ls-remote", "origin", f"refs/heads/{main}").split()[0]
    here = subprocess.run(["git", "cat-file", "--batch-all-objects", "--batch-check=%(objectname)"], cwd=TEXTS,
                          capture_output=True, text=True).stdout
    if tip not in here:
        git("fetch", "-q", "--depth=1", "--filter=blob:none", "origin", f"refs/heads/{main}")
    return tip, main


def groups(items, limit):
    """Split (blobs, source) pairs into lists of at most `limit` bytes of text."""
    size, group = 0, []
    for item in items:
        if group and size + item[1]["size_bytes"] > limit:
            yield group
            size, group = 0, []
        group.append(item)
        size += item[1]["size_bytes"]
    if group:
        yield group


def receive(batch, remotes, cwd):
    """Download the blobs of a batch in small requests, and ask again for any that did not arrive."""
    for attempt in range(1, 6):
        held = set(git("cat-file", "--batch-all-objects", "--batch-check=%(objectname)", cwd=cwd).split())
        batch = [item for item in batch if not held.issuperset(item[0])]
        if not batch:
            return
        if attempt > 1:
            time.sleep(20 * attempt)
        for remote in dict.fromkeys(remotes[src["upstream_url"]] for _, src in batch):
            here = [item for item in batch if remotes[item[1]["upstream_url"]] == remote]
            for part in groups(here, 300_000_000):
                wanted = dict.fromkeys(blob for blobs, _ in part for blob in blobs if blob not in held)
                subprocess.run(["git", "-c", "fetch.negotiationAlgorithm=noop", "-c", "maintenance.auto=false",
                                "fetch", "-q", remote, "--no-tags", "--no-write-fetch-head", "--filter=blob:none",
                                "--stdin"], cwd=cwd, input="".join(f"{blob}\n" for blob in wanted), text=True)
    sys.exit(f"{len(batch)} texts could not be downloaded, first: {batch[0][1]['upstream_id']}")


def snapshots(wanted, folder):
    """Fetch whole commits, eight at a time, for an archive that has a repository for each work.

    Returns the files of every commit. Asking for the files one repository after another would take hours."""
    def snapshot(item):
        number, url, ref = item
        for attempt in range(1, 9):
            with tempfile.TemporaryDirectory(prefix="snapshot-") as own:
                git("init", "-q", "--bare", own)
                done = subprocess.run(["git", "-c", "fetch.unpackLimit=1", "-c", "maintenance.auto=false", "fetch", "-q",
                                       "--depth=1", "--no-tags", url, ref], cwd=own, text=True, capture_output=True,
                                      env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
                if done.returncode == 0:
                    files = tree(ref, cwd=own)
                    for pack in sorted(Path(own, "objects/pack").glob("pack-*"), key=lambda p: p.suffix == ".idx"):
                        shutil.move(pack, Path(folder, "objects/pack", pack.name))
                    return files
            time.sleep(15 * attempt)
        raise RuntimeError(f"could not fetch {url}: {done.stderr.strip()[-500:]}")

    with ThreadPoolExecutor(8) as pool:
        found = {}
        for (number, _, _), files in zip(wanted, pool.map(snapshot, wanted)):
            found[number] = files
            if len(found) % 500 == 0:
                print(f"{len(found)}/{len(wanted)} repositories fetched", flush=True)
    git("multi-pack-index", "write", cwd=folder)
    return found


def check_blobs(batch, cwd):
    """Compare size and SHA-256 of every edition in the batch with its catalog record."""
    with tempfile.TemporaryFile() as wanted:
        wanted.write("".join(f"{blob}\n" for blobs, _ in batch for blob in blobs).encode())
        wanted.seek(0)
        with subprocess.Popen(["git", "cat-file", "--batch", "--buffer"], cwd=cwd, stdin=wanted,
                              stdout=subprocess.PIPE) as reader:
            for blobs, src in batch:
                size, sha = 0, hashlib.sha256()
                for number, blob in enumerate(blobs):
                    head = reader.stdout.readline().split()
                    if len(head) != 3 or head[0].decode() != blob:
                        sys.exit(f"not received from the archive: {src['upstream_id']}")
                    data = reader.stdout.read(int(head[2]))
                    reader.stdout.read(1)
                    if len(data) > FILE_LIMIT:
                        sys.exit(f"a file of {src['upstream_id']} is too large for GitHub: {len(data)} bytes")
                    if number:
                        data = SEPARATOR + data
                    size += len(data)
                    sha.update(data)
                if size != src["size_bytes"] or sha.hexdigest() != src["checksum_sha256"]:
                    sys.exit(f"checksum mismatch: {src['upstream_id']}")


def store():
    """Copy every hosted text that main does not have yet from its archive into the repository `STORE`.

    Works on git objects only, so nothing is unpacked to disk. Each batch is one commit and one push;
    a run that was interrupted continues where it stopped.
    """
    names = {s["id"]: s["name"] for s in load(CATALOG / "sources.json")}
    archives = {}
    for record in sorted((CATALOG / "works").rglob("*.json")):
        for src in load(record)["sources"]:
            if (src.get("path") or "").startswith("text/") and src.get("repository", HOME) == STORE:
                url, ref, path = origin(src)
                archives.setdefault(src["source_id"], {}).setdefault((url, ref), []).append((src, path))
    version = (TEXTS / "VERSION").read_text(encoding="utf-8").strip()
    tip, main = main_tip()
    have = tree(tip, "text")
    for archive, repositories in sorted(archives.items()):
        with tempfile.TemporaryDirectory(prefix="archive-") as folder:
            git("init", "-q", "--bare", folder)
            todo, remotes = [], {}
            texts = [text for held in repositories.values() for text in held]
            # A text never changes under its name.
            wanted = [(number, url, ref, held) for number, ((url, ref), held)
                      in enumerate(sorted(repositories.items(), key=lambda item: item[0]))
                      if not all(path in have for src, _ in held for path in places(src))]
            whole = snapshots([item[:3] for item in wanted], folder) if len(wanted) > 100 else {}
            for number, url, ref, held in wanted:
                remote = f"r{number}"
                if whole:
                    there = whole[number]
                else:
                    git("remote", "add", remote, url, cwd=folder)
                    commit = ref if re.fullmatch(r"[0-9a-f]{40}", ref) else f"refs/tags/{ref}"
                    git("fetch", "-q", "--depth=1", "--filter=blob:none", remote, commit, cwd=folder)
                    there = tree("FETCH_HEAD", cwd=folder)
                for src, path in sorted(held, key=lambda t: t[0]["path"]):
                    remotes[src["upstream_url"]] = remote
                    names_there = [f"{path}/{part}".lstrip("/") for part in src["parts"]] if src.get("parts") else [path]
                    blobs = [there.get(name) for name in names_there]
                    if None in blobs:
                        sys.exit(f"not in the archive: {src['upstream_id']}")
                    if [have.get(path) for path in places(src)] != blobs:
                        todo.append((blobs, src))
            print(f"{names[archive]}: {len(texts)} editions in the catalog, {len(todo)} to copy", flush=True)
            batches = list(groups(todo, BATCH))
            for number, batch in enumerate(batches, 1):
                receive(batch, remotes, folder)
                check_blobs(batch, folder)
                # The folders and the commit are written without looking at the archive: git would not
                # store a folder that the archive has too, and the archive is deleted afterwards.
                index = {"GIT_INDEX_FILE": f"{folder}/store.index"}
                git("read-tree", tip, **index)
                git("update-index", "--index-info", **index,
                    stdin="".join(f"100644 {blob}\t{path}\n" for blobs, src in batch
                                  for blob, path in zip(blobs, places(src))))
                new = git("write-tree", "--missing-ok", **index).strip()
                tip = git("-c", "user.name=github-actions[bot]",
                          "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                          "commit-tree", new, "-p", tip, "-m",
                          f"v{version}: texts from {names[archive]} ({number} of {len(batches)})").strip()
                archive_too = {**os.environ, "GIT_ALTERNATE_OBJECT_DIRECTORIES": f"{folder}/objects"}
                for attempt in range(1, 4):
                    # The texts arrive compressed; searching for better compression would take hours.
                    push = subprocess.run(["git", "-c", "pack.window=0", "push", "-q", "origin",
                                           f"{tip}:refs/heads/{main}"], cwd=TEXTS, env=archive_too,
                                          text=True, capture_output=True)
                    if push.returncode == 0:
                        break
                    print(push.stderr.strip()[-1000:], flush=True)
                    time.sleep(20 * attempt)
                else:
                    sys.exit("push failed three times")
                print(f"{number}/{len(batches)}: {len(batch)} editions", flush=True)
            stored = tree(tip, "text")
            missing = [path for src, _ in texts for path in places(src) if path not in stored]
            if missing:
                sys.exit(f"{len(missing)} files are missing, first: {missing[0]}")
            print(f"{names[archive]}: all {len(texts)} editions are in the repository", flush=True)


def validate():
    from jsonschema import Draft202012Validator

    errors = []
    sources = load(CATALOG / "sources.json")
    works, paths = [], []
    checker = Draft202012Validator(load(CATALOG / "schema/item.schema.json"))
    for err in Draft202012Validator(load(CATALOG / "schema/sources.schema.json")).iter_errors(sources):
        errors.append(f"sources.json: {err.json_path}: {err.message}")
    source_ids = [s["id"] for s in sources]
    if len(source_ids) != len(set(source_ids)):
        errors.append("sources.json: duplicate id")
    for path in sorted((CATALOG / "works").rglob("*.json")):
        work = load(path)
        found = [f"{path.name}: {e.json_path}: {e.message}" for e in checker.iter_errors(work)]
        errors += found
        if found:
            continue
        works.append(work)
        if path.stem != work["id"]:
            errors.append(f"{path.name}: file name does not match id {work['id']}")
        for src in work["sources"]:
            if not src["id"].startswith(f"{work['id']}.{src['language']}."):
                errors.append(f"{path.name}: edition ID {src['id']} does not fit the work or the language")
            if src["source_id"] not in source_ids:
                errors.append(f"{path.name}: unknown source_id {src['source_id']}")
            if src["language"] not in work["languages"]:
                errors.append(f"{path.name}: {src['language']} missing from languages")
            if src.get("path"):
                local = ROOT / src["path"]
                if "repository" not in src and local.is_file() and digest(local) != src.get("checksum_sha256"):
                    errors.append(f"{path.name}: checksum mismatch for {src['path']}")
                if not src.get("checksum_sha256") or not src.get("size_bytes"):
                    errors.append(f"{path.name}: hosted file without size and checksum")
                paths += [f"{src.get('repository', HOME)}/{path}" for path in places(src)]
                if src["redistribution"] is not True:
                    errors.append(f"{path.name}: hosted file without redistribution permission")
        available = {s["language"] for s in work["sources"]}
        for lang in set(work["languages"]) - available:
            errors.append(f"{path.name}: language {lang} has no source")
    ids = {w["id"] for w in works}
    editions = [s["id"] for w in works for s in w["sources"]]
    for key, values in (("id", [w["id"] for w in works]), ("edition id", editions), ("slug", [w["slug"] for w in works]), ("path", paths)):
        errors += [f"duplicate {key}: {value}" for value, times in Counter(values).items() if times > 1]
    for work in works:
        for rel in work["relations"]:
            if rel["target"] not in ids or rel["target"] == work["id"]:
                errors.append(f"{work['id']}: bad relation target {rel['target']}")
    if errors:
        sys.exit("\n".join(errors))
    print(f"valid: {len(works)} works, {sum(len(w['sources']) for w in works)} editions, {len(sources)} sources")
    return works, sources


def permanent():
    """An ID that was published once stays with its work or edition for good."""
    try:
        with urllib.request.urlopen(f"{RELEASES}/index.json", timeout=120) as answer:
            published = json.loads(answer.read())
    except OSError as error:
        sys.exit(f"the last release could not be read: {error}")
    now = {s["id"]: (s["source_id"], s.get("upstream_id")) for path in (CATALOG / "works").rglob("*.json")
           for s in load(path)["sources"]}
    works = {path.stem for path in (CATALOG / "works").rglob("*.json")}
    broken = [w["id"] for w in published if w["id"] not in works]
    broken += [s["id"] for w in published for s in w["sources"]
               if "id" in s and now.get(s["id"]) != (s["source_id"], s.get("upstream_id"))]
    if broken:
        sys.exit(f"{len(broken)} published IDs are gone or stand for something else, first: {broken[0]}")
    print(f"permanent: every ID of the last release still stands for the same thing, {len(published)} works")


def build():
    works, sources = validate()
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    for old in dist.iterdir():
        old.unlink()
    works.sort(key=lambda w: w["id"])
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=1) + "\n"
    index = ",\n".join(json.dumps(w, ensure_ascii=False, separators=(",", ":")) for w in works)
    (dist / "index.json").write_text(f"[\n{index}\n]\n", encoding="utf-8")
    (dist / "sources.json").write_text(dump(sources), encoding="utf-8")
    db = sqlite3.connect(dist / "catalog.sqlite")
    db.executescript("""
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE works(id TEXT PRIMARY KEY, slug TEXT UNIQUE, title TEXT, author TEXT, category TEXT,
                           region TEXT,
                           original_language TEXT, author_dates TEXT, author_century INTEGER, record TEXT);
        CREATE TABLE editions(id TEXT PRIMARY KEY, work_id TEXT REFERENCES works(id), source_id TEXT, upstream_id TEXT, type TEXT,
                              format TEXT, language TEXT, url TEXT, path TEXT, size_bytes INTEGER, sha256 TEXT,
                              license TEXT);
        CREATE TABLE relations(work_id TEXT, type TEXT, target TEXT);
        CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, title, author, aliases);
    """)
    db.execute("INSERT INTO meta VALUES('version', ?)", (VERSION,))
    for w in works:
        db.execute("INSERT INTO works VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (w["id"], w["slug"], w["title"]["canonical"], w["author"]["canonical"], w["category"],
                    w["region"], w["original_language"], w.get("author_dates"), w.get("author_century"),
                    json.dumps(w, ensure_ascii=False)))
        db.execute("INSERT INTO search VALUES(?,?,?,?)",
                   (w["id"], fold(" ".join(w["title"].values())), fold(" ".join(w["author"].values())),
                    fold(" ".join(w.get("aliases", [])))))
        db.executemany("INSERT INTO relations VALUES(?,?,?)",
                       [(w["id"], r["type"], r["target"]) for r in w["relations"]])
        db.executemany("INSERT INTO editions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(s["id"], w["id"], s["source_id"], s.get("upstream_id"), s["type"], s["format"], s["language"],
                         s.get("external_url"), s.get("path"), s.get("size_bytes"), s.get("checksum_sha256"),
                         s["license"]) for s in w["sources"]])
    db.commit()
    for query in ("iliad", "İLİAD", "galen", "mahabharata", "Mahābhārata", "carakasamhita", "論語", "analects", "revizor", "çehov", "madame bovary",
                  "kebra nagast", "pistis sophia", "kangyur", "hellenica oxyrhynchia", "magical papyri", "太平御覽", "taipingyulan"):
        if not db.execute("SELECT 1 FROM search WHERE search MATCH ?", (fold(query) + "*",)).fetchone():
            sys.exit(f"search self-check failed: {query}")
    db.close()
    sums = "".join(f"{digest(p)}  {p.name}\n" for p in sorted(dist.iterdir()))
    (dist / "SHA256SUMS").write_text(sums, encoding="utf-8")
    print("built:", ", ".join(p.name for p in sorted(dist.iterdir())))


if __name__ == "__main__":
    {"validate": validate, "permanent": permanent, "build": build, "store": store}[sys.argv[1]]()

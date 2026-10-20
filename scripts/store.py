#!/usr/bin/env python3
"""The pipeline data stores, kept in Convex (stdlib only).

Since 2026-10-20 nothing the pipelines produce is written to files in the repo
(Bob: "make sure nothing is written to files, everything is in convex"). Every
store keeps the repo path it used to have as its name, so the scripts still
say `ROOT / "research" / "data" / "papers.jsonl"`, but read and write it
through this module:

    read_jsonl(path)            -> list of records ([] if the store is empty)
    write_jsonl(path, records)  -> replace the store (sent as a diff)
    append_jsonl(path, records) -> add records after the last one
    read_text(path)             -> a document's text, or None
    write_text(path, text)      -> replace a document (graph.json, CSVs, digests)
    exists(path), listdir(prefix), delete(path)

Backends:
  * Convex (the default): the internal functions in convex/store.ts, called
    over the Convex HTTP API with a deploy key, so the stores (which carry
    scores) are never reachable from a public route. Needs CONVEX_DEPLOY_KEY
    (or CONVEX_PROD_DEPLOYMENT). The deployment URL comes from the key
    (https://<name>.eu-west-1.convex.cloud) unless CONVEX_URL is set.
  * STORE_DIR=<dir>: plain files under <dir> with the same layout, for tests
    and offline work on an export (`python3 scripts/store.py export <dir>`).

CLI:
    python3 scripts/store.py ls [prefix]          # stores, sizes, last write
    python3 scripts/store.py cat <name>           # print a store or document
    python3 scripts/store.py export <dir>         # copy every store to files
    python3 scripts/store.py import <dir> <name>... # load files into stores
    python3 scripts/store.py rebuild              # redeploy the site (Render deploy hook)
"""
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGION = "eu-west-1"

ROW_PAGE = 400          # rows per read (with JSON)
INDEX_PAGE = 2000       # rows per read (position + hash only)
BATCH_BYTES = 1_500_000  # per write call
BATCH_ROWS = 800
CHUNK_CHARS = 200_000   # per document chunk (Convex caps a document at 1 MiB)
DOC_PART_CHUNKS = 20    # chunks per write call


def name_of(path):
    """Repo-relative POSIX name of a store path (accepts Path or str)."""
    p = Path(path)
    if p.is_absolute():
        try:
            p = p.resolve().relative_to(ROOT)
        except ValueError:
            raise ValueError(f"store path outside the repo: {path}")
    return p.as_posix()


def dumps(rec):
    """The one serialization of a record (stable, so unchanged rows diff away)."""
    return json.dumps(rec, ensure_ascii=False)


def _hash(line):
    return hashlib.sha1(line.encode("utf-8")).hexdigest()


# ---- backends --------------------------------------------------------------

class FileBackend:
    """STORE_DIR: the old file layout, for tests and offline exports."""

    def __init__(self, base):
        self.base = Path(base)

    def _p(self, name):
        return self.base / name

    def lines(self, name):
        p = self._p(name)
        if not p.exists():
            return []
        with open(p, encoding="utf-8") as f:
            return [l.rstrip("\n") for l in f if l.strip()]

    def write_lines(self, name, lines):
        p = self._p(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(l + "\n" for l in lines), encoding="utf-8")

    def append_lines(self, name, lines):
        p = self._p(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            for l in lines:
                f.write(l + "\n")

    def get_doc(self, name):
        p = self._p(name)
        return p.read_text(encoding="utf-8") if p.exists() else None

    def put_doc(self, name, text):
        p = self._p(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def delete(self, name):
        p = self._p(name)
        if p.exists():
            p.unlink()

    def list(self, prefix):
        out = []
        for p in sorted(self.base.rglob("*")):
            if p.is_file():
                n = p.relative_to(self.base).as_posix()
                if n.startswith(prefix):
                    kind = "rows" if n.endswith(".jsonl") else "doc"
                    out.append({"name": n, "kind": kind,
                                "count": len(self.lines(n)) if kind == "rows" else 1,
                                "updatedAt": p.stat().st_mtime * 1000})
        return out


class ConvexBackend:
    def __init__(self, key, url):
        self.key = key
        self.url = url.rstrip("/")

    def _call(self, kind, path, args):
        body = json.dumps({"path": path, "args": args, "format": "json"}).encode("utf-8")
        for attempt in range(5):
            req = urllib.request.Request(
                f"{self.url}/api/{kind}", data=body, method="POST",
                headers={"Content-Type": "application/json",
                         "Authorization": f"Convex {self.key}"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    res = json.loads(r.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:500]
                if e.code < 500 or attempt == 4:
                    raise RuntimeError(f"Convex {path}: HTTP {e.code}: {detail}") from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == 4:
                    raise RuntimeError(f"Convex {path}: {e}") from None
            time.sleep(2 ** attempt)
        if res.get("status") != "success":
            raise RuntimeError(f"Convex {path}: {res.get('errorMessage', res)}")
        return res.get("value")

    def _rows(self, name, with_json):
        cursor, out = None, []
        while True:
            res = self._call("query", "store:rowsPage", {
                "store": name, "withJson": with_json,
                "paginationOpts": {"numItems": ROW_PAGE if with_json else INDEX_PAGE,
                                   "cursor": cursor}})
            out += res["page"]
            if res["isDone"]:
                return out
            cursor = res["continueCursor"]

    def lines(self, name):
        return [r["json"] for r in self._rows(name, True)]

    def _send(self, name, deletes, moves, inserts, count):
        """Apply a diff in batches small enough for one mutation each."""
        ops = ([("d", x) for x in deletes] + [("m", x) for x in moves]
               + [("i", x) for x in inserts])
        batch, size = {"d": [], "m": [], "i": []}, 0
        def flush(final):
            args = {"store": name, "deletes": batch["d"], "moves": batch["m"],
                    "inserts": batch["i"]}
            if final:
                args["count"] = count
            self._call("mutation", "store:applyRows", args)
        n = 0
        for kind, op in ops:
            batch[kind].append(op)
            n += 1
            size += len(op["json"].encode("utf-8")) if kind == "i" else 60
            if size >= BATCH_BYTES or n >= BATCH_ROWS:
                flush(False)
                batch, size, n = {"d": [], "m": [], "i": []}, 0, 0
        flush(True)

    def write_lines(self, name, lines):
        current = self._rows(name, False)
        free = {}
        for r in current:
            free.setdefault(r["hash"], []).append(r)
        keep, inserts, moves = set(), [], []
        for pos, line in enumerate(lines):
            h = _hash(line)
            if free.get(h):
                r = free[h].pop(0)
                keep.add(r["id"])
                if int(r["pos"]) != pos:
                    moves.append({"id": r["id"], "pos": pos})
            else:
                inserts.append({"pos": pos, "hash": h, "json": line})
        deletes = [r["id"] for r in current if r["id"] not in keep]
        # moves go to fresh positions only after the deletes free theirs, and
        # positions are not unique in the schema, so order inside a batch is moot
        self._send(name, deletes, moves, inserts, len(lines))

    def append_lines(self, name, lines):
        rows = [{"hash": _hash(l), "json": l} for l in lines]
        batch, size = [], 0
        for r in rows:
            batch.append(r)
            size += len(r["json"].encode("utf-8"))
            if size >= BATCH_BYTES or len(batch) >= BATCH_ROWS:
                self._call("mutation", "store:appendRows", {"store": name, "rows": batch})
                batch, size = [], 0
        if batch:
            self._call("mutation", "store:appendRows", {"store": name, "rows": batch})

    def get_doc(self, name):
        return self._call("query", "store:getDoc", {"name": name})

    def put_doc(self, name, text):
        chunks = [text[i:i + CHUNK_CHARS] for i in range(0, len(text), CHUNK_CHARS)] or [""]
        parts = [chunks[i:i + DOC_PART_CHUNKS] for i in range(0, len(chunks), DOC_PART_CHUNKS)]
        for i, part in enumerate(parts):
            self._call("mutation", "store:putDoc", {
                "name": name, "part": i, "chunks": part, "last": i == len(parts) - 1})

    def delete(self, name):
        self._call("mutation", "store:deleteDoc", {"name": name})

    def list(self, prefix):
        return self._call("query", "store:list", {"prefix": prefix})


_backend = None


def backend():
    global _backend
    if _backend is None:
        if os.environ.get("STORE_DIR"):
            _backend = FileBackend(os.environ["STORE_DIR"])
        else:
            key = os.environ.get("CONVEX_DEPLOY_KEY") or os.environ.get("CONVEX_PROD_DEPLOYMENT")
            if not key:
                sys.exit("store: no data store configured. Set CONVEX_DEPLOY_KEY (the "
                         "Convex deploy key; CONVEX_PROD_DEPLOYMENT also works), or "
                         "STORE_DIR=<dir> to work on a file export.")
            url = os.environ.get("CONVEX_URL")
            if not url:
                # "prod:scintillating-mole-733|…" -> https://scintillating-mole-733.<region>.convex.cloud
                dep = key.split("|", 1)[0].split(":", 1)[-1]
                url = f"https://{dep}.{REGION}.convex.cloud"
            _backend = ConvexBackend(key, url)
    return _backend


# ---- the API the scripts use -------------------------------------------------

_cache = {}   # name -> list of JSON lines, for repeated reads within one run


def _lines(name):
    if name not in _cache:
        _cache[name] = backend().lines(name)
    return _cache[name]


def read_jsonl(path):
    return [json.loads(l) for l in _lines(name_of(path))]


def write_jsonl(path, records):
    name = name_of(path)
    lines = [dumps(r) for r in records]
    backend().write_lines(name, lines)
    _cache[name] = lines


def append_jsonl(path, records):
    name = name_of(path)
    lines = [dumps(r) for r in records]
    if not lines:
        return
    backend().append_lines(name, lines)
    if name in _cache:
        _cache[name] = _cache[name] + lines


_docs = {}


def read_text(path):
    name = name_of(path)
    if name not in _docs:
        _docs[name] = backend().get_doc(name)
    return _docs[name]


def write_text(path, text):
    name = name_of(path)
    backend().put_doc(name, text)
    _docs[name] = text


def read_json(path, default=None):
    text = read_text(path)
    return json.loads(text) if text is not None else default


def exists(path):
    name = name_of(path)
    if name.endswith(".jsonl"):
        return bool(_lines(name))
    return read_text(name) is not None


def listdir(prefix):
    """Names of the stores/documents under `prefix` (a path or name), sorted."""
    p = name_of(prefix)
    p = p if p.endswith("/") or "." in Path(p).name else p + "/"
    return sorted(r["name"] for r in backend().list(p))


def delete(path):
    name = name_of(path)
    backend().delete(name)
    _docs.pop(name, None)


# ---- CLI -------------------------------------------------------------------

def _cli(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    if cmd == "ls":
        for r in backend().list(args[0] if args else ""):
            when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["updatedAt"] / 1000))
            print(f"{when}Z  {r['kind']:4}  {int(r['count']):6}  {r['name']}")
    elif cmd == "cat":
        name = name_of(args[0])
        if name.endswith(".jsonl"):
            for l in _lines(name):
                print(l)
        else:
            text = read_text(name)
            if text is None:
                sys.exit(f"store: no such store: {name}")
            sys.stdout.write(text)
    elif cmd == "export":
        out = Path(args[0])
        for r in backend().list(""):
            p = out / r["name"]
            p.parent.mkdir(parents=True, exist_ok=True)
            if r["kind"] == "rows":
                p.write_text("".join(l + "\n" for l in _lines(r["name"])), encoding="utf-8")
            else:
                p.write_text(read_text(r["name"]) or "", encoding="utf-8")
            print(f"exported {r['name']}")
    elif cmd == "import":
        base = Path(args[0])
        for name in args[1:]:
            src = base / name
            if name.endswith(".jsonl"):
                with open(src, encoding="utf-8") as f:
                    recs = [json.loads(l) for l in f if l.strip()]
                write_jsonl(name, recs)
                print(f"imported {name}: {len(recs)} rows")
            else:
                write_text(name, src.read_text(encoding="utf-8"))
                print(f"imported {name}: document")
    elif cmd == "rebuild":
        b = backend()
        if not isinstance(b, ConvexBackend):
            sys.exit("store: rebuild needs the Convex backend")
        res = b._call("action", "store:rebuildSite", {})
        print(f"site rebuild: {res}")
        if not res.get("ok"):
            sys.exit(1)
    else:
        sys.exit(f"store: unknown command {cmd} (ls, cat, export, import, rebuild)")


if __name__ == "__main__":
    _cli(sys.argv[1:])

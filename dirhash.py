"""dirhash — checksum manifests for whole directory trees (create + verify)."""

import argparse
import fnmatch
import hashlib
import json
import sys
from pathlib import Path

__version__ = "0.2.0"
__all__ = [
    "hash_file", "build_manifest", "manifest_to_text", "parse_manifest",
    "manifest_to_dict", "manifest_from_dict", "verify", "main", "__version__",
]

HEADER = "# dirhash/1 algo="


def _new_hasher(algo):
    try:
        return hashlib.new(algo)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"unknown hash algorithm {algo!r}") from exc


def hash_file(path, algo="sha256", chunk_size=1024 * 1024):
    hasher = _new_hasher(algo)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _ignored(rel_posix, name, ignore):
    return any(fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat)
               for pat in ignore)


def build_manifest(root, algo="sha256", ignore=(), include_hidden=False):
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    _new_hasher(algo)  # validate early
    files = {}
    for entry in sorted(root.rglob("*")):
        if entry.is_dir() or entry.is_symlink():
            continue
        rel = entry.relative_to(root).as_posix()
        if not include_hidden and any(part.startswith(".") for part in Path(rel).parts):
            continue
        if _ignored(rel, entry.name, ignore):
            continue
        files[rel] = {"hash": hash_file(entry, algo), "size": entry.stat().st_size}
    return {"algo": algo, "files": files}


def manifest_to_text(manifest):
    lines = [HEADER + manifest["algo"]]
    for rel in sorted(manifest["files"]):
        lines.append(f"{manifest['files'][rel]['hash']}  {rel}")
    return "\n".join(lines) + "\n"


def parse_manifest(text):
    algo = "sha256"
    files = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(HEADER):
            algo = line[len(HEADER):].strip()
            continue
        if line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"malformed manifest line: {line!r}")
        digest, rel = parts[0], parts[1].lstrip()
        if rel.startswith("*"):  # sha256sum binary marker
            rel = rel[1:]
        files[rel] = {"hash": digest.lower(), "size": None}
    return {"algo": algo, "files": files}


def manifest_to_dict(manifest):
    return {"algo": manifest["algo"],
            "files": {rel: dict(info) for rel, info in manifest["files"].items()}}


def manifest_from_dict(data):
    if not isinstance(data, dict) or "algo" not in data or "files" not in data:
        raise ValueError("manifest JSON must have 'algo' and 'files' keys")
    return {"algo": str(data["algo"]), "files": dict(data["files"])}


def verify(root, manifest, ignore=(), check_added=True):
    """Compare the tree at `root` against `manifest`.

    Returns {"ok": [...], "modified": [...], "missing": [...], "added": [...]}
    with sorted relative paths in each bucket.
    """
    current = build_manifest(root, algo=manifest["algo"], ignore=ignore,
                             include_hidden=True)["files"]
    # hidden files are excluded from manifests by default; exclude them here
    # too unless the manifest itself contains them.
    recorded = manifest["files"]
    if not any(part.startswith(".") for rel in recorded for part in Path(rel).parts):
        current = {rel: info for rel, info in current.items()
                   if not any(part.startswith(".") for part in Path(rel).parts)}
        if ignore:
            current = {rel: info for rel, info in current.items()
                       if not _ignored(rel, Path(rel).name, ignore)}
    result = {"ok": [], "modified": [], "missing": [], "added": []}
    for rel, info in recorded.items():
        if rel not in current:
            result["missing"].append(rel)
        elif current[rel]["hash"] != info["hash"]:
            result["modified"].append(rel)
        else:
            result["ok"].append(rel)
    if check_added:
        result["added"] = sorted(set(current) - set(recorded))
    for bucket in result.values():
        bucket.sort()
    return result


def build_parser():
    p = argparse.ArgumentParser(prog="dirhash", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("create", help="build a manifest for a directory tree")
    c.add_argument("root")
    c.add_argument("--algo", default="sha256")
    c.add_argument("--ignore", action="append", default=[], help="fnmatch pattern (repeatable)")
    c.add_argument("--include-hidden", action="store_true")
    c.add_argument("--format", choices=["text", "json"], default="text")
    c.add_argument("--out", default=None, help="write manifest to this file (default: stdout)")

    v = sub.add_parser("verify", help="check a tree against a manifest")
    v.add_argument("root")
    v.add_argument("--manifest", default="-", help="manifest file (default: stdin)")
    v.add_argument("--ignore", action="append", default=[])
    v.add_argument("--no-added", action="store_true", help="ignore files not in the manifest")
    v.add_argument("--quiet", action="store_true", help="print nothing on success")
    v.add_argument("--format", choices=["text", "json"], default="text")
    return p


def _load_manifest(source):
    text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    if text.lstrip().startswith("{"):
        return manifest_from_dict(json.loads(text))
    return parse_manifest(text)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "create":
            manifest = build_manifest(args.root, algo=args.algo, ignore=args.ignore,
                                      include_hidden=args.include_hidden)
            text = json.dumps(manifest_to_dict(manifest), indent=2) + "\n" \
                if args.format == "json" else manifest_to_text(manifest)
            if args.out:
                Path(args.out).write_text(text, encoding="utf-8")
                print(f"wrote {len(manifest['files'])} entries to {args.out}", file=sys.stderr)
            else:
                sys.stdout.write(text)
            return 0
        manifest = _load_manifest(args.manifest)
        result = verify(args.root, manifest, ignore=args.ignore,
                        check_added=not args.no_added)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    problems = result["modified"] + result["missing"] + result["added"]
    if args.format == "json":
        print(json.dumps(result, indent=2))
        return 1 if problems else 0
    if not args.quiet or problems:
        for rel in result["modified"]:
            print(f"MODIFIED {rel}")
        for rel in result["missing"]:
            print(f"MISSING  {rel}")
        for rel in result["added"]:
            print(f"ADDED    {rel}")
        if not problems:
            print(f"OK ({len(result['ok'])} files verified)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

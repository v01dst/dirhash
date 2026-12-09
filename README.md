# dirhash

Checksum manifests for whole directory trees: snapshot every file's hash,
then later verify nothing changed, went missing, or snuck in. Pure Python
stdlib (`hashlib`), zero dependencies.

```bash
dirhash create ./release            > MANIFEST        # sha256 by default
dirhash create ./release --ignore "*.log" --algo sha512 --format json
dirhash verify ./release --manifest MANIFEST          # exit 1 on any difference
cat MANIFEST | dirhash verify ./release               # manifest from stdin
```

Verification output groups paths as `MODIFIED`, `MISSING`, `ADDED` (added
files can be ignored with `--no-added`).

```python
import dirhash

manifest = dirhash.build_manifest("./release", ignore=["*.log"])
text = dirhash.manifest_to_text(manifest)          # sha256sum-style lines
result = dirhash.verify("./release", manifest)     # {"ok": [...], "modified": [...], ...}
```

Manifest text format: a `# dirhash/1 algo=<algo>` header line, then
`<hash>  <relative path>` lines (compatible with `sha256sum -c` style input).
JSON format is also supported for create/verify.

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT — see `LICENSE`.

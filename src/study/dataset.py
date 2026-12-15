"""Build and validate the SIGNAL open dataset (dataset/README.md, schema 1.0.0). Standard library only.

  export(archive_dir, out_dir, start, as_of, code_commit)   archive -> calls/, graduations/, gaps.json, dataset.json
  validate(out_dir)                                         every row checked against dataset/schema/*.json

Flag A is recomputed here with the same rule as the registered report (src/study/flags_report.py), which is
left untouched; tests check both give identical flags on the same archive.
"""
import hashlib, json, re, time
from collections import defaultdict
from pathlib import Path

SCHEMA_VERSION = "1.0.0"
LICENSE = "CC-BY-4.0 to the extent possible, otherwise CC0-1.0 (data); MIT (code)"
H48 = 48 * 3600


def _day(t): return time.strftime("%Y-%m-%d", time.gmtime(t))


def _jsonl(path):
    for line in Path(path).open(encoding="utf-8"):
        line = line.strip()
        if line:
            try: yield json.loads(line)
            except ValueError: pass


def _read(dirpath, last_day):
    out = []
    for f in sorted(Path(dirpath).glob("*.jsonl")):
        if f.stem <= last_day: out.extend(_jsonl(f))
    return out


def snapshot_hash(files):
    """Canonical: the {path: sha256} map with keys sorted, compact JSON (no spaces), UTF-8, then sha256.
    corrections.json is never part of it, so adding a correction never changes an existing snapshot_id."""
    return hashlib.sha256(json.dumps(dict(sorted(files.items())), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def flag_a(prior, grads, t):
    """Registered rule: >= 3 other launches by the creator in the 48 h before T, none graduated before T."""
    return len(prior) >= 3 and not any(pm in grads and grads[pm] < t for _, pm in prior)


def export(archive_dir, out_dir, start, as_of, code_commit="unknown"):
    arc, out = Path(archive_dir), Path(out_dir)
    last = _day(as_of)
    first = {}
    for r in _read(arc / "creations", last):
        m, t = r.get("mint"), int(r.get("ts") or 0)
        if m and r.get("creator") and t and (m not in first or t < int(first[m]["ts"])): first[m] = r
    grads, dropped = {}, 0
    for g in _read(arc / "graduations", last):
        m, t = g.get("mint"), int(g.get("ts") or 0)
        if t > as_of: dropped += 1; continue
        if m and t and (m not in grads or t < grads[m]): grads[m] = t
    dropped += sum(1 for r in first.values() if int(r["ts"]) > as_of)
    by_creator = defaultdict(list)
    for m, r in first.items(): by_creator[r["creator"]].append((int(r["ts"]), m))
    calls = []
    for m, r in sorted(first.items(), key=lambda kv: (int(kv[1]["ts"]), kv[0])):
        t = int(r["ts"])
        if not (start <= t <= as_of): continue
        prior = [(pt, pm) for pt, pm in by_creator[r["creator"]] if t - H48 <= pt < t and pm != m]
        calls.append({"pop": "full", "mint": m, "creator": r["creator"], "T": t,
                      "flags": {"A": flag_a(prior, grads, t), "B": None}, "check": "ok"})
    sample = {}
    for r in _read(arc / "flagb", last):
        if "mint" not in r or not (start <= int(r.get("T") or 0) <= as_of): continue
        prev = sample.get(r["mint"])
        if prev is None or int(r.get("computed_at") or 0) < int(prev.get("computed_at") or 0): sample[r["mint"]] = r
    for m, r in sorted(sample.items(), key=lambda kv: (int(kv[1]["T"]), kv[0])):
        t, c = int(r["T"]), r["creator"]
        if first.get(m) and int(first[m]["ts"]) != t: continue           # repeat with a wrong T: not a call
        prior = [(pt, pm) for pt, pm in by_creator[c] if t - H48 <= pt < t and pm != m]
        ok = bool(r.get("ok"))
        calls.append({"pop": "sample", "mint": m, "creator": c, "T": t,
                      "flags": {"A": flag_a(prior, grads, t), "B": bool(r["result"]["flag_b"]) if ok else None},
                      "check": "ok" if ok else "failed"})
    files = {}
    def write(rel, rows):
        p = out / rel; p.parent.mkdir(parents=True, exist_ok=True)
        body = "".join(json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n" for x in rows)
        p.write_text(body); files[rel] = hashlib.sha256(body.encode()).hexdigest()
    by_day = defaultdict(list)
    for c in calls: by_day[_day(c["T"])].append(c)
    for d, rows in sorted(by_day.items()): write(f"calls/{d}.jsonl", rows)
    g_day = defaultdict(list)
    for m, t in sorted(grads.items(), key=lambda kv: (kv[1], kv[0])):
        if t >= start: g_day[_day(t)].append({"mint": m, "ts": t})
    for d, rows in sorted(g_day.items()): write(f"graduations/{d}.jsonl", rows)
    from src.study.flags_report import archive_gaps
    gaps = archive_gaps(_read(arc / "creations", last), start, as_of)
    gp = out / "gaps.json"; gp.write_text(json.dumps([list(g) for g in gaps]))
    files["gaps.json"] = hashlib.sha256(gp.read_bytes()).hexdigest()
    files = dict(sorted(files.items()))
    content = snapshot_hash(files)
    manifest = {"schema_version": SCHEMA_VERSION, "as_of": as_of, "start": start, "code_commit": code_commit,
                "snapshot_id": time.strftime("%Y-%m-%dT%H%MZ", time.gmtime(as_of)) + "-" + content[:16],
                "source": "solana-public-chain-via-shyft-rpc", "license": LICENSE,
                "events_after_as_of_dropped": dropped, "files": files}
    (out / "dataset.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return manifest


# ---------- validation against the published JSON Schemas (the subset they use) ----------
SUPPORTED_KEYWORDS = {"$schema", "title", "type", "required", "additionalProperties", "properties", "enum",
                      "minLength", "maxLength", "minimum", "pattern", "format", "items"}

def _check(value, schema, path, errs):
    t = schema.get("type")
    if "enum" in schema and value not in schema["enum"]: errs.append(f"{path}: {value!r} not in {schema['enum']}"); return
    types = t if isinstance(t, list) else [t] if t else []
    pyt = {"string": str, "integer": int, "boolean": bool, "null": type(None), "object": dict, "array": list}
    if types and not any(isinstance(value, pyt[x]) and not (x == "integer" and isinstance(value, bool)) for x in types):
        errs.append(f"{path}: type {type(value).__name__}, expected {types}"); return
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 1 << 30):
            errs.append(f"{path}: length {len(value)}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: does not match {schema['pattern']}")
        if schema.get("format") == "date":
            try: time.strptime(value, "%Y-%m-%d")
            except ValueError: errs.append(f"{path}: not a YYYY-MM-DD date")
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value): _check(v, schema["items"], f"{path}[{i}]", errs)
    if isinstance(value, int) and not isinstance(value, bool) and value < schema.get("minimum", -(1 << 62)):
        errs.append(f"{path}: {value} < minimum")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value: errs.append(f"{path}: missing {k}")
        for k, v in value.items():
            if k in props: _check(v, props[k], f"{path}.{k}", errs)
            elif schema.get("additionalProperties") is False: errs.append(f"{path}: unexpected field {k}")
            elif isinstance(schema.get("additionalProperties"), dict): _check(v, schema["additionalProperties"], f"{path}.{k}", errs)


def validate(out_dir, schema_dir=Path(__file__).resolve().parents[2] / "dataset" / "schema"):
    out, errs, n = Path(out_dir), [], 0
    load = lambda name: json.loads((Path(schema_dir) / name).read_text())
    for kind, sch in (("calls", load("call.schema.json")), ("graduations", load("graduation.schema.json"))):
        for f in sorted((out / kind).glob("*.jsonl")):
            for i, row in enumerate(_jsonl(f)):
                n += 1; _check(row, sch, f"{kind}/{f.name}:{i + 1}", errs)
    man = json.loads((out / "dataset.json").read_text())
    _check(man, load("dataset.schema.json"), "dataset.json", errs)
    for rel, sha in man["files"].items():
        if hashlib.sha256((out / rel).read_bytes()).hexdigest() != sha: errs.append(f"{rel}: sha256 mismatch")
    return {"rows": n, "errors": errs}

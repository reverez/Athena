"""Append-only, hash-chained experiment ledger (``ledger.jsonl``) and its human view (``results.tsv``).

Every record carries ``seq``, ``prev`` (the previous record's hash) and ``hash`` (sha256 of the canonical record
without ``hash``). The chain detects changes or missing records within the retained sequence.
Lines are flushed and fsynced as they are written. On reopen, the bytes after the last newline are classified:
a complete record (one JSON object that extends the hash chain) whose newline was lost is kept and the newline is
restored; anything else is a torn write, moved to a sidecar file and reported. Any other damage refuses to open.

Committed head (#66): the hash chain alone accepts any intact prefix, so deleting whole records from the end would
go unnoticed and resume would hand back their evaluation reservations. After each record is fsynced, the writer
atomically replaces ``ledger.head`` with ``{schema, seq, hash}`` of that record. On open the ledger must still hold
that record with that hash; it may be at most one record ahead (the writer died between the record's fsync and the
checkpoint), in which case the head is advanced. Anything else fails closed, before any tail repair, leaving the
files as found. This detects truncation and substitution of committed records after a process interruption; it
is not a power-loss durability qualification (the rename's metadata may not be durable on Windows), and a
same-user process that rewrites both files consistently is not prevented without an external trust boundary
(#11).

Reproducibility: ``decision_digest`` hashes the records with volatile fields removed (wall-clock times, measured
durations, chain hashes), so two runs of the same spec with deterministic stubs produce the same digest.
"""
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import hashing

GENESIS = "0" * 64
HEAD_SCHEMA = "hermeslab.ledger-head/1"
HEAD_NAME = "ledger.head"
VOLATILE = ("utc", "timing", "hash", "prev")
TSV_COLUMNS = ("seq", "kind", "candidate", "parent", "status", "reason", "stat", "improvement_pct", "description")


class LedgerCorrupt(RuntimeError):
    pass


class RunBusy(RuntimeError):
    """Another writer holds the experiment run directory."""


def record_hash(rec):
    return hashing.json_hash({k: v for k, v in rec.items() if k != "hash"})


def verify_records(records):
    """List of problems; empty when the chain is intact."""
    problems, prev = [], GENESIS
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            return [*problems, f"record {i}: expected an object"]
        if rec.get("seq") != i:
            problems.append(f"record {i}: seq {rec.get('seq')} out of order")
        if rec.get("prev") != prev:
            problems.append(f"record {i}: prev does not match the previous record's hash")
        if rec.get("hash") != record_hash(rec):
            problems.append(f"record {i}: content hash mismatch (record edited)")
        prev = rec.get("hash")
    return problems


def _complete_record(records, tail):
    """The tail as a record if it is one JSON object that extends the intact chain, else None."""
    try:
        rec = json.loads(tail.decode("utf-8"))
    except ValueError:
        return None
    if not isinstance(rec, dict) or verify_records([*records, rec]):
        return None
    return rec


def _read(path):
    """(records, torn_tail_bytes). Raises LedgerCorrupt on an unparseable line that is not the last one.

    A final line without its newline counts as a record when it is complete and extends the hash chain (the
    process died between writing the record and its newline, or the newline was lost); otherwise it is torn.
    """
    data = Path(path).read_bytes() if Path(path).exists() else b""
    records, torn = [], b""
    lines = data.split(b"\n")
    tail = lines.pop()  # bytes after the last newline: empty for a cleanly written file
    for n, line in enumerate(lines, 1):
        try:
            records.append(json.loads(line.decode("utf-8")))
        except ValueError:
            raise LedgerCorrupt(f"{path}: line {n} is not valid JSON") from None
    if tail:
        rec = _complete_record(records, tail)
        if rec is None:
            torn = tail
        else:
            records.append(rec)
    return records, torn


def _parse_head(data):
    """(seq, hash) from checkpoint bytes; raises ValueError on anything malformed."""
    head = json.loads(data.decode("utf-8"))
    if not (isinstance(head, dict) and set(head) == {"schema", "seq", "hash"} and head["schema"] == HEAD_SCHEMA
            and type(head["seq"]) is int and head["seq"] >= 0 and isinstance(head["hash"], str)
            and len(head["hash"]) == 64 and all(c in "0123456789abcdef" for c in head["hash"])):
        raise ValueError("malformed ledger head checkpoint")
    return head["seq"], head["hash"]


def head_problems(records, head_path):
    """([problems], ahead_by). Compares the committed head checkpoint with the retained records.

    No checkpoint is acceptable only for an empty ledger. The ledger may be at most one record ahead of the
    checkpoint (a crash between the record fsync and the checkpoint write); every other mismatch is a problem.
    """
    head_path = Path(head_path)
    if not head_path.exists():
        return ([] if not records else [f"{head_path.name} missing for a non-empty ledger: committed records "
                                        "cannot be proven intact"]), 0
    try:
        seq, digest = _parse_head(head_path.read_bytes())
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return [f"{head_path.name}: {exc}"], 0
    if seq >= len(records):
        return [f"committed record {seq} missing: ledger holds {len(records)} record(s); a committed suffix was "
                "removed"], 0
    if not isinstance(records[seq], dict) or records[seq].get("hash") != digest:
        return [f"record {seq} does not match the committed head hash"], 0
    ahead = len(records) - 1 - seq
    if ahead > 1:
        return [f"ledger is {ahead} records ahead of its committed head; at most one uncheckpointed record is "
                "possible after a crash"], ahead
    return [], ahead


def write_head(run_dir, rec):
    """Atomically replace the committed head checkpoint with ``rec`` (fsync before rename)."""
    run_dir = Path(run_dir)
    tmp = run_dir / (HEAD_NAME + ".tmp")
    with open(tmp, "wb") as f:
        f.write(json.dumps({"schema": HEAD_SCHEMA, "seq": rec["seq"], "hash": rec["hash"]}, sort_keys=True)
                .encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, run_dir / HEAD_NAME)


def verify_status(path):
    """{"integrity", "problems"}. ``integrity`` names what was actually established:

    - ``checkpoint-verified``: the hash chain is intact and matches the committed head checkpoint, so no committed
      suffix is missing (process-interruption guarantee; see docs/experiment-engine.md);
    - ``chain-only``: the hash chain is intact but there is no ``ledger.head`` (ledgers written before #66, or a
      deleted checkpoint). An intact prefix with a removed suffix looks the same, so this is weaker;
    - ``failed``: any problem, including a torn final line or a checkpoint mismatch.
    """
    try:
        records, torn = _read(path)
    except LedgerCorrupt as e:
        return {"integrity": "failed", "problems": [str(e)]}
    problems = verify_records(records) if records else [f"{path}: no complete records"]
    head_path = Path(path).with_name(HEAD_NAME)
    has_head = head_path.exists()
    if has_head and not problems:  # compare the checkpoint only against a structurally valid chain
        problems += head_problems(records, head_path)[0]
    if torn:
        problems.append(f"torn final line ({len(torn)} bytes) after record {len(records) - 1}")
    level = "failed" if problems else ("checkpoint-verified" if has_head else "chain-only")
    return {"integrity": level, "problems": problems}


def verify(path):
    """Problems found (empty when nothing is wrong). A ledger without a checkpoint can pass here on its chain
    alone; use ``verify_status`` to tell chain-only from checkpoint-verified integrity."""
    return verify_status(path)["problems"]


def decision_digest(records, exclude_kinds=("resume",)):
    stripped = [{k: v for k, v in json.loads(json.dumps(r)).items() if k not in VOLATILE} for r in records
                if r.get("kind") not in exclude_kinds]  # deep copy: never mutate the caller's records
    for r in stripped:
        r.pop("seq", None)  # resume records shift sequence numbers without changing any decision
        for key in ("repeats", "baseline_repeats"):
            for rep in r.get(key, []) or []:
                rep.pop("timing", None)
    return hashing.json_hash(stripped)


class Ledger:
    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        self.path = self.run_dir / "ledger.jsonl"
        self.tsv_path = self.run_dir / "results.tsv"
        self.records = []
        self.torn_tail = None
        self.completed_tail = None
        self.head_advanced = None
        self._writable = False

    @classmethod
    @contextmanager
    def open(cls, run_dir):
        """Hold the exclusive writer lock through replay, evaluation and summary writes."""
        led = cls(run_dir)
        led.run_dir.mkdir(parents=True, exist_ok=True)
        with (led.run_dir / "ledger.lock").open("a+b") as guard:
            guard.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RunBusy(f"cannot acquire exclusive writer lock for {led.run_dir}: {exc}") from exc
            records, torn = _read(led.path)
            problems = verify_records(records)
            if problems:
                raise LedgerCorrupt(f"{led.path}: " + "; ".join(problems))
            # Judge the committed head against the parsed records BEFORE any repair: a refusal must leave the
            # ledger bytes, any torn tail and any temporary checkpoint exactly as found, as evidence.
            head_errors, ahead = head_problems(records, led.run_dir / HEAD_NAME)
            if head_errors:
                raise LedgerCorrupt(f"{led.path}: " + "; ".join(head_errors) + " (refusing to resume: committed "
                                    "evaluation reservations are never refunded)")
            if torn:
                # Preserve the evidence before truncating, even after a second interruption at the same offset.
                with tempfile.NamedTemporaryFile(dir=led.run_dir, prefix=f"ledger.torn-{len(records)}-",
                                                 suffix=".bin", delete=False) as side:
                    side.write(torn)
                    side.flush()
                    os.fsync(side.fileno())
                with open(led.path, "r+b") as f:
                    f.truncate(f.seek(0, os.SEEK_END) - len(torn))
                    f.flush()
                    os.fsync(f.fileno())
                led.torn_tail = {"bytes": len(torn), "saved_to": Path(side.name).name}
            elif records and not led.path.read_bytes().endswith(b"\n"):
                # The final record is complete and chained; only its newline is missing. Restore it so the next
                # append starts on a new line, and keep the record (nothing goes to a sidecar).
                with open(led.path, "ab") as f:
                    f.write(b"\n")
                    f.flush()
                    os.fsync(f.fileno())
                led.completed_tail = {"record": len(records) - 1}
            # A leftover temporary checkpoint means the writer died before the rename: the previous head stands.
            (led.run_dir / (HEAD_NAME + ".tmp")).unlink(missing_ok=True)
            if ahead:
                write_head(led.run_dir, records[-1])
                led.head_advanced = {"from": records[-2]["seq"], "to": records[-1]["seq"]}
            led.records = records
            led._writable = True
            try:
                yield led
            finally:
                led._writable = False

    def append(self, kind, **fields):
        if not self._writable:
            raise RunBusy("ledger writer lock is not held")
        rec = {"seq": len(self.records), "prev": self.records[-1]["hash"] if self.records else GENESIS,
               "kind": kind, **fields}
        rec["hash"] = record_hash(rec)
        line = json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n"
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        self.records.append(rec)
        write_head(self.run_dir, rec)  # after the record is durable: a crash in between leaves it one ahead
        return rec

    def of_kind(self, *kinds):
        return [r for r in self.records if r["kind"] in kinds]

    def write_tsv(self):
        if not self._writable:
            raise RunBusy("ledger writer lock is not held")
        rows = ["\t".join(TSV_COLUMNS)]
        for r in self.records:
            if r["kind"] not in ("baseline", "candidate", "reproduction", "stop", "final"):
                continue
            vals = {"seq": r["seq"], "kind": r["kind"], "candidate": r.get("candidate", ""),
                    "parent": r.get("parent", ""), "status": r.get("status", r.get("decision", "")),
                    "reason": r.get("reason", ""), "stat": r.get("stat", ""),
                    "improvement_pct": r.get("improvement_pct", ""), "description": r.get("description", "")}
            rows.append("\t".join(str("" if vals[c] is None else vals[c]).replace("\t", " ").replace("\n", " ")
                                  for c in TSV_COLUMNS))
        tmp = self.tsv_path.with_name(self.tsv_path.name + ".tmp")
        tmp.write_text("\n".join(rows) + "\n", encoding="utf-8")
        os.replace(tmp, self.tsv_path)

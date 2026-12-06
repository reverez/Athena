"""Sequential experiment loop: baseline -> propose -> scope check -> pinned evaluator -> gates -> keep/discard.

Statuses per candidate (workflows.md section 2): ``keep`` (gates pass on every repeat and the statistic improves
on the current best by at least ``acceptance.min_improvement_pct``), ``discard`` (gates fail or not enough
improvement), ``crash`` (proposer error, evaluator non-zero exit, timeout, unreadable result, or interrupted),
``invalid`` (empty diff, a path outside ``permitted_paths``/inside ``prohibited_paths``, a path escaping the
workspace, an inference budget overrun, or an evaluator tampered with during evaluation).

Every decision is appended to the ledger before the next step starts, so a killed run resumes from the ledger: an
attempt that started but never finished is recorded as ``crash``/``interrupted`` and the loop continues. Promotion
of the best candidate requires a fresh-seed reproduction against the baseline on ``seeds.reproduction``.

Candidate trees are rebuilt from the baseline plus each ancestor's recorded changes, so retention can delete trees
without losing the ability to resume or reproduce.
"""
import json
import os
import shutil
import statistics
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from . import ENGINE_VERSION, hashing
from . import spec as specmod
from .evaluator import Evaluator, EvaluatorTampered
from .ledger import Ledger, decision_digest

ABORT_REASONS = {"baseline-hash-mismatch", "baseline-invalid", "evaluator-hash-mismatch", "evaluator-tampered",
                 "invalid-inference-count", "candidate-mutated"}


@dataclass
class Proposal:
    description: str
    changes: dict  # relative posix path -> full new text, or None to delete the file
    inference_requests: int = 0  # reported usage of a trusted proposer; no broker enforcement


class ResumeMismatch(RuntimeError):
    """The run directory belongs to a different spec (or is not an experiment ledger)."""


class RunDirError(ValueError):
    pass


def improvement_pct(reference, value, direction):
    gain = (reference - value) if direction == "minimize" else (value - reference)
    return round(gain / max(abs(reference), 1e-12) * 100.0, 6)


def _overlaps(a, b):
    return a == b or a in b.parents or b in a.parents


def check_change_paths(changes, permitted, prohibited):
    """[(path, reason)] for every change the candidate is not allowed to make. Deterministic, no I/O."""
    if not isinstance(changes, dict):
        return [("<changes>", "changes must be an object of path -> text|null")]
    bad = []
    for p, text in changes.items():
        if not (isinstance(p, str) and specmod._safe_rel(p)) or "\\" in p or p.startswith("./"):
            bad.append((p, "unsafe path (absolute, drive, '..' or backslash)"))
        elif not (text is None or isinstance(text, str)):
            bad.append((p, "content must be text or null"))
        elif specmod.matches(p, prohibited):
            bad.append((p, "in prohibited_paths"))
        elif not specmod.matches(p, permitted):
            bad.append((p, "not in permitted_paths"))
    return bad


def _copy_tree(src, dst):
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*hashing.IGNORED_DIRS))


def _apply(root, changes):
    root = root.resolve()
    for rel in sorted(changes):
        target = (root / rel).resolve()
        if root not in target.parents:  # defence in depth; check_change_paths already rejected these
            raise RunDirError(f"change {rel!r} escapes the candidate workspace")
        if changes[rel] is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(changes[rel].encode("utf-8"))


def _diff(before, after):
    return sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))


class Experiment:
    def __init__(self, resolved, run_dir, proposer, executor=None, clock=time.monotonic):
        self.r = resolved
        self.spec = resolved["spec"]
        self.run_dir = Path(run_dir).resolve()
        for name in ("baseline_dir", "evaluator_dir"):
            if _overlaps(self.run_dir, resolved[name]):
                raise RunDirError(f"run directory must not overlap {name} ({resolved[name]})")
        self.proposer = proposer
        self.evaluator = Evaluator(resolved, self.run_dir, executor)
        self.clock = clock
        self.t0 = None
        self.wall_offset = 0.0
        self.led = None
        self.st = None

    # ---- bookkeeping -------------------------------------------------------------------------------------------
    def wall(self):
        return round(self.wall_offset + (self.clock() - self.t0), 6)

    def remaining_wall(self):
        return max(0, self.spec["budget"]["wall_s"] - self.wall())

    def _append(self, kind, **fields):
        timing = {**fields.pop("timing", {}), "wall_s_used": self.wall()}
        return self.led.append(kind, **fields, timing=timing)

    def _replay(self):
        st = {"baseline": None, "best": "baseline", "best_stat": None, "iterations": 0, "evaluations": 0,
              "inference": 0, "crashes": 0, "stop": None, "reproduction": None, "final": None,
              "kept": {}, "pending": None, "history": [], "wall": 0.0}
        for r in self.led.records:
            st["wall"] = r.get("timing", {}).get("wall_s_used", st["wall"])
            k = r["kind"]
            if k == "baseline":
                st["baseline"] = r
                st["best_stat"] = r.get("stat")
            elif k == "evaluation-start":
                # A durable reservation is charged even if the evaluator or driver
                # dies before a result can be appended.
                st["evaluations"] += 1
            elif k == "attempt":
                st["pending"] = r
            elif k == "candidate":
                st["pending"] = None
                st["iterations"] += 1
                requests = r.get("inference_requests", 0)
                if type(requests) is not int or requests < 0:
                    raise ResumeMismatch("ledger contains an invalid inference request count")
                st["inference"] += requests
                st["history"].append({key: r.get(key) for key in ("candidate", "parent", "status", "reason", "stat")})
                if r["status"] == "keep":
                    st["best"], st["best_stat"] = r["candidate"], r["stat"]
                    st["kept"][r["candidate"]] = r
                if r["status"] == "crash":
                    st["crashes"] += 1
                elif r["status"] in ("keep", "discard"):
                    st["crashes"] = 0
            elif k == "stop":
                st["stop"] = r
            elif k == "reproduction":
                st["reproduction"] = r
            elif k == "final":
                st["final"] = r
        return st

    # ---- trees -------------------------------------------------------------------------------------------------
    def _changes_file(self, cid):
        return self.run_dir / "candidates" / f"{cid}.changes.json"

    def _materialize(self, cid, dest):
        """Baseline plus the recorded changes of every ancestor up to and including cid."""
        chain = []
        while cid != "baseline":
            record = self.st["kept"][cid]
            chain.append(record)
            cid = record["parent"]
        _copy_tree(self.r["baseline_dir"], dest)
        if hashing.tree_hash(dest) != self.spec["baseline"]["hash"]:
            raise ResumeMismatch("copied baseline does not match the pinned baseline tree")
        for record in reversed(chain):
            anc = record["candidate"]
            try:
                data = json.loads(self._changes_file(anc).read_text(encoding="utf-8"))
                changes = data["changes"]
                if data.get("candidate") != anc or data.get("parent") != record["parent"]:
                    raise ValueError("candidate or parent mismatch")
                if check_change_paths(changes, self.spec["permitted_paths"], self.spec.get("prohibited_paths", [])):
                    raise ValueError("candidate changes are outside the write scope")
                if hashing.json_hash(changes) != record["changes_hash"]:
                    raise ValueError("change hash mismatch")
                _apply(dest, changes)
                if hashing.tree_hash(dest) != record["tree_hash"]:
                    raise ValueError("reconstructed tree hash mismatch")
            except (OSError, TypeError, ValueError, KeyError) as exc:
                raise ResumeMismatch(f"cannot restore {anc}: {exc}") from exc
        return dest

    def _sources(self, root):
        spec = self.spec
        out = {}
        for rel in hashing.tree_files(root):
            if specmod.matches(rel, spec["permitted_paths"]) and not specmod.matches(rel, spec.get("prohibited_paths", [])):
                out[rel] = (root / rel).read_text(encoding="utf-8", errors="replace")
        return out

    def _retain(self, cid, work, status):
        policy = self.spec["retention"]["candidate_trees"]
        if policy == "all" or (policy == "kept" and status == "keep"):
            dest = self.run_dir / "candidates" / cid
            if dest.exists():
                shutil.rmtree(dest)
            shutil.move(str(work), str(dest))
        else:
            shutil.rmtree(work, ignore_errors=True)

    # ---- evaluation --------------------------------------------------------------------------------------------
    def _evaluate_all(self, tree, seeds, label, expected_hash):
        """(status, reason, repeats). Stops at the first crash or tamper; gates are judged per repeat."""
        repeats = []
        for seed in seeds:
            if self.remaining_wall() <= 0:
                return "budget-wall", "wall budget exhausted before evaluation", repeats
            if hashing.tree_hash(tree) != expected_hash:
                return "candidate-mutated", "candidate tree differs from its evaluation pin", repeats
            charged = sum(r["kind"] == "evaluation-start" for r in self.led.records)
            if charged >= self.spec["budget"]["evaluations"]:
                return "budget-evaluations", "evaluation budget exhausted", repeats
            ordinal = charged + 1
            self._append("evaluation-start", label=label, seed=seed, tree_hash=expected_hash, evaluation=ordinal)
            try:
                rep = self.evaluator.evaluate(tree, seed, label, self.remaining_wall, ordinal)
            except EvaluatorTampered as e:  # changed between evaluations: nothing ran for this seed
                repeats.append({"seed": seed, "status": "tampered", "reason": str(e)})
                return "tampered", str(e), repeats
            if rep is None:
                return "budget-wall", "wall budget exhausted before evaluation", repeats
            actual_hash = hashing.tree_hash(tree)
            rep["candidate_hash_before"] = expected_hash
            rep["candidate_hash_after"] = actual_hash
            if actual_hash != expected_hash and rep["status"] != "tampered":
                repeats.append({**rep, "status": "candidate-mutated", "reason": "candidate changed during evaluation"})
                return "candidate-mutated", "candidate changed during evaluation", repeats
            if rep["status"] == "ok":
                rep["gates"] = specmod.gate_results(self.spec["gates"], rep["metrics"])
                rep["gates_passed"] = all(g["passed"] for g in rep["gates"])
            repeats.append(rep)
            if rep["status"] != "tampered" and self.remaining_wall() <= 0:
                return "budget-wall", "wall budget exhausted during evaluation", repeats
            if rep["status"] != "ok":
                return rep["status"], rep.get("reason"), repeats
        return "ok", None, repeats

    def _stat(self, repeats):
        vals = [rep["metrics"].get(self.spec["metrics"]["primary"]) for rep in repeats]
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            return None
        fn = statistics.median if self.spec["acceptance"]["statistic"] == "median" else statistics.fmean
        return round(float(fn(vals)), 9)

    # ---- phases ------------------------------------------------------------------------------------------------
    def _baseline(self):
        work = self.run_dir / "work" / "baseline"
        _copy_tree(self.r["baseline_dir"], work)
        status, reason, repeats = self._evaluate_all(work, self.spec["seeds"]["search"], "baseline",
                                                     self.spec["baseline"]["hash"])
        shutil.rmtree(work, ignore_errors=True)
        stat = self._stat(repeats) if status == "ok" else None
        if status == "ok" and not all(rep["gates_passed"] for rep in repeats):
            status, reason = "invalid", "baseline fails its own correctness gates"
        elif status == "ok" and stat is None:
            status, reason = "invalid", f"primary metric {self.spec['metrics']['primary']!r} missing or not numeric"
        elif status == "tampered":
            status = "invalid"
        self._append("baseline", candidate="baseline", status="ok" if status == "ok" else "invalid",
                     reason=reason, stat=stat, repeats=repeats, tree_hash=self.spec["baseline"]["hash"])
        if status != "ok":
            stop = ("evaluator-tampered" if any(rp["status"] == "tampered" for rp in repeats)
                    else status if status in ("budget-wall", "budget-evaluations", "candidate-mutated")
                    else "baseline-invalid")
            self._append("stop", reason=stop, detail=reason)

    def _budget_stop(self):
        b, st, seeds = self.spec["budget"], self.st, self.spec["seeds"]
        if st["iterations"] >= b["iterations"]:
            return "budget-iterations"
        if st["evaluations"] + len(seeds["search"]) + 2 * len(seeds["reproduction"]) > b["evaluations"]:
            return "budget-evaluations"  # always keep enough evaluations in reserve for the reproduction gate
        if self.remaining_wall() <= 0:
            return "budget-wall"
        return None

    def _candidate(self):
        spec, st = self.spec, self.st
        cid = f"c{st['iterations'] + 1:04d}"
        parent = st["best"]
        work = self.run_dir / "work" / cid
        self._materialize(parent, work)
        before = hashing.tree_files(work)
        ctx = {"iteration": st["iterations"], "candidate": cid, "parent": parent,
               "hypothesis": spec["hypothesis"], "hypothesis_space": spec.get("hypothesis_space", ""),
               "primary": spec["metrics"]["primary"], "direction": spec["metrics"]["direction"],
               "baseline_stat": st["baseline"]["stat"], "best_stat": st["best_stat"],
               "history": [dict(h) for h in st["history"]], "sources": self._sources(work),
               "permitted_paths": list(spec["permitted_paths"]),
               "prohibited_paths": list(spec.get("prohibited_paths", []))}
        base = {"candidate": cid, "parent": parent}
        if self.remaining_wall() <= 0:
            shutil.rmtree(work, ignore_errors=True)
            return "budget-wall"
        try:
            proposal = self.proposer.propose(ctx)
        except Exception as e:
            shutil.rmtree(work, ignore_errors=True)
            self._append("candidate", **base, status="crash", reason=f"proposer error: {type(e).__name__}: {e}",
                         description="", repeats=[], inference_requests=0)
            return None
        if proposal is None:
            shutil.rmtree(work, ignore_errors=True)
            return "proposer-exhausted"
        changes = proposal.changes if isinstance(proposal.changes, dict) else {}
        req = proposal.inference_requests
        if type(req) is not int or req < 0:
            self._append("candidate", **base, status="invalid", reason="invalid inference request count",
                         description=str(proposal.description)[:500], repeats=[], inference_requests=0,
                         reported_inference_requests=repr(req)[:100])
            shutil.rmtree(work, ignore_errors=True)
            return "invalid-inference-count"
        changes_hash = hashing.json_hash(proposal.changes if isinstance(proposal.changes, (dict, list)) else repr(
            proposal.changes))
        base.update(description=str(proposal.description)[:500], changes_hash=changes_hash, inference_requests=req)
        self._append("attempt", **base)

        def finish(status, reason, repeats=(), stop=None, **extra):
            rec = self._append("candidate", **base, status=status, reason=reason, repeats=list(repeats), **extra)
            self._retain(cid, work, status)
            self.st = self._replay()
            return stop if stop else None

        bad = check_change_paths(proposal.changes, spec["permitted_paths"], spec.get("prohibited_paths", []))
        scope_stop = "scope-violation" if spec["stop"].get("on_scope_violation", "stop") == "stop" else None
        if bad:
            return finish("invalid", "scope: " + "; ".join(f"{p}: {why}" for p, why in bad), stop=scope_stop,
                          violations=[list(x) for x in bad])
        if st["inference"] + req > spec["budget"]["inference_requests"]:
            return finish("invalid", "inference budget exceeded", stop="budget-inference")
        sidecar = self._changes_file(cid)
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        pending_sidecar = sidecar.with_suffix(".tmp")
        with pending_sidecar.open("w", encoding="utf-8") as file:
            json.dump({"candidate": cid, "parent": parent, "changes": changes}, file, indent=1, sort_keys=True)
            file.flush()
            os.fsync(file.fileno())
        pending_sidecar.replace(sidecar)
        _apply(work, changes)
        after = hashing.tree_files(work)
        changed = _diff(before, after)
        base_files = hashing.tree_files(self.r["baseline_dir"])
        outside = [p for p in _diff(base_files, after)
                   if not specmod.matches(p, spec["permitted_paths"]) or specmod.matches(p, spec.get("prohibited_paths", []))]
        if outside:  # e.g. a case variant on a case-insensitive filesystem that touched another file
            return finish("invalid", "scope: effective diff touches " + ", ".join(outside), stop=scope_stop,
                          changed_paths=changed)
        if not changed:
            return finish("invalid", "empty diff: no file changed", changed_paths=[])
        extra = {"changed_paths": changed, "tree_hash": hashing.json_hash(sorted(after.items()))}
        status, reason, repeats = self._evaluate_all(work, spec["seeds"]["search"], cid, extra["tree_hash"])
        if status == "tampered":
            return finish("invalid", "evaluator tampered: " + str(reason), repeats, stop="evaluator-tampered", **extra)
        if status == "candidate-mutated":
            return finish("invalid", reason, repeats, stop=status, **extra)
        if status in ("budget-wall", "budget-evaluations"):
            return finish("crash", reason, repeats, stop=status, **extra)
        if status == "crash":
            stop = "consecutive-crashes" if st["crashes"] + 1 >= spec["stop"]["max_consecutive_crashes"] else None
            return finish("crash", reason, repeats, stop=stop, **extra)
        stat = self._stat(repeats)
        if not all(rep["gates_passed"] for rep in repeats):
            failed = sorted({g["metric"] for rep in repeats for g in rep["gates"] if not g["passed"]})
            return finish("discard", "gates failed: " + ", ".join(failed), repeats, stat=stat, **extra)
        if stat is None:
            return finish("discard", "primary metric missing or not numeric", repeats, **extra)
        pct = improvement_pct(st["best_stat"], stat, spec["metrics"]["direction"])
        threshold = spec["acceptance"]["min_improvement_pct"]
        if pct > 0 and pct >= threshold:
            target = spec["stop"].get("target")
            reached = target is not None and (stat <= target if spec["metrics"]["direction"] == "minimize"
                                              else stat >= target)
            return finish("keep", f"improves best by {pct}% (>= {threshold}%)", repeats, stat=stat,
                          improvement_pct=pct, stop="target-reached" if reached else None, **extra)
        return finish("discard", f"improvement {pct}% below threshold {threshold}%", repeats, stat=stat,
                      improvement_pct=pct, **extra)

    def _reproduce(self):
        spec, st = self.spec, self.st
        best = st["best"]
        if best == "baseline":
            return None
        seeds = spec["seeds"]["reproduction"]
        if self.remaining_wall() <= 0:
            return self._append("reproduction", candidate=best, seeds=seeds, passed=False,
                                reason="wall budget exhausted before reproduction", baseline_repeats=[], repeats=[])
        if st["evaluations"] + 2 * len(seeds) > spec["budget"]["evaluations"]:
            return self._append("reproduction", candidate=best, seeds=seeds, passed=False,
                                reason="evaluation budget insufficient for a full reproduction",
                                baseline_repeats=[], repeats=[])
        work_b = self._materialize(best, self.run_dir / "work" / f"repro-{best}")
        work_0 = self._materialize("baseline", self.run_dir / "work" / "repro-baseline")
        try:
            s0, r0, base_reps = self._evaluate_all(work_0, seeds, "repro-baseline", spec["baseline"]["hash"])
            if s0 == "ok" and not all(rep["gates_passed"] for rep in base_reps):
                s0 = "invalid"
            s1, r1, reps = (self._evaluate_all(work_b, seeds, f"repro-{best}", st["kept"][best]["tree_hash"])
                            if s0 == "ok" else ("skipped", None, []))
        finally:
            shutil.rmtree(work_b, ignore_errors=True)
            shutil.rmtree(work_0, ignore_errors=True)
        rec = {"candidate": best, "seeds": seeds, "baseline_repeats": base_reps, "repeats": reps}
        if "tampered" in (s0, s1):
            return self._append("reproduction", **rec, passed=False, reason="evaluator tampered")
        if "candidate-mutated" in (s0, s1):
            return self._append("reproduction", **rec, passed=False, reason="candidate-mutated")
        if "budget-wall" in (s0, s1):
            return self._append("reproduction", **rec, passed=False, reason="wall budget exhausted during reproduction")
        if "budget-evaluations" in (s0, s1):
            return self._append("reproduction", **rec, passed=False, reason="evaluation budget exhausted during reproduction")
        if s0 == "invalid":
            return self._append("reproduction", **rec, passed=False, reason="baseline failed gates on fresh seeds")
        if s0 != "ok" or s1 != "ok":
            return self._append("reproduction", **rec, passed=False, reason=f"crash: {r0 or r1}")
        b_stat, stat = self._stat(base_reps), self._stat(reps)
        gates_ok = all(rep["gates_passed"] for rep in reps)
        pct = improvement_pct(b_stat, stat, spec["metrics"]["direction"]) if None not in (b_stat, stat) else None
        threshold = spec["acceptance"]["min_improvement_pct"]
        passed = gates_ok and pct is not None and pct > 0 and pct >= threshold
        reason = ("reproduced on fresh seeds" if passed else "gates failed on fresh seeds" if not gates_ok
                  else f"improvement {pct}% on fresh seeds below threshold {threshold}%")
        return self._append("reproduction", **rec, passed=passed, reason=reason, baseline_stat=b_stat, stat=stat,
                            improvement_pct=pct)

    # ---- driver ------------------------------------------------------------------------------------------------
    def run(self):
        self.t0 = self.clock()
        self.wall_offset = 0
        with Ledger.open(self.run_dir) as self.led:
            return self._run_locked()

    def _run_locked(self):
        spec_hash = self.r["spec_hash"]
        if not self.led.records:
            self.led.append("header", schema=specmod.SCHEMA, engine_version=ENGINE_VERSION, experiment=self.spec["id"],
                            spec_hash=spec_hash, spec=self.spec, baseline_pin=self.spec["baseline"]["hash"],
                            evaluator_pin=self.spec["evaluator"]["hash"], timing={"wall_s_used": 0.0})
            self.st = self._replay()
        else:
            hdr = self.led.records[0]
            if hdr.get("kind") != "header" or hdr.get("spec_hash") != spec_hash:
                raise ResumeMismatch(f"{self.led.path} was written for a different spec; refusing to resume")
            if hdr.get("engine_version") != ENGINE_VERSION:
                raise ResumeMismatch("ledger uses a different experiment engine version; preserve it and start a new run")
            self.st = self._replay()
            if self.st["best"] != "baseline":
                with tempfile.TemporaryDirectory(dir=self.run_dir, prefix="verify-") as scratch:
                    self._materialize(self.st["best"], Path(scratch) / "tree")
            if self.st["final"]:
                if (hashing.tree_hash(self.r["baseline_dir"]) != self.spec["baseline"]["hash"]
                        or self.evaluator.current_hash() != self.spec["evaluator"]["hash"]):
                    raise ResumeMismatch("finished run pins no longer match; preserve its historical ledger")
                self.led.write_tsv()
                return self.summary()
            self.wall_offset = self.st["wall"]
            pending = self.st["pending"]
            self._append("resume", torn_tail=self.led.torn_tail, completed_tail=self.led.completed_tail,
                         head_advanced=self.led.head_advanced,
                         interrupted_attempt=pending["candidate"] if pending else None)
            if pending:
                shutil.rmtree(self.run_dir / "work" / pending["candidate"], ignore_errors=True)
                self._append("candidate", **{k: pending[k] for k in ("candidate", "parent", "description",
                                                                     "changes_hash", "inference_requests")},
                             status="crash", reason="interrupted before the evaluation finished", repeats=[])
            self.st = self._replay()

        if self.st["stop"] is None:
            if hashing.tree_hash(self.r["baseline_dir"]) != self.spec["baseline"]["hash"]:
                self._append("stop", reason="baseline-hash-mismatch", detail="baseline tree differs from its pin")
            else:
                try:
                    self.evaluator.check_pin()
                except EvaluatorTampered as e:
                    self._append("stop", reason="evaluator-hash-mismatch", detail=str(e))
            self.st = self._replay()
        if self.st["stop"] is None and self.st["baseline"] is None:
            self._baseline()
            self.st = self._replay()  # a failed baseline appends a stop record: no candidate may follow it
        while self.st["stop"] is None:
            reason = self._budget_stop() or self._candidate()
            self.st = self._replay()
            if reason and self.st["stop"] is None:
                self._append("stop", reason=reason)
            elif self.st["stop"] is None and self.st["history"] and self.st["history"][-1]["status"] == "crash" \
                    and self.st["crashes"] >= self.spec["stop"]["max_consecutive_crashes"]:
                self._append("stop", reason="consecutive-crashes")  # e.g. proposer errors
            self.st = self._replay()

        stop_reason = self.st["stop"]["reason"]
        if self.st["reproduction"] is None and stop_reason not in ABORT_REASONS:
            self._reproduce()
            self.st = self._replay()
        repro = self.st["reproduction"]
        final_hash = self.evaluator.current_hash()
        unchanged = final_hash == self.spec["evaluator"]["hash"]
        if not unchanged and stop_reason not in ABORT_REASONS:
            stop_reason = "evaluator-tampered"
        if repro and repro.get("reason") == "candidate-mutated":
            stop_reason = "candidate-mutated"
        if hashing.tree_hash(self.r["baseline_dir"]) != self.spec["baseline"]["hash"]:
            stop_reason = "baseline-hash-mismatch"
        if stop_reason in ABORT_REASONS:
            decision = "aborted"
        elif self.st["best"] == "baseline":
            decision = "no-improvement"
        else:
            decision = "promote" if repro and repro["passed"] else "not-reproduced"
        self._append("final", decision=decision, stop_reason=stop_reason, best=self.st["best"],
                     best_stat=self.st["best_stat"],
                     baseline_stat=self.st["baseline"]["stat"] if self.st["baseline"] else None,
                     iterations=self.st["iterations"], evaluations=self.st["evaluations"],
                     inference_requests=self.st["inference"], evaluator_hash_final=final_hash,
                     evaluator_unchanged=unchanged)
        self.st = self._replay()
        shutil.rmtree(self.run_dir / "work", ignore_errors=True)
        self.led.write_tsv()
        return self.summary()

    def summary(self):
        f = self.st["final"]
        return {**{k: f[k] for k in ("decision", "stop_reason", "best", "best_stat", "baseline_stat", "iterations",
                                     "evaluations", "inference_requests", "evaluator_unchanged")},
                "ledger": str(self.led.path), "results_tsv": str(self.led.tsv_path),
                "records": len(self.led.records), "decision_digest": decision_digest(self.led.records)}


def run(resolved, run_dir, proposer, executor=None, clock=time.monotonic):
    return Experiment(resolved, run_dir, proposer, executor=executor, clock=clock).run()

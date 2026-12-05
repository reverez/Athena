"""Summarize observed physical I/O without confusing engine logical reads with disk bytes."""
import argparse
import json
import pathlib
import statistics
ROOT=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument("--run",required=True)
a=p.parse_args()
run=(ROOT/"experiments"/a.run).resolve()
if run.parent!=(ROOT/"experiments").resolve(): raise SystemExit("Invalid run")
rows=[json.loads(x) for x in (run/"physical-io-samples.jsonl").read_text(encoding="utf-8-sig").splitlines() if x.strip()]
if not rows: raise SystemExit("No samples")
def describe(k):
    values=[r[k] for r in rows]
    return {"min":min(values),"median":statistics.median(values),"max":max(values),"mean":statistics.mean(values)}
report={"sample_count":len(rows),"start":rows[0]["time"],"end":rows[-1]["time"],
        "physical_read_mib_s":describe("physicalReadMBs"),"physical_write_mib_s":describe("physicalWriteMBs"),
        "available_gib":describe("availableGiB"),"page_inputs_per_s":describe("pagesInputPerSec"),
        "page_outputs_per_s":describe("pagesOutputPerSec"),"engine_working_set_gib":describe("engineWorkingSetGiB"),
        "scope":"Brief system-wide formatted-counter sample, not whole-run totals or per-process SSD I/O; page input includes file-backed mappings and is not proof of pagefile usage."}
(run/"physical-io-summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report,indent=2))

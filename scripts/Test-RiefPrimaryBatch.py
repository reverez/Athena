"""Batch replay and selection regression tests; no inference engine required."""
import importlib.util
import json
import pathlib
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("batch",ROOT/"scripts"/"Resume-RiefPrimaryBatch.py")
batch=importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
PRIOR=ROOT/"experiments"/"gemma-verified-suite-20261203-192924"
class Batch(unittest.TestCase):
    def test_real_legacy_record(self):
        plan,jobs=batch.prepare(PRIOR,2)
        self.assertEqual(len(plan["pending_primary"]),6)
        self.assertEqual([x[0].task for x in jobs],["compose-1","compose-2"])
    def test_fresh_inputs(self):
        _,jobs=batch.prepare(PRIOR,3)
        for job,query,oracle,inputs,lang in jobs:
            self.assertEqual(len(inputs),721)
            self.assertEqual(len(set(inputs)),721)
            self.assertEqual(lang,"expression")
    def test_reject_modified_contract(self):
        self.mutate(lambda r:r["results"][0].update(prompt="changed"))
    def test_reject_modified_candidate(self):
        self.mutate(lambda r:r["results"][0]["attempts"][0].update(answer="def transform(x): return 0"))
    def test_reject_forged_score(self):
        self.mutate(lambda r:r["results"][0]["attempts"][0]["score"].update(passed=401,failed=0,**{"pass":True}))
    def mutate(self,fn):
        report=json.loads((PRIOR/"verified-suite.json").read_text())
        fn(report)
        with tempfile.TemporaryDirectory(dir=ROOT/"experiments") as td:
            p=pathlib.Path(td)
            (p/"verified-suite.json").write_text(json.dumps(report))
            with self.assertRaises(ValueError): batch.prepare(p,2)
if __name__=="__main__": unittest.main(verbosity=2)

"""Regression tests for revalidating specialist evidence before loading primary."""
import copy
import importlib.util
import json
import pathlib
import tempfile
import unittest
from repair_routing import Stage
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("resume",ROOT/"scripts"/"Resume-RiefPrimary.py")
resume=importlib.util.module_from_spec(spec)
spec.loader.exec_module(resume)
ORIGINAL=ROOT/"experiments"/"routed-20261203-193658-specialist"
class Replay(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((ORIGINAL/"verified-suite.json").read_text(encoding="utf-8"))
    def mutated(self,mutator):
        report=copy.deepcopy(self.report)
        mutator(report)
        with tempfile.TemporaryDirectory(dir=ROOT/"experiments") as temp:
            p=pathlib.Path(temp)
            (p/"verified-suite.json").write_text(json.dumps(report),encoding="utf-8")
            with self.assertRaises(ValueError): resume.replay(p)
    def test_real_failure(self):
        job,row,prompt,oracle,language,inputs=resume.replay(ORIGINAL)
        self.assertEqual(job.stage,Stage.PRIMARY)
        self.assertEqual(job.attempts,2)
        self.assertEqual(len(inputs),721)
        self.assertEqual(len(set(inputs)),721)
    def test_changed_source(self):
        self.mutated(lambda r:r["results"][0]["attempts"][0].update(answer="def transform(x): return 0"))
    def test_forged_score(self):
        self.mutated(lambda r:r["results"][0]["attempts"][0]["score"].update(passed=401,failed=0,**{"pass":True}))
    def test_wrong_seed(self):
        self.mutated(lambda r:r.update(seed=r["seed"]+1))
    def test_wrong_state(self):
        self.mutated(lambda r:r["results"][0].update(stage="accepted_benchmark"))
    def test_wrong_model(self):
        self.mutated(lambda r:r.update(model="unknown"))
if __name__=="__main__": unittest.main(verbosity=2)

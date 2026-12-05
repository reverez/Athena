"""Regression tests for routing transitions and replay of real reviewed results."""
import hashlib
import json
import pathlib
import tempfile
import unittest
from repair_routing import Job,Stage,submitted,reviewed,save
ROOT=pathlib.Path(__file__).resolve().parents[1]
FIRST=ROOT/"experiments"/"gemma-repair-suite-20261203-191935"
RETRY=ROOT/"experiments"/"gemma-repair-suite-20261203-192115"

def evidence(run,task):
    p=run/task
    candidate=(p/"candidate.py.txt").read_bytes()
    score=json.loads((p/"independent-score.json").read_text(encoding="utf-8"))
    return candidate,score

def submit(job,run,task,seconds):
    data,score=evidence(run,task)
    return reviewed(submitted(job,hashlib.sha256(data).hexdigest(),seconds),data,score)

class Routing(unittest.TestCase):
    def test_actual_passes(self):
        for task,seconds in (("interval",5.453),("topology",6.063)):
            self.assertEqual(submit(Job(task),FIRST,task,seconds).stage,Stage.ACCEPTED)
    def test_actual_retry(self):
        job=submit(Job("rolling"),FIRST,"rolling",2.937)
        self.assertEqual(job.stage,Stage.RETRY)
        job=submit(job,RETRY,"rolling",6.094)
        self.assertEqual(job.stage,Stage.ACCEPTED)
        self.assertAlmostEqual(job.request_seconds,9.031)
    def test_escalation(self):
        job=submit(Job("rolling"),FIRST,"rolling",2.937)
        job=submit(job,FIRST,"rolling",2.937)
        self.assertEqual(job.stage,Stage.PRIMARY)
        self.assertEqual(job.tier,"primary")
        job=submit(job,FIRST,"rolling",100)
        self.assertEqual(job.stage,Stage.STOPPED)
    def test_unreviewed(self):
        data,score=evidence(FIRST,"interval")
        job=submitted(Job("interval"),score["sha256"],5)
        self.assertEqual(job.stage,Stage.REVIEW)
        with self.assertRaises(ValueError): submitted(job,score["sha256"],5)
    def test_mutated_source(self):
        data,score=evidence(FIRST,"interval")
        job=submitted(Job("interval"),score["sha256"],5)
        with self.assertRaises(ValueError): reviewed(job,data+b"\n# changed",score)
    def test_wrong_task(self):
        data,score=evidence(FIRST,"interval")
        job=submitted(Job("rolling"),score["sha256"],5)
        with self.assertRaises(ValueError): reviewed(job,data,score)
    def test_bad_counts(self):
        data,score=evidence(FIRST,"interval")
        job=submitted(Job("interval"),score["sha256"],5)
        for changes in ({"checks":0},{"failed":1},{"pass":1},{"passed":True},{"passed":-1}):
            with self.assertRaises(ValueError): reviewed(job,data,dict(score,**changes))
    def test_bad_digest(self):
        with self.assertRaises(ValueError): submitted(Job("interval"),"x"*64,1)
    def test_terminal_stage(self):
        job=submit(Job("interval"),FIRST,"interval",5.453)
        with self.assertRaises(ValueError): submitted(job,"0"*64,1)
    def test_persist(self):
        job=submit(Job("rolling"),FIRST,"rolling",2.937)
        with tempfile.TemporaryDirectory(dir=ROOT/"experiments") as temp:
            p=pathlib.Path(temp)/"job.json"
            save(job,p)
            state=json.loads(p.read_text())
            self.assertEqual(state["stage"],"specialist_retry")
            self.assertEqual(state["attempts"],1)

if __name__=="__main__":
    unittest.main(verbosity=2)

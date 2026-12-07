"""Synthetic history declarations; actual native digest and delivery adapters."""
import copy
import json
import unittest

from scope_projection import CONTEXT, full_digest, project
from taskpack import PackError, pack_digest, sha
from test_task_receipt import fixture_receipt
from task_receipt import review_task_receipt


def fixture():
    pack, base, candidate, options, task = fixture_receipt()
    context = b"# Native inspect context\r\n"
    full = {**candidate, CONTEXT: context}
    history = {"status": "history_consistent_review_required",
               "inspect_status": "initial_transition_matched", "task_id": task["id"],
               "plan_sha256": "a"*64, "inspect_sha256": "b"*64,
               "candidate_sha256": full_digest(full), "attempts": 1,
               "settled_scoped_steps": ["implement"], "pending_scoped_steps": [],
               **{key: False for key in ("resume_authorized", "retry_authorized",
                                        "delivery_authorized", "task_state_authorized",
                                        "execution_authorized")}}
    args = dict(pack_options=options["pack_options"], history_report=history,
                expected_history_sha256=pack_digest(history), expected_task_id=task["id"],
                expected_plan_sha256="a"*64, expected_inspect_sha256="b"*64,
                context_bytes=context, expected_context_sha256=sha(context),
                expected_runtime_sha256=options["runtime_candidate_sha256"])
    return pack, base, full, args, options, task


class ProjectionTests(unittest.TestCase):
    def test_projection_into_actual_receipt_validator(self):
        p,b,f,args,options,t = fixture()
        result = project(p,b,f,dict(f),**args)
        self.assertFalse(result["delivery_authorized"])
        self.assertNotIn(CONTEXT, result["candidate"])
        self.assertEqual(result["candidate_inventory_sha256"],
                         options["expected_candidate_inventory_sha256"])
        raw = json.dumps(t).encode()
        report = review_task_receipt(p,b,result["candidate"],**options,
                                     task_raw=raw,task_pin=sha(raw))
        self.assertEqual(report["status"], "delivery_review_required")
        self.assertFalse(report["promotion_authorized"])

    def test_unknown_metadata_or_bytecode_rejected(self):
        p,b,f,args,_,_ = fixture()
        for path in (".hermeslab/extra.md", "__pycache__/x.pyc", "new.py"):
            changed = {**f,path:b"x"}
            with self.assertRaises(PackError):
                project(p,b,changed,changed,**args)

    def test_missing_or_modified_context_rejected(self):
        p,b,f,args,_,_ = fixture()
        for changed in ({k:v for k,v in f.items() if k != CONTEXT},
                        {**f,CONTEXT:b"tampered"}):
            with self.assertRaises(PackError):
                project(p,b,changed,changed,**args)

    def test_post_history_change_rejected(self):
        p,b,f,args,_,_ = fixture()
        changed = {**f,"docs/example.md":b"changed after review\n"}
        with self.assertRaisesRegex(PackError, "after history"):
            project(p,b,f,changed,**args)

    def test_history_bindings_and_attempts_rejected(self):
        for patch in ({"task_id":"other"}, {"plan_sha256":"c"*64},
                      {"inspect_sha256":"c"*64}, {"candidate_sha256":"c"*64},
                      {"attempts":True}, {"attempts":2},
                      {"pending_scoped_steps":["implement"]},
                      {"delivery_authorized":True}):
            p,b,f,args,_,_ = fixture()
            args["history_report"].update(patch)
            args["expected_history_sha256"] = pack_digest(args["history_report"])
            with self.assertRaises(PackError):
                project(p,b,f,f,**args)

    def test_coherent_history_with_out_of_scope_edit_rejected(self):
        p,b,f,args,_,_ = fixture()
        f["utils/helper.py"] = b"outside scope\n"
        args["history_report"]["candidate_sha256"] = full_digest(f)
        args["expected_history_sha256"] = pack_digest(args["history_report"])
        with self.assertRaisesRegex(PackError, "outside reviewed scope"):
            project(p,b,f,f,**args)

    def test_stale_history_and_native_digest_rejected(self):
        p,b,f,args,_,_ = fixture()
        for key in ("expected_history_sha256", "expected_runtime_sha256",
                    "expected_context_sha256"):
            with self.assertRaises(PackError):
                project(p,b,f,f,**(args | {key:"d"*64}))


if __name__ == "__main__":
    unittest.main()

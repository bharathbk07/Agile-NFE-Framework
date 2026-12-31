import tempfile,unittest,json,hashlib
from pathlib import Path
from agile_nfe.pipeline import demo_pipeline,validate,plan,run
from agile_nfe.gate import GateError
from agile_nfe.demo import demo,save

class PipelineTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.scope=dict(application="shop",environment="test",revision="build-1",workload="w")
        self.gate=dict(id="quality",kind="jmeter-gate",enabled=True,required=True,depends_on=[],policy="policy.json",receipt="run.json")
        self.profile=dict(schema_version="1",pipeline_id="test-pipeline",scope=self.scope,email_draft=False,stages=[self.gate])
    def test_missing_evidence_blocks_and_independent_stages_continue(self):
        self.profile["stages"].append({**self.gate,"id":"dependent","depends_on":["quality"]})
        path=self.root/"profile.json";save(path,self.profile)
        r=run(path,self.root/"out");self.assertEqual(r["status"],"blocked")
        self.assertEqual(r["stage_history"][1]["reason"],"Earlier dependency not satisfied")
    def test_reject_disabled_required_forward_dependency_reserved(self):
        for change in ({"enabled":False},{"depends_on":["later"]},{"id":"summary"},{"id":"CON"},{"id":"email"}):
            p={**self.profile,"stages":[{**self.gate,**change}]}
            with self.subTest(change=change),self.assertRaises(GateError):validate(p)
    def test_plan_never_reads_selected_artifacts(self):
        p=self.root/"profile.json";save(p,self.profile);r=plan(p)
        self.assertFalse(r["active_execution"]);self.assertFalse(r["release_authorized"])
    def test_traversal_blocks(self):
        self.gate["policy"]="../private.json";p=self.root/"profile.json";save(p,self.profile)
        r=run(p,self.root/"out");self.assertEqual(r["status"],"blocked");self.assertIn("safe relative",r["stage_history"][0]["reason"])
    def test_external_review_requires_matching_scope_and_fingerprint(self):
        p=self.root/"profile.json";artifact=self.root/"smoke.txt";artifact.write_text("synthetic smoke")
        record=dict(schema_version="1",scope=self.scope,status="pass",criterion_state="approved",decision_ref="reviewed synthetic",artifact=artifact.name,sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())
        save(self.root/"review.json",record);self.profile["stages"].insert(0,dict(id="preflight",kind="review",enabled=True,required=True,depends_on=[],record="review.json"));save(p,self.profile)
        self.assertEqual(run(p,self.root/"out")["stage_history"][0]["status"],"pass")
        artifact.write_text("changed");self.assertEqual(run(p,self.root/"second")["stage_history"][0]["status"],"blocked")
    def test_real_pipeline_demo_and_no_send(self):
        r=demo_pipeline(self.root/"demo")
        self.assertEqual(r["stage_statuses"],{"smoke-evidence":"pass","performance-gate":"fail","independent-insufficient":"blocked","dependent-retest":"blocked","optional-telemetry":"skipped"})
        self.assertFalse(r["email_sent"]);self.assertTrue((self.root/"demo/pipeline/email/email.eml").exists())
        self.assertTrue((self.root/"demo/pipeline/performance-gate/gate.json").exists())
    def test_pass_with_optional_skipped(self):
        fixture=self.root/"fixture";demo(fixture);scope=json.loads((fixture/"policy.json").read_text())["scope"]
        self.profile["scope"]=scope;self.gate.update(policy="fixture/policy.json",receipt="fixture/passing/run.json")
        self.profile["stages"].append(dict(id="telemetry",kind="datadog-review",enabled=False,required=False,depends_on=[]))
        p=self.root/"profile.json";save(p,self.profile)
        r=run(p,self.root/"result");self.assertEqual(r["status"],"pass");self.assertEqual(r["stage_history"][1]["status"],"skipped")

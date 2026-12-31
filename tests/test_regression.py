import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from agile_nfe.regression import compare,validate_regression_policy,write_report,render
from agile_nfe.gate import GateError,exit_code

class RegressionTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.context={key:"a"*64 for key in ("workload_sha256","test_plan_sha256","environment_sha256","data_sha256")}
        self.context.update(runner_version="5.6.3",measurement_selection="steady-window")
        self.baseline_scope=dict(application="shop",environment="test",revision="r1",workload="profile")
        self.candidate_scope={**self.baseline_scope,"revision":"r2"}
        self.spec=dict(id="errors",label="checkout",metric="error_rate_pct",mode="percentage_points",criterion_state="approved",decision_ref="approved-demo",max_increase=5,candidate_limit=60,min_samples=2)
        self.policy=dict(schema_version="1",baseline_scope=self.baseline_scope,candidate_scope=self.candidate_scope,comparison_context=self.context,checks=[self.spec])
        self.baseline=self.make("baseline",self.baseline_scope,1000,[100,200],[True,True])
        self.candidate=self.make("candidate",self.candidate_scope,3000,[120,250],[True,False])
    def make(self,name,scope,start,times,oks,**kw):
        folder=self.root/name;folder.mkdir(exist_ok=True);p=folder/"raw.jtl"
        with p.open("w",newline="",encoding="utf-8") as f:
            w=csv.writer(f);w.writerow(["timeStamp","elapsed","label","success","responseCode"])
            for i,(t,ok) in enumerate(zip(times,oks)):w.writerow([start+i,t,"checkout","true" if ok else "false","200"])
        r=dict(schema_version="1",format="jmeter-csv-raw",producer="native-jmeter",scope=scope,run_id=name,complete=True,runner_exit_code=0,window_start_ms=start,window_end_ms=start+1000,expected_rows=len(times),artifact=p.name,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),comparison_context=self.context)
        r.update(kw);path=folder/"run.json";path.write_text(json.dumps(r),encoding="utf-8");return path
    def check(self):return compare(self.policy,self.baseline,self.candidate)
    def test_regression_fails_even_absolute_passes(self):
        r=self.check();row=r["checks"][0];self.assertEqual(row["baseline_actual"],0);self.assertEqual(row["candidate_actual"],50);self.assertEqual(row["delta"],50)
        self.assertEqual(row["absolute_status"],"pass");self.assertEqual(row["regression_status"],"fail");self.assertEqual(exit_code(r),1)
    def test_unchanged_pass_and_improvement_does_not_override_absolute_failure(self):
        self.candidate=self.make("candidate",self.candidate_scope,3000,[100,200],[True,True])
        self.assertEqual(self.check()["status"],"pass")
        self.baseline=self.make("baseline",self.baseline_scope,1000,[100,200],[False,False])
        self.candidate=self.make("candidate",self.candidate_scope,3000,[100,200],[True,False])
        self.spec["candidate_limit"]=1
        row=self.check()["checks"][0];self.assertEqual(row["regression_status"],"pass");self.assertEqual(row["absolute_status"],"fail")
    def test_relative_p95_and_zero_baseline(self):
        self.spec.update(metric="p95_ms",mode="relative_pct",max_increase=20,candidate_limit=1000)
        row=self.check()["checks"][0];self.assertEqual(row["delta"],25);self.assertEqual(row["status"],"fail")
        self.baseline=self.make("baseline",self.baseline_scope,1000,[0,0],[True,True])
        row=self.check()["checks"][0];self.assertIsNone(row["delta"]);self.assertEqual(row["status"],"blocked")
        self.spec.update(mode="absolute_ms",max_increase=300)
        self.assertEqual(self.check()["status"],"pass")
    def test_proposed_and_insufficient(self):
        self.spec["criterion_state"]="proposed";self.assertEqual(self.check()["status"],"blocked")
        self.spec["criterion_state"]="approved";self.spec["min_samples"]=3;self.assertEqual(self.check()["status"],"blocked")
    def test_context_producer_and_overlap(self):
        for kw in ({"comparison_context":{**self.context,"workload_sha256":"b"*64}},{"producer":"local-http-fixture"},{"window_start_ms":1500}):
            with self.subTest(kw=kw):
                self.candidate=self.make("candidate",self.candidate_scope,3000,[120,250],[True,False],**kw)
                self.assertEqual(self.check()["status"],"blocked")
        r=json.loads(self.candidate.read_text());r.pop("comparison_context");self.candidate.write_text(json.dumps(r))
        self.assertEqual(self.check()["status"],"blocked")
    def test_reused_result_and_wrong_revision(self):
        self.candidate=self.make("candidate",self.candidate_scope,1000,[100,200],[True,True])
        self.assertEqual(self.check()["status"],"blocked")
        self.candidate=self.make("candidate",self.baseline_scope,3000,[120,250],[True,False])
        self.assertEqual(self.check()["status"],"blocked")
    def test_changed_result_blocks(self):
        (self.candidate.parent/"raw.jtl").write_text("changed");self.assertEqual(self.check()["status"],"blocked")
    def test_invalid_policy(self):
        self.spec["mode"]="relative_pct"
        with self.assertRaises(GateError):validate_regression_policy(self.policy)
        self.spec["mode"]="percentage_points";self.policy["candidate_scope"]["environment"]="other"
        with self.assertRaises(GateError):validate_regression_policy(self.policy)
    def test_exact_percentage_boundary(self):
        self.baseline=self.make("baseline",self.baseline_scope,1000,[100]*10,[False]+[True]*9)
        self.candidate=self.make("candidate",self.candidate_scope,3000,[100]*10,[False]*3+[True]*7)
        self.spec["max_increase"]=20;self.assertEqual(self.check()["status"],"pass")
    def test_cli_and_escaped_report(self):
        p=self.root/"policy.json";p.write_text(json.dumps(self.policy))
        result=subprocess.run([sys.executable,"-B","-m","agile_nfe","compare","--policy",str(p),"--baseline",str(self.baseline),"--candidate",str(self.candidate),"--output-dir",str(self.root/"report")],capture_output=True,encoding="utf-8",timeout=15)
        self.assertEqual(result.returncode,1,result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"],"fail")
        self.spec["label"]="<b>fake</b>";r=self.check();self.assertIn("&lt;b&gt;fake&lt;/b&gt;",render(r));self.assertNotIn("<b>fake</b>",render(r))
        with self.assertRaises(FileExistsError):write_report(self.root/"report",r)

    def test_insufficient_baseline_does_not_hide_candidate_absolute_failure(self):
        self.baseline=self.make("baseline",self.baseline_scope,1000,[100],[True])
        self.spec["candidate_limit"]=1
        row=self.check()["checks"][0];self.assertEqual(row["regression_status"],"blocked");self.assertEqual(row["absolute_status"],"fail");self.assertEqual(row["status"],"fail")

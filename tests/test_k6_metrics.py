import hashlib,json,tempfile,unittest
from pathlib import Path
from agile_nfe.k6_metrics import evaluate,create_receipt,METRIC_TYPES
from agile_nfe.gate import GateError,exit_code
from agile_nfe.report import render

class K6Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.scope=dict(application="demo",environment="test",revision="r1",workload="w1")
        self.selection=dict(scenario="default",name="checkout",method="GET",group="")
        self.check=dict(id="errors",selector=self.selection,metric="http_error_rate_pct",criterion_state="approved",decision_ref="fixture",limit=0,min_samples=2)
        self.policy=dict(schema_version="1",scope=self.scope,checks=[self.check])
        self.receipt=self.root/"run.json";self.metrics=self.root/"k6.json"
        self.rows=[]
        for m,(typ,contains) in METRIC_TYPES.items():self.rows.append(dict(type="Metric",metric=m,data=dict(name=m,type=typ,contains=contains)))
        for i,failed in ((1,False),(2,True)):
            tags={**self.selection,"status":"503" if failed else "200","expected_response":"false" if failed else "true","url":"https://private.invalid/value?secret=TOKEN"}
            for m,v in (("http_reqs",1),("http_req_failed",int(failed)),("http_req_duration",i*10.5)):
                self.rows.append(dict(type="Point",metric=m,data=dict(time=f"1970-01-01T00:00:0{i}.000+00:00",value=v,tags=dict(tags))))
        self.save()
    def save(self,**kw):
        self.metrics.write_text("\n".join(map(json.dumps,self.rows))+"\n",encoding="utf-8")
        self.meta=dict(schema_version="1",format="k6-json-points",producer="native-k6",scope=self.scope,run_id="fixture",runner_version="2.1.0",complete=True,runner_exit_code=0,window_start_ms=0,window_end_ms=4000,expected_requests=2)
        self.meta.update(kw)
        r={**self.meta,"artifact":"k6.json","sha256":hashlib.sha256(self.metrics.read_bytes()).hexdigest()};self.receipt.write_text(json.dumps(r))
    def gate(self):return evaluate(self.policy,self.receipt)
    def test_native_rate_and_p95(self):
        r=self.gate();self.assertEqual(r["status"],"fail");self.assertEqual(r["checks"][0]["actual"],50)
        self.check.update(metric="p95_http_duration_ms",limit=21);r=self.gate();self.assertEqual(r["status"],"pass");self.assertEqual(r["checks"][0]["actual"],21)
        self.assertNotIn("private.invalid",json.dumps(r))
    def test_incomplete_series_and_identity_mismatch(self):
        last=self.rows.pop();self.save();self.assertEqual(self.gate()["status"],"blocked")
        self.rows.append(last);self.rows[-1]["data"]["tags"]["name"]="other";self.save();self.assertEqual(self.gate()["status"],"blocked")
    def test_native_failure_and_count_digest_scope(self):
        for kw in ({"runner_exit_code":99},{"expected_requests":3},{"scope":{**self.scope,"revision":"other"}}):
            self.save(**kw);self.assertEqual(exit_code(self.gate()),2)
        self.save();self.metrics.write_text("changed");self.assertEqual(self.gate()["status"],"blocked")
    def test_unapproved_and_exact_selector(self):
        self.check["criterion_state"]="proposed";self.assertEqual(self.gate()["status"],"blocked")
        self.check["criterion_state"]="approved";self.check["selector"]={**self.selection,"scenario":"other"};r=self.gate();self.assertEqual(r["status"],"blocked");self.assertEqual(r["unselected_requests"],2)
    def test_failed_flag_and_aggregate_counter(self):
        self.rows[-2]["data"]["value"]=0;self.save();self.assertEqual(self.gate()["status"],"blocked")
        self.rows[-2]["data"]["value"]=1;self.rows[-3]["data"]["value"]=2;self.save();self.assertEqual(self.gate()["status"],"blocked")
    def test_timestamp_outside_window_and_duplicate_declaration(self):
        self.save(window_end_ms=1500);self.assertEqual(self.gate()["status"],"blocked")
        self.rows.insert(2,self.rows[0]);self.save();self.assertEqual(self.gate()["status"],"blocked")
    def test_receipt_and_render(self):
        p=self.root/"meta.json";p.write_text(json.dumps(self.meta));out=self.root/"fresh.json"
        create_receipt(p,self.metrics,out);self.assertEqual(evaluate(self.policy,out)["status"],"fail")
        with self.assertRaises(GateError):create_receipt(p,self.metrics,out)
        self.check["selector"]={**self.selection,"name":"<b>private</b>"}
        self.assertIn("&lt;b&gt;private&lt;/b&gt;",render(self.gate()))

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from agile_nfe.gate import evaluate,exit_code,validate_policy,GateError,read_json,create_receipt
from agile_nfe.report import render,write_report
from agile_nfe.demo import demo

class GateTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
        self.scope={"application":"shop","environment":"test","revision":"build-1","workload":"closed-5"}
        self.check={"id":"errors","label":"checkout","metric":"error_rate_pct","criterion_state":"approved","decision_ref":"synthetic-test-policy","limit":0,"min_samples":2}
        self.policy={"schema_version":"1","scope":dict(self.scope),"checks":[self.check]}
        self.receipt=self.root/"run.json"
        self.make([["1000","100","checkout","true","200"],["1001","300","checkout","true","200"]])
    def make(self,rows,header=None,**updates):
        path=self.root/"test.jtl"
        with path.open("w",newline="",encoding="utf-8") as f:
            writer=csv.writer(f);writer.writerow(header or ["timeStamp","elapsed","label","success","responseCode"]);writer.writerows(rows)
        receipt=dict(schema_version="1",format="jmeter-csv-raw",producer="local-http-fixture",scope=self.scope,run_id="synthetic",complete=True,runner_exit_code=0,window_start_ms=900,window_end_ms=10000,expected_rows=len(rows),artifact=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        receipt.update(updates);self.receipt.write_text(json.dumps(receipt),encoding="utf-8")
    def run_gate(self):
        return evaluate(self.policy,self.receipt)
    def test_pass(self):
        r=self.run_gate();self.assertEqual(r["status"],"pass");self.assertEqual(exit_code(r),0);self.assertFalse(r["release_authorized"]);self.assertEqual(r["checks"][0]["actual"],0)
        self.assertEqual(len(r["policy_sha256"]),64);self.assertEqual(len(r["evidence_sha256"]),64)
    def test_business_assertion_http_200_still_fails(self):
        self.make([["1000","100","checkout","false","200"],["1001","300","checkout","true","200"]])
        r=self.run_gate();self.assertEqual(r["status"],"fail");self.assertEqual(exit_code(r),1);self.assertEqual(r["checks"][0]["actual"],50)
    def test_p95_nearest_rank_includes_failed_samples(self):
        self.check.update(metric="p95_ms",limit=300)
        self.assertEqual(self.run_gate()["checks"][0]["actual"],300)
        self.check["limit"]=299;self.assertEqual(self.run_gate()["status"],"fail")
    def test_unknown_and_proposed_targets_block(self):
        self.check.update(criterion_state="unknown",limit=None)
        r=self.run_gate();self.assertEqual(r["status"],"blocked");self.assertEqual(r["checks"][0]["actual"],0)
        self.check.update(criterion_state="proposed",limit=0);self.assertEqual(exit_code(self.run_gate()),2)
    def test_wrong_revision_and_incomplete_or_failed_runner(self):
        for kwargs in ({"scope":{**self.scope,"revision":"other"}},{"complete":False},{"runner_exit_code":1}):
            self.make([["1000","100","checkout","true","200"]],**kwargs)
            with self.subTest(kwargs=kwargs):self.assertEqual(self.run_gate()["status"],"blocked")
    def test_missing_insufficient_and_unselected_samples(self):
        self.make([["1000","100","checkout","true","200"],["1001","100","other","true","200"]])
        r=self.run_gate();self.assertEqual(r["status"],"blocked");self.assertEqual(r["unselected_row_count"],1)
        self.receipt.unlink();self.assertEqual(self.run_gate()["status"],"blocked")
    def test_count_and_digest_mismatch(self):
        self.make([["1000","100","checkout","true","200"]],expected_rows=2);self.assertEqual(self.run_gate()["status"],"blocked")
        self.make([["1000","100","checkout","true","200"]]);(self.root/"test.jtl").write_text("changed")
        self.assertEqual(self.run_gate()["status"],"blocked")
    def test_outside_scope_and_aggregated_rows(self):
        self.make([["1000","100","checkout","true","200"]],artifact="../test.jtl");self.assertEqual(self.run_gate()["status"],"blocked")
        self.make([["9999","100","checkout","true","200"]]);self.assertEqual(self.run_gate()["status"],"blocked")
        self.make([["1000","100","checkout","true","200","2"]],header=["timeStamp","elapsed","label","success","responseCode","SampleCount"]);self.assertEqual(self.run_gate()["status"],"blocked")
    def test_malformed_csv_and_duplicate_headers(self):
        self.make([["1000","100","checkout","maybe","200"]]);self.assertEqual(self.run_gate()["status"],"blocked")
        self.make([["1000","100","checkout","true","200","checkout"]],header=["timeStamp","elapsed","label","success","responseCode","label"]);self.assertEqual(self.run_gate()["status"],"blocked")
        self.make([["1000","100","checkout","true"]]);self.assertEqual(self.run_gate()["status"],"blocked")
    def test_invalid_policy_fails_closed(self):
        self.check["limit"]=float("nan")
        with self.assertRaises(GateError):validate_policy(self.policy)
        self.check["limit"]=0;self.check["decision_ref"]=None
        with self.assertRaises(GateError):validate_policy(self.policy)
        self.check["decision_ref"]="synthetic";self.policy["checks"].append(dict(self.check))
        with self.assertRaises(GateError):validate_policy(self.policy)
    def test_duplicate_json_key(self):
        p=self.root/"invalid.json";p.write_text('{"a":1,"a":2}')
        with self.assertRaises(GateError):read_json(p)
    def test_html_escaping_and_no_overwrite(self):
        self.check["label"]="<b>synthetic</b>";r=self.run_gate()
        self.assertNotIn("<b>synthetic</b>",render(r));self.assertIn("&lt;b&gt;synthetic&lt;/b&gt;",render(r))
        target=self.root/"report";write_report(target,r)
        with self.assertRaises(FileExistsError):write_report(target,r)
    def test_fail_takes_priority_over_blocked(self):
        self.make([["1000","100","checkout","false","200"],["1001","300","checkout","true","200"]])
        self.policy["checks"].append({**self.check,"id":"missing","label":"missing"})
        self.assertEqual(self.run_gate()["status"],"fail")
    def test_actual_loopback_demo_and_cli_exit_codes(self):
        path=self.root/"demo";r=demo(path)
        self.assertEqual(r["total_requests"],11);self.assertEqual(r["results"]["failing"]["error_rate_pct"],20)
        for name,code in (("passing",0),("failing",1),("insufficient",2)):
            proc=subprocess.run([sys.executable,"-B","-m","agile_nfe","gate","--policy",str(path/"policy.json"),"--receipt",str(path/name/"run.json")],capture_output=True,encoding="utf-8",timeout=15)
            self.assertEqual(proc.returncode,code,proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"],r["results"][name]["status"])

    def test_receipt_validation_and_no_overwrite(self):
        original=json.loads(self.receipt.read_text());metadata={k:v for k,v in original.items() if k not in ("artifact","sha256")}
        meta=self.root/"metadata.json";meta.write_text(json.dumps(metadata))
        output=self.root/"new-run.json"
        r=create_receipt(meta,self.root/"test.jtl",output)
        self.assertTrue(r["receipt_created"]);self.assertEqual(evaluate(self.policy,output)["status"],"pass")
        with self.assertRaises(GateError):create_receipt(meta,self.root/"test.jtl",output)
        metadata["expected_rows"]=3;meta.write_text(json.dumps(metadata))
        with self.assertRaises(GateError):create_receipt(meta,self.root/"test.jtl",self.root/"bad.json")
        self.assertFalse((self.root/"bad.json").exists())

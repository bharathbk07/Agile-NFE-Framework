import hashlib,json,tempfile,unittest
from pathlib import Path
from agile_nfe.datadog_review import review

class DatadogReviewTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);self.meta=self.root/"meta.json";self.query=self.root/"query.json";self.response=self.root/"response.json"
        self.q={"data":{"type":"timeseries_request","attributes":{"from":1000,"to":3999,"interval":1000,"queries":[{"data_source":"metrics","name":"a","query":"avg:example.cpu{test_run_id:demo} by {test_run_id}"}],"formulas":[{"formula":"a"}]}}}
        self.r={"data":{"type":"timeseries_response","attributes":{"times":[1000,2000,3000],"series":[{"query_index":0,"group_tags":["test_run_id:demo"],"unit":[{"name":"percent","scale_factor":1},None]}],"values":[[25,50,75]]}}}
        self.save()
    def save(self):
        self.query.write_text(json.dumps(self.q),encoding="utf-8");self.response.write_text(json.dumps(self.r),encoding="utf-8")
        m=dict(schema_version="1",scope=dict(application="demo",environment="test",revision="r1",workload="w1"),run_id="demo",query_sha256=hashlib.sha256(self.query.read_bytes()).hexdigest(),response_sha256=hashlib.sha256(self.response.read_bytes()).hexdigest(),window_start_ms=1000,window_end_ms=3999,interval_ms=1000,first_point_ms=1000,expected_points=3,group_tags=["test_run_id:demo"],unit_name="percent",unit_scale=1)
        self.meta.write_text(json.dumps(m))
    def go(self):return review(self.meta,self.query,self.response)
    def test_valid_review_not_gate(self):
        r=self.go();self.assertEqual(r["status"],"observed");self.assertEqual(r["average"],50);self.assertFalse(r["release_authorized"])
    def test_null_points_block_not_zero(self):
        self.r["data"]["attributes"]["values"][0][1]=None;self.save();r=self.go();self.assertEqual(r["status"],"blocked");self.assertIsNone(r["average"])
    def test_run_tag_or_unit_mismatch(self):
        series=self.r["data"]["attributes"]["series"][0];series["group_tags"]=["test_run_id:other"];self.save();self.assertEqual(self.go()["status"],"blocked")
        series["group_tags"]=["test_run_id:demo"];series["unit"][0]["scale_factor"]=100;self.save();self.assertEqual(self.go()["status"],"blocked")
    def test_rollup_missing_points_and_digest(self):
        self.r["data"]["attributes"]["times"]=[1000,3000,4000];self.save();self.assertEqual(self.go()["status"],"blocked")
        self.response.write_text("changed");self.assertEqual(self.go()["status"],"blocked")
    def test_error_payload_and_ambiguous_formula(self):
        self.r["errors"]=["forbidden"];self.save();self.assertEqual(self.go()["status"],"blocked")
        self.r.pop("errors");self.q["data"]["attributes"]["formulas"]=[{"formula":"a*100"}];self.save();self.assertEqual(self.go()["status"],"blocked")

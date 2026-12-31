import json,tempfile,unittest
from pathlib import Path
from email import policy
from email.parser import BytesParser
from agile_nfe.demo import demo
from agile_nfe.email_draft import generate,prepare
from agile_nfe.gate import GateError

class EmailDraftTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.scope=dict(application="shop",environment="staging",revision="build-1",workload="profile")
        self.row=dict(id="errors",label="<img onerror=alert(1)>",metric="error_rate_pct",status="fail",actual=20,limit=0,reason="Threshold exceeded")
        self.r=dict(schema_version="1",scope=self.scope,checks=[self.row],status="fail",release_authorized=False)
        self.input=self.root/"gate.json";self.save()
    def save(self):self.input.write_text(json.dumps(self.r),encoding="utf-8")
    def test_html_escaped_and_no_recipients_multipart(self):
        out=self.root/"email";r=generate(self.input,out);self.assertFalse(r["sent"]);self.assertIn("FAIL",r["subject"])
        html=(out/"email.html").read_text();self.assertNotIn("<img onerror=",html);self.assertIn("&lt;img onerror=",html)
        parsed=BytesParser(policy=policy.default).parsebytes((out/"email.eml").read_bytes())
        self.assertNotIn("To",parsed);self.assertNotIn("From",parsed);self.assertTrue(parsed.is_multipart());self.assertEqual(len(list(parsed.iter_parts())),2)
        with self.assertRaises(FileExistsError):generate(self.input,out)
    def test_inconsistent_state_and_release_claim_rejected(self):
        self.r["status"]="pass";self.save()
        with self.assertRaises(GateError):prepare(self.input)
        self.r["status"]="fail";self.r["release_authorized"]=True;self.save()
        with self.assertRaises(GateError):prepare(self.input)
    def test_subject_header_injection_rejected(self):
        self.scope["application"]="app\nBcc: other@example.invalid";self.save()
        with self.assertRaises(GateError):prepare(self.input)
    def test_actual_three_demo_reports(self):
        d=self.root/"demo";demo(d)
        for case,status in [("passing","PASS"),("failing","FAIL"),("insufficient","BLOCKED")]:
            r=generate(d/case/"report/gate.json",self.root/case)
            self.assertIn(status,r["subject"]);self.assertFalse(r["sent"])

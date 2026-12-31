"""Bounded isolated localhost fixture; JTL-compatible CSV, not a native JMeter run."""
import csv
import hashlib
import http.client
import json
import time
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from .gate import evaluate,exit_code
from .report import write_report

def save(path,obj):
    path.write_text(json.dumps(obj,indent=2)+"\n",encoding="utf-8")

def demo(output):
    output=Path(output);output.mkdir(exist_ok=False)
    scope={"application":"synthetic-shop","environment":"loopback-fixture","revision":"demo-1","workload":"five-sequential-requests"}
    policy={"schema_version":"1","scope":scope,"checks":[{"id":"checkout-error-rate","label":"checkout","metric":"error_rate_pct","criterion_state":"approved","decision_ref":"synthetic demonstration criterion only","limit":0,"min_samples":5}]}
    save(output/"policy.json",policy)
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            code=200 if self.path=="/healthy" else 503
            self.send_response(code);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(b'{"fixture":true}')
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    results={}
    try:
        for name,paths in (("passing",["/healthy"]*5),("failing",["/healthy"]*4+["/failure"]),("insufficient",["/healthy"])):
            folder=output/name;folder.mkdir();rows=[];begin=time.time_ns()//1_000_000
            for path in paths:
                connection=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                stamp=time.time_ns()//1_000_000;start=time.monotonic_ns()
                try:
                    connection.request("GET",path);reply=connection.getresponse();reply.read();code=reply.status
                finally:connection.close()
                elapsed=(time.monotonic_ns()-start)//1_000_000
                rows.append([stamp,elapsed,"checkout","true" if code==200 else "false",code])
            end=max(time.time_ns()//1_000_000+1,begin+1,max(r[0]+r[1] for r in rows))
            path=folder/"samples.jtl"
            with path.open("w",encoding="utf-8",newline="") as f:
                writer=csv.writer(f);writer.writerow(["timeStamp","elapsed","label","success","responseCode"]);writer.writerows(rows)
            receipt={"schema_version":"1","format":"jmeter-csv-raw","producer":"local-http-fixture","scope":scope,"run_id":"demo-"+name,"complete":True,"runner_exit_code":0,"window_start_ms":int(begin),"window_end_ms":int(end),"expected_rows":len(rows),"artifact":path.name,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
            save(folder/"run.json",receipt);result=evaluate(policy,folder/"run.json");write_report(folder/"report",result)
            results[name]={"status":result["status"],"exit_code":exit_code(result),"samples":len(rows),"error_rate_pct":result["checks"][0]["actual"],"report":name+"/report/gate.html"}
    finally:
        server.shutdown();server.server_close();worker.join(timeout=3)
    summary={"scope":"actual sequential HTTP requests to owned localhost fixture; raw JTL-compatible format, not a native JMeter run","total_requests":11,"results":results,"release_authorized":False}
    if [results[x]["status"] for x in ("passing","failing","insufficient")]!=["pass","fail","blocked"]:raise RuntimeError("Demo outcomes diverged")
    save(output/"summary.json",summary);return summary

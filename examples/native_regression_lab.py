"""Three actual isolated native JMeter revisions, same plan and comparable fixture."""
import argparse
import hashlib
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agile_nfe.demo import save
from agile_nfe.gate import create_receipt,exit_code
from agile_nfe.regression import compare,write_report
from native_jmeter_lab import test_plan,require_exact_jmeter

def sha(data):return hashlib.sha256(data).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--jmeter-home",required=True,type=Path);p.add_argument("--java",required=True,type=Path);p.add_argument("--output-dir",required=True,type=Path);a=p.parse_args()
    jm=a.jmeter_home.resolve();java=a.java.resolve();out=a.output_dir.resolve();out.mkdir(exist_ok=False);home=out/"java-home";home.mkdir()
    jar=jm/"bin/ApacheJMeter.jar"
    if not jar.is_file() or not java.is_file():raise RuntimeError("Missing selected native runner")
    require_exact_jmeter(java,jm,home)
    state={"name":"baseline","count":0}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path!="/checkout":self.send_error(404);return
            state["count"]+=1;code=503 if state["name"]=="regression" and state["count"]==5 else 200
            self.send_response(code);self.end_headers();self.wfile.write(b"fixture")
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler);worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        plan=out/"same-plan.jmx";plan.write_text(test_plan(server.server_port,"/checkout"),encoding="utf-8")
        context={"workload_sha256":sha(b"one user five requests"),"test_plan_sha256":sha(plan.read_bytes()),"environment_sha256":sha(b"owned-loopback-same-process"),"data_sha256":sha(b"same-no-payload-fixture"),"runner_version":"5.6.3","measurement_selection":"all-five-fixture-requests"}
        common={"application":"synthetic-shop","environment":"loopback-fixture","workload":"five-sequential-requests"}
        scopes={name:{**common,"revision":"demo-"+name} for name in ("baseline","unchanged","regression")}
        receipts={}
        argv0=[str(java),"-Djava.awt.headless=true",f"-Duser.home={home}","-jar",str(jar),"-d",str(jm),"-n","-t",str(plan)]
        opts=["-Jjmeter.save.saveservice.output_format=csv","-Jjmeter.save.saveservice.print_field_names=true","-Jjmeter.save.saveservice.timestamp_format=ms","-Jsampleresult.timestamp.start=true","-Jjmeter.save.saveservice.time=true","-Jjmeter.save.saveservice.label=true","-Jjmeter.save.saveservice.response_code=true","-Jjmeter.save.saveservice.successful=true","-Jjmeter.save.saveservice.url=false"]
        for name in scopes:
            state.update(name=name,count=0);folder=out/name;folder.mkdir();jtl=folder/"samples.jtl";start=time.time_ns()//1_000_000
            proc=subprocess.run(argv0+["-l",str(jtl),"-j",str(folder/"jmeter.log")]+opts,cwd=folder,capture_output=True,encoding="utf-8",timeout=60)
            end=time.time_ns()//1_000_000+1
            (folder/"stdout.log").write_text(proc.stdout,encoding="utf-8");(folder/"stderr.log").write_text(proc.stderr,encoding="utf-8")
            if proc.returncode or state["count"]!=5:raise RuntimeError("Native execution failed or sample count differs")
            metadata={"schema_version":"1","format":"jmeter-csv-raw","producer":"native-jmeter","scope":scopes[name],"run_id":"native-"+name,"complete":True,"runner_exit_code":proc.returncode,"window_start_ms":int(start),"window_end_ms":int(end),"expected_rows":5,"comparison_context":context}
            save(folder/"execution.json",metadata);receipt=folder/"run.json";create_receipt(folder/"execution.json",jtl,receipt);receipts[name]=receipt
        results={}
        for name in ("unchanged","regression"):
            policy={"schema_version":"1","baseline_scope":scopes["baseline"],"candidate_scope":scopes[name],"comparison_context":context,"checks":[{"id":"checkout-errors","label":"checkout","metric":"error_rate_pct","mode":"percentage_points","criterion_state":"approved","decision_ref":"synthetic regression demo only","max_increase":5,"candidate_limit":25,"min_samples":5}]}
            save(out/name/"regression-policy.json",policy);r=compare(policy,receipts["baseline"],receipts[name]);write_report(out/name/"comparison",r);row=r["checks"][0]
            results[name]={"status":r["status"],"exit_code":exit_code(r),"baseline_error_pct":row["baseline_actual"],"candidate_error_pct":row["candidate_actual"],"delta_percentage_points":row["delta"],"absolute_status":row["absolute_status"],"regression_status":row["regression_status"],"baseline_samples":row["baseline_samples"],"candidate_samples":row["candidate_samples"]}
        if results["unchanged"]["status"]!="pass" or results["regression"]["status"]!="fail" or results["regression"]["absolute_status"]!="pass":raise RuntimeError("Unexpected regression outcomes")
        summary={"scope":"actual native JMeter 5.6.3 on owned loopback fixture, same exact plan and synthetic comparison context; five requests per revision","native_requests":15,"all_native_exit_codes":0,"results":results,"release_authorized":False}
        save(out/"summary.json",summary);print(json.dumps(summary,indent=2))
    finally:server.shutdown();server.server_close();worker.join(timeout=3)
if __name__=="__main__":main()

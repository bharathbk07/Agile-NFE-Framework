"""Real k6 2.1.0 JSON point qualification on owned localhost, not a load benchmark."""
import argparse,os,json,re,subprocess,sys,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agile_nfe.demo import save
from agile_nfe.k6_metrics import create_receipt,evaluate
from agile_nfe.report import write_report
from agile_nfe.gate import exit_code

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--k6",type=Path,required=True);p.add_argument("--output-dir",type=Path,required=True);a=p.parse_args()
    k6=a.k6.resolve();out=a.output_dir.resolve();out.mkdir(exist_ok=False)
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("K6_") and k.upper() not in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY"}}
    env["NO_PROXY"]="127.0.0.1";env["K6_NO_USAGE_REPORT"]="true"
    version=subprocess.run([str(k6),"version"],env=env,capture_output=True,encoding="utf-8",timeout=10,check=True).stdout
    if not re.match(r"k6 v2\.1\.0\b",version):raise RuntimeError("Qualification fixture requires k6 v2.1.0")
    state={"name":"passing","count":0}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path!="/checkout":self.send_error(404);return
            state["count"]+=1;self.send_response(503 if state["name"]=="failing" and state["count"]==5 else 200);self.end_headers();self.wfile.write(b"fixture")
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler);worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    scope=dict(application="synthetic-shop",environment="loopback-fixture",revision="k6-demo-1",workload="five-sequential-requests")
    key=dict(scenario="default",name="checkout",method="GET",group="")
    policy=dict(schema_version="1",scope=scope,checks=[dict(id="checkout-http-errors",selector=key,metric="http_error_rate_pct",criterion_state="approved",limit=0,decision_ref="synthetic demonstration only",min_samples=5),dict(id="checkout-http-p95",selector=key,metric="p95_http_duration_ms",criterion_state="approved",limit=5000,decision_ref="synthetic demonstration only",min_samples=5)])
    save(out/"policy.json",policy);res={}
    try:
        for name,count in (("passing",5),("failing",5),("insufficient",1)):
            state.update(name=name,count=0);folder=out/name;folder.mkdir();js=folder/"script.js";metrics=folder/"points.json"
            js.write_text("import http from 'k6/http'; export const options={vus:1,iterations:"+str(count)+"}; export default function(){http.get('http://127.0.0.1:"+str(server.server_port)+"/checkout',{tags:{name:'checkout'},redirects:0,timeout:'3s'});}",encoding="utf-8")
            begin=time.time_ns()//1_000_000
            proc=subprocess.run([str(k6),"run","--quiet","--no-usage-report","--out","json="+str(metrics),str(js)],cwd=folder,env=env,capture_output=True,encoding="utf-8",timeout=30)
            end=time.time_ns()//1_000_000+1
            (folder/"stdout.log").write_text(proc.stdout,encoding="utf-8");(folder/"stderr.log").write_text(proc.stderr,encoding="utf-8")
            if proc.returncode or state["count"]!=count:raise RuntimeError("Native k6 fixture did not complete expected request count")
            metadata=dict(schema_version="1",format="k6-json-points",producer="native-k6",scope=scope,run_id="k6-"+name,runner_version="2.1.0",complete=True,runner_exit_code=proc.returncode,window_start_ms=int(begin),window_end_ms=int(end),expected_requests=count)
            save(folder/"execution.json",metadata);receipt=folder/"run.json";create_receipt(folder/"execution.json",metrics,receipt)
            r=evaluate(policy,receipt);write_report(folder/"report",r)
            res[name]=dict(status=r["status"],exit_code=exit_code(r),native_exit_code=proc.returncode,requests=count,error_rate_pct=r["checks"][0]["actual"],p95_ms=r["checks"][1]["actual"])
    finally:server.shutdown();server.server_close();worker.join(timeout=3)
    if [res[x]["status"] for x in ("passing","failing","insufficient")]!=["pass","fail","blocked"]:raise RuntimeError("Unexpected fixture outcomes")
    summary={"scope":"k6 2.1.0 actual native JSON output, owned loopback fixture, sequential request counts independently observed by server","total_requests":11,"results":res,"release_authorized":False}
    save(out/"summary.json",summary);print(json.dumps(summary,indent=2))
if __name__=="__main__":main()

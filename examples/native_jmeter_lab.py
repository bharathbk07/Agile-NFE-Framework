"""Opt-in native JMeter 5.6.3 qualification of an owned loopback fixture only."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from xml.sax.saxutils import escape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agile_nfe.gate import evaluate,exit_code,create_receipt
from agile_nfe.report import write_report
from agile_nfe.demo import save

def require_exact_jmeter(java,jm,home):
    proc=subprocess.run([str(java),"-Djava.awt.headless=true",f"-Duser.home={home}","-jar",str(jm/"bin/ApacheJMeter.jar"),"-d",str(jm),"-v"],cwd=home,capture_output=True,encoding="utf-8",timeout=30)
    if proc.returncode or not any(line.rstrip().endswith(" 5.6.3") for line in proc.stdout.splitlines()):
        raise RuntimeError("This qualification fixture requires native JMeter 5.6.3")

def test_plan(port,path):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">
<hashTree><TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="Isolated qualification" enabled="true">
<elementProp name="TestPlan.user_defined_variables" elementType="Arguments" guiclass="ArgumentsPanel" testclass="Arguments" testname="Variables"><collectionProp name="Arguments.arguments"/></elementProp>
<boolProp name="TestPlan.functional_mode">false</boolProp></TestPlan><hashTree>
<ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="Five sequential requests" enabled="true">
<stringProp name="ThreadGroup.on_sample_error">continue</stringProp>
<elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController" testname="Loop" enabled="true">
<boolProp name="LoopController.continue_forever">false</boolProp><stringProp name="LoopController.loops">5</stringProp></elementProp>
<stringProp name="ThreadGroup.num_threads">1</stringProp><stringProp name="ThreadGroup.ramp_time">1</stringProp>
<boolProp name="ThreadGroup.scheduler">false</boolProp></ThreadGroup><hashTree>
<HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" testname="checkout" enabled="true">
<elementProp name="HTTPsampler.Arguments" elementType="Arguments"><collectionProp name="Arguments.arguments"/></elementProp>
<stringProp name="HTTPSampler.domain">127.0.0.1</stringProp><stringProp name="HTTPSampler.port">{port}</stringProp>
<stringProp name="HTTPSampler.protocol">http</stringProp><stringProp name="HTTPSampler.path">{escape(path)}</stringProp>
<stringProp name="HTTPSampler.method">GET</stringProp><boolProp name="HTTPSampler.follow_redirects">false</boolProp>
<boolProp name="HTTPSampler.auto_redirects">false</boolProp><stringProp name="HTTPSampler.connect_timeout">3000</stringProp>
<stringProp name="HTTPSampler.response_timeout">3000</stringProp></HTTPSamplerProxy><hashTree/>
</hashTree></hashTree></hashTree></jmeterTestPlan>'''

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--jmeter-home",type=Path,required=True);p.add_argument("--java",type=Path,required=True);p.add_argument("--output-dir",type=Path,required=True)
    a=p.parse_args();jm=a.jmeter_home.resolve();java=a.java.resolve();out=a.output_dir.resolve();out.mkdir(exist_ok=False)
    jar=jm/"bin/ApacheJMeter.jar"
    if not jar.is_file() or not java.is_file():raise RuntimeError("Select an existing JMeter and Java install")
    home=out/"java-home";home.mkdir()
    require_exact_jmeter(java,jm,home)
    scope={"application":"synthetic-shop","environment":"loopback-fixture","revision":"native-demo-1","workload":"five-sequential-requests"}
    policy={"schema_version":"1","scope":scope,"checks":[{"id":"checkout-errors","label":"checkout","metric":"error_rate_pct","criterion_state":"approved","limit":0,"min_samples":5,"decision_ref":"synthetic native qualification only"}]}
    save(out/"policy.json",policy);counts={"passing":0,"failing":0}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            name=self.path.removeprefix("/")
            if name not in counts:self.send_error(404);return
            counts[name]+=1;code=503 if name=="failing" and counts[name]==5 else 200
            self.send_response(code);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(b'{"fixture":true}')
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler);worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    results={}
    try:
        for name in counts:
            folder=out/name;folder.mkdir()
            plan=folder/"plan.jmx";plan.write_text(test_plan(server.server_port,"/"+name),encoding="utf-8")
            jtl=folder/"samples.jtl"
            argv=[str(java),"-Djava.awt.headless=true",f"-Duser.home={home}","-jar",str(jar),"-d",str(jm),"-n","-t",str(plan),"-l",str(jtl),"-j",str(folder/"jmeter.log"),"-Jjmeter.save.saveservice.output_format=csv","-Jjmeter.save.saveservice.print_field_names=true","-Jjmeter.save.saveservice.timestamp_format=ms","-Jsampleresult.timestamp.start=true","-Jjmeter.save.saveservice.time=true","-Jjmeter.save.saveservice.label=true","-Jjmeter.save.saveservice.response_code=true","-Jjmeter.save.saveservice.successful=true","-Jjmeter.save.saveservice.url=false"]
            begin=time.time_ns()//1_000_000
            proc=subprocess.run(argv,cwd=folder,capture_output=True,encoding="utf-8",timeout=60)
            end=time.time_ns()//1_000_000+1
            (folder/"stdout.log").write_text(proc.stdout,encoding="utf-8");(folder/"stderr.log").write_text(proc.stderr,encoding="utf-8")
            if proc.returncode!=0 or counts[name]!=5:raise RuntimeError("Native run or independently counted requests did not complete")
            metadata={"schema_version":"1","format":"jmeter-csv-raw","producer":"native-jmeter","scope":scope,"run_id":"native-"+name,"complete":True,"runner_exit_code":proc.returncode,"window_start_ms":int(begin),"window_end_ms":int(end),"expected_rows":5}
            save(folder/"execution.json",metadata)
            create_receipt(folder/"execution.json",jtl,folder/"run.json")
            result=evaluate(policy,folder/"run.json");write_report(folder/"report",result)
            results[name]={"status":result["status"],"gate_exit_code":exit_code(result),"jmeter_exit_code":proc.returncode,"actual_requests":counts[name],"error_rate_pct":result["checks"][0]["actual"]}
    finally:server.shutdown();server.server_close();worker.join(timeout=3)
    if results["passing"]["status"]!="pass" or results["failing"]["status"]!="fail":raise RuntimeError("Unexpected native gate outcomes")
    summary={"scope":"actual isolated native JMeter 5.6.3, one thread, five iterations per case, owned loopback fixture only","results":results,"release_authorized":False}
    save(out/"summary.json",summary);print(json.dumps(summary,indent=2))
if __name__=="__main__":main()

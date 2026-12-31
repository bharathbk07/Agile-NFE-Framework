import argparse
import json
import platform
import sys
from pathlib import Path
from . import __version__
from .gate import GateError,read_json,validate_policy,evaluate,exit_code,create_receipt
from .report import write_report
from .demo import demo,save
from .regression import compare,write_report as write_comparison
from . import k6_metrics
from .email_draft import generate as email_draft
from .datadog_review import review as datadog_review
from . import pipeline

def main(argv=None):
    p=argparse.ArgumentParser(prog="nfe",description="Offline NFE evidence gate; no external target execution")
    p.add_argument("--version",action="version",version=__version__)
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("doctor")
    init=sub.add_parser("init");init.add_argument("--output-dir",type=Path,required=True)
    plan=sub.add_parser("plan");plan.add_argument("--policy",type=Path,required=True)
    receipt=sub.add_parser("receipt");receipt.add_argument("--metadata",type=Path,required=True);receipt.add_argument("--jtl",type=Path,required=True);receipt.add_argument("--output",type=Path,required=True)
    gate=sub.add_parser("gate");gate.add_argument("--policy",type=Path,required=True);gate.add_argument("--receipt",type=Path,required=True);gate.add_argument("--output-dir",type=Path)
    regression=sub.add_parser("compare");regression.add_argument("--policy",type=Path,required=True);regression.add_argument("--baseline",type=Path,required=True);regression.add_argument("--candidate",type=Path,required=True);regression.add_argument("--output-dir",type=Path)
    kr=sub.add_parser("k6-receipt");kr.add_argument("--metadata",type=Path,required=True);kr.add_argument("--metrics",type=Path,required=True);kr.add_argument("--output",type=Path,required=True)
    kg=sub.add_parser("k6-gate");kg.add_argument("--policy",type=Path,required=True);kg.add_argument("--receipt",type=Path,required=True);kg.add_argument("--output-dir",type=Path)
    mail=sub.add_parser("email");mail.add_argument("--report",type=Path,required=True);mail.add_argument("--output-dir",type=Path,required=True)
    dd=sub.add_parser("datadog-review");dd.add_argument("--metadata",type=Path,required=True);dd.add_argument("--query",type=Path,required=True);dd.add_argument("--response",type=Path,required=True)
    pp=sub.add_parser("pipeline-plan");pp.add_argument("--profile",type=Path,required=True)
    pr=sub.add_parser("pipeline-run");pr.add_argument("--profile",type=Path,required=True);pr.add_argument("--output-dir",type=Path,required=True)
    pd=sub.add_parser("pipeline-demo");pd.add_argument("--output-dir",type=Path,required=True)
    lab=sub.add_parser("demo");lab.add_argument("--output-dir",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        rc=0
        if a.command=="doctor":out={"version":__version__,"python":platform.python_version(),"platform":platform.system(),"runtime_dependencies":"standard library only","network_required":False,"native_tools_executed":False}
        elif a.command=="init":
            a.output_dir.mkdir(exist_ok=False)
            obj={"schema_version":"1","scope":{"application":"replace-application","environment":"replace-environment","revision":"replace-revision","workload":"replace-workload"},"checks":[{"id":"error-rate","label":"replace-label","metric":"error_rate_pct","criterion_state":"unknown","limit":None,"min_samples":1}]}
            save(a.output_dir/"policy.json",obj);out={"created":"policy.json","status":"draft","message":"Set actual scope, selection and approved limits before gate evaluation."}
        elif a.command=="plan":out={"policy":validate_policy(read_json(a.policy)),"mode":"offline-read-only","active_effects":False}
        elif a.command=="demo":out=demo(a.output_dir)
        elif a.command=="receipt":out=create_receipt(a.metadata,a.jtl,a.output)
        elif a.command=="pipeline-plan":out=pipeline.plan(a.profile)
        elif a.command=="pipeline-demo":out=pipeline.demo_pipeline(a.output_dir)
        elif a.command=="pipeline-run":
            out=pipeline.run(a.profile,a.output_dir);rc=exit_code(out)
        elif a.command=="datadog-review":
            out=datadog_review(a.metadata,a.query,a.response);rc=0 if out["status"]=="observed" else 2
        elif a.command=="email":out=email_draft(a.report,a.output_dir)
        elif a.command=="k6-receipt":out=k6_metrics.create_receipt(a.metadata,a.metrics,a.output)
        elif a.command=="k6-gate":
            out=k6_metrics.evaluate(read_json(a.policy),a.receipt);rc=exit_code(out)
            if a.output_dir:write_report(a.output_dir,out)
        elif a.command=="compare":
            out=compare(read_json(a.policy),a.baseline,a.candidate);rc=exit_code(out)
            if a.output_dir:write_comparison(a.output_dir,out)
        else:
            out=evaluate(read_json(a.policy),a.receipt);rc=exit_code(out)
            if a.output_dir:write_report(a.output_dir,out)
        print(json.dumps(out,indent=2,ensure_ascii=False));return rc
    except (GateError,OSError,ValueError,TypeError,RuntimeError,RecursionError):
        print("NFE command blocked: invalid setup, input, or output destination; review command and supplied evidence.",file=sys.stderr);return 2

if __name__=="__main__":raise SystemExit(main())

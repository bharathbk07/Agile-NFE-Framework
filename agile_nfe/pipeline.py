"""Deterministic CI evidence orchestration; native tools and deployments belong to the CI owner."""
import hashlib
import json
import html
import re
from pathlib import Path
from . import gate,k6_metrics,regression,datadog_review
from .demo import demo,save
from .report import write_report
from .email_draft import generate as email_draft

KINDS={"review":("record",),"jmeter-gate":("policy","receipt"),"k6-gate":("policy","receipt"),
       "regression":("policy","baseline","candidate"),"datadog-review":("metadata","query","response")}
GATES={"jmeter-gate","k6-gate","regression"}

def safe_path(root,ref):
    if not isinstance(ref,str) or not ref or "\\" in ref or ":" in ref or any(p in ("",".","..") for p in ref.split("/")):
        raise gate.GateError("Pipeline requires safe relative file references")
    path=root/ref
    if not path.resolve(strict=True).is_relative_to(root) or not path.is_file():raise gate.GateError("Evidence path missing or outside profile directory")
    for p in (path,*path.parents):
        if p==root:break
        if p.is_symlink():raise gate.GateError("Pipeline evidence symlinks not allowed")
    return path

def validate(profile):
    gate.fields(profile,("schema_version","pipeline_id","scope","email_draft","stages"))
    if profile["schema_version"]!="1" or type(profile["email_draft"]) is not bool:raise gate.GateError("Unsupported pipeline profile")
    gate.identifier(profile["pipeline_id"]);gate.validate_scope(profile["scope"])
    stages=profile["stages"]
    if not isinstance(stages,list) or not 1<=len(stages)<=40:raise gate.GateError("Choose 1–40 ordered stages")
    known={};has_gate=False
    for s in stages:
        gate.fields(s,("id","kind","enabled","required","depends_on"),("policy","receipt","record","baseline","candidate","metadata","query","response"))
        id=gate.identifier(s["id"])
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}",id) or id in {"summary","email","con","prn","aux","nul",*(f"com{i}" for i in range(1,10)),*(f"lpt{i}" for i in range(1,10))}:raise gate.GateError("Stage ID is reserved or not portable")
        if id in known or s["kind"] not in KINDS or type(s["enabled"]) is not bool or type(s["required"]) is not bool:raise gate.GateError("Invalid stage identity/kind/selection")
        if s["required"] and not s["enabled"]:raise gate.GateError("Required stages cannot be disabled")
        if s["kind"]=="datadog-review" and s["required"]:raise gate.GateError("Telemetry observation cannot replace a required gate")
        deps=s["depends_on"]
        if not isinstance(deps,list) or any(not isinstance(d,str) or d not in known for d in deps) or len(deps)!=len(set(deps)):raise gate.GateError("Dependencies must reference distinct earlier stages")
        refs=set(s)-{"id","kind","enabled","required","depends_on"}
        if (s["enabled"] and refs!=set(KINDS[s["kind"]])) or (not s["enabled"] and refs):raise gate.GateError("Missing/irrelevant evidence references for stage selection")
        if any(not isinstance(s[r],str) for r in refs):raise gate.GateError("Expected explicit relative file references")
        if s["enabled"] and s["required"] and s["kind"] in GATES:has_gate=True
        known[id]=s
    if not has_gate:raise gate.GateError("Select at least one required native evidence gate")
    return profile

def plan(profile_path):
    profile=validate(gate.read_json(profile_path))
    return {"pipeline_id":profile["pipeline_id"],"scope":profile["scope"],"mode":"offline-evidence-orchestration","stages":[{"id":s["id"],"kind":s["kind"],"enabled":s["enabled"],"required":s["required"],"depends_on":s["depends_on"]} for s in profile["stages"]],"email_draft":profile["email_draft"],"active_execution":False,"release_authorized":False}

def external_review(root,record_path,scope):
    r=gate.read_json(record_path)
    gate.fields(r,("schema_version","scope","status","criterion_state","decision_ref","artifact","sha256"))
    gate.validate_scope(r["scope"])
    if r["schema_version"]!="1" or r["scope"]!=scope or r["status"] not in ("pass","fail","blocked"):raise gate.GateError("External review scope/status mismatch")
    gate.bounded_text(r["decision_ref"])
    if not isinstance(r["sha256"],str) or not gate.SHA256.fullmatch(r["sha256"]):raise gate.GateError("External review fingerprint invalid")
    path=safe_path(root,r["artifact"]);digest=hashlib.sha256(gate.read_bytes(path,gate.MAX_JTL)).hexdigest()
    if digest!=r["sha256"]:raise gate.GateError("Reviewed artifact fingerprint changed")
    state=r["status"] if r["criterion_state"]=="approved" else "blocked"
    return {"status":state,"reason":"Caller-reviewed stage record with matching evidence bytes; not independent attestation" if state!="blocked" else "Review unconfirmed or blocked","sha256":digest,"scope":scope}

def run(profile_path,output):
    profile_path=Path(profile_path);profile=validate(gate.read_json(profile_path));root=profile_path.resolve().parent
    output=Path(output);output.mkdir(exist_ok=False);results={}
    for stage in profile["stages"]:
        key=stage["id"];kind=stage["kind"];record={"id":key,"kind":kind,"required":stage["required"],"depends_on":stage["depends_on"],"status":"blocked","reason":"","artifact":None}
        if not stage["enabled"]:record.update(status="skipped",reason="Explicitly disabled optional stage")
        elif any(results[d]["status"] not in ("pass","observed") for d in stage["depends_on"]):
            record["reason"]="Earlier dependency not satisfied"
        else:
            try:
                inputs={r:safe_path(root,stage[r]) for r in KINDS[kind]}
                if kind=="review":r=external_review(root,inputs["record"],profile["scope"])
                elif kind=="regression":
                    p=gate.read_json(inputs["policy"])
                    if p.get("candidate_scope")!=profile["scope"]:raise gate.GateError("Regression candidate scope mismatch")
                    r=regression.compare(p,inputs["baseline"],inputs["candidate"])
                elif kind=="datadog-review":
                    r=datadog_review.review(inputs["metadata"],inputs["query"],inputs["response"])
                    if r["scope"]!=profile["scope"]:raise gate.GateError("Telemetry scope mismatch")
                else:
                    p=gate.read_json(inputs["policy"])
                    if p.get("scope")!=profile["scope"]:raise gate.GateError("Gate policy scope mismatch")
                    r=(k6_metrics.evaluate if kind=="k6-gate" else gate.evaluate)(p,inputs["receipt"])
                folder=output/key
                if kind in ("jmeter-gate","k6-gate"):write_report(folder,r);artifact=key+"/gate.json"
                elif kind=="regression":regression.write_report(folder,r);artifact=key+"/comparison.json"
                else:folder.mkdir();save(folder/"review.json",r);artifact=key+"/review.json"
                record.update(status=r["status"],reason=r.get("reason","See complete scoped stage evidence"),artifact=artifact)
            except (gate.GateError,OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
                record["reason"]=str(exc) if isinstance(exc,gate.GateError) else "Missing, malformed or unavailable stage evidence"
        results[key]=record
    states={s["status"] for s in results.values()}
    outcome="fail" if "fail" in states else "blocked" if "blocked" in states else "pass"
    checks=[{"id":s["id"],"label":s["kind"],"metric":"pipeline-stage","status":s["status"],"actual":None,"limit":None,"samples":0,"reason":s["reason"]} for s in results.values() if s["status"] in ("pass","fail","blocked")]
    result={"schema_version":"1","kind":"pipeline","scope":profile["scope"],"pipeline_id":profile["pipeline_id"],"status":outcome,"checks":checks,
            "stage_history":list(results.values()),"release_authorized":False,"run_id":profile["pipeline_id"],"producer":"offline-pipeline-coordinator","evidence_sha256":None,
            "policy_sha256":hashlib.sha256(json.dumps(profile,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
            "limitations":["CI owns deployment, authorized native execution and artifact acquisition.","A reviewed external stage record binds selected evidence, not signed attestation.","Optional disabled stages are explicit; independently runnable work continues; any enabled fail/blocked stage prevents a pass.","No deployment or email send authority."]}
    render_pipeline(output/"summary",result)
    if profile["email_draft"]:email_draft(output/"summary/gate.json",output/"email")
    return result

def render_pipeline(folder,result):
    folder.mkdir(exist_ok=False);save(folder/"gate.json",result)
    esc=lambda x:html.escape(str(x),quote=True)
    rows=[]
    for i,stage in enumerate(result["stage_history"],1):
        evidence=stage["artifact"]
        detail=('<a href="../'+esc(evidence)+'">View stage evidence</a>') if evidence else "No stage artifact"
        rows.append('<article><span class="step">'+str(i)+'</span><div><h3>'+esc(stage["id"])+' <span class="pill '+esc(stage["status"])+'">'+esc(stage["status"].upper())+'</span></h3><p>'+esc(stage["kind"])+' · '+esc(stage["reason"])+'</p><small>Depends on: '+esc(", ".join(stage["depends_on"]) or "none")+' · '+detail+'</small></div></article>')
    states={s:sum(x["status"]==s for x in result["stage_history"]) for s in ("pass","fail","blocked","skipped","observed")}
    markup=''.join('<div><strong>'+str(n)+'</strong><br><span class="pill '+s+'">'+s.upper()+'</span></div>' for s,n in states.items())
    page="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NFE Pipeline Evidence</title><style>body{background:#f4f7fb;font:15px system-ui;margin:0;color:#182a43}main{max-width:1050px;padding:30px;margin:auto}h1{font-size:38px;margin:4px 0}h3{margin:0 0 6px}p{margin:6px 0}small{color:#64738a}.counts{display:flex;flex-wrap:wrap;gap:12px;margin:20px 0}.counts div{background:white;border:1px solid #dce4ef;border-radius:12px;padding:16px;min-width:115px}.counts strong{font-size:25px}article{display:flex;gap:15px;align-items:flex-start;border:1px solid #dce4ef;background:white;border-radius:14px;padding:20px;margin:12px 0}.step{font-weight:bold;color:#45628e;background:#edf2f9;padding:12px;border-radius:50%}.pill{border-radius:20px;padding:5px 9px;font-size:12px;font-weight:700}.pass{background:#e3f5e9;color:#16754a}.fail{background:#fde9ef;color:#b42643}.blocked{background:#fff3d9;color:#92601b}.skipped,.observed{background:#e7edf5;color:#526982}details{background:white;border-radius:14px;padding:18px}a{color:#2b59a8}</style></head><body><main><p>AGILE NFE · CONTINUOUS PIPELINE REVIEW</p><h1>"""+esc(result["status"].upper())+"""</h1><p>"""+esc(result["pipeline_id"])+""" · """+esc(result["scope"]["application"])+""" · """+esc(result["scope"]["revision"])+"""</p><div class="counts">"""+markup+"""</div><h2>Stage decisions and dependencies</h2>"""+''.join(rows)+"""<details><summary>Evidence scope and limitations</summary><p>"""+esc(json.dumps(result["scope"]))+"""</p><ul>"""+''.join("<li>"+esc(x)+"</li>" for x in result["limitations"])+"""</ul></details></main></body></html>"""
    (folder/"gate.html").write_text(page,encoding="utf-8")

def demo_pipeline(output):
    output=Path(output);output.mkdir(exist_ok=False)
    demo(output/"fixture")
    scope=gate.read_json(output/"fixture/policy.json")["scope"]
    def stage(id,case,deps=()):
        return dict(id=id,kind="jmeter-gate",enabled=True,required=True,depends_on=list(deps),policy="fixture/policy.json",receipt=f"fixture/{case}/run.json")
    profile=dict(schema_version="1",pipeline_id="synthetic-quality-pipeline",scope=scope,email_draft=True,stages=[
        stage("smoke-evidence","passing"),stage("performance-gate","failing",("smoke-evidence",)),
        stage("independent-insufficient","insufficient"),stage("dependent-retest","passing",("performance-gate",)),
        dict(id="optional-telemetry",kind="datadog-review",enabled=False,required=False,depends_on=[])])
    save(output/"profile.json",profile);r=run(output/"profile.json",output/"pipeline")
    expected=["pass","fail","blocked","blocked","skipped"]
    actual=[s["status"] for s in r["stage_history"]]
    if actual!=expected or r["status"]!="fail":raise RuntimeError("Orchestrator fixture outcomes diverged")
    return {"scope":"owned local HTTP fixture, evidence orchestration only","stage_statuses":dict(zip((s["id"] for s in r["stage_history"]),actual)),"status":r["status"],"gate_exit_code":1,"email_draft":True,"email_sent":False,"release_authorized":False}

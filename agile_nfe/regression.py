"""Compare two independently supplied, scoped raw result receipts without executing tests."""
import csv
import hashlib
import html
import json
from pathlib import Path
from fractions import Fraction
from .gate import (GateError,fields,validate_scope,validate_comparison_context,identifier,bounded_text,integer,number,MAX_ROWS,METRICS,load_run,measure,display_number,exact_limit)

def validate_regression_policy(policy):
    fields(policy,("schema_version","baseline_scope","candidate_scope","comparison_context","checks"))
    if policy["schema_version"]!="1":raise GateError("Unsupported regression policy version")
    for key in ("baseline_scope","candidate_scope"):validate_scope(policy[key])
    b,c=policy["baseline_scope"],policy["candidate_scope"]
    if b["revision"]==c["revision"] or any(b[k]!=c[k] for k in ("application","environment","workload")):
        raise GateError("Compare distinct scoped revisions, same application, environment and workload")
    validate_comparison_context(policy["comparison_context"])
    rows=policy["checks"]
    if not isinstance(rows,list) or not 1<=len(rows)<=100:raise GateError("Select 1–100 checks")
    ids=set()
    for row in rows:
        fields(row,("id","label","metric","criterion_state","mode","max_increase","candidate_limit","min_samples"),("decision_ref",))
        key=identifier(row["id"]);bounded_text(row["label"]);integer(row["min_samples"],1,MAX_ROWS)
        if key in ids:raise GateError("Duplicate check")
        ids.add(key)
        if row["metric"] not in METRICS:raise GateError("Unknown metric")
        modes={"error_rate_pct":{"percentage_points"},"p95_ms":{"absolute_ms","relative_pct"}}
        if row["mode"] not in modes[row["metric"]]:raise GateError("Invalid delta units for metric")
        if row["criterion_state"] not in ("approved","proposed","unknown"):raise GateError("Invalid criterion state")
        if row["criterion_state"]=="approved":bounded_text(row.get("decision_ref"))
        for key,maximum in (("max_increase",100 if row["mode"]=="percentage_points" else 86_400_000),("candidate_limit",100 if row["metric"]=="error_rate_pct" else 86_400_000)):
            if row["criterion_state"]=="approved" or row[key] is not None:number(row[key],0,maximum)
    return policy

def compare(policy,baseline_receipt,candidate_receipt):
    policy=validate_regression_policy(policy)
    result={"schema_version":"1","kind":"regression","status":"blocked","release_authorized":False,
        "baseline_scope":policy["baseline_scope"],"candidate_scope":policy["candidate_scope"],
        "comparison_context":policy["comparison_context"],"baseline":None,"candidate":None,
        "policy_sha256":hashlib.sha256(json.dumps(policy,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest(),
        "checks":[],"limitations":["Matching caller-supplied fingerprints and scope do not prove equivalent deployment, actual load, representative data or statistical significance.",
        "Compare exact independent raw label samples; p95 uses nearest rank including failed samples; error deltas are percentage points.",
        "Both absolute candidate and relative regression limits must pass; no release authorization."]}
    def block_row(row,reason):
        return dict(id=row["id"],label=row["label"],metric=row["metric"],mode=row["mode"],status="blocked",
            baseline_actual=None,candidate_actual=None,baseline_samples=0,candidate_samples=0,
            delta=None,max_increase=row["max_increase"],candidate_limit=row["candidate_limit"],absolute_status="blocked",regression_status="blocked",reason=reason)
    try:
        br,bs=load_run(baseline_receipt,policy["baseline_scope"]);cr,cs=load_run(candidate_receipt,policy["candidate_scope"])
        if br["run_id"]==cr["run_id"] or br["sha256"]==cr["sha256"]:raise GateError("Baseline and candidate must be independent run evidence")
        if br["window_end_ms"]>cr["window_start_ms"]:raise GateError("Baseline and candidate windows overlap or are out of order")
        if br["producer"]!=cr["producer"]:raise GateError("Evidence producer differs")
        if br.get("comparison_context")!=policy["comparison_context"] or cr.get("comparison_context")!=policy["comparison_context"]:
            raise GateError("Missing or incompatible reviewed comparison context")
    except (GateError,OSError,UnicodeError,json.JSONDecodeError,csv.Error,RecursionError) as exc:
        reason=str(exc) if isinstance(exc,GateError) else "Missing, unreadable or malformed evidence"
        result["checks"]=[block_row(c,reason) for c in policy["checks"]];return result
    def receipt_summary(r):
        return {"run_id":r["run_id"],"producer":r["producer"],"sha256":r["sha256"],"window_ms":[r["window_start_ms"],r["window_end_ms"]],"rows":r["expected_rows"]}
    result["baseline"]=receipt_summary(br);result["candidate"]=receipt_summary(cr)
    labels={c["label"] for c in policy["checks"]}
    result["unselected_rows"]={"baseline":sum(len(r) for k,r in bs.items() if k not in labels),"candidate":sum(len(r) for k,r in cs.items() if k not in labels)}
    for spec in policy["checks"]:
        b=bs.get(spec["label"],[]);c=cs.get(spec["label"],[])
        row=block_row(spec,"Insufficient samples in one or both runs")
        row["baseline_samples"]=len(b);row["candidate_samples"]=len(c)
        bv=measure(b,spec["metric"]) if len(b)>=spec["min_samples"] else None
        cv=measure(c,spec["metric"]) if len(c)>=spec["min_samples"] else None
        row["baseline_actual"]=display_number(bv);row["candidate_actual"]=display_number(cv)
        delta=None
        if bv is not None and cv is not None:
            delta=cv-bv
            if spec["mode"]=="relative_pct":delta=None if bv==0 else Fraction(100)*delta/bv
        row["delta"]=display_number(delta)
        if spec["criterion_state"]!="approved":row["reason"]="Criterion unapproved; observation only"
        else:
            if cv is not None:row["absolute_status"]="pass" if cv<=exact_limit(spec["candidate_limit"]) else "fail"
            if delta is not None:row["regression_status"]="pass" if delta<=exact_limit(spec["max_increase"]) else "fail"
            states={row["absolute_status"],row["regression_status"]}
            row["status"]="fail" if "fail" in states else "blocked" if "blocked" in states else "pass"
            if row["status"]=="pass":row["reason"]="Both criteria satisfied"
            elif row["status"]=="fail":row["reason"]="Absolute candidate and/or regression limit breached"
            elif bv is not None and cv is not None:row["reason"]="Relative baseline is zero; use an approved absolute delta criterion"
        result["checks"].append(row)
    states={r["status"] for r in result["checks"]}
    result["status"]="fail" if "fail" in states else "blocked" if "blocked" in states else "pass"
    return result

def render(result):
    def esc(v):
        if v is None:return "—"
        if type(v) is float:return html.escape(f"{v:.3f}".rstrip("0").rstrip("."),quote=True)
        return html.escape(str(v),quote=True)
    def pill(status):
        return '<span class="pill '+esc(status)+'">'+esc(status.upper())+'</span>'
    def chart(row):
        unit="%" if row["metric"]=="error_rate_pct" else " ms"
        b,c=row["baseline_actual"],row["candidate_actual"];cap=row["candidate_limit"]
        scale=100 if row["metric"]=="error_rate_pct" else max([v for v in (b,c,cap) if v is not None]+[1])
        bars=[]
        for key,value,color in (("Baseline",b,"base"),("Candidate",c,"candidate")):
            width=0 if value is None else 100*value/scale
            bars.append('<div class="bar-label">'+key+' <strong>'+esc(value)+(unit if value is not None else '')+'</strong></div><div class="track"><div class="bar '+color+'" style="width:'+f'{width:.3f}'+'%"></div></div>')
        delta_unit={"percentage_points":" pp","absolute_ms":" ms","relative_pct":"%"}[row["mode"]]
        delta=row["delta"]
        signed=("+" if delta is not None and delta>0 else "")+esc(delta)+(delta_unit if delta is not None else "")
        return '<article class="card"><header>'+pill(row["status"])+'<h3>'+esc(row["id"])+'</h3><p>'+esc(row["label"])+' · '+esc(row["metric"])+'</p></header><div class="hero"><span>Observed change</span><strong>'+signed+'</strong></div>'+''.join(bars)+'<small>Bar scale: 0–'+esc(scale)+unit+'</small><div class="criteria"><div><span>Absolute limit</span><strong>'+esc(cap)+(unit if cap is not None else '')+'</strong>'+pill(row["absolute_status"])+'</div><div><span>Allowed increase</span><strong>'+esc(row["max_increase"])+(delta_unit if row["max_increase"] is not None else '')+'</strong>'+pill(row["regression_status"])+'</div></div><p>'+esc(row["reason"])+'</p><small>Samples: baseline '+esc(row["baseline_samples"])+' · candidate '+esc(row["candidate_samples"])+'</small></article>'
    cards=''.join(chart(row) for row in result["checks"])
    total={status:sum(r["status"]==status for r in result["checks"]) for status in ("pass","fail","blocked")}
    details=[]
    for k in ("baseline","candidate"):
        details.append("<h3>"+k.title()+"</h3><p>"+esc(json.dumps(result[k+"_scope"]))+"</p><code>"+esc(json.dumps(result[k]))+"</code>")
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NFE Regression Gate</title><style>
:root{color-scheme:light}body{margin:0;background:#f3f6fb;font:15px system-ui;color:#1b2940}main{max-width:1180px;margin:auto;padding:32px}h1{font-size:38px;letter-spacing:-1px;margin:8px 0}h2{margin-top:0}h3{margin:8px 0 2px}.eyebrow,small{color:#61718a}.summary{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}.summary>div{background:white;padding:13px 20px;border-radius:12px;border:1px solid #dce3ee;font-weight:650}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:16px}.card,details{background:white;border:1px solid #dce3ee;border-radius:16px;padding:20px}.card header p{margin:0;color:#65758d}.hero{background:#eff4fb;padding:15px;border-radius:10px;margin:18px 0;display:flex;align-items:center;justify-content:space-between}.hero strong{font-size:32px}.track{height:12px;border-radius:10px;background:#e9eef6;overflow:hidden;margin:6px 0 13px}.bar{height:100%;border-radius:10px}.base{background:#7b91ac}.candidate{background:#4068c9}.bar-label,.criteria>div{display:flex;justify-content:space-between;align-items:center;gap:8px}.criteria{border-top:1px solid #e6eaf0;padding-top:12px}.criteria>div{margin:8px 0}.criteria span{color:#586a82}.pill{font-size:12px;padding:5px 9px;display:inline-block;border-radius:20px;font-weight:700}.pass{color:#13754b;background:#e4f6ea}.fail{color:#b02442;background:#fde8ee}.blocked{color:#8b570a;background:#fff1d9}h1.pass,h1.fail,h1.blocked{background:none}details{margin:18px 0;overflow:auto}summary{cursor:pointer;font-weight:700}code{overflow-wrap:anywhere}li{margin:4px 0}</style></head><body><main><p class="eyebrow">AGILE NFE · BASELINE REGRESSION</p><h1 class='"""+esc(result["status"])+"""'>"""+esc(result["status"].upper())+"""</h1><p>Both absolute and regression criteria must pass. No deployment authorization.</p><div class="summary">"""+''.join('<div>'+esc(total[k])+' '+pill(k)+'</div>' for k in total)+"""</div><div class="cards">"""+cards+"""</div><details><summary>Run scope, fingerprints and policy details</summary>"""+''.join(details)+"""<p>Policy SHA-256: <code>"""+esc(result["policy_sha256"])+"""</code></p></details><details><summary>Measurement limitations</summary><ul>"""+''.join("<li>"+esc(x)+"</li>" for x in result["limitations"])+"""</ul></details></main></body></html>"""

def write_report(path,result):
    path=Path(path);path.mkdir(exist_ok=False)
    (path/"comparison.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    (path/"comparison.html").write_text(render(result),encoding="utf-8")

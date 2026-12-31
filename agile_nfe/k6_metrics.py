"""Bounded local k6 JSON output gate for exact HTTP request metric series."""
import hashlib
import json
import math
from collections import Counter,defaultdict
from datetime import datetime,timezone
from fractions import Fraction
from pathlib import Path
from .gate import (GateError,fields,identifier,bounded_text,validate_scope,integer,number,read_json,read_bytes,safe_artifact,MAX_ROWS,MAX_JTL,SHA256,exact_limit,display_number)

METRIC_TYPES={"http_reqs":("counter","default"),"http_req_failed":("rate","default"),"http_req_duration":("trend","time")}
SPECS={"http_error_rate_pct":100,"p95_http_duration_ms":86_400_000}

def selector(s):
    fields(s,("scenario","name","method","group"))
    for k in ("scenario","name","method"):bounded_text(s[k])
    if not isinstance(s["group"],str) or len(s["group"])>160 or any(ord(c)<32 for c in s["group"]):raise GateError("Invalid reviewed group")
    return tuple(s[k] for k in ("scenario","name","method","group"))

def validate_policy(p):
    fields(p,("schema_version","scope","checks"))
    if p["schema_version"]!="1":raise GateError("Unsupported k6 policy version")
    validate_scope(p["scope"]);ids=set()
    if not isinstance(p["checks"],list) or not 1<=len(p["checks"])<=100:raise GateError("Select 1–100 checks")
    for c in p["checks"]:
        fields(c,("id","selector","metric","criterion_state","limit","min_samples"),("decision_ref",))
        identifier(c["id"]);selector(c["selector"])
        if c["id"] in ids:raise GateError("Duplicate check")
        ids.add(c["id"]);integer(c["min_samples"],1,MAX_ROWS)
        if c["metric"] not in SPECS or c["criterion_state"] not in ("approved","proposed","unknown"):raise GateError("Unsupported metric or criterion")
        if c["criterion_state"]=="approved":bounded_text(c.get("decision_ref"))
        if c["criterion_state"]=="approved" or c["limit"] is not None:number(c["limit"],0,SPECS[c["metric"]])
    return p

def unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise GateError("Duplicate JSON point field")
        result[key]=value
    return result

def timestamp(value):
    if not isinstance(value,str) or len(value)>64:raise GateError("Invalid metric timestamp")
    instant=datetime.fromisoformat(value.replace("Z","+00:00"))
    if instant.tzinfo is None:raise GateError("Metric timestamp must have offset")
    epoch=instant.astimezone(timezone.utc)-datetime(1970,1,1,tzinfo=timezone.utc)
    return (epoch.days*86400+epoch.seconds)*1000+epoch.microseconds//1000

def parse_points(data,start,end,expected):
    declarations={};counts={m:Counter() for m in METRIC_TYPES};values=defaultdict(lambda:defaultdict(list))
    recognized=0
    for line in data.splitlines():
        if not line or len(line)>65536:raise GateError("Empty or oversized JSON output line")
        def reject(_):raise GateError("Non-finite JSON point")
        event=json.loads(line,object_pairs_hook=unique,parse_constant=reject)
        if not isinstance(event,dict) or event.get("type") not in ("Metric","Point"):raise GateError("Unrecognized JSON output record")
        m=event.get("metric")
        if not isinstance(m,str):raise GateError("Invalid metric name")
        if m not in METRIC_TYPES:continue
        row=event.get("data")
        if not isinstance(row,dict):raise GateError("Invalid metric data")
        if event["type"]=="Metric":
            if m in declarations or row.get("name")!=m or (row.get("type"),row.get("contains"))!=METRIC_TYPES[m]:raise GateError("Metric declaration mismatch")
            declarations[m]=True;continue
        if m not in declarations:raise GateError("Point precedes expected metric declaration")
        recognized+=1
        if recognized>3*expected or recognized>3*MAX_ROWS:raise GateError("More HTTP points than expected")
        time=row.get("time");ms=timestamp(time)
        if not start<=ms<=end:raise GateError("HTTP point outside declared window")
        tags=row.get("tags")
        if not isinstance(tags,dict):raise GateError("Missing metric tags")
        selected=selector({k:tags.get(k) for k in ("scenario","name","method","group")})
        status=tags.get("status");response=tags.get("expected_response")
        if not isinstance(status,str) or not status or len(status)>20 or response not in ("true","false"):raise GateError("Missing response classification tags")
        # Same timestamp and complete tags must occur equally in counter, rate and duration series.
        # A hash avoids retaining raw URLs or authorization-related tag values in reports.
        if any(not isinstance(k,str) or not isinstance(v,str) for k,v in tags.items()):raise GateError("Invalid metric tag values")
        identity=hashlib.sha256(json.dumps([time,tags],sort_keys=True,separators=(",",":")).encode()).hexdigest()
        counts[m][identity]+=1
        value=row.get("value")
        if m=="http_reqs":
            if type(value) is not int or value!=1:raise GateError("Expected individual HTTP counter point")
        elif m=="http_req_failed":
            if type(value) is not int or value not in (0,1) or value!=(0 if response=="true" else 1):raise GateError("Unexpected HTTP failed metric flag")
        else:number(value,0,86_400_000)
        values[selected][m].append(value)
    if set(declarations)!=set(METRIC_TYPES) or any(sum(c.values())!=expected for c in counts.values()) or not counts["http_reqs"]==counts["http_req_failed"]==counts["http_req_duration"]:
        raise GateError("HTTP counter/rate/duration evidence incomplete or not aligned by tags/time")
    return values

META=("schema_version","format","producer","scope","run_id","complete","runner_exit_code","window_start_ms","window_end_ms","expected_requests","runner_version")
def validate_run(r,receipt_path,expected_scope):
    fields(r,META+("artifact","sha256"))
    if r["schema_version"]!="1" or r["format"]!="k6-json-points" or r["producer"]!="native-k6":raise GateError("Unsupported k6 receipt format")
    validate_scope(r["scope"]);identifier(r["run_id"]);identifier(r["runner_version"])
    if r["scope"]!=expected_scope:raise GateError("Scope mismatch")
    if r["complete"] is not True or type(r["runner_exit_code"]) is not int or r["runner_exit_code"]!=0:raise GateError("Runner not complete with exit 0; inspect native failure")
    start=integer(r["window_start_ms"],0,10**15);end=integer(r["window_end_ms"],start+1,10**15)
    expected=integer(r["expected_requests"],1,MAX_ROWS)
    if not isinstance(r["sha256"],str) or not SHA256.fullmatch(r["sha256"]):raise GateError("Invalid evidence fingerprint")
    data=read_bytes(safe_artifact(receipt_path,r["artifact"]),MAX_JTL)
    if hashlib.sha256(data).hexdigest()!=r["sha256"]:raise GateError("Changed evidence fingerprint")
    return parse_points(data,start,end,expected)

def create_receipt(metadata_path,metrics_path,output):
    meta=read_json(metadata_path);fields(meta,META)
    metrics_path=Path(metrics_path);output=Path(output)
    if output.exists() or output.is_symlink() or output.resolve().parent!=metrics_path.resolve().parent or metrics_path.is_symlink():raise GateError("Receipt must be a new sibling of output")
    data=read_bytes(metrics_path,MAX_JTL)
    receipt={**meta,"artifact":metrics_path.name,"sha256":hashlib.sha256(data).hexdigest()}
    validate_run(receipt,output,meta["scope"])
    with output.open("x",encoding="utf-8") as f:json.dump(receipt,f,indent=2);f.write("\n")
    return {"receipt_created":True,"run_id":receipt["run_id"],"expected_requests":receipt["expected_requests"],"sha256":receipt["sha256"]}

def evaluate(policy,receipt_path):
    p=validate_policy(policy)
    result={"schema_version":"1","scope":p["scope"],"status":"blocked","checks":[],"run_id":None,"producer":None,"evidence_sha256":None,"policy_sha256":hashlib.sha256(json.dumps(p,sort_keys=True,separators=(",",":")).encode()).hexdigest(),"release_authorized":False,"limitations":["Scope, completion and independent expected request count are caller-supplied; fingerprint is not signed attestation.","HTTP failed rate uses k6 response classification, not business checks.","p95 is nearest rank of raw HTTP duration points; includes failed HTTP samples. No cross-runner equivalence or deployment authorization."]}
    try:
        r=read_json(receipt_path);data=validate_run(r,receipt_path,p["scope"])
    except (GateError,OSError,UnicodeError,ValueError,TypeError,RecursionError) as exc:
        reason=str(exc) if isinstance(exc,GateError) else "Missing or malformed k6 evidence"
        data=None
    if data is not None:
        result.update(run_id=r["run_id"],producer=r["producer"],evidence_sha256=r["sha256"],runner_version=r["runner_version"],expected_requests=r["expected_requests"])
    selected={selector(c["selector"]) for c in p["checks"]}
    for spec in p["checks"]:
        key=selector(spec["selector"]);label=" / ".join(k or "(root group)" for k in key)
        rows=data.get(key,{}) if data is not None else {}
        n=len(rows.get("http_reqs",[]))
        row={"id":spec["id"],"label":label,"selector":spec["selector"],"metric":spec["metric"],"status":"blocked","samples":n,"actual":None,"limit":spec["limit"],"reason":"Missing or insufficient selected samples" if data is not None else reason}
        if n>=spec["min_samples"]:
            if spec["metric"]=="http_error_rate_pct":actual=Fraction(sum(rows["http_req_failed"])*100,n)
            else:actual=Fraction(str(sorted(rows["http_req_duration"])[math.ceil(.95*n)-1]))
            row["actual"]=display_number(actual)
            if spec["criterion_state"]!="approved":row["reason"]="Unapproved criterion; observation only"
            else:
                row["status"]="pass" if actual<=exact_limit(spec["limit"]) else "fail"
                row["reason"]="Measured value within approved limit" if row["status"]=="pass" else "Measured value exceeds approved limit"
        result["checks"].append(row)
    if data is not None:result["unselected_requests"]=sum(len(v["http_reqs"]) for k,v in data.items() if k not in selected)
    states={r["status"] for r in result["checks"]};result["status"]="fail" if "fail" in states else "blocked" if "blocked" in states else "pass"
    return result

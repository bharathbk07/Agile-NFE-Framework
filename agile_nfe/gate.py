"""Offline quality gate. Never executes a supplied command or contacts a service."""
import csv
import hashlib
import io
import json
import math
import re
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

MAX_JSON = 1024 * 1024
MAX_JTL = 32 * 1024 * 1024
MAX_ROWS = 250_000
SCOPE = ("application", "environment", "revision", "workload")
METRICS = {"error_rate_pct", "p95_ms"}
REQUIRED = {"timeStamp", "elapsed", "label", "success", "responseCode"}
SHA256 = re.compile(r"[a-f0-9]{64}\Z")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")

class GateError(ValueError):
    pass

def fields(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() or obj.keys() - set(required) - set(optional):
        raise GateError("Missing or unexpected fields: " + ", ".join(required))

def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value) or value in {".", ".."}:
        raise GateError("Invalid scope or check identity")
    return value

def bounded_text(value, limit=160):
    if not isinstance(value, str) or not value.strip() or len(value)>limit or any(ord(c)<32 for c in value):
        raise GateError("Invalid bounded reviewed text")
    return value

def integer(value, low, high):
    if type(value) is not int or not low<=value<=high:
        raise GateError("Integer outside supported bounds")
    return value

def number(value, low, high):
    if type(value) not in (int,float) or not low<=value<=high or not math.isfinite(value):
        raise GateError("Invalid threshold")
    return value

def read_bytes(path, limit):
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise GateError("Expected an existing regular non-symlink input file")
    with path.open("rb") as stream:
        data=stream.read(limit+1)
    if not data or len(data)>limit:
        raise GateError("Empty input or configured size bound exceeded")
    return data

def parse_json_bytes(data):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise GateError("Duplicate JSON field")
            result[k]=v
        return result
    def reject(value): raise GateError("Non-finite JSON value")
    return json.loads(data,object_pairs_hook=unique,parse_constant=reject)

def read_json(path):return parse_json_bytes(read_bytes(path,MAX_JSON))

def validate_scope(row):
    fields(row,SCOPE)
    for value in row.values():identifier(value)

COMPARISON_FIELDS = ("workload_sha256","test_plan_sha256","environment_sha256","data_sha256","runner_version","measurement_selection")

def validate_comparison_context(context):
    fields(context,COMPARISON_FIELDS)
    for k in COMPARISON_FIELDS[:4]:
        if not isinstance(context[k],str) or not SHA256.fullmatch(context[k]):raise GateError("Invalid comparison context fingerprint")
    identifier(context["runner_version"]);identifier(context["measurement_selection"])
    return context

def validate_policy(policy):
    fields(policy,("schema_version","scope","checks"))
    if policy["schema_version"]!="1":raise GateError("Unsupported policy version")
    validate_scope(policy["scope"])
    rows=policy["checks"]
    if not isinstance(rows,list) or not 1<=len(rows)<=100:raise GateError("Select 1–100 explicit checks")
    ids=set()
    for c in rows:
        fields(c,("id","label","metric","criterion_state","limit","min_samples"),("decision_ref",))
        identifier(c["id"]);bounded_text(c["label"])
        if c["id"] in ids:raise GateError("Duplicate check ID")
        ids.add(c["id"])
        if c["metric"] not in METRICS:raise GateError("Unsupported metric")
        integer(c["min_samples"],1,MAX_ROWS)
        if c["criterion_state"] not in ("approved","proposed","unknown"):raise GateError("Invalid criterion state")
        if c["criterion_state"]=="approved":
            bounded_text(c.get("decision_ref"),160)
            number(c["limit"],0,100 if c["metric"]=="error_rate_pct" else 86_400_000)
        elif c["limit"] is not None:
            number(c["limit"],0,100 if c["metric"]=="error_rate_pct" else 86_400_000)
    return policy

def safe_artifact(manifest_path, name):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",name) or name in {".",".."}:
        raise GateError("JTL must be a plain sibling filename")
    folder=Path(manifest_path).resolve().parent
    p=folder/name
    if p.is_symlink() or p.resolve().parent!=folder:
        raise GateError("Artifact escapes receipt directory")
    return p

def load_run(path, expected_scope):
    return validate_run(read_json(path),path,expected_scope)

def validate_run(receipt,path,expected_scope):
    fields(receipt,("schema_version","format","producer","scope","run_id","complete","runner_exit_code","window_start_ms","window_end_ms","expected_rows","artifact","sha256"),("comparison_context",))
    if receipt["schema_version"]!="1" or receipt["format"]!="jmeter-csv-raw":raise GateError("Unsupported run receipt format")
    if receipt["producer"] not in ("native-jmeter","local-http-fixture"):raise GateError("Unsupported evidence producer")
    validate_scope(receipt["scope"]);identifier(receipt["run_id"])
    if receipt["scope"]!=expected_scope:raise GateError("Run scope does not match policy")
    if "comparison_context" in receipt:validate_comparison_context(receipt["comparison_context"])
    if receipt["complete"] is not True:raise GateError("Run not confirmed complete")
    integer(receipt["runner_exit_code"],-255,255)
    if receipt["runner_exit_code"]!=0:raise GateError("Runner did not complete successfully; inspect failure evidence")
    start=integer(receipt["window_start_ms"],0,10**15)
    end=integer(receipt["window_end_ms"],start+1,10**15)
    count=integer(receipt["expected_rows"],1,MAX_ROWS)
    if not isinstance(receipt["sha256"],str) or not SHA256.fullmatch(receipt["sha256"]):raise GateError("Invalid evidence fingerprint")
    data=read_bytes(safe_artifact(path,receipt["artifact"]),MAX_JTL)
    if hashlib.sha256(data).hexdigest()!=receipt["sha256"]:raise GateError("Evidence digest changed")
    # Headers may contain sensitive extra fields: only recognized columns are consumed.
    reader=csv.DictReader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
    headers=reader.fieldnames
    if not headers or len(headers)!=len(set(headers)) or not REQUIRED<=set(headers):raise GateError("Missing or duplicate raw JTL columns")
    samples=defaultdict(list);seen=0
    for row in reader:
        seen+=1
        if seen>count or seen>MAX_ROWS or None in row or any(v is None for v in row.values()):raise GateError("Truncated, extra or malformed JTL row")
        for k in ("timeStamp","elapsed"):
            if not re.fullmatch(r"[0-9]{1,15}",row[k]):raise GateError("Invalid JTL timestamp/elapsed")
        stamp=integer(int(row["timeStamp"]),start,end)
        elapsed=integer(int(row["elapsed"]),0,86_400_000)
        if stamp+elapsed>end:raise GateError("Sample falls outside declared run window")
        label=bounded_text(row["label"])
        if row["success"] not in ("true","false"):raise GateError("Invalid raw JTL success flag")
        if not row["responseCode"] or len(row["responseCode"])>100:raise GateError("Missing or oversized response code")
        for key in ("SampleCount","sampleCount"):
            if key in row and row[key]!="1":raise GateError("Aggregated JTL rows unsupported")
        for key in ("ErrorCount","errorCount"):
            if key in row and row[key]!=("0" if row["success"]=="true" else "1"):raise GateError("Inconsistent aggregated error flag")
        samples[label].append((elapsed,row["success"]=="true"))
    if seen!=count:raise GateError("Row count does not match execution receipt")
    return receipt,samples

def create_receipt(metadata_path,jtl_path,output):
    metadata=read_json(metadata_path)
    fields(metadata,("schema_version","format","producer","scope","run_id","complete","runner_exit_code","window_start_ms","window_end_ms","expected_rows"),("comparison_context",))
    jtl_path=Path(jtl_path);output=Path(output)
    if output.exists() or output.is_symlink() or output.resolve().parent!=jtl_path.resolve().parent or jtl_path.is_symlink():
        raise GateError("Receipt must be a new sibling of the selected result file")
    data=read_bytes(jtl_path,MAX_JTL)
    receipt={**metadata,"artifact":jtl_path.name,"sha256":hashlib.sha256(data).hexdigest()}
    validate_run(receipt,output,metadata["scope"])
    with output.open("x",encoding="utf-8") as stream:
        json.dump(receipt,stream,indent=2,ensure_ascii=False);stream.write("\n")
    return {"receipt_created":True,"run_id":receipt["run_id"],"expected_rows":receipt["expected_rows"],"sha256":receipt["sha256"],"limitations":["Metadata remains caller-supplied; hash binds result bytes, not external runner authenticity."]}

def measure(rows,metric):
    if not rows:raise GateError("No selected rows")
    if metric=="error_rate_pct":return Fraction(100*sum(not ok for _,ok in rows),len(rows))
    if metric=="p95_ms":return sorted(t for t,_ in rows)[math.ceil(.95*len(rows))-1]
    raise GateError("Unknown metric")

def display_number(value):
    return float(value) if isinstance(value,Fraction) else value

def exact_limit(value):return Fraction(str(value))

def evaluate(policy, receipt_path):
    policy=validate_policy(policy)
    policy_hash=hashlib.sha256(json.dumps(policy,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()
    result={"schema_version":"1","scope":policy["scope"],"status":"blocked","checks":[],"run_id":None,"producer":None,"evidence_sha256":None,"policy_sha256":policy_hash,"window_ms":None,"expected_rows":None,"release_authorized":False,
            "limitations":["Reviewed receipt is caller-supplied metadata, not runner attestation.","Exact label selection only. Do not combine request and parent-transaction labels.","No automatic deployment authorization."]}
    try:receipt,samples=load_run(receipt_path,policy["scope"])
    except (GateError,OSError,UnicodeError,json.JSONDecodeError,csv.Error,RecursionError) as exc:
        # Input failures block every measurement. Generic reason avoids leaking paths/data.
        reason=str(exc) if isinstance(exc,GateError) else "Missing, unreadable or malformed evidence"
        result["checks"]=[{"id":c["id"],"metric":c["metric"],"label":c["label"],"status":"blocked","actual":None,"limit":c["limit"],"samples":0,"reason":reason} for c in policy["checks"]]
        return result
    result["run_id"]=receipt["run_id"];result["producer"]=receipt["producer"];result["evidence_sha256"]=receipt["sha256"];result["window_ms"]=[receipt["window_start_ms"],receipt["window_end_ms"]];result["expected_rows"]=receipt["expected_rows"]
    for c in policy["checks"]:
        rows=samples.get(c["label"],[])
        row={"id":c["id"],"metric":c["metric"],"label":c["label"],"status":"blocked","actual":None,"limit":c["limit"],"samples":len(rows)}
        if len(rows)<c["min_samples"]:row["reason"]="Missing or insufficient selected samples"
        else:
            actual=measure(rows,c["metric"])
            row["actual"]=display_number(actual)
            if c["criterion_state"]!="approved":row["reason"]="Criterion is not approved; observation only"
            else:
                row["status"]="pass" if actual<=exact_limit(c["limit"]) else "fail"
                row["reason"]="Measured value within approved limit" if row["status"]=="pass" else "Measured value exceeds approved limit"
        result["checks"].append(row)
    states={r["status"] for r in result["checks"]}
    result["status"]="fail" if "fail" in states else "blocked" if "blocked" in states else "pass"
    selected={c["label"] for c in policy["checks"]}
    result["unselected_row_count"]=sum(len(rows) for label,rows in samples.items() if label not in selected)
    return result

def exit_code(result):return {"pass":0,"fail":1,"blocked":2}[result["status"]]

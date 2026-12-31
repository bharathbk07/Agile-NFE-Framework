"""Offline review of an explicitly supplied Datadog v2 timeseries query/response pair."""
import hashlib
import statistics
from pathlib import Path
from .gate import GateError,fields,identifier,bounded_text,integer,number,validate_scope,read_bytes,parse_json_bytes,read_json,SHA256,MAX_JSON

# No HTTP client, credentials, dynamic query execution, or result upload.
def review(metadata_path,query_path,response_path):
    meta=read_json(metadata_path)
    fields(meta,("schema_version","scope","run_id","query_sha256","response_sha256","window_start_ms","window_end_ms","interval_ms","first_point_ms","expected_points","group_tags","unit_name","unit_scale"))
    if meta["schema_version"]!="1":raise GateError("Unsupported telemetry review metadata")
    validate_scope(meta["scope"]);identifier(meta["run_id"])
    start=integer(meta["window_start_ms"],0,10**15);end=integer(meta["window_end_ms"],start+1,10**15)
    step=integer(meta["interval_ms"],1,86_400_000);first=integer(meta["first_point_ms"],start,end);count=integer(meta["expected_points"],1,100_000)
    # Declared expected grid must span the full review window to within a single interval.
    last=first+(count-1)*step
    if first-start>=step or last>end or end-last>=step:raise GateError("Expected telemetry grid does not cover the reviewed run window")
    tags=meta["group_tags"]
    if not isinstance(tags,list) or not 1<=len(tags)<=32 or any(not isinstance(x,str) for x in tags) or len(tags)!=len(set(tags)):raise GateError("Expected exact series tags")
    for tag in tags:bounded_text(tag)
    if f'test_run_id:{meta["run_id"]}' not in tags:raise GateError("Require exact test_run_id group tag")
    unit=bounded_text(meta["unit_name"]);scale=number(meta["unit_scale"],1e-15,1e15)
    result={"schema_version":"1","kind":"telemetry-observation","status":"blocked","scope":meta["scope"],"run_id":meta["run_id"],"query_sha256":None,"response_sha256":None,"unit":unit,"points":0,"min":None,"average":None,"max":None,"release_authorized":False,
            "limitations":["Offline Datadog API-v2 response review, not a live authenticated connection.","Metadata and hashes bind supplied local files; they do not attest actual capture or query correctness.","Rollup point summaries are not raw request percentiles, workload gates or causal proof."]}
    try:
        q=read_bytes(query_path,MAX_JSON);r=read_bytes(response_path,MAX_JSON)
        for key,data in (("query_sha256",q),("response_sha256",r)):
            digest=hashlib.sha256(data).hexdigest()
            if not isinstance(meta[key],str) or not SHA256.fullmatch(meta[key]) or digest!=meta[key]:raise GateError("Export fingerprint mismatch")
            result[key]=digest
        query=parse_json_bytes(q);response=parse_json_bytes(r)
        attrs=query["data"]["attributes"]
        if query["data"]["type"]!="timeseries_request" or attrs.get("from")!=start or attrs.get("to")!=end or attrs.get("interval")!=step:raise GateError("Query request scope/window mismatch")
        queries=attrs.get("queries")
        if not isinstance(queries,list) or len(queries)!=1 or queries[0].get("data_source")!="metrics" or not isinstance(queries[0].get("query"),str):raise GateError("Select one explicit metrics query")
        name=identifier(queries[0].get("name"));formulas=attrs.get("formulas",[])
        if formulas and (not isinstance(formulas,list) or len(formulas)!=1 or formulas[0]!={"formula":name}):raise GateError("Formula transformations/limits not supported")
        # Exact grouping confirms a response tag, not semantics of arbitrary query syntax.
        if response.get("errors") or response["data"]["type"]!="timeseries_response":raise GateError("API error or unsupported response type")
        body=response["data"]["attributes"];series=body["series"];times=body["times"];values=body["values"]
        if not isinstance(series,list) or not isinstance(values,list) or len(series)!=len(values) or len(series)!=1:raise GateError("Select a single exact grouped series")
        series=series[0];selected=values[0]
        gt=series.get("group_tags")
        if type(series.get("query_index")) is not int or series["query_index"]!=0 or not isinstance(gt,list) or any(not isinstance(x,str) for x in gt) or len(gt)!=len(tags) or set(gt)!=set(tags):raise GateError("Series identity or run tag mismatch")
        units=series.get("unit")
        if not isinstance(units,list) or len(units) not in (1,2) or (len(units)==2 and units[1] is not None) or not isinstance(units[0],dict) or units[0].get("name")!=unit or units[0].get("scale_factor")!=scale:raise GateError("Unit does not match reviewed unit/scale; no automatic conversion")
        if not isinstance(times,list) or not isinstance(selected,list) or len(times)!=count or len(selected)!=count or any(type(v) is not int or v!=first+i*step for i,v in enumerate(times)):raise GateError("Missing, duplicate, out-of-window or unexpected interval points")
        if any(v is None for v in selected):raise GateError("Null telemetry sample is missing, not zero")
        for v in selected:number(v,-1e15,1e15)
        result.update(status="observed",points=count,min=min(selected),average=statistics.mean(selected),max=max(selected),interval_ms=step,reason="Complete reviewed series window; observation only")
    except (GateError,OSError,ValueError,KeyError,TypeError,AttributeError,IndexError,RecursionError) as exc:
        result["reason"]=str(exc) if isinstance(exc,GateError) else "Invalid or unavailable Datadog query/response export"
    return result

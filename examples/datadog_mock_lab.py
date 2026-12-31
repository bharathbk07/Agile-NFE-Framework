"""Synthetic documented API-v2 response shape; never a real Datadog query."""
import argparse,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agile_nfe.demo import save
from agile_nfe.datadog_review import review
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output-dir",type=Path,required=True);out=p.parse_args().output_dir;out.mkdir(exist_ok=False)
    query={"data":{"type":"timeseries_request","attributes":{"from":1000,"to":3999,"interval":1000,"queries":[{"data_source":"metrics","name":"a","query":"avg:example.cpu{test_run_id:demo} by {test_run_id}"}],"formulas":[{"formula":"a"}]}}}
    response={"data":{"type":"timeseries_response","attributes":{"series":[{"query_index":0,"group_tags":["test_run_id:demo"],"unit":[{"name":"percent","scale_factor":1},None]}],"times":[1000,2000,3000],"values":[[25,50,75]]}}}
    save(out/"query.json",query);sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    results={}
    for name,points in (("complete",[25,50,75]),("missing",[25,None,75])):
        response["data"]["attributes"]["values"]=[points];save(out/(name+".json"),response)
        meta={"schema_version":"1","scope":{"application":"demo","environment":"fixture","revision":"r1","workload":"w1"},"run_id":"demo","query_sha256":sha(out/"query.json"),"response_sha256":sha(out/(name+".json")),"window_start_ms":1000,"window_end_ms":3999,"interval_ms":1000,"first_point_ms":1000,"expected_points":3,"group_tags":["test_run_id:demo"],"unit_name":"percent","unit_scale":1}
        save(out/(name+"-metadata.json"),meta);r=review(out/(name+"-metadata.json"),out/"query.json",out/(name+".json"))
        results[name]={k:r[k] for k in ("status","points","average","max","reason")}
    assert results["complete"]["status"]=="observed" and results["missing"]["status"]=="blocked"
    print(json.dumps({"scope":"synthetic API v2 shape only; no live Datadog calls","results":results},indent=2))
if __name__=="__main__":main()

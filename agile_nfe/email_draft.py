"""Compose a local release-review email from a reviewed gate result; never send."""
import hashlib
import html
import json
import math
from email.message import EmailMessage
from email import policy as email_policy
from pathlib import Path
from .gate import GateError,read_bytes,parse_json_bytes,MAX_JSON,bounded_text,validate_scope,identifier

STATES=("pass","fail","blocked")
COLORS={"pass":("#126846","#e8f6ee"),"fail":("#b4233e","#fdebef"),"blocked":("#8c570c","#fff3d9")}
ACTIONS={"pass":"Selected quality criteria passed. Review remaining coverage, risk and release approvals before promotion.",
         "fail":"Investigate failed criteria and retain the original evidence. Retest a corrected revision before promotion.",
         "blocked":"Request missing evidence or an approved criterion. Do not treat an unassessed gate as passing."}

def as_number(value):
    if value is None:return "TBD / unavailable"
    if type(value) not in (int,float) or not -1e15<=value<=1e15 or not math.isfinite(value):raise GateError("Invalid report number")
    return f"{value:.3f}".rstrip("0").rstrip(".") if type(value) is float else str(value)

def prepare(report_path):
    data=read_bytes(report_path,MAX_JSON)
    result=parse_json_bytes(data)
    if not isinstance(result,dict) or result.get("schema_version")!="1" or result.get("status") not in STATES or result.get("release_authorized") is not False:
        raise GateError("Unsupported gate output or unsafe release claim")
    regression=result.get("kind")=="regression";pipeline=result.get("kind")=="pipeline";scope=result.get("candidate_scope") if regression else result.get("scope")
    validate_scope(scope)
    if regression:validate_scope(result.get("baseline_scope"))
    rows=result.get("checks")
    if not isinstance(rows,list) or not 1<=len(rows)<=100:raise GateError("Invalid gate check list")
    ids=set();items=[]
    for c in rows:
        if not isinstance(c,dict) or c.get("status") not in STATES:raise GateError("Invalid check state")
        key=identifier(c.get("id"))
        if key in ids:raise GateError("Duplicate check")
        ids.add(key);label=bounded_text(c.get("label"),700);metric=bounded_text(c.get("metric"))
        reason=bounded_text(c.get("reason"),400)
        if pipeline:
            observed=c["status"].upper();target="Review scoped stage evidence";decision=observed
        elif regression:
            bv=as_number(c.get("baseline_actual"));cv=as_number(c.get("candidate_actual"));delta=as_number(c.get("delta"))
            mode=bounded_text(c.get("mode"));mode={"percentage_points":"pp","absolute_ms":"ms","relative_pct":"%"}.get(mode,mode)
            if c.get("absolute_status") not in STATES or c.get("regression_status") not in STATES:raise GateError("Invalid comparison status")
            nested={c["absolute_status"],c["regression_status"]}
            actual_status="fail" if "fail" in nested else "blocked" if "blocked" in nested else "pass"
            if actual_status!=c["status"]:raise GateError("Comparison check statuses disagree")
            observed=f"{bv} → {cv} (change {delta} {mode})"
            target=f"Absolute ≤ {as_number(c.get('candidate_limit'))}; change ≤ {as_number(c.get('max_increase'))} {mode}"
            decision=f"Absolute {c['absolute_status'].upper()} / regression {c['regression_status'].upper()}"
        else:
            observed=as_number(c.get("actual"));target="≤ "+as_number(c.get("limit"))
            # Show units where the metric contract identifies them.
            unit="%" if metric.endswith("_pct") else " ms" if metric.endswith("_ms") else ""
            observed+=unit if c.get("actual") is not None else "";target+=unit if c.get("limit") is not None else ""
            decision=c["status"].upper()
            if c["status"] in ("pass","fail") and (c.get("actual") is None or c.get("limit") is None):raise GateError("Assessed check lacks evidence value or criterion")
        items.append(dict(id=key,label=label,metric=metric,status=c["status"],observed=observed,target=target,decision=decision,reason=reason))
    counts={state:sum(x["status"]==state for x in items) for state in STATES}
    overall="fail" if counts["fail"] else "blocked" if counts["blocked"] else "pass"
    if result["status"]!=overall:raise GateError("Gate and check outcomes disagree")
    selected=sorted(items,key=lambda r:({"fail":0,"blocked":1,"pass":2}[r["status"]],r["id"]))[:12]
    return dict(scope=scope,kind="Pipeline quality decision" if pipeline else "Baseline regression" if regression else "Absolute quality gate",status=overall,counts=counts,items=selected,omitted=len(items)-len(selected),result_sha256=hashlib.sha256(data).hexdigest(),action=ACTIONS[overall],release_authorized=False)

def generate(report_path,output):
    r=prepare(report_path)
    esc=lambda x:html.escape(str(x),quote=True)
    state=r["status"];fg,bg=COLORS[state];scope=r["scope"]
    subject=f"[NFE {state.upper()}] {scope['application']} · {scope['revision']} · {scope['environment']}"
    sections=[]
    for row in r["items"]:
        c,b=COLORS[row["status"]]
        sections.append(f'<tr><td style="padding:14px;border-bottom:1px solid #e4e9ef;font-size:14px"><strong>{esc(row["id"])}</strong><br><span style="color:#52677e">{esc(row["label"])} · {esc(row["metric"])}</span><br><span style="color:{c};font-weight:bold">{esc(row["status"].upper())}</span> · {esc(row["decision"])}<br>Observed: <strong>{esc(row["observed"])}</strong><br>Criterion: {esc(row["target"])}<br><span style="color:#52677e">{esc(row["reason"])}</span></td></tr>')
    summary=''.join(f'<td width="33%" style="padding:13px;background:{COLORS[s][1]};color:{COLORS[s][0]};border:4px solid #ffffff"><strong style="font-size:24px">{r["counts"][s]}</strong><br>{s.upper()}</td>' for s in STATES)
    body=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(subject)}</title></head><body style="margin:0;background:#f2f5fa;color:#182b43;font-family:Arial,sans-serif"><table role="presentation" width="100%" cellspacing="0" cellpadding="12" style="background:#f2f5fa"><tr><td align="center"><table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:680px;background:white;border:1px solid #dce4ef"><tr><td style="background:#17283f;color:#fff;padding:24px"><span style="font-size:12px;letter-spacing:2px">AGILE NFE · RELEASE REVIEW</span><h1 style="font-size:25px;margin:10px 0">{esc(scope["application"])} / {esc(scope["revision"])}</h1><p style="margin:0;font-size:14px">{esc(scope["environment"])} · {esc(r["kind"])}</p></td></tr><tr><td style="padding:24px"><table role="presentation" width="100%" cellspacing="0"><tr><td style="background:{bg};color:{fg};padding:18px"><strong style="font-size:24px">{state.upper()}</strong><p style="margin:7px 0 0">{esc(r["action"])}</p></td></tr></table><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:12px"><tr>{summary}</tr></table><h2 style="font-size:18px">Decision-driving checks</h2><table width="100%" cellspacing="0" cellpadding="0">{''.join(sections)}</table><p style="font-size:13px;color:#52677e">{r["omitted"]} additional checks not shown. Review the full source report.</p><h2 style="font-size:18px">Scope and evidence</h2><p>Workload: {esc(scope["workload"])}</p><p style="font-size:12px;overflow-wrap:anywhere">Result file SHA-256: {esc(r["result_sha256"])}</p><p style="color:#52677e;font-size:12px">This is a locally generated draft from a reviewed result file, not independent evidence attestation or release approval. Verify intended audience and attachment redaction before sending.</p></td></tr></table></td></tr></table></body></html>'''
    text=subject+"\n\n"+r["action"]+"\n"+" | ".join(f"{s.upper()}: {r['counts'][s]}" for s in STATES)+"\n\n"
    for x in r["items"]:text+=f"{x['status'].upper()} · {x['id']} ({x['label']})\nObserved: {x['observed']} | Criterion: {x['target']}\n{x['decision']}: {x['reason']}\n\n"
    text+=f"Workload: {scope['workload']}\nResult file SHA-256: {r['result_sha256']}\n{r['omitted']} additional checks not shown. Review full source report.\nLocal review draft only; no release authorization.\n"
    output=Path(output);output.mkdir(exist_ok=False)
    (output/"subject.txt").write_text(subject+"\n",encoding="utf-8");(output/"email.txt").write_text(text,encoding="utf-8");(output/"email.html").write_text(body,encoding="utf-8")
    eml=EmailMessage(policy=email_policy.SMTP);eml["Subject"]=subject;eml.set_content(text);eml.add_alternative(body,subtype="html")
    (output/"email.eml").write_bytes(eml.as_bytes())
    return {"draft_created":True,"sent":False,"subject":subject,"status":state,"counts":r["counts"],"result_sha256":r["result_sha256"],"release_authorized":False}

"""Self-contained, escaped HTML and JSON gate receipts."""
import html
import json
from pathlib import Path

def render(result):
    def esc(v):return html.escape(str(v),quote=True)
    rows=[]
    for r in result["checks"]:
        values=[r["id"],r["label"],r["metric"],r["samples"],r["actual"] if r["actual"] is not None else "—",r["limit"] if r["limit"] is not None else "TBD",r["status"].upper(),r["reason"]]
        rows.append("<tr>"+"".join("<td>"+esc(v)+"</td>" for v in values)+"</tr>")
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NFE Quality Gate</title><style>
body{margin:0;background:#f5f7fa;font:15px system-ui,sans-serif;color:#172335}main{max-width:1150px;margin:36px auto;padding:28px}h1{font-size:28px}section{border:1px solid #dfe4ed;background:#fff;padding:22px;border-radius:14px;margin:18px 0;overflow:auto}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:11px;border-bottom:1px solid #e3e7ee}th{background:#edf2fa} .pass{color:#137248}.fail{color:#b42442}.blocked{color:#975b10}code{overflow-wrap:anywhere}</style></head><body><main><p>AGILE NFE · EVIDENCE-BASED QUALITY GATE</p><h1 class='"""+esc(result["status"])+"""'>"""+esc(result["status"].upper())+"""</h1><p>Only selected checks are assessed; this is not a deployment authorization.</p><section><h2>Run scope</h2><p>"""+esc(json.dumps(result["scope"]))+"""</p><p>Run: """+esc(result["run_id"])+""" · Producer: """+esc(result["producer"])+"""</p><code>Evidence SHA-256: """+esc(result["evidence_sha256"])+"""</code><p><code>Policy SHA-256: """+esc(result["policy_sha256"])+"""</code></p></section><section><h2>Quality checks</h2><table><thead><tr><th>Check</th><th>Label</th><th>Metric</th><th>Samples</th><th>Actual</th><th>Limit</th><th>Status</th><th>Reason</th></tr></thead><tbody>"""+''.join(rows)+"""</tbody></table></section><section><h2>Limitations</h2><ul>"""+''.join("<li>"+esc(x)+"</li>" for x in result["limitations"])+"""</ul></section></main></body></html>"""

def write_report(output,result):
    output=Path(output)
    output.mkdir(exist_ok=False)
    (output/"gate.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    (output/"gate.html").write_text(render(result),encoding="utf-8")

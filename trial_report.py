"""Render the verified comparison without network access or raw model reasoning."""
import html
import json
from pathlib import Path
import comparison as c

ROOT=Path(__file__).resolve().parent
FIELDS=dict(schema="Exact JSON keys",paths="Exact citation paths",roots="Distinct test sources",
            remaining_tests="Surviving tests",remaining_approvals="Surviving approvals",
            directive="Governing rule citation",behavior_changed="Behavior change",
            counterexample_cents="Exact counterexample",execute="Executable counterexample / equivalence",
            verdict="Verdict")
ARMS=("full","retrieved")

def ledger():
    p=ROOT/"trial-status.json"
    return c.parse((p if p.exists() else ROOT/"ledger.json").read_bytes())

def case_rows(live):
    for case,outcome in live["pairs"].items():
        values=[]
        for arm in ARMS:
            row=live["requests"][case+"-"+arm]
            if row["exact"] is True: desc="Exact"
            elif row["exact"] is None: desc=row["status"].capitalize()
            elif row["status"]=="response": desc=f"Partial ({sum(row['fields'].values())}/10)"
            else: desc=row["status"].capitalize()
            values.append(desc)
        yield (case.upper(),*values,outcome.capitalize())

def field_rows(live):
    for field,label in FIELDS.items():
        yield (label,*(f"{live['arms'][arm]['fields'][field]}/{live['arms'][arm]['scored']}" if live['arms'][arm]['scored'] else "—" for arm in ARMS))

def overview(live):
    data=ledger()
    attempts=data["attempts"]
    if not attempts: return "No live checkout comparison has been run."
    complete=live["complete_pairs"]
    full=live["arms"]["full"]; retrieved=live["arms"]["retrieved"]
    if all(r["status"]=="response" for r in data["requests"]):
        opening=f"Savant returned answers to all {attempts} requests."
    else:
        opening=f"Of eight planned requests, {attempts} were attempted and {complete} of four pairs could be scored."
    return (f"{opening} With the full history, Savant got {full['exact']} of {full['scored']} cases entirely right. "
            f"With linked records, it got {retrieved['exact']} of {retrieved['scored']} entirely right.")

def usage_rows():
    for r in ledger()["requests"]:
        u=r.get("usage") or {}
        yield (r["id"],str(r["records"]),r["status"],
               str(u.get("prompt_tokens","—")),str(u.get("completion_tokens","—")),
               str(u.get("reasoning_tokens","—")),
               str(r["latency"]) if r.get("latency") is not None else "—")

def table(headers, rows):
    return ("| "+" | ".join(headers)+" |\n| "+" | ".join("---" for _ in headers)+" |\n"+
            "\n".join("| "+" | ".join(map(str,row))+" |" for row in rows))

def interpretation(live):
    total=live["arms"]["full"]["scored"]+live["arms"]["retrieved"]["scored"]
    rows=list(live["requests"].values())
    if total and sum(r["status"]=="truncated" for r in rows)==total:
        return "Every scored response exhausted the output cap. The matched comparison establishes a budget limitation but provides no substantive answer-quality result for either arm."
    if not total:
        return "There are no scored live responses, so no answer-quality comparison is available."
    if live["complete_pairs"]==0:
        return "There are no complete pairs. Individual results remain available, but the arms cannot be compared."
    counts=live["counts"]
    outcome=(f"Both methods got {counts['both']} cases right. Full history alone got {counts['full only']} right; "
             f"linked retrieval alone got {counts['retrieved only']} right.")
    if counts["neither"]:
        outcome += f" Neither was fully right in {counts['neither']} cases."
    if counts["full only"]==counts["retrieved only"]:
        outcome += " The methods tied."
    else:
        winner="Full history" if counts["full only"]>counts["retrieved only"] else "Linked retrieval"
        outcome += f" {winner} got more of these cases right."
    return outcome+" Four related cases are too few to say which method is generally better."


def usage_summary():
    rows=ledger()["requests"]
    if not all(isinstance(r.get("usage"),dict) for r in rows):
        return ""
    full=sum(r["usage"]["prompt_tokens"] for r in rows if r["id"].endswith("-full"))
    retrieved=sum(r["usage"]["prompt_tokens"] for r in rows if r["id"].endswith("-retrieved"))
    generated=sum(r["usage"]["completion_tokens"] for r in rows)
    reasoning=sum(r["usage"]["reasoning_tokens"] or 0 for r in rows)
    elapsed={arm:sum(r["latency"] for r in rows if r["id"].endswith("-"+arm)) for arm in ARMS}
    outputs={arm:sum(r["usage"]["completion_tokens"] for r in rows if r["id"].endswith("-"+arm)) for arm in ARMS}
    return (f"The eight requests used {full+retrieved:,} input tokens in total: {full:,} for the full history and {retrieved:,} for linked records "
            f"({(1-retrieved/full)*100:.1f}% fewer). Savant generated {generated:,} tokens, including {reasoning:,} reasoning tokens. "
            f"The full-history requests generated {outputs['full']:,} tokens in {elapsed['full']:.1f} seconds altogether; "
            f"the linked-record requests generated {outputs['retrieved']:,} in {elapsed['retrieved']:.1f} seconds. "
            "Retrieval used fewer input tokens, but took longer in this test.")
    
def path_discrepancies(live):
    result=[]
    for r in ledger()["requests"]:
        code=r["id"]
        scored=live["requests"][code]
        if scored["status"]!="response" or scored["fields"]["paths"]:
            continue
        answer=c.parse(r["answer"])
        key=c.parse((ROOT/f"frozen/truth/{code[0]}.json").read_bytes())["key"]
        if not isinstance(answer,dict) or not isinstance(answer.get("paths"),list) or not all(isinstance(p,list) and all(isinstance(v,str) for v in p) for p in answer["paths"]):
            continue
        have={tuple(p) for p in answer["paths"]}; want={tuple(p) for p in key["paths"]}
        fmt=lambda paths: "; ".join(" → ".join(p) for p in sorted(paths)) or "—"
        result.append((code,fmt(want-have),fmt(have-want)))
    return result

def markdown(live):
    return (overview(live)+"\n\n"+interpretation(live)+"\n\n"
          +"Both methods used Savant 1.4, seed 42, high reasoning and the same 32,768-token limit, including reasoning. The first trial ran out of tokens at 2,048 on all eight requests. For the second trial, we raised the token limit and allowed a longer HTTP timeout. We kept the prompts unchanged and used no retries, tools or extra context. The first trial is in FIRST-TRIAL-RESULTS.md. We report the two trials separately. See RERUN-PROTOCOL.md and rerun-manifest.json for the exact settings.\n\n"
          +table(("Case","Full history","Linked retrieval","Pair outcome"),case_rows(live))+"\n\n"
          +"### Exact field checks\n\n"+table(("Required field","Full history","Linked retrieval"),field_rows(live))+"\n\n"
          +("### Citation-path discrepancies\n\n"+table(("Request","Expected paths absent","Returned paths not expected"),path_discrepancies(live))+"\n\n" if path_discrepancies(live) else "")
          +"### Request accounting\n\n"+usage_summary()+"\n\n"+table(("Request","Records","Provider status","Input tokens","Output tokens","Reasoning tokens","Seconds"),usage_rows())+"\n\n"
          +"Source: [SubQ Chat Completions documentation](https://docs.subq.ai/endpoints/chat-completions-api/). "
          +"The [published model prices](https://docs.subq.ai/using-the-api/models/) listed free input and output on December 18. "
          +"We saved the original answers, token counts and timings. The API confirms the model ID and token use, but not its internal sampling or reasoning configuration. We did not save the model’s hidden reasoning text. "
          +"All records are synthetic. Based on the published prices, the API cost was US$0. We did not check the invoice separately.\n")

def web_table(headers,rows,label):
    esc=lambda v:html.escape(str(v))
    return ('<table aria-label="'+esc(label)+'"><thead><tr>'+
            ''.join(f'<th scope="col">{esc(h)}</th>' for h in headers)+
            '</tr></thead><tbody>'+''.join('<tr>'+''.join(
            f'<{"th" if i==0 else "td"}'+(' scope="row"' if i==0 else '')+'>'+
            esc(v)+f'</{"th" if i==0 else "td"}>' for i,v in enumerate(row))+'</tr>' for row in rows)
            +'</tbody></table>')

def html_section(live):
    return ('<section id="trial" aria-labelledby="trialTitle" class="panel"><span class="tag">Checkout comparison · December 18</span>'
            '<h2 id="trialTitle">Did Savant need the whole history?</h2><p>'+html.escape(overview(live))+'</p><p>'+html.escape(interpretation(live))+'</p>'
            '<p>We gave Savant the same four questions twice, once with the full history and once with linked records. Both used a 32,768-token limit. In a separate earlier trial, all eight requests ran out of tokens at 2,048 without giving an answer.</p>'
            +web_table(("Case","Full history","Linked retrieval","Pair outcome"),case_rows(live),"Exact results by case")
            +'<details><summary>See field checks and token use</summary>'
            +web_table(("Required field","Full","Retrieved"),field_rows(live),"Exact checks by field")
            +'<p>'+html.escape(usage_summary())+'</p>'
            +'<p>The source package includes the original answers, token counts and scoring code. '
            'This checkout comparison is separate from the recorded transit experiment.</p>'
            +'</details></section>')

if __name__=="__main__":
    print(markdown(c.report()["live_checkout"]))

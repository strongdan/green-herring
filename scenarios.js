"use strict";
// Bounded JavaScript port of the Python implementations and independent rules.
// Browser tests compare EVERY verdict and value against Python; no arbitrary code.
function checkRefundRevisions(events){
 const seen=new Map();
 for(const e of events){
  const id=JSON.stringify([e.id,e.revision]);
  const value=JSON.stringify([e.amount,e.status]);
  if(seen.has(id)&&seen.get(id)!==value)throw Error("Conflicting refund records for the same ID and revision");
  seen.set(id,value);
 }
}
function implementation(key,c,v){
 if(key==="permissions"){
  if(v==="unsafe"||!c.valid||!c.tenant)return false;
  if(c.path==="login")return c.grant;
  if(!c.issued)return false;
  return v==="fixed"||(v==="partial"&&c.path==="session")?c.grant:true;
 }
 if(key==="billing"){
  if(v==="unsafe"||!c.used||c.posted)return 0;
  const premium=v==="fixed"?c.effective:v==="partial"?(c.opening&&c.effective):c.opening;
  return premium?800:0;
 }
 if(key==="privacy"){
  if(!c.exists)return false;
  if(!c.deleted)return true;
  if(v==="unsafe")return false;
  if(v==="fixed")return c.store==="restricted-archive"&&c.hold;
  if(v==="partial")return !["profile","cache","search"].includes(c.store);
  return c.store!=="profile";
 }
 if(key==="reporting"){
  checkRefundRevisions(c.events);
  let refunds;
  if(v==="unsafe")return c.sales;
  if(v==="fixed"){
   const latest=new Map();
   for(const e of c.events){if(!latest.has(e.id)||e.revision>latest.get(e.id).revision)latest.set(e.id,e)}
   refunds=[...latest.values()].filter(e=>e.status==="settled").map(e=>e.amount);
  }else{
   refunds=c.events.filter(e=>e.status==="settled").map(e=>e.amount);
   if(v==="partial")refunds=[...new Set(refunds)];
  }
  return c.sales-refunds.reduce((a,b)=>a+b,0);
 }
 throw Error("Unknown scenario");
}
function ruleValue(key,c,policy){
 if(key==="permissions"){
  const allowed=[["login",true,false,true,true]];
  for(const path of ["session","api","export-job"]){
   allowed.push([path,true,true,true,true]);
   if(policy==="historical")allowed.push([path,false,true,true,true]);
  }
  return allowed.some(x=>x.every((v,i)=>v===[c.path,c.grant,c.issued,c.valid,c.tenant][i]));
 }
 if(key==="billing"){
  const entitled=policy==="historical"?c.opening:c.effective;
  return entitled===true&&c.used===true&&c.posted===false?800:0;
 }
 if(key==="privacy"){
  const removed=new Set(c.deleted?(policy==="historical"?["profile"]:["profile","cache","search","export","restricted-archive"]):[]);
  if(policy!=="historical"&&c.hold)removed.delete("restricted-archive");
  return c.exists&&!removed.has(c.store);
 }
 if(key==="reporting"){
  checkRefundRevisions(c.events);
  const eligible=c.events.filter(e=>policy!=="historical"||e.source==="ledger");
  let total=0;
  for(const id of new Set(eligible.map(e=>e.id))){
   const newest=eligible.filter(e=>e.id===id).sort((a,b)=>b.revision-a.revision)[0];
   if(newest.status==="settled")total+=newest.amount;
  }
  return c.sales-total;
 }
 throw Error("Unknown rule");
}
function assess(key,version,policy){
 if(!Object.hasOwn(SCENARIOS,key)||!Object.hasOwn(SCENARIOS[key].variants,version)
    ||!Object.hasOwn(SCENARIOS[key].rules,policy))throw Error("Unknown scenario, version or policy");
 return SCENARIOS[key].cases.map(row=>{
  const actual=implementation(key,row.input,version),expected=ruleValue(key,row.input,policy);
  return {...row,actual,expected,passed:actual===expected};
 });
}
const el=id=>document.getElementById(id);
let active="permissions";
function text(id,value){el(id).textContent=value}
function format(key,val){
 const mode=SCENARIOS[key].format;
 return mode==="access"?(val?"Allow":"Deny"):mode==="retention"?(val?"Retain":"Remove"):new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(val/100);
}
function renderScenario(key){
 active=key;const model=SCENARIOS[key];
 for(const btn of document.querySelectorAll("[data-scenario]"))btn.setAttribute("aria-pressed",String(btn.dataset.scenario===key));
 text("scenario-title",model.question);text("scenario-desc",model.description);text("code-text",model.code);
 const options=el("code");options.replaceChildren();
 for(const [id,name] of Object.entries(model.variants)){const option=document.createElement("option");option.value=id;option.textContent=name;options.append(option)}
 el("policy").value="current";
 const history=el("history");history.replaceChildren();
 for(const [id,name,description] of model.sources){
  const li=document.createElement("li");
  const h=document.createElement("b");h.textContent=name;
  const ref=document.createElement("code");ref.textContent=id;
  const p=document.createElement("p");p.textContent=description;
  li.append(h,ref,p);history.append(li);
 }
 run();
}
function run(){
 const v=el("code").value,policy=el("policy").value,data=SCENARIOS[active],rows=assess(active,v,policy);
 const misses=rows.filter(r=>!r.passed),existing=rows.filter(r=>r.existing);
 const oldPassed=existing.filter(r=>r.passed).length;
 text("ruleNote",data.rules[policy]);text("policy-kind",policy==="historical"?"Earlier rule (changes behavior)":policy==="reworded"?"Reworded rule (same behavior)":"Current requirement");
 text("suite-count",oldPassed+" / "+existing.length);text("domain-count",(rows.length-misses.length)+" / "+rows.length);
 el("suite-metric").classList.toggle("bad",oldPassed!==existing.length);el("domain-metric").classList.toggle("bad",misses.length>0);
 text("headline",misses.length?"Requirement mismatch":"All checked cases pass");
 el("verdict").classList.toggle("fail",misses.length>0);
 const first=misses[0];
 text("finding",first?first.label+": actual "+format(active,first.actual)+", expected "+format(active,first.expected)+".":"No mismatches in this test set.");
 text("counterexample-input",JSON.stringify(first?first.input:rows[0].input,null,2));
 text("input-label",first?"First failing input":"Example passing input");
 const list=el("rows");list.replaceChildren();
 for(const row of rows.filter(r=>r.show)){
  const tr=list.insertRow();if(!row.passed)tr.className="focus";
  for(const cell of [row.label,format(active,row.actual),format(active,row.expected),row.passed?"Pass":"Fail"]){tr.insertCell().textContent=cell}
 }
 text("scope-note",active==="reporting"?"The table shows selected cases. The checks include different feeds, revisions and statuses, but are not a full accounting audit.":"The table shows selected cases. The counts include all the example inputs and the original tests.");
 text("command","python3 -B scenarios.py --scenario "+active+" --version "+v+" --policy "+policy);
 text("expected-exit","Expected exit code "+(misses.length?1:0)+".");
 text("test-summary",misses.length+" mismatch"+(misses.length===1?"":"es")+" across "+rows.length+" checked cases.");
}
document.querySelectorAll("[data-scenario]").forEach(b=>b.addEventListener("click",()=>renderScenario(b.dataset.scenario)));
el("check-form").addEventListener("submit",e=>{e.preventDefault();run()});
for(const id of ["policy","code"])el(id).addEventListener("change",run);
renderScenario("permissions");

// Unanimous is a separate, hand-authored synthetic evidence graph.
const approvalPaths=[
 ["Quinn","Release summary","Auth test run AC-T01"],
 ["Jin","Approval checklist","Auth test run AC-T01"],
 ["Ari","Security review note","Release summary","Auth test run AC-T01"],
 ["Mara","Release summary","Auth test run AC-T01"],
 ["Ruth","Approval checklist","Auth test run AC-T01"],
 ["Eli","Auth test run AC-T01"],
 ["Lee","Independent API probe AC-T02"]
];
let selected=0,off=false;
function drawEvidence(){
 const count=el("control").checked?7:6;
 if(selected>=count)selected=0;
 const list=approvalPaths.slice(0,count),valid=list.filter(path=>!off||path.at(-1)!=="Auth test run AC-T01");
 const independent=new Set(valid.map(p=>p.at(-1))).size;
 el("people").replaceChildren();
 list.forEach((path,i)=>{
  const b=document.createElement("button");b.type="button";b.setAttribute("aria-pressed",String(i===selected));b.setAttribute("aria-controls","chain");
  b.textContent=path[0];const span=document.createElement("span");span.textContent=i===6?"Hold (test cited)":valid.includes(path)?"Test cited":"Test withdrawn";b.setAttribute("aria-label",path[0]+", "+span.textContent);b.append(span);
  b.onclick=()=>{selected=i;drawEvidence();el("people").children[i].focus({preventScroll:true})};el("people").append(b);
 });
 const path=list[selected];el("chain").replaceChildren();
 path.forEach((name,i)=>{
  const li=document.createElement("li"),b=document.createElement("b");b.textContent=i===0?name+(selected===6?" held release":" signed off"):name;li.append(b);
  const p=document.createElement("span");p.textContent=i===path.length-1?(off&&name.includes("AC-T01")?"Withdrawn test evidence":name.includes("AC-T02")?"Independent receipt (found a failure)":"Original test evidence"):i?"Cited by previous record":"Relied on the record below";li.append(p);el("chain").append(li);
 });
 const approvals=valid.filter(p=>p[0]!=="Lee").length;
 text("count",approvals+(approvals===1?" approval backed":" approvals backed")+(count===7?", 1 hold backed":""));
 text("sourcecount",independent+(independent===1?" independent test run cited":" independent test runs cited"));
 text("explain",off?"The six original signatures still exist, but their evidence is withdrawn.":"Six approvals depend on AC-T01, which never exercised issued credentials after suspension.");
 el("sources").classList.toggle("off",off);
 text("withdraw",off?"Restore shared test":"Withdraw shared test");
 text("remaining","AC-T02: An independent API probe used a token issued before suspension. Access was allowed. That is a failure under the current requirement."+(count===7?" Lee cited it to hold the release.":" No original approver cited this receipt.")+" Withdrawing AC-T01 never changes code behavior.");
}
el("control").addEventListener("change",drawEvidence);
el("withdraw").addEventListener("click",()=>{off=!off;drawEvidence()});
drawEvidence();
for(const button of document.querySelectorAll(".swap")){
 button.onclick=()=>{
  const active=button.getAttribute("aria-pressed")!=="true";
  const [original,alternative]=document.getElementById(button.getAttribute("aria-controls")).children;
  original.hidden=active;alternative.hidden=!active;button.setAttribute("aria-pressed",String(active));
 };
}

// The browser switches between outcomes from the same verified offline Git replay.
function selectGitRule(changed){
 el("git-original").setAttribute("aria-pressed",String(!changed));
 el("git-changed").setAttribute("aria-pressed",String(changed));
 el("git-original-panel").hidden=changed;
 el("git-changed-panel").hidden=!changed;
}
el("git-original").addEventListener("click",()=>selectGitRule(false));
el("git-changed").addEventListener("click",()=>selectGitRule(true));
// Start the replay at the original result when activated from the introduction.
document.querySelector(".replay-entry").addEventListener("click",()=>selectGitRule(false));

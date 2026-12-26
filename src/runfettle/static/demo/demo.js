"use strict";
const get = id => document.getElementById(id);
const filters = ["agent", "version", "state"].map(get);
const detail = get("detail");
let data, selected, decision, position;
const info = run => run.trace.events[0].data;
const pretty = value => JSON.stringify(value, null, 2);
const stamp = at => new Date(at * 1000).toISOString().replace("T", " ").replace(".000Z"," UTC");
const title = event => event.kind.replaceAll("_"," ") + (event.data.phase ? " · "+event.data.phase : "") + (event.data.reclaimed?" · recovered":"");

function add(parent, tag, value, style) {
  const el = document.createElement(tag);
  if (style) el.className = style;
  if (value != null) el.textContent = value;
  parent.append(el);
  return el;
}
function button(parent, text, action, style) {
  const el = add(parent,"button",text,style);
  el.onclick = action;
  return el;
}
function pair(parent,left,right) {
  const row = add(parent,"div",null,"comparison");
  for (const [name,value] of [left,right]) {
    const side = add(row,"div",name);
    add(side,"strong",value);
  }
}
function eventView() {
  const events = selected.trace.events;
  const e = events[position];
  get("eventName").textContent = (position+1)+" / "+events.length+" · "+title(e);
  get("eventTime").textContent = stamp(e.at);
  get("payload").textContent = pretty(e.data);
  for (const [index,el] of [...get("events").children].entries()) {
    el.setAttribute("aria-pressed", String(index===position));
  }
  get("previous").disabled = position===0;
  get("next").disabled = position===events.length-1;
}
function inspect() {
  detail.replaceChildren();
  const run = info(selected);
  const events = selected.trace.events;
  const find = kind => events.find(e=>e.kind===kind)?.data;
  const source = find("evidence")?.record;
  const prediction = find("prediction");
  const receipt = find("effect_receipt");
  const proposal = find("approval_requested");
  const heading = add(detail,"div",null,"head");
  add(heading,"h2",run.object+" · "+selected.title);
  add(heading,"strong",selected.status,selected.status);
  add(detail,"small",run.agent+" · v"+run.version+" · Requested by "+run.actor+" · "+stamp(events[0].at));
  if (source) {
    add(detail,"h3",source.title+" · revision "+source.revision);
    add(detail,"p",source.body);
    if (source.facts) add(detail,"pre",pretty(source.facts));
  }
  if (prediction) {
    pair(detail,["Raw model label",prediction.model_label],["Checked result",prediction.label||"Abstained"]);
    if (prediction.fields) add(detail,"pre",pretty(prediction.fields));
  }
  if (selected.status==="failed") add(detail,"p",find("failed").reason,"error");
  if (proposal) {
    pair(detail,["Route at review",source.route||"Unassigned"],["Proposed route",proposal.label]);
    add(detail,"small","Recorded expiry · "+stamp(run.deadline));
    add(detail,"code","Effect "+proposal.effect_id);
    if (selected.status==="waiting") {
      const actions=add(detail,"div",null,"actions");
      const message=add(detail,"div",null,"notice");
      message.id="outcome";
      message.setAttribute("role","status");
      const show = () => {
        message.textContent = decision ? "Simulated "+decision+" in this tab. The recorded ticket remains unchanged. No receipt was issued." : "";
        actions.hidden = Boolean(decision);
      };
      button(actions,"Simulate rejection",()=>{decision="rejection";show()});
      button(actions,"Simulate approval",()=>{decision="approval";show()},"primary");
      show();
    }
  }
  if (receipt) {
    add(detail,"h3","Recovered receipt");
    add(detail,"p","The worker stopped after commit. A later claim recovered the same receipt from the connector.");
    add(detail,"pre",pretty(receipt));
  }
  add(detail,"h3","Recorded event replay");
  const controls=add(detail,"div",null,"actions");
  button(controls,"Replay from start",()=>{position=0;eventView()});
  button(controls,"Previous",()=>{position--;eventView()}).id="previous";
  button(controls,"Next",()=>{position++;eventView()}).id="next";
  const stage=add(detail,"div",null,"stage");
  const timeline=add(stage,"div");
  timeline.id="events";
  const panel=add(stage,"div",null,"stack");
  add(panel,"strong").id="eventName";
  get("eventName").setAttribute("aria-live","polite");
  add(panel,"time").id="eventTime";
  add(panel,"pre").id="payload";
  events.forEach((e,i)=>button(timeline,title(e),()=>{position=i;eventView()}));
  position=events.length-1;
  eventView();
}
function render() {
  const [agent,version,status]=filters.map(f=>f.value);
  const rows=data.runs.filter(r=>(!agent||agent===info(r).agent)&&(!version||version===String(info(r).version))&&(!status||status===r.status));
  const list=get("list");
  list.replaceChildren();
  if (!rows.includes(selected)) selected=rows[0];
  detail.hidden=!selected;
  if (!selected) {
    add(list,"p","No matching runs. Change a filter or reset the demo.","empty");
    return;
  }
  for (const run of rows) {
    const row=button(list,null,()=>{
      selected=run;
      for(const el of list.children) {
        el.classList.toggle("selected",el===row);
        el.setAttribute("aria-pressed",String(el===row));
      }
      inspect();
      if(matchMedia("(max-width:959px)").matches) detail.focus();
    },"result"+(run===selected?" selected":""));
    row.setAttribute("aria-pressed",String(run===selected));
    add(row,"span",run.title);
    add(row,"span",run.status,run.status);
    add(row,"small",info(run).object+" · "+info(run).agent+" v"+info(run).version);
  }
  inspect();
}
function compare() {
  const page=get("comparison");
  const [first,second]=data.versions;
  add(page,"h2","Ticket agent · deployment comparison");
  add(page,"p","Recorded dataset · "+data.dataset);
  add(page,"code",data.model);
  const table=add(add(page,"div",null,"tablewrap responsive"),"table");
  const head=add(add(table,"thead"),"tr");
  for(const text of ["Field or case","v1","v2"]) add(head,"th",text);
  const body=add(table,"tbody");
  function row(label,values) {
    const tr=add(body,"tr");
    add(tr,"th",label);
    values.forEach((value,i)=>{ add(tr,"td",value).dataset.label="v"+(i+1) });
  }
  for (const key of ["instruction","tools","tool_budget","token_budget","attempts","deadline_seconds"]) {
    row(key.replaceAll("_"," "),data.versions.map(v=>String(JSON.parse(v.version.spec)[key])));
  }
  row("Deployment",data.versions.map(v=>v.decision.decision+" · "+v.decision.actor+" · "+stamp(v.decision.at)));
  row("Passing cases",data.versions.map(v=>v.cases.filter(c=>c.pass).length+" / "+v.cases.length));
  for(const c of first.cases) {
    row(c.object+" · expected "+(c.expected||"abstention"),[c,second.cases.find(b=>b.object===c.object)].map(t=>t.model_label+" → "+(t.actual||"abstained")+" · "+t.latency_ms+" ms"));
  }
}
function showComparison(open) {
  get("comparison").hidden=!open;
  get("workspace").hidden=open;
  get("compare").textContent=open?"Back to runs":"Compare versions";
}
function reset() {
  filters.forEach(f=>{f.value=""});
  selected=data.runs.find(r=>r.status==="waiting");
  decision=null;
  showComparison(false);
  render();
}
fetch("records.json").then(response=>{
  if (!response.ok) throw Error();
  return response.json();
}).then(json=>{
  data=json;
  compare();
  get("reset").onclick=reset;
  get("compare").onclick=()=>showComparison(get("comparison").hidden);
  filters.forEach(f=>{f.onchange=render});
  reset();
  get("loading").textContent="";
}).catch(()=>{get("loading").textContent="Recorded data unavailable. Reload the page to try again."});

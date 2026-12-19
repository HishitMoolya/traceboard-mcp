"use strict";
const $ = selector => document.querySelector(selector);
const make = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
const modes = {
  search_code: ["Search code", "M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0", ["query", "repo?", "kind"]],
  plan_change: ["Plan a change", "M4 5l2 2 3-4M4 13l2 2 3-4M4 20h16M13 6h7M13 14h7", ["repo", "paths", "depth"]],
  trace_imports: ["Trace imports", "M6 8v8M6 13q12 0 12-5M9 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M21 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M9 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0", ["repo", "path", "direction", "depth"]],
  inspect_file: ["Inspect file", "M6 2h8l5 5v15H5V2h1M13 2v6h6M9 12h6M9 16h6", ["repo", "path"]],
  compare_repositories: ["Compare repos", "M3 4h7v16H3zM14 4h7v16h-7z", ["left", "right"]],
  list_files: ["Browse files", "M2 5h7l3 3h10v12H2zM3 11h18", ["repo", "prefix", "tests_only"]],
  list_repositories: ["Repositories", "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z", []]
};
let serial = 0, generation = 0, raw = false, current, repos, tools, record, protocol;
async function rpc(method, params, notify = false) {
  const req = {jsonrpc: "2.0", method, params};
  if (!notify) req.id = ++serial;
  const headers = {"Content-Type":"application/json", Accept:"application/json, text/event-stream"};
  if (protocol) headers["MCP-Protocol-Version"] = protocol;
  const response = await fetch("/mcp", {method:"POST", headers, body:JSON.stringify(req)});
  if (!response.ok) throw Error("Server returned HTTP " + response.status);
  if (notify) return;
  const {result, error} = await response.json();
  if (error) throw Error(error.message);
  if (result.isError) throw Error(result.content[0].text);
  return result;
}
function call(name, args) {
  return rpc("tools/call", {name, arguments:args}).then(r => r.structuredContent);
}
function notice(text, cls="notice") { $("#out").append(make("p", text, cls)); }
function row(kind, title, details, url) {
  const el = make("div", undefined, "hit"), block = make("div");
  block.append(make("b", title), make("small", details));
  el.append(make("span", kind, "kind"), block);
  if (url && url.startsWith("https://github.com/")) {
    const a = make("a", "Source ↗");
    a.href = url; a.target = "_blank"; a.rel = "noopener"; el.append(a);
  }
  $("#out").append(el);
}
function draw() {
  $("#results").setAttribute("aria-pressed", String(!raw));
  $("#json").setAttribute("aria-pressed", String(raw));
  $("#out").replaceChildren();
  if (!record) return;
  const {data:d, name, req} = record;
  if (raw) {
    $("#out").append(make("pre", JSON.stringify({request:{method:"tools/call",
      params:{name,arguments:req}}, structuredContent:d}, null, 2)));
    return;
  }
  if (d.hits) {
    for (const h of d.hits) row(h.kind, h.name, h.repo+" / "+h.path+(h.line?" · L"+h.line:""), h.url);
    if (d.matched > d.hits.length) notice("Showing "+d.hits.length+" of "+d.matched+" matches. Narrow your search for more detail.");
  }
  if (d.repositories || d.left) {
    for (const p of d.repositories || [d.left,d.right]) {
      row("Repo", p.repo, p.indexed+" indexed files · "+p.symbols+" symbols · "+p.test_files+" test files · "+(p.commit?.slice(0,7)||"empty"), p.url);
    }
    if (d.left) notice("Shared languages · "+(d.shared_languages.join(", ")||"None"));
  }
  if (d.symbols) {
    row("File", d.path, d.language+" · "+d.lines+" lines · "+d.total_symbols+" symbols", d.url);
    for (const s of d.symbols) row(s.kind, s.name, "Line "+s.line, s.url);
    for (const [file,line] of Object.entries(d.imports)) row("Import", file, "Line "+line,d.url+"#L"+line);
  }
  if (d.paths) {
    for (const p of d.paths) row("File",p,req.repo);
  }
  if (d.nodes || d.candidate_tests) {
    if (d.candidate_tests) notice(d.dependent_count+" affected importers · "+d.test_count+" candidate tests");
    for (const n of d.nodes || d.candidate_tests) {
      row(n.test?"Test":"Source",n.path,n.chain.map(c=>c.importer+" imports "+c.imported+" (L"+c.line+")").join(" · ")||"Changed directly",n.chain.at(-1)?.url);
    }
    if (d.dependents?.length) notice("Importers · "+d.dependents.join(", "));
  }
  if (d.note) notice(d.note);
  if (!$("#out").childElementCount) notice("No results for this selection. Try another query or repository.");
  if (d.total_symbols>d.symbols?.length || d.total>d.paths?.length || d.reachable>d.nodes?.length)
    notice("Preview limited. Use offset and limit in an MCP client to see more.");
}
function showError(e) {
  $("#out").replaceChildren();
  notice(e.message,"notice error");
}
async function run() {
  const id = ++generation;
  const req = {};
  for (const [key,val] of new FormData($("form"))) {
    if (!val.trim()) continue;
    req[key] = key==="paths" ? val.split(",").map(s=>s.trim()) :
      key==="depth" ? Number(val) : key==="tests_only" ? val==="Tests only" : val.trim();
  }
  const name = current, start = performance.now();
  record = null; $("#run").disabled=true; $("#timing").textContent="Running…";
  try {
    const data = await call(name,req);
    if (id!==generation) return;
    record = {name,req,data};
    $("#timing").textContent = Math.round(performance.now()-start)+" ms · MCP";
    draw();
  } catch(e) {
    if (id===generation) { showError(e); $("#timing").textContent="Failed"; }
  } finally {
    if (id===generation) $("#run").disabled=false;
  }
}
function field(key, text, options, value) {
  const label = make("label",text), el = make(options?"select":"input");
  if (options) for (const x of options) el.add(new Option(x||"All repositories",x));
  el.name=key;
  if (value!==undefined) el.value=value;
  label.append(el); $("#fields").append(label);
  return el;
}
async function start(name) {
  const id=++generation;
  current=name; record=null; raw=false; draw();
  $("#timing").textContent=""; $("#run").disabled=true;
  for (const b of document.querySelectorAll("nav button")) b.setAttribute("aria-current", String(b.name===name));
  $("#tool").textContent=modes[name][0];
  $("#description").textContent=tools.find(t=>t.name===name).description;
  $("#fields").replaceChildren(); $("#examples").replaceChildren();
  const names = repos.map(p=>p.repo);
  const preferred = names.includes("GraphGuard")?"GraphGuard":repos.find(p=>p.indexed)?.repo || names[0];
  let repo, path;
  for (const key of modes[name][2]) {
    if (key==="query") {
      const el=field("query","Search terms",null,names.includes("GraphGuard")?"temporal edges":"main");
      el.required=true; el.maxLength=200;
      for (const example of ["temporal edges","forecast","retrieve","score match"]) {
        const b=make("button",example);
        b.onclick=()=>{el.value=example; $("form").elements.repo.value=""; $("form").elements.kind.value="all"; run();};
        $("#examples").append(b);
      }
    } else if (key==="repo?") field("repo","Repository",["",...names]);
    else if (key==="repo") repo=field(key,"Repository",names,preferred);
    else if (key==="left"||key==="right") field(key,key==="left"?"First repository":"Second repository",names,key==="left"?preferred:names.find(n=>n!==preferred));
    else if (key==="kind") field(key,"Kind",["all","function","class","file","heading"]);
    else if (key==="path"||key==="paths") path=field(key,key==="path"?"File":"Changed file",[]);
    else if (key==="depth") field(key,"Depth",[1,2,3,4,5],3);
    else if (key==="direction") field(key,"Direction",["dependents","dependencies"]);
    else if (key==="tests_only") field(key,"Filter",["All files","Tests only"]);
    else if (key==="prefix") field(key,"Path prefix");
  }
  if (path) {
    const refresh=async()=>{
      const token=++generation;
      $("#run").disabled=true; path.replaceChildren();
      try {
        let items=[], total;
        do {
          const page=await call("list_files",{repo:repo.value,offset:items.length});
          if (token!==generation) return;
          items.push(...page.paths); total=page.total;
        } while(items.length<total);
        if (!items.length) throw Error("No indexed files in this repository.");
        for (const file of items) path.add(new Option(file,file));
        if (items.includes("graphguard/graph.py")) path.value="graphguard/graph.py";
        await run();
      } catch(e) { if(token===generation) showError(e); }
    };
    repo.onchange=refresh;
    if (id===generation) await refresh();
  } else await run();
}
$("form").onsubmit=e=>{e.preventDefault();run();};
$("#results").onclick=()=>{raw=false;draw();};
$("#json").onclick=()=>{raw=true;draw();};
$("#address").textContent=location.origin+"/mcp";
$("#copy").onclick=async()=>{
  try { await navigator.clipboard.writeText($("#address").textContent); $("#copy").textContent="Copied"; }
  catch { window.getSelection().selectAllChildren($("#address")); $("#copy").textContent="Selected"; }
  setTimeout(()=>$("#copy").textContent="Copy URL",1700);
};
async function init() {
  const hello=await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"traceboard-web",version:"1.0.0"}});
  protocol=hello.protocolVersion;
  await rpc("notifications/initialized",{},true);
  tools=(await rpc("tools/list",{})).tools;
  repos=[];
  let total;
  do {
    const page=await call("list_repositories",{offset:repos.length});
    total=page.total; repos.push(...page.repositories);
  } while(repos.length<total);
  $("#status").className="ok"; $("#status").textContent="Connected";
  $("#count").textContent=tools.length;
  const sum=k=>repos.reduce((a,b)=>a+b[k],0);
  $("#stats").textContent=repos.length+" repositories · "+sum("indexed")+" files";
  for (const [name,[label,icon]] of Object.entries(modes)) {
    const b=make("button"); b.name=name;
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 24 24"); svg.setAttribute("fill","none");
    svg.setAttribute("stroke","currentColor"); svg.setAttribute("stroke-width","1.8");
    const path=document.createElementNS(svg.namespaceURI,"path"); path.setAttribute("d",icon);
    svg.append(path); b.append(svg,label); b.onclick=()=>start(name); $("nav").append(b);
  }
  await start("search_code");
}
init().catch(e=>{ $("#status").textContent="Offline"; $("#tool").textContent="Unable to connect"; showError(e); });

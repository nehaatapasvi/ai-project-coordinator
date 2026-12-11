'use strict';
let state=null, activeTab='overview', lastSignature='', modalContext=null;
const app=document.querySelector('#app');
const modal=document.querySelector('#modal');
const paths={
 target:'<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r=".5"/>',
 grid:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
 evidence:'<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 12h7M9 16h5"/>',
 tasks:'<rect x="4" y="4" width="16" height="17" rx="2"/><path d="M9 4V2h6v2M8 10l1 1 2-2M14 10h3M8 16l1 1 2-2M14 16h3"/>',
 shield:'<path d="M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
 history:'<path d="M3 10a9 9 0 1 1 1 7M3 4v6h6M12 7v5l3 2"/>',
 chevron:'<path d="M9 5l7 7-7 7"/>',
 arrow:'<path d="M4 12h16M14 6l6 6-6 6"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 refresh:'<path d="M20 8a8 8 0 0 0-14-3L3 8M3 3v5h5M4 16a8 8 0 0 0 14 3l3-3M21 21v-5h-5"/>',
 check:'<path d="M5 12l4 4L19 6"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 warning:'<path d="M10.5 4a1.7 1.7 0 0 1 3 0L22 19a1.3 1.3 0 0 1-1.2 2H3.2A1.3 1.3 0 0 1 2 19zM12 9v5M12 17h.01"/>',
 spark:'<path d="M12 3l2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4zM20 3v4M18 5h4"/>',
 users:'<circle cx="9" cy="8" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 5a3 3 0 0 1 0 6M17 15a5 5 0 0 1 4 5"/>',
 video:'<rect x="3" y="5" width="13" height="14" rx="2"/><path d="M16 9l5-3v12l-5-3"/>',
 calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4M17 3v4M3 11h18M8 15h2M14 15h2"/>',
 lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/>',
 close:'<path d="M6 6l12 12M18 6L6 18"/>',
 download:'<path d="M12 3v12M7 10l5 5 5-5M4 17v4h16v-4"/>',
 external:'<path d="M14 3h7v7M21 3L11 13M10 3H3v18h18v-7"/>',
 pause:'<path d="M9 5v14M15 5v14"/>',
 book:'<path d="M3 4h7l2 2 2-2h7v16h-7l-2 2-2-2H3zM12 6v16"/>'
};
const icon=n=>`<svg viewBox="0 0 24 24" aria-hidden="true">${paths[n]||paths.evidence}</svg>`;
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const readable=value=>String(value??'').replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());
const badge=(label,type=label)=>`<span class="badge ${esc(type)}">${type==='supported'||type==='approved'?icon('check'):''}${esc(readable(label))}</span>`;
const citations=ids=>`<span class="citations">${[...new Set(ids||[])].map(id=>`<button type="button" class="cite" data-action="source" data-id="${id}" title="Read update ${id}">R${id}</button>`).join('')}</span>`;
const time=value=>new Date(value).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
const date=value=>new Date(value).toLocaleString([],{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
const owner=name=>`<span class="owner"><span class="mini-avatar">${esc(name[0])}</span>${esc(name)}</span>`;
const writable=()=>state&&state.role!=='Observer';
const disabled=condition=>condition?' disabled':'';
const button=(text,action,kind='',attrs='')=>{
 const locked=/\bdisabled\b/.test(attrs);
 const safeAttrs=attrs.replace(/\bdisabled\b/g,'data-locked="true" aria-haspopup="dialog" title="See what is needed to continue"');
 return `<button type="button" class="btn ${kind}" data-action="${action}" ${safeAttrs}>${text}${locked?icon('lock'):''}</button>`;
};
const empty=text=>`<div class="card empty">${icon('check')}<br>${esc(text)}</div>`;
function toast(message){const el=document.querySelector('#toast');el.textContent=message;el.classList.add('visible');clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.classList.remove('visible'),5000);}
async function request(url,data){
 const response=await fetch(url,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});
 const payload=await response.json();if(!response.ok)throw new Error(payload.error||'Request failed.');return payload;
}
async function refresh(force=false){
 try{const next=await request('/api/state');const sig=JSON.stringify(next);state=next;if(force||sig!==lastSignature){lastSignature=sig;render();}}
 catch(e){if(!state)app.innerHTML=`<div class="boot">Could not connect to the local server.<br><br>${esc(e.message)}</div>`;}
}
async function act(action,extra={},revision=state.revision){await request('/api/action',{action,revision,...extra});await refresh(true);}
function nav(){
 const count=state.proposals.filter(p=>p.state==='pending').length;
 return `<aside class="sidebar"><div class="brand"><span class="brand-mark">${icon('arrow')}</span><span>outcome.</span></div><div class="workspace"><span class="workspace-avatar">N</span><div>Northgate workspace<small>INTERNAL OPERATIONS</small></div></div><p class="nav-label">WORKSPACE</p>${[['overview','grid','Goal overview',''],['evidence','target','Evidence',state.claims.filter(c=>c.in_scope).length],['work','tasks','Pending work',state.decision.blockers.length],['records','evidence','Updates',state.records.length],['approvals','shield','Reviews',count||''],['history','history','Activity','']].map(([id,i,label,n])=>`<button type="button" class="nav-item ${activeTab===id?'active':''}" data-tab="${id}">${icon(i)}<span>${label}</span>${n!==''?`<span class="nav-count">${n}</span>`:''}</button>`).join('')}<div class="side-bottom"><span class="dot"></span> Local demo<p>Your goal, progress,<br>and next steps.</p></div></aside>`;
}
function hero(){
 const d=state.decision;
 return `<section class="goal-summary"><div><div class="overline">THE GOAL</div><h2>${esc(state.goal.title)}</h2><p>Show the customer both behaviors we promised.</p><div class="goal-details"><span>${icon('calendar')}${esc(state.goal.timing)}</span><span>${icon('users')}Final approval: Arun</span><button type="button" class="text-button" data-action="source" data-id="1">View customer request ${icon('chevron')}</button></div></div><span class="goal-state ${d.status==='Blocked'?'attention':'complete'}"><span class="status-dot"></span>${esc(d.signed?'Approved':d.eligible?'Ready for review':'Not ready yet')}</span></section>`;
}
function claimCard(c,full=false){
 const a=state.claim_assessments[c.id];const supported=a.finding==='supported';const ref=c.clip?`${c.clip}${c.timestamp?' · '+c.timestamp:''}`:'Capture reference needed';
 const evidence=state.evidence.filter(e=>a.evidence_ids.includes(e.id));
 return `<article class="outcome"><div class="outcome-head"><div class="outcome-title"><span class="claim-icon ${supported?'':'warn'}">${icon(c.id==='alert'?'video':'users')}</span><div><h3>${esc(c.title)}</h3><p class="sub">${c.in_scope?'Requested by the customer':'Not in the current demo'} · ${esc(c.id==='alert'?'Alert behavior':'Counting across both cameras')}</p></div></div>${badge(c.in_scope?a.finding:'out of scope',c.in_scope?a.finding:'out-of-scope')}</div><div class="evidence-note"><strong>${icon('video')} ${esc(ref)}</strong>${esc(a.explanation)}</div><div class="outcome-footer"><span>${supported?'This behavior is verified':'A test is still needed'}</span>${citations([...c.source_ids,...a.source_ids,5])}</div>${full?evidence.map(e=>`<div class="review-fields"><p class="details-line">Reviewed by ${esc(e.reviewed_by)} · ${esc(e.reference)}</p><blockquote class="evidence-note">“${esc(e.excerpt)}”</blockquote></div>`).join(''):''}</article>`;
}
function assistant(){
 const n=state.decision.next_action;
 let title='Everything is approved',description='The current demo has Arun’s final approval. New updates will trigger another check.',control='';
 if(n?.type==='internal'){
  title=n.owner==='Mira'?'Ask Mira for the missing clip':'Ask Dev for a test';
  const c=state.claims.find(c=>c.id===n.task_key?.split(':')[1]);
  description=n.owner==='Mira'?'We need a clip showing the promised behavior.':c?.id==='visitors'?'The test counts camera tracks. It does not confirm that each visitor is counted only once.':'We need a test that verifies the after-hours alert on the current clip.';
  control=button(`Review message ${icon('arrow')}`,'review-action','primary',disabled(!writable()));
 }else if(n?.type==='review'){
  title='Review the new update';description=`${n.owner} needs to check what this update changes before we use it.`;
  control=button(`Open update ${icon('arrow')}`,'source','primary',`data-id="${n.record_id}"`);
 }else if(n?.type==='waiting'){
  title=`Waiting for ${n.owner}`;description='The follow-up was approved and simulated. Add their response when it arrives.';
  control=button(`${icon('plus')} Add their response`,'add-record','primary',disabled(!writable()));
 }else if(n?.type==='materials'){
  title='Check the demo wording';description='Make sure the proposed presentation covers the agreed scope. Arun approves any wording changes.';
  control=button(`Review wording ${icon('arrow')}`,'go-approvals','primary');
 }else if(n?.type==='signoff'){
  title='Get Arun’s final approval';description='The evidence and demo wording are ready. Arun makes the final decision.';
  control=button(`Review & approve ${icon('arrow')}`,'signoff','primary',disabled(state.role!=='Arun'));
 }else if(state.decision.signed)control=button('Review customer message','external','primary',disabled(state.role!=='Arun'));
 return `<section class="card next-step"><div class="section-kicker"><span class="assistant-symbol">${icon('spark')}</span>ASSISTANT’S NEXT STEP</div><h2>${esc(title)}</h2><p>${esc(description)}</p>${n?.owner?`<div class="next-owner">Next-step owner ${owner(n.owner)}</div>`:''}${control}${n?.draft?`<details class="next-action-details"><summary>View exact next action</summary><p><strong>To: ${esc(n.recipient)}</strong></p><div class="draft-box">${esc(n.draft)}</div>${citations(n.cites||n.source_ids)}</details>`:''}<div class="safety-note">${icon('shield')}You review the action. No messages are sent.</div></section>`;
}
function gates(){return `<section class="card gate-card"><h3>What “ready” requires</h3>${state.decision.gates.map(g=>`<div class="gate ${g.passed?'passed':''}">${icon(g.passed?'check':'clock')}${esc({'Exact-behavior evidence':'Each promise has supporting evidence','Materials reflect scope':'The wording matches the customer’s request','Incoming records reviewed':'New updates have been reviewed','Arun’s final sign-off':'Arun has given final approval'}[g.label]||g.label)}</div>`).join('')}<div class="initial-notice">${citations([5])} Final sign-off is always Arun’s decision.</div></section>`;}
function overview(){
 const d=state.decision;
 const shortTitles={alert:'After-hours alert',visitors:'Distinct visitor counting'};
 const shortStatuses={supported:'Verified',unverified:'Needs a test',failed:'Test failed',conflicting:'Results conflict'};
 const cards=state.claims.filter(c=>c.in_scope).map(c=>{
  const a=state.claim_assessments[c.id];const good=a.finding==='supported';
  const description=c.id==='alert'&&good?'An alert appeared six seconds after entry.':c.id==='visitors'&&a.finding==='unverified'?'Counting each person once across both cameras is not yet verified.':good?'A reviewed test supports this behavior.':a.finding==='conflicting'?'The test results disagree. Dev needs to resolve this.':'We need verified evidence for the current demo clip.';
  return `<div class="readiness-row"><span class="readiness-icon ${good?'good':'pending'}">${icon(good?'check':'clock')}</span><div class="readiness-copy"><h3>${esc(shortTitles[c.id]||c.title)}</h3><p>${esc(description)}</p><button type="button" class="text-button" data-action="source" data-id="${a.source_ids[0]||c.source_ids[0]}">View evidence</button></div><span class="plain-status ${good?'good':'pending'}">${shortStatuses[a.finding]}</span></div>`;
 }).join('');
 const blockers=d.blockers.map(t=>{
  let title=t.kind==='materials'?'Confirm the demo wording':t.kind==='capture'?'Provide the missing clip':t.kind==='review'?`Review update R${t.record_id}`:t.claim_id==='visitors'?'Verify cross-camera visitor counting':'Verify the after-hours alert';
  let text=t.kind==='materials'?'The full presentation has not been checked against the agreed scope.':t.kind==='capture'?'The assistant needs a current clip reference.':t.kind==='review'?'A person needs to check this update before it changes the plan.':'Provide evidence that shows the exact customer-requested behavior.';
  if(t.kind==='materials'&&state.materials.at(-1).state==='proposed')text='The proposed wording is waiting for Arun’s approval.';
  if(t.affected_materials?.includes('Slide 4')){title='Update Slide 4 for the agreed scope';text='Slide 4 still promises a capability the customer removed. Arun needs to approve revised wording.';}
  return `<div class="attention-row"><span class="attention-mark">${icon(t.kind==='materials'?'evidence':'warning')}</span><div><h3>${esc(title)}</h3><p>${esc(text)}</p></div><div class="attention-owner">${owner(t.owner)}<button type="button" class="text-button" data-tab="${t.kind==='materials'?'approvals':t.kind==='review'?'records':'work'}">View ${icon('chevron')}</button></div></div>`;
 }).join('');
 return `${hero()}<div class="overview-grid"><section class="card readiness"><div class="card-heading"><h2>What’s ready</h2><span class="coverage-label">${d.supported} of ${d.total} verified</span></div><progress value="${d.supported}" max="${d.total||1}" aria-label="Claims with supporting evidence"></progress>${cards}<div class="card-bottom"><span>${d.signed?'Final approval complete.':d.eligible?'Ready for Arun’s final review.':'Final approval comes after the evidence and wording are ready.'}</span><button type="button" class="text-button" data-tab="evidence">All evidence ${icon('arrow')}</button></div></section>${assistant()}</div><section class="card attention-card"><div class="card-heading"><h2>What needs attention</h2><span class="quiet-count">${d.blockers.length} open</span></div>${blockers||'<div class="empty">No open blockers. '+(d.signed?'Arun has approved the demo.':'The demo is ready for Arun’s final review.')+'</div>'}</section><div class="overview-note">${icon('shield')}Arun approves customer-facing wording and gives final sign-off.<button type="button" class="text-button" data-action="source" data-id="5">Company rules</button></div>`;
}
function evidenceView(){
 const superseded=new Set(state.evidence.flatMap(e=>e.supersedes));
 return `<p class="page-intro">Each customer promise needs evidence showing that exact behavior. Earlier findings stay in the history.</p><div class="content-grid"><div class="stack"><div class="card">${state.claims.map(c=>claimCard(c,true)).join('')}</div><section><div class="section-head"><h2>Evidence history</h2><small>${state.evidence.length} findings saved</small></div><div class="card">${state.evidence.slice().reverse().map(e=>`<div class="record-row"><span class="record-number">R${e.record_id}</span><div class="record-copy"><h3>${esc(state.claims.find(c=>c.id===e.claim_id)?.title)} ${badge(e.finding)}</h3><small>${esc(e.reference)} · ${esc(e.material_version)} ${superseded.has(e.id)?'· Replaced by a newer finding':''}</small><p>${esc(e.explanation)}</p><p>“${esc(e.excerpt)}”</p>${citations([e.record_id])}<small> Reviewed by ${esc(e.reviewed_by)}</small></div></div>`).join('')}</div></section></div><div class="stack">${gates()}<div class="notice">A new clip does not inherit an earlier clip’s test results. A passing finding does not silently erase conflicting evidence.</div></div></div>`;
}
function workView(){
 const tasks=state.tasks.slice().sort((a,b)=>(a.status==='resolved')-(b.status==='resolved'));
 return `<p class="page-intro">These steps close the gaps in the demo. A step is finished when reviewed evidence shows its requirement is met.</p><div class="card table-wrap"><table class="task-table"><thead><tr><th>Work & what will finish it</th><th>Owner</th><th>Status</th><th>Sources</th><th></th></tr></thead><tbody>${tasks.map(t=>`<tr><td><strong>${esc(t.title)}</strong><p>${esc(t.resolution)}</p>${t.dependencies.length?`<small>Depends on: ${esc(t.dependencies.join(', '))}</small>`:''}${t.updates.at(-1)?`<p>Latest: ${esc(t.updates.at(-1).note)}</p>`:''}</td><td>${owner(t.owner)}</td><td>${badge(t.status)}</td><td>${citations(t.source_ids)}</td><td>${t.status!=='resolved'?button('Update','task','small',`data-id="${t.id}"${disabled(!writable()||![t.owner,'Arun'].includes(state.role))}`):icon('check')}</td></tr>`).join('')}</tbody></table></div>`;
}
function recordsView(){return `<p class="page-intro">Add an update when new information arrives. The assistant checks it, and a person reviews any changes to the evidence or scope.</p><div class="records-search"><input id="record-search" type="search" placeholder="Search updates…" aria-label="Search records"></div><div id="record-list" class="card">${recordRows('')}</div>`;}
function recordRows(search){const records=state.records.filter(r=>(r.title+' '+r.text+' R'+r.id).toLowerCase().includes(search.toLowerCase()));return records.map(r=>`<article class="record-row"><span class="record-number">R${r.id}</span><div class="record-copy"><h3>${esc(r.title)}</h3><p>${esc(r.text.length>270?r.text.slice(0,270)+'…':r.text)}</p><small>${esc(readable(r.kind))} · ${date(r.received_at)}</small><div class="record-actions">${badge(r.review_state)}${button('Read update','source','small',`data-id="${r.id}"`)}${r.review_state==='pending'?button('Add a finding','interpret','small',`data-id="${r.id}"${disabled(!writable())}`):''}</div></div></article>`).join('')||'<div class="empty">No records match this search.</div>';}
function proposalCard(p){
 const role={evidence:state.records.find(r=>r.id===p.record_id)?.kind==='capture'?'Mira':'Dev',capture:'Mira',materials:'Arun',scope:'Arun'}[p.kind];
 return `<article class="card review-card"><div class="meta">${badge(p.kind,'pending')}${citations([p.record_id,5])}</div><h3>${esc(p.kind==='evidence'?(state.claims.find(c=>c.id===p.claim_id)?.title||'Evidence finding'):readable(p.kind)+' interpretation')}${p.finding?' · '+esc(readable(p.finding)):''}</h3><p>${esc(p.explanation)}</p><blockquote>“${esc(p.excerpt)}”</blockquote><div class="blocker-meta">${owner(role)}<span>Suggested by ${esc(p.created_by)} · waiting for review</span></div><div class="record-actions">${button('Review finding','review-proposal','primary small',`data-id="${p.id}"${disabled(state.role!==role)}`)}</div></article>`;
}
function approvalsView(){
 const m=state.materials.at(-1);const pending=state.proposals.filter(p=>p.state==='pending');
 return `<div class="content-grid"><div class="stack"><section><div class="section-head"><h2>Updates to review</h2><small>${pending.length} pending</small></div>${pending.length?pending.map(proposalCard).join(''):empty('No findings need review right now.')}<div class="initial-notice">If an update needs clarification, open Updates to add or review a finding.</div></section><section><div class="section-head"><h2>Demo wording</h2>${badge(m.state)}</div><div class="card materials-card"><h3>${m.state==='existing'?'Current wording':'Proposed wording'}</h3><p>${m.coverage_assessed?'The proposed presentation has been checked against the customer’s request.':'We know what Slide 4 says. The rest of the presentation still needs checking.'}</p><pre>${esc(m.wording)}</pre>${citations(m.source_ids)}<p>Approving the wording does not approve the whole demo. The tests must also support each promise.</p><div class="buttons">${m.state==='proposed'?button('Approve exact wording','approve-materials','primary',disabled(state.role!=='Arun')):button('Draft demo wording','prepare-materials','primary',disabled(!writable()))}</div></div></section><section><div class="section-head"><h2>Message history</h2><small>Nothing is sent externally</small></div>${state.actions.length?state.actions.slice().reverse().map(a=>`<div class="card materials-card"><h3>To: ${esc(a.recipient)} ${badge('simulated')}</h3><pre>${esc(a.draft)}</pre><p>Approved by ${esc(a.approved_by)} · ${date(a.time)} · ${esc(a.kind)}</p>${citations(a.source_ids)}</div>`).join(''):empty('No messages have been simulated yet.')}</section></div><div class="stack">${gates()}<div class="card materials-card"><h3>Final decision</h3><p>${state.decision.signed?'Arun has signed off the current goal.':'Arun can approve the demo once the evidence, wording, and new updates have been checked.'}</p>${button(state.decision.signed?'Review customer message':'Review final sign-off',state.decision.signed?'external':'signoff','primary',disabled(state.role!=='Arun'||(!state.decision.eligible)))}${state.signoff?`<p>${badge(state.signoff.state)} ${date(state.signoff.time)}</p>`:''}</div><div class="notice">Arun approves customer-facing wording, handles customer messages, and gives final approval. ${citations([5])}</div><div class="card materials-card"><h3>Approval history</h3>${state.approvals.length?state.approvals.map(a=>`<p>${badge(a.state)} ${esc(a.actor)} · ${date(a.time)}<br>Demo wording approved</p>`).join(''):'<p>No wording changes approved yet.</p>'}</div></div></div>`;
}
function activityText(a){
 if(a.event.startsWith('Initialized the goal'))return 'Created the Northgate demo plan.';
 if(a.event.startsWith('Assessed goal'))return 'Checked the latest updates and prepared findings for review.';
 if(a.event.startsWith('Requested a fresh assistant'))return 'Requested a new progress check.';
 if(a.event.startsWith('Assessment could not complete'))return 'The progress check failed. The saved plan has not changed.';
 if(a.event.startsWith('Added R')){const id=a.event.match(/Added R(\d+)/)?.[1];return `Added update R${id} for review.`;}
 if(a.event.startsWith('Prepared an internal proposed materials'))return 'Drafted presentation wording for Arun to review.';
 return a.event;
}
function historyView(){return `<p class="page-intro">See the changes to this goal, including the supporting records and who approved them.</p><div class="card">${state.audit.slice().reverse().map(a=>`<article class="history-row"><span class="activity-mark">${icon(a.actor==='Assistant'?'spark':'history')}</span><div><h3>${esc(activityText(a))}</h3><small>${esc(a.actor)} · ${date(a.time)}</small> ${citations(a.source_ids)}${Object.keys(a.changes).length?`<details><summary>View recorded changes</summary><pre>${esc(JSON.stringify(a.changes,null,2))}</pre></details>`:''}</div></article>`).join('')}</div><details class="check-details"><summary>AI check details</summary><h2 class="list-title">AI checks</h2><div class="card">${state.runs.slice().reverse().map(r=>`<div class="record-row"><div class="record-copy"><h3>${badge(r.status)} Progress check</h3><p>${esc(r.summary||r.error||'Reading supplied records…')}</p><small>${date(r.started_at)}${r.proposal_count!==undefined?' · '+r.proposal_count+' new proposals':''}</small></div></div>`).join('')||'<div class="empty">No assessments yet.</div>'}</div></details>`;}
function render(){
 const labels={overview:'Northgate demo',evidence:'Evidence',work:'Pending work',records:'Updates',approvals:'Reviews & approvals',history:'Activity'};
 const subtitles={overview:'Everything you need to know before the customer demo.',evidence:'What supports each customer promise.',work:'Who needs to do what next.',records:'The information the assistant uses to understand the goal.',approvals:'Decisions that need a person’s review.',history:'What changed, who changed it, and why.'};
 const run=state.runs.at(-1);
 const status=run?.status==='running'?'Assistant is checking the latest updates…':run?.status==='error'?'AI check needs attention — open Activity for details.':run?.finished_at?'Last checked at '+time(run.finished_at):'Your progress is saved automatically.';
 app.innerHTML=`${nav()}<div class="shell"><header class="topbar"><div class="breadcrumb">Workspace ${icon('chevron')}<strong>Northgate demo</strong></div><div class="identity"><span class="demo-tag">DEMO ROLE</span><label for="role">Viewing as</label><select id="role" aria-label="Select demo identity">${['Observer','Dev','Mira','Arun'].map(r=>`<option${state.role===r?' selected':''}>${r}</option>`).join('')}</select><span class="avatar">${esc(state.role[0])}</span></div></header><main class="main"><div class="page-heading"><div><h1>${labels[activeTab]}</h1><p>${subtitles[activeTab]}</p></div><div class="buttons">${button(`${icon('refresh')} Check progress`,'check-now','',disabled(!writable()||run?.status==='running'))}${button(`${icon('plus')} Add update`,'add-record','primary',disabled(!writable()))}</div></div>${state.role==='Observer'?`<div class="viewer-hint">${icon('users')}<span>You’re viewing only. Choose a demo role to add updates or review actions.</span><button type="button" class="text-button" data-action="choose-role">Choose role ${icon('arrow')}</button></div>`:''}${['evidence','work'].includes(activeTab)?'<button type="button" class="text-button back-link" data-tab="overview">← Back to overview</button>':''}${({overview,evidence:evidenceView,work:workView,records:recordsView,approvals:approvalsView,history:historyView}[activeTab])()}<footer class="footer-note"><span><span class="dot ${run?.status==='running'?'pulse':''}"></span>${esc(status)}</span><a href="/api/export" download="northgate-work-record.json">${icon('download')} Download saved work record</a></footer><div class="local-label">Preview mode · messages are not sent</div></main></div>`;
}
function showModal(title,subtitle,body,context={}){
 modalContext={...context,revision:state.revision};document.querySelector('#modal-body').innerHTML=`<div class="modal-header"><div><h2 id="modal-title">${esc(title)}</h2><p>${esc(subtitle)}</p></div><button type="button" class="close-btn" data-action="close" aria-label="Close dialog">${icon('close')}</button></div><div class="modal-content">${body}</div>`;modal.showModal();
}
const field=(label,name,value='',type='text',extra='')=>`<label class="form-field">${label}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;
const textarea=(label,name,value='',extra='')=>`<label class="form-field">${label}<textarea name="${name}" ${extra}>${esc(value)}</textarea></label>`;
const select=(label,name,items,value='')=>`<label class="form-field">${label}<select name="${name}">${items.map(item=>{const [v,l]=Array.isArray(item)?item:[item,readable(item)];return `<option value="${esc(v)}"${v===value?' selected':''}>${esc(l)}</option>`;}).join('')}</select></label>`;
const footer=(label='Save',kind='primary')=>`<div class="form-error hidden" id="form-error" role="alert"></div><div class="modal-footer"><button type="button" class="btn" data-action="close">Cancel</button><button type="submit" class="btn ${kind}">${label}</button></div>`;
function roleModal(required=''){
 const items=required?[required]:['Dev','Mira','Arun','Observer'];
 showModal('Choose a demo role','These roles demonstrate the approval rules. They are not real user accounts.',`<form data-form="role"><div class="role-descriptions"><p><strong>Dev</strong> checks tests and evidence.</p><p><strong>Mira</strong> checks video and capture.</p><p><strong>Arun</strong> approves customer wording and the final demo.</p><p><strong>Observer</strong> can read without making changes.</p></div>${select('Use this role','role',items,required||'Dev')}${footer('Use role')}</form>`);
}
function lockedAction(action,id){
 let required='';
 if(['approve-materials','signoff','external'].includes(action))required='Arun';
 if(action==='review-proposal'){
  const p=state.proposals.find(p=>p.id===id);required={evidence:state.records.find(r=>r.id===p?.record_id)?.kind==='capture'?'Mira':'Dev',capture:'Mira',materials:'Arun',scope:'Arun'}[p?.kind]||'';
 }
 if(action==='task')required=state.tasks.find(t=>t.id===id)?.owner||'';
 if(action==='check-now'&&state.runs.at(-1)?.status==='running'){
  showModal('The assistant is already checking','The result will appear automatically.',`<p>You can keep browsing while the assistant checks the latest information.</p>${button('Close','close','primary')}`);return;
 }
 if(action==='signoff'&&!state.decision.eligible){
  showModal('The demo isn’t ready for final approval','Finish these checks before Arun signs off.',`${gates()}<p>Open Reviews to check the wording, or add the missing evidence.</p><div class="modal-footer">${button('Close','close')}${button('Open reviews','go-approvals','primary')}</div>`);return;
 }
 roleModal(required);
}
function sourceModal(id){
 const r=state.records.find(r=>r.id===Number(id));if(!r)return;
 const p=state.proposals.filter(p=>p.record_id===r.id&&p.state==='pending');
 showModal(`R${r.id} · ${r.title}`,`${readable(r.kind)} · ${readable(r.review_state)}`,`<div class="source-body">${esc(r.text)}</div>${r.review_note?`<p>Review: ${esc(r.review_note)}</p>`:''}${p.length?`<h3 class="list-title">Findings to review</h3>${p.map(proposalCard).join('')}`:''}${r.review_state==='pending'?`<div class="modal-footer">${button('No change needed','dismiss-record','',`data-id="${r.id}"${disabled(!writable())}`)}${button('Add a finding','interpret','primary',`data-id="${r.id}"${disabled(!writable())}`)}</div>`:''}`);
}
function addRecordModal(){showModal('Add an update','Paste new information. The assistant will check what it changes.',`<form data-form="add-record">${field('Update title','title','','text','required maxlength="200" placeholder="e.g. Dev’s follow-up test · 11:45"')}${select('Source type','kind',[['test','Test report · Dev'],['capture','Capture update · Mira'],['customer','Customer confirmation'],['materials','Materials snapshot'],['context','Other context']])}${textarea('What’s the update?','text','','required maxlength="12000" placeholder="Paste the original message or report, including clip version and test details…"')}<div class="notice">A statement that something is “ready” is not proof of exact behavior. New evidence is reviewed before it can support a claim.</div>${footer('Save update')}</form>`);}
function interpretModal(id){
 const r=state.records.find(r=>r.id===Number(id));if(!r)return;
 const kind={test:'evidence',capture:'capture',materials:'materials',customer:'scope',context:'evidence'}[r.kind];
 showModal(`Interpret R${r.id}`,'Prepare a cited proposal. This step does not accept evidence or change confirmed scope.',`<form data-form="interpret"><div class="source-body">${esc(r.text)}</div><div class="review-fields">${select('Interpretation type','kind',[['evidence','Behavior evidence'],['capture','Current capture'],['materials','Existing materials coverage'],['scope','Requested by the customer']],kind)}<div id="interpret-fields"></div>${textarea('Exact quote from the update','excerpt','','required placeholder="Copy the relevant passage exactly from the source above."')}${textarea('What does this establish?','explanation','','required minlength="10"')}${footer('Save for review')}</div></form>`,{record_id:r.id});
 updateInterpretFields();
}
function updateInterpretFields(){
 const form=modal.querySelector('form');const kind=form.elements.kind.value;const claims=state.claims.map(c=>[c.id,c.title]);
 const checkClaims=`<label class="form-field">${kind==='scope'?'Entire proposed customer-confirmed scope':'Claims explicitly covered'}</label>${state.claims.map(c=>`<label class="checkbox"><input type="checkbox" name="claim_ids" value="${c.id}"${c.in_scope?' checked':''}>${esc(c.title)}</label>`).join('')}`;
 let html='';
 if(kind==='evidence'||kind==='capture')html=`${select('Claim','claim_id',kind==='capture'?[['','Both claims'],...claims]:claims,'visitors')}${kind==='evidence'?select('Finding','finding',[['supported','Supported · exact behavior verified'],['unverified','Unverified · behavior not established'],['failed','Failed · test establishes a failure'],['conflicting','Conflicting · results disagree']],'unverified'):''}${field('Material version / exact clip filename','material_version','northgate-r3.mp4','text',kind==='evidence'?'required':'placeholder="Leave blank only if the source says the clip is missing"')}${field('Clip + timestamp or test reference','reference','','text',(kind==='evidence'?'required ':'')+'placeholder="northgate-r3.mp4 · 01:14 / test T6"')}`;
 if(kind==='materials')html=`${textarea('Exact existing wording from source','wording','','required')}${checkClaims}`;
 if(kind==='scope')html=`<div class="notice">Only explicit customer confirmation can change scope. Arun reviews this proposal.</div>${checkClaims}`;
 modal.querySelector('#interpret-fields').innerHTML=html;
}
function reviewProposalModal(id){
 const p=state.proposals.find(p=>p.id===id);if(!p)return;
 const older=state.evidence.filter(e=>e.claim_id===p.claim_id&&e.record_id<p.record_id);
 showModal('Review finding',`Update R${p.record_id} · reviewer: ${state.role}`,`<form data-form="review-proposal"><div class="notice">${esc(p.explanation)}</div><div class="source-body">“${esc(p.excerpt)}”</div><p>${esc(p.reference||p.wording||('Proposed scope: '+p.claim_ids.map(k=>state.claims.find(c=>c.id===k)?.title).join('; ')))}</p>${p.finding?`<p>Finding: ${badge(p.finding)}</p>`:''}${select('Decision','accept',[['true','Accept this finding'],['false','Reject this finding']])}${p.kind==='evidence'&&p.finding==='supported'?'<label class="checkbox"><input type="checkbox" name="exact">I checked that this test verifies what the customer asked for.</label>':''}${p.kind==='scope'?'<label class="checkbox"><input type="checkbox" name="customer_confirmed">The customer explicitly confirmed this change.</label>':''}${p.kind==='evidence'&&older.length?`<details class="earlier-findings"><summary>Does this replace an earlier finding? <span>Optional</span></summary><p class="details-line">Only select an earlier finding if this update clearly replaces it. Otherwise leave these unchecked.</p>${older.map(e=>`<label class="checkbox"><input type="checkbox" name="supersedes" value="${e.id}">Update R${e.record_id} · ${esc(e.finding)} · ${esc(e.reference)}</label>`).join('')}</details>`:''}${textarea('Review note','note','','required minlength="10" placeholder="What did you check? For example: each person was counted once."')}${footer('Save review')}</form>`,{proposal_id:p.id});
}
function dismissModal(id){showModal(`Review R${id} without changing facts`,'Explain why the source requires no accepted change to scope, evidence, or materials.',`<form data-form="dismiss">${textarea('Review rationale','note','','required minlength="10"')}${footer('Save review')}</form>`,{record_id:Number(id)});}
function taskModal(id){const t=state.tasks.find(t=>t.id===id);showModal('Update pending work',t.title,`<form data-form="task"><div class="notice">Resolution condition: ${esc(t.resolution)}</div>${select('Work status','status',[['open','Open'],['in_progress','In progress'],['waiting','Waiting']],t.status)}${textarea('Progress note','note','','required minlength="5"')}${footer('Save progress')}</form>`,{task_id:id});}
function confirmModal(kind){
 let title='',subtitle='',body='',extra={};
 if(kind==='review-action'){
  const n=state.decision.next_action;if(n?.type!=='internal')return;
  title='Approve internal follow-up';subtitle=`Recipient: ${n.recipient} · local simulation only`;body=`<div class="draft-box">${esc(n.draft)}</div>${citations(n.source_ids)}`;extra={action:'simulate_action',fingerprint:n.fingerprint};
 }else if(kind==='approve-materials'){
  const m=state.materials.at(-1);title='Approve exact customer-facing wording';subtitle='Approve the exact wording shown below.';body=`<div class="draft-box">${esc(m.wording)}</div><p>This approves the wording only. Final demo approval comes later.</p>`;extra={action:'approve_materials',material_id:m.id};
 }else if(kind==='signoff'){
  title='Final sign-off';subtitle='Check the evidence and wording before approving the demo.';body=`${gates()}<p>Verified customer promises: ${state.decision.supported} of ${state.decision.total} verified.</p><div class="draft-box">${esc(state.materials.at(-1).wording)}</div>`;extra={action:'signoff',fingerprint:state.signoff_fingerprint};
 }else if(kind==='external'){
  title='Approve customer-message simulation';subtitle='Recipient: Aditi (Northgate) · Arun only · no message will be sent';const draft='Aditi — The Northgate demo is ready for the agreed session. Proposed demo content:\n'+state.materials.at(-1).wording;body=`<div class="draft-box">${esc(draft)}</div>`;extra={action:'simulate_action',external:true};
 }
 showModal(title,subtitle,`<form data-form="confirm">${body}<label class="checkbox"><input type="checkbox" name="confirm" required>I approve the exact content and action shown above.</label>${footer(kind==='signoff'?'Give final sign-off':kind==='approve-materials'?'Approve wording':'Approve & simulate locally')}</form>`,extra);
}
document.addEventListener('click',async event=>{
 const tab=event.target.closest('[data-tab]');if(tab){activeTab=tab.dataset.tab;render();window.scrollTo({top:0});return;}
 const el=event.target.closest('[data-action]');if(!el||el.disabled)return;
 const a=el.dataset.action,id=el.dataset.id;
 if(a==='close'){modal.close();return;}
 if(el.dataset.locked){event.preventDefault();if(modal.open)modal.close();lockedAction(a,id);return;}
 if(a==='choose-role'){if(modal.open)modal.close();roleModal();return;}
 if(['source','interpret','review-proposal','dismiss-record','task'].includes(a)&&modal.open)modal.close();
 try{
  if(a==='source')sourceModal(id);
  else if(a==='add-record')addRecordModal();
  else if(a==='interpret')interpretModal(id);
  else if(a==='review-proposal')reviewProposalModal(id);
  else if(a==='dismiss-record')dismissModal(id);
  else if(a==='task')taskModal(id);
  else if(a==='go-approvals'){if(modal.open)modal.close();activeTab='approvals';render();window.scrollTo({top:0});}
  else if(['review-action','approve-materials','signoff','external'].includes(a))confirmModal(a);
  else if(a==='check-now'){el.disabled=true;await act('check_now');toast('The assistant is checking the latest updates.');}
  else if(a==='prepare-materials'){el.disabled=true;await act('prepare_materials');toast('Wording prepared for Arun’s approval.');}
 }catch(e){toast(e.message);await refresh(true);}
});
document.addEventListener('change',async event=>{
 if(event.target.id==='role'){
  try{await request('/api/session',{role:event.target.value});await refresh(true);toast(`Demo identity: ${state.role}${state.role==='Observer'?' · read-only':''}`);}catch(e){toast(e.message);}
 }
 if(event.target.name==='kind'&&event.target.closest('[data-form="interpret"]'))updateInterpretFields();
});
document.addEventListener('input',event=>{if(event.target.id==='record-search')document.querySelector('#record-list').innerHTML=recordRows(event.target.value);});
modal.addEventListener('click',event=>{if(event.target===modal)modal.close();});
modal.addEventListener('submit',async event=>{
 event.preventDefault();const form=event.target;const f=new FormData(form);const type=form.dataset.form;const ctx=modalContext;const submit=form.querySelector('[type="submit"]');submit.disabled=true;
 let action='',extra={};
 if(type==='role'){
  try{await request('/api/session',{role:f.get('role')});await refresh(true);modal.close();toast('Now using the '+state.role+' demo role. You can continue.');}
  catch(e){const error=form.querySelector('#form-error');error.textContent=e.message;error.classList.remove('hidden');submit.disabled=false;}
  return;
 }
 if(type==='add-record'){action='add_record';extra={title:f.get('title'),text:f.get('text'),kind:f.get('kind')};}
 if(type==='interpret'){action='propose';extra={proposal:{kind:f.get('kind'),record_id:ctx.record_id,claim_id:f.get('claim_id')||'',finding:f.get('finding')||'',reference:f.get('reference')||'',material_version:f.get('material_version')||'',excerpt:f.get('excerpt'),explanation:f.get('explanation'),wording:f.get('wording')||'',claim_ids:f.getAll('claim_ids')}};}
 if(type==='review-proposal'){action='review_proposal';extra={proposal_id:ctx.proposal_id,accept:f.get('accept')==='true',exact:f.has('exact'),customer_confirmed:f.has('customer_confirmed'),supersedes:f.getAll('supersedes'),note:f.get('note')};}
 if(type==='dismiss'){action='dismiss_record';extra={record_id:ctx.record_id,note:f.get('note')};}
 if(type==='task'){action='task_update';extra={task_id:ctx.task_id,status:f.get('status'),note:f.get('note')};}
 if(type==='confirm'){action=ctx.action;extra={...ctx,confirm:f.has('confirm')};delete extra.revision;delete extra.action;}
 try{await act(action,extra,ctx.revision);modal.close();toast(type==='add-record'?'Update saved. The assistant is checking it.':type==='confirm'?'Your decision is saved.':'Saved to the work record.');}
 catch(e){const error=form.querySelector('#form-error');error.textContent=e.message;error.classList.remove('hidden');submit.disabled=false;}
});
refresh();setInterval(()=>refresh(),3000);

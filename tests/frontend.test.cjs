const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {execFileSync}=require('node:child_process');
const {JSDOM}=require('jsdom');
const fixture=JSON.parse(execFileSync('python3',['-B','-c',
 'import app,json; s=app.seed(); o=app.snapshot(s); o["signoff_fingerprint"]=app.dependencies(s); print(json.dumps(o))'],{encoding:'utf8'}));
const html=fs.readFileSync('static/index.html','utf8');
const script=fs.readFileSync('static/app.js','utf8');
const flush=()=>new Promise(resolve=>setImmediate(resolve));
async function setup(role='Observer'){
 const state=structuredClone(fixture);state.role=role;
 const requests=[];
 const dom=new JSDOM(html,{url:'http://127.0.0.1:8000',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window;
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
 w.HTMLDialogElement.prototype.close=function(){this.open=false;};
 w.scrollTo=()=>{};w.setInterval=()=>0;
 w.fetch=async(url,options)=>{
  if(options?.method==='POST'){
   const body=JSON.parse(options.body);requests.push({url,body});
   if(url==='/api/session')state.role=body.role;
   return {ok:true,json:async()=>({ok:true})};
  }
  return {ok:true,json:async()=>structuredClone(state)};
 };
 w.eval(script+'\nwindow.__appTest={refresh,render};');await w.__appTest.refresh(true);w.__appTest.render();await flush();
 return {w,document:w.document,state,requests,close:()=>w.close()};
}
function click(document,selector){const el=document.querySelector(selector);assert.ok(el,`Missing ${selector}`);el.click();return el;}
function fill(document,name,value){const el=document.querySelector(`[name="${name}"]`);assert.ok(el,`Missing ${name}`);el.value=value;}
function submit(w,document){document.querySelector('dialog form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));}

test('overview answers manager goal, progress, blockers and next action',async()=>{
 const t=await setup();try{
  const text=t.document.body.textContent;
  for(const phrase of ['Get the Northgate demo ready','What’s ready','What needs attention','Ask Dev for a test','Needs a test','Not ready yet'])assert.ok(text.includes(phrase),phrase);
  assert.equal(t.document.querySelector('progress').value,1);
  assert.equal(t.document.querySelector('progress').max,2);
  assert.equal(t.document.querySelector('[data-action="add-record"]').dataset.locked,'true');
 }finally{t.close();}
});
test('all workspace views render and navigation switches content',async()=>{
 const t=await setup('Arun');try{
  const expectations={evidence:'Evidence history',work:'Work & what will finish it',records:'Search updates',approvals:'Demo wording',history:'AI checks',overview:'What’s ready'};
  for(const [tab,expected] of Object.entries(expectations)){
   if(!t.document.querySelector(`[data-tab="${tab}"]`))click(t.document,'[data-tab="overview"]');
   click(t.document,`[data-tab="${tab}"]`);
   const content=tab==='records'?t.document.querySelector('#record-search').placeholder:t.document.body.textContent;
   assert.ok(content.includes(expected),tab);
  }
 }finally{t.close();}
});
test('demo role switch calls session API and updates controls',async()=>{
 const t=await setup();try{
  const select=t.document.querySelector('#role');select.value='Dev';select.dispatchEvent(new t.w.Event('change',{bubbles:true}));await flush();await flush();
  assert.equal(t.requests[0].url,'/api/session');assert.equal(t.requests[0].body.role,'Dev');
  assert.equal(t.document.querySelector('[data-action="add-record"]').disabled,false);
 }finally{t.close();}
});
test('record submission sends exact source text and expected revision',async()=>{
 const t=await setup('Dev');try{
  click(t.document,'[data-action="add-record"]');
  fill(t.document,'title','Follow-up test');fill(t.document,'kind','test');fill(t.document,'text','northgate-r3.mp4 test evidence <original>.');
  submit(t.w,t.document);await flush();await flush();
  const req=t.requests.find(r=>r.body.action==='add_record');assert.ok(req);
  assert.equal(req.body.text,'northgate-r3.mp4 test evidence <original>.');assert.equal(req.body.revision,fixture.revision);
  assert.equal(t.document.querySelector('dialog').open,false);
 }finally{t.close();}
});
test('citations open original source and search filters records',async()=>{
 const t=await setup();try{
  click(t.document,'[data-action="source"][data-id="4"]');
  assert.ok(t.document.querySelector('.source-body').textContent.includes('four volunteers')||t.document.querySelector('.source-body').textContent.includes('Four volunteers'));
  click(t.document,'[data-action="close"]');click(t.document,'[data-tab="records"]');
  const input=t.document.querySelector('#record-search');input.value='six seconds';input.dispatchEvent(new t.w.Event('input',{bubbles:true}));
  assert.equal(t.document.querySelectorAll('#record-list .record-row').length,1);
 }finally{t.close();}
});
test('action confirmation shows exact recipient and draft with approval checkbox',async()=>{
 const t=await setup('Dev');try{
  click(t.document,'[data-action="review-action"]');
  assert.ok(t.document.querySelector('#modal-body').textContent.includes('Recipient: Dev'));
  assert.ok(t.document.querySelector('.draft-box').textContent.includes('distinct visitors'));
  const confirm=t.document.querySelector('[name="confirm"]');assert.ok(confirm.required);confirm.checked=true;
  submit(t.w,t.document);await flush();await flush();
  const req=t.requests.find(r=>r.body.action==='simulate_action');assert.ok(req.body.confirm);assert.ok(req.body.fingerprint);
 }finally{t.close();}
});
test('untrusted records are rendered as text rather than executable markup',async()=>{
 const t=await setup('Arun');try{
  t.state.records[0].text='<img src=x onerror="window.pwned=true">';
  await t.w.__appTest.refresh(true);click(t.document,'[data-tab="records"]');
  assert.equal(t.document.querySelectorAll('#record-list img').length,0);
  assert.ok(t.document.querySelector('#record-list').textContent.includes('<img src=x'));
  assert.equal(t.w.pwned,undefined);
 }finally{t.close();}
});
test('proposal review includes exact-behavior confirmation and source',async()=>{
 const t=await setup('Dev');try{
  t.state.proposals.push({id:'p-test',kind:'evidence',record_id:4,claim_id:'visitors',finding:'supported',reference:'northgate-r3.mp4 · 01:14',excerpt:'Four volunteers walk through both cameras.',explanation:'A new exact-behavior interpretation needs review.',state:'pending',created_by:'Assistant',claim_ids:[]});
  await t.w.__appTest.refresh(true);click(t.document,'[data-tab="approvals"]');click(t.document,'[data-action="review-proposal"]');
  assert.ok(t.document.querySelector('[name="exact"]'));
  fill(t.document,'note','Reviewed the exact report and counted unique people.');t.document.querySelector('[name="exact"]').checked=true;
  submit(t.w,t.document);await flush();await flush();
  const req=t.requests.find(r=>r.body.action==='review_proposal');assert.ok(req.body.exact);assert.equal(req.body.proposal_id,'p-test');
 }finally{t.close();}
});
test('server errors remain visible in review without claiming success',async()=>{
 const t=await setup('Dev');try{
  click(t.document,'[data-action="add-record"]');fill(t.document,'title','New test');fill(t.document,'text','Some exact report.');
  t.w.fetch=async()=>({ok:false,json:async()=>({error:'This work record changed. Review again.'})});
  submit(t.w,t.document);await flush();await flush();
  assert.ok(t.document.querySelector('dialog').open);assert.ok(t.document.querySelector('#form-error').textContent.includes('changed'));
  assert.equal(t.document.querySelector('dialog [type="submit"]').disabled,false);
 }finally{t.close();}
});


test('locked action explains the role requirement instead of silently doing nothing',async()=>{
 const t=await setup();try{
  click(t.document,'[data-action="add-record"]');
  assert.ok(t.document.querySelector('dialog').open);
  assert.ok(t.document.querySelector('#modal-title').textContent.includes('Choose a demo role'));
  assert.equal(t.requests.length,0);
  fill(t.document,'role','Dev');submit(t.w,t.document);await flush();await flush();
  assert.equal(t.requests[0].url,'/api/session');
  assert.equal(t.requests[0].body.role,'Dev');
  click(t.document,'[data-action="add-record"]');
  assert.ok(t.document.querySelector('form[data-form="add-record"]'));
 }finally{t.close();}
});
test('clicking a source in a confirmation form does not submit the action',async()=>{
 const t=await setup('Dev');try{
  click(t.document,'[data-action="review-action"]');
  const source=t.document.querySelector('dialog [data-action="source"]');
  assert.equal(source.type,'button');source.click();await flush();
  assert.equal(t.requests.filter(r=>r.url==='/api/action').length,0);
  assert.ok(t.document.querySelector('.source-body'));
 }finally{t.close();}
});
test('premature sign-off explains remaining checks',async()=>{
 const t=await setup('Arun');try{
  click(t.document,'[data-tab="approvals"]');click(t.document,'[data-action="signoff"]');
  assert.ok(t.document.querySelector('#modal-title').textContent.includes('isn’t ready'));
  assert.ok(t.document.querySelector('.gate-card'));
  assert.equal(t.requests.length,0);
 }finally{t.close();}
});

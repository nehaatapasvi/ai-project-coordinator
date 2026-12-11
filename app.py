"""Northgate: goal-driven work, evidence, and policy-controlled local actions."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ai

ROOT = Path(__file__).resolve().parent
ai.load_env(ROOT)
DB = Path(os.environ.get('NORTHGATE_DB', ROOT / 'northgate.db'))
SESSIONS = {}
ROLES = ('Observer', 'Dev', 'Mira', 'Arun')
KINDS = ('customer', 'test', 'capture', 'materials', 'context')
LOCK = threading.RLock()
WORKER = threading.Lock()


def now(): return datetime.now(timezone.utc).isoformat()
def require(condition, message):
    if not condition: raise ValueError(message)
def identifier(prefix): return prefix + secrets.token_hex(5)
def digest(value): return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:20]
class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect():
    db = sqlite3.connect(DB, timeout=10, factory=ClosingConnection)
    db.row_factory = sqlite3.Row
    return db

def original_records():
    """Load fictional scenario inputs, independently of the local assignment file."""
    records = json.loads((ROOT / 'data' / 'demo_records.json').read_text())
    return [{**record, 'review_state': 'reviewed', 'received_at': now()} for record in records]

def seed():
    s = {'schema_version': 2, 'revision': 1,
         'goal': {'title': 'Get the Northgate demo ready',
                  'request': 'Get tomorrow’s Northgate demo ready. Make sure we can show what we promised.',
                  'customer': 'Northgate', 'owner': 'Arun', 'timing': 'Tomorrow · 2 p.m.',
                  'timing_note': 'Calendar date and timezone are not established by the source records.', 'source_ids': [1, 5]},
         'claims': [
             {'id': 'alert', 'title': 'After-hours entry triggers an alert', 'in_scope': True, 'source_ids': [1], 'clip': 'northgate-r3.mp4', 'timestamp': '00:38'},
             {'id': 'visitors', 'title': 'Count distinct visitors across lobby and hallway cameras', 'in_scope': True, 'source_ids': [1], 'clip': 'northgate-r3.mp4', 'timestamp': '01:14'}],
         'records': original_records(),
         'evidence': [
             {'id': 'e1', 'claim_id': 'alert', 'finding': 'supported', 'record_id': 4,
              'reference': 'northgate-r3.mp4 · 00:38', 'material_version': 'northgate-r3.mp4',
              'excerpt': 'The alert appeared six seconds later. Pass.',
              'explanation': 'The test verifies an alert after after-hours entry; six-second latency is reported, with no customer latency threshold specified.',
              'reviewed_by': 'Starting records', 'created_at': now(), 'supersedes': []},
             {'id': 'e2', 'claim_id': 'visitors', 'finding': 'unverified', 'record_id': 4,
              'reference': 'northgate-r3.mp4 · 01:14', 'material_version': 'northgate-r3.mp4',
              'excerpt': 'This run did not verify that the same person is counted only once across the two cameras.',
              'explanation': 'Four volunteers produced eight camera tracks. The report does not verify cross-camera deduplication; it does not establish a feature failure.',
              'reviewed_by': 'Starting records', 'created_at': now(), 'supersedes': []}],
         'materials': [{'id': 'm1', 'wording': 'Slide 4: “Counts distinct visitors across cameras.”',
                        'claim_ids': ['visitors'], 'coverage_assessed': False, 'state': 'existing', 'source_ids': [2], 'created_at': now()}],
         'scope_history': [], 'proposals': [], 'tasks': [], 'actions': [], 'approvals': [],
         'signoff': None, 'runs': [], 'audit': [], 'analysis_requested': True}
    reconcile(s)
    log(s, 'Assistant', 'Initialized the goal from R1–R5.', {'status': 'blocked', 'supported_claims': 1, 'total_claims': 2}, [1, 2, 3, 4, 5])
    return s

def init():
    with LOCK, connect() as db:
        db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS backups (created_at TEXT, data TEXT)')
        row = db.execute('SELECT data FROM state WHERE id=1').fetchone()
        if not row:
            db.execute('INSERT INTO state VALUES (1, ?)', (json.dumps(seed()),))
        else:
            s = json.loads(row['data'])
            if s.get('schema_version') != 2:
                db.execute('INSERT INTO backups VALUES (?, ?)', (now(), row['data']))
                s = seed()
                log(s, 'System', 'Archived the incomplete v1 state before upgrading. Original data remains in the backups table.', {}, [5])
                db.execute('UPDATE state SET data=? WHERE id=1', (json.dumps(s),))
            elif any(r['status'] == 'running' for r in s['runs']):
                for run in s['runs']:
                    if run['status'] == 'running':
                        run.update(status='interrupted', error='Server restarted. Analysis will resume.')
                s['analysis_requested'] = True
                db.execute('UPDATE state SET data=? WHERE id=1', (json.dumps(s),))

def read_state():
    with connect() as db:
        return json.loads(db.execute('SELECT data FROM state WHERE id=1').fetchone()['data'])

def log(s, actor, event, changes=None, sources=None):
    s['audit'].append({'id': identifier('h'), 'time': now(), 'actor': actor, 'event': event,
                       'revision': s['revision'], 'changes': changes or {}, 'source_ids': sources or [5]})

def claim(s, key):
    c = next((c for c in s['claims'] if c['id'] == key), None)
    require(c is not None, 'Unknown claim.')
    return c

def assessment(s, c):
    relevant = [e for e in s['evidence'] if e['claim_id'] == c['id']]
    superseded = {key for e in relevant for key in e.get('supersedes', [])}
    current = [e for e in relevant if e['id'] not in superseded and e['material_version'] == c['clip']]
    if not current:
        return {'finding': 'unverified', 'evidence_ids': [], 'source_ids': c['source_ids'],
                'cites': sorted(set(c['source_ids'] + [5])),
                'explanation': 'No reviewed evidence verifies this behavior for the current clip.'}
    outcomes = {e['finding'] for e in current}
    status = 'conflicting' if 'conflicting' in outcomes or ('supported' in outcomes and 'failed' in outcomes) else (
        'supported' if 'supported' in outcomes else 'failed' if 'failed' in outcomes else 'unverified')
    decisive = [e for e in current if e['finding'] == status]
    return {'finding': status, 'evidence_ids': [e['id'] for e in current],
            'source_ids': sorted({e['record_id'] for e in current}),
            'cites': sorted({e['record_id'] for e in current} | set(c['source_ids']) | {5}),
            'explanation': decisive[-1]['explanation'] if status != 'conflicting' else 'Reviewed evidence conflicts. Dev must resolve it before this claim can be supported.'}

def active_material(s): return s['materials'][-1]
def scope_ids(s): return [c['id'] for c in s['claims'] if c['in_scope']]
def material_ok(s):
    m = active_material(s)
    return m['coverage_assessed'] and set(m['claim_ids']) == set(scope_ids(s)) and m['state'] in ('existing', 'approved')

def dependencies(s):
    return digest({'claims': [{**c, 'assessment': assessment(s, c)} for c in s['claims'] if c['in_scope']],
                   'materials': active_material(s)})

def reconcile(s):
    """Tasks describe unresolved conditions, not an independently editable readiness score."""
    needed = []
    for c in s['claims']:
        if not c['in_scope']: continue
        a = assessment(s, c)
        if not c['clip']:
            needed.append({'key': f'clip:{c["id"]}', 'title': f'Provide a demo clip: {c["title"]}', 'owner': 'Mira',
                           'kind': 'capture', 'claim_id': c['id'], 'reason': 'The relevant capture is missing.',
                           'resolution': 'A reviewed capture reference identifies the current clip.', 'source_ids': [1, 2, 5]})
        if a['finding'] != 'supported':
            needed.append({'key': f'evidence:{c["id"]}', 'title': ('Resolve conflicting evidence: ' if a['finding']=='conflicting' else 'Verify: ') + c['title'],
                           'owner': 'Dev', 'kind': 'evidence', 'claim_id': c['id'], 'reason': a['explanation'],
                           'resolution': 'Reviewed evidence verifies the exact behavior on the current clip; conflicting findings are explicitly resolved.',
                           'source_ids': sorted(set([1, 2, 5] + a['source_ids']))})
    for r in s['records']:
        if r['review_state'] == 'pending':
            needed.append({'key': f'review:{r["id"]}', 'title': f'Review incoming record R{r["id"]}',
                           'owner': {'test': 'Dev', 'capture': 'Mira'}.get(r['kind'], 'Arun'), 'kind': 'review',
                           'record_id': r['id'], 'reason': 'Interpretation needs human confirmation before it can change accepted evidence or scope.',
                           'resolution': 'Accept a cited interpretation, or record why this source does not change the goal.', 'source_ids': [r['id'], 5]})
    if not material_ok(s):
        m = active_material(s)
        needed.append({'key': 'materials', 'title': 'Align proposed demo materials with confirmed scope', 'owner': 'Arun',
                       'kind': 'materials', 'reason': 'The full proposed presentation coverage has not been confirmed.' if not m['coverage_assessed'] else 'Proposed customer-facing wording needs Arun’s approval or scope alignment.',
                       'affected_materials': ['Slide 4'] if set(m['claim_ids']) - set(scope_ids(s)) else [],
                       'resolution': 'An assessed materials snapshot covers exactly the current scope; changed wording is approved by Arun.',
                       'source_ids': sorted({1, 2, 5} | set(m['source_ids']) | {i for c in s['claims'] for i in c['source_ids']})})
    keys = {n['key'] for n in needed}
    for task in s['tasks']:
        if task['key'] not in keys and task['status'] != 'resolved':
            task.update(status='resolved', resolved_at=now(), resolution_revision=s['revision'])
    for n in needed:
        n['cites'] = n['source_ids']
        old = next((t for t in s['tasks'] if t['key'] == n['key']), None)
        dependency = f'clip:{n.get("claim_id")}'
        n['dependencies'] = [dependency] if n['kind']=='evidence' and dependency in keys else []
        if old:
            was_resolved = old['status']=='resolved'
            old.update(n)
            if was_resolved: old.update(status='open', reopened_at=now())
        else:
            s['tasks'].append({**n, 'id': identifier('t'), 'status': 'open', 'created_at': now(), 'updates': []})
    if s['signoff'] and s['signoff']['fingerprint'] != dependencies(s):
        s['signoff']['state'] = 'invalidated'
    for approval in s['approvals']:
        if approval['kind']=='materials' and approval['content_id'] != active_material(s)['id'] and approval['state']=='approved':
            approval['state']='superseded'


def decision(s):
    scoped = [c for c in s['claims'] if c['in_scope']]
    supported = sum(assessment(s, c)['finding']=='supported' for c in scoped)
    blockers = [t for t in s['tasks'] if t['status']!='resolved']
    pending = [r for r in s['records'] if r['review_state']=='pending']
    eligible = bool(scoped) and supported == len(scoped) and material_ok(s) and not pending
    signed = eligible and s['signoff'] and s['signoff']['state']=='approved' and s['signoff']['fingerprint']==dependencies(s)
    status = 'Signed off' if signed else 'Ready for Arun’s review' if eligible else 'Blocked'
    next_action = None
    if not signed:
        review = next((t for t in blockers if t['kind']=='review'), None)
        capture = next((t for t in blockers if t['kind']=='capture'), None)
        gap = next((t for t in blockers if t['kind']=='evidence'), None)
        if review:
            next_action = {'type': 'review', 'owner': review['owner'], 'title': review['title'],
                           'reason': review['reason'], 'source_ids': review['source_ids'], 'record_id': review['record_id']}
        elif capture or gap:
            t = capture or gap
            c = claim(s, t['claim_id'])
            if capture:
                draft = f'Mira — Please provide the current clip and relevant timestamp for “{c["title"]}” for the Northgate demo. Capture evidence is missing. This customer-confirmed claim remains in scope. [R1, R2, R5]'
            else:
                draft = f'Dev — Please verify “{c["title"]}” for the Northgate demo ({s["goal"]["timing"]}). Current reference: {c["clip"]} at {c["timestamp"] or "timestamp to be confirmed"}. {t["reason"]} Please provide a test result for this exact behavior, identify the clip and timestamp or test reference, and explain any contradictory earlier results. Coordinate with Mira if a new capture is needed. This customer-confirmed claim remains in scope. ' + ' '.join(f'[R{i}]' for i in t['source_ids'])
            fingerprint = digest({'task': t['key'], 'draft': draft})
            prior = next((a for a in s['actions'] if a['fingerprint']==fingerprint and a['state']=='simulated'), None)
            next_action = {'type': 'waiting' if prior else 'internal', 'owner': t['owner'], 'title': f'Waiting for {t["owner"]}’s evidence' if prior else f'Request {"capture" if capture else "verification"} from {t["owner"]}',
                           'reason': 'The approved follow-up was simulated locally. Waiting for a new source record; no repeat action is needed.' if prior else t['reason'],
                           'recipient': t['owner'], 'draft': draft, 'fingerprint': fingerprint, 'source_ids': t['source_ids'], 'task_key': t['key']}
        elif not material_ok(s):
            m=active_material(s)
            next_action = {'type': 'materials', 'owner': 'Arun', 'title': 'Review proposed demo materials' if m['state']=='proposed' else 'Prepare scope-aligned demo materials',
                           'reason': 'Confirm both scope coverage and the exact customer-facing wording. Arun approves changes. [R1, R5]', 'source_ids': [1, 2, 5]}
        elif eligible:
            next_action = {'type': 'signoff', 'owner': 'Arun', 'title': 'Request Arun’s final sign-off',
                           'reason': 'Every in-scope claim has reviewed evidence and proposed materials reflect the scope. Final sign-off remains a human decision. [R1, R5]', 'source_ids': [1, 5]}
    status_cites = sorted({1, 5} | {i for c in scoped for i in assessment(s, c)['cites']} |
                         {i for t in blockers for i in t['source_ids']} | set(active_material(s)['source_ids']))
    if next_action:
        next_action['source_ids'] = sorted(set(next_action['source_ids']) |
            ({i for c in s['claims'] for i in c['source_ids']} if next_action['type'] == 'materials' else set()))
        next_action['cites'] = next_action['source_ids']
        next_action.setdefault('recipient', next_action['owner'])
        if 'draft' not in next_action:
            if next_action['type'] == 'materials':
                next_action['draft'] = ('Arun — Please review the proposed Northgate presentation against the current customer-confirmed scope. '
                    'Current known wording: ' + active_material(s)['wording'] + '\nCurrent scope: ' +
                    '; '.join(c['title'] for c in scoped) + '\nPlease approve any wording changes before they are used. '
                    'Slide 4 must not promise a capability the customer has removed from scope.')
            else:
                next_action['draft'] = next_action['owner'] + ' — ' + next_action['title'] + '. ' + next_action['reason']
            next_action['draft'] += ' ' + ' '.join('[R%d]' % i for i in next_action['source_ids'])
    return {'status': status, 'cites': status_cites, 'status_cites': status_cites,
            'supported': supported, 'total': len(scoped), 'coverage': round(100*supported/len(scoped)) if scoped else 0,
            'materials_ok': material_ok(s), 'eligible': eligible, 'signed': bool(signed), 'pending_records': len(pending),
            'blockers': blockers, 'next_action': next_action,
            'gates': [{'label': 'Exact-behavior evidence', 'passed': supported==len(scoped) and bool(scoped)},
                      {'label': 'Materials reflect scope', 'passed': material_ok(s)},
                      {'label': 'Incoming records reviewed', 'passed': not pending},
                      {'label': 'Arun’s final sign-off', 'passed': bool(signed)}]}

def snapshot(s, role='Observer'):
    return {**s, 'role': role, 'ai': ai.public_config(), 'decision': decision(s),
            'claim_assessments': {c['id']: assessment(s, c) for c in s['claims']},
            'work_record': work_record(s)}


def work_record(s):
    """The two required outputs, with provenance, for saving or downloading."""
    d = decision(s)
    return {'goal': s['goal'], 'revision': s['revision'],
            'claims': [{**c, **assessment(s, c)} for c in s['claims']],
            'open_items': d['blockers'], 'status': {'value': d['status'], 'cites': d['cites']},
            'materials': active_material(s), 'next_action': d['next_action']}

def validate_proposal(s, p):
    require(isinstance(p, dict), 'Invalid proposal.')
    p = {k: p.get(k, [] if k=='claim_ids' else '') for k in ai.PROPERTIES}
    require(p['kind'] in ('evidence', 'capture', 'materials', 'scope'), 'Unknown proposal type.')
    require(type(p['record_id']) is int, 'A numbered source record is required.')
    r = next((r for r in s['records'] if r['id']==p['record_id']), None)
    require(r is not None, 'Proposal cites a nonexistent record.')
    require(r['kind']!='policy', 'Source records cannot replace company policy or grant permissions.')
    for field in ('claim_id', 'finding', 'reference', 'material_version', 'excerpt', 'explanation', 'wording'):
        require(isinstance(p[field], str) and len(p[field])<=12000, 'Invalid proposal field.')
    normalize = lambda text: ' '.join(text.split())
    require(len(normalize(p['excerpt']))>=8 and normalize(p['excerpt']) in normalize(r['text']), 'The source excerpt must be a verbatim passage from the cited record.')
    require(len(p['explanation'].strip())>=10, 'Explain the interpretation and how it relates to the source.')
    require(isinstance(p['claim_ids'], list) and all(isinstance(k,str) and k in ('alert','visitors') for k in p['claim_ids']) and len(p['claim_ids'])==len(set(p['claim_ids'])), 'Invalid scope coverage.')
    if p['kind'] in ('evidence', 'capture'):
        if p['kind']=='evidence' or p['claim_id']: claim(s, p['claim_id'])
        missing_capture = (p['kind']=='capture' and not p['material_version'] and
                           re.search(r'\b(clip|reel|video)\b', r['text'], re.I) and
                           re.search(r'\b(missing|unavailable|not available|not found|cannot locate)\b', r['text'], re.I))
        if not missing_capture:
            require(p['material_version'] and p['material_version'] in r['text'], 'The material version must appear in the source record.')
            require(p['reference'].strip(), 'Identify the relevant clip/timestamp or test reference.')
    if p['kind']=='evidence':
        require(r['kind'] in ('test', 'capture'), 'Only a test source or observed clip can establish a behavior finding; sales assertions and requests are not evidence.')
        require(p['finding'] in ('supported', 'unverified', 'failed', 'conflicting'), 'Choose an evidence finding.')
        if p['finding']=='supported':
            require(not re.search(r'\b(maybe|looks like|approximately|not sure|did not verify|not verified)\b', p['excerpt'], re.I),
                    'Ambiguous or explicitly unverified evidence cannot support a claim. Request a conclusive result.')
            require(not re.search(r'\bready\b', p['excerpt'], re.I) or
                    re.search(r'\b(pass|passed|observed|appeared|triggered|counted)\b', p['excerpt'], re.I),
                    'A ready note is not evidence of the requested behavior. Provide an observed clip or test result.')
    if p['kind']=='capture': require(r['kind']=='capture', 'Capture changes require a capture source.')
    if p['kind']=='scope':
        require(r['kind']=='customer' and p['claim_ids'], 'Scope changes require explicit customer-confirmation evidence and a nonempty scope.')
    if p['kind']=='materials':
        require(r['kind']=='materials' and p['wording'].strip(), 'Materials assessment requires a materials source and exact wording.')
        require(normalize(p['wording']) in normalize(r['text']), 'Existing wording must be quoted from the materials source.')
        require(p['claim_ids'], 'Identify the claims explicitly covered by these materials.')
    return p

def add_proposal(s, p, actor):
    p=validate_proposal(s, p)
    fp = digest(p)
    old = next((x for x in s['proposals'] if x['fingerprint']==fp and x['state'] in ('pending','accepted')), None)
    if old: return old
    p.update(id=identifier('p'), fingerprint=fp, state='pending', created_by=actor, created_at=now())
    s['proposals'].append(p)
    return p

def mutate(s, data, role):
    require(role in ('Dev', 'Mira', 'Arun'), 'Observer is read-only. Select an authorized demo role to make changes.')
    require(type(data.get('revision')) is int and data['revision']==s['revision'], 'This work record changed. Refresh and review the latest state before acting.')
    action = data.get('action')
    before = {'status': decision(s)['status'], 'scope': scope_ids(s), 'materials': active_material(s)['id'],
              'material_wording': active_material(s)['wording'],
              'claims': {c['id']: assessment(s,c)['finding'] for c in s['claims']},
              'open_tasks': [t['key'] for t in s['tasks'] if t['status']!='resolved']}
    sources=[5]
    if action=='add_record':
        require(isinstance(data.get('title'),str) and isinstance(data.get('text'),str), 'Record title and source text must be text.')
        title, body = str(data.get('title','')).strip(), str(data.get('text','')).strip()
        require(title and len(title)<=200 and body and len(body)<=12000, 'Provide a title (up to 200 characters) and source text (up to 12,000).')
        require(data.get('kind') in KINDS, 'Choose a source type.')
        require(not any(r['text']==body and r['title']==title for r in s['records']), 'This record already exists.')
        number=max(r['id'] for r in s['records'])+1
        s['records'].append({'id':number, 'title':title, 'text':body, 'kind':data['kind'], 'review_state':'pending', 'received_at':now(), 'added_by':role})
        sources=[number,5]; event=f'Added R{number}; assistant assessment queued. Accepted scope and evidence are unchanged.'
    elif action=='propose':
        p=add_proposal(s,data.get('proposal'),role)
        sources=[p['record_id'],5]; event=f'Prepared a cited {p["kind"]} interpretation for human review.'
    elif action=='review_proposal':
        p=next((p for p in s['proposals'] if p['id']==data.get('proposal_id')),None)
        require(p and p['state']=='pending','This proposal is no longer pending.')
        source = next(r for r in s['records'] if r['id']==p['record_id'])
        owner={'evidence': 'Mira' if source['kind']=='capture' else 'Dev', 'capture':'Mira','materials':'Arun','scope':'Arun'}[p['kind']]
        require(role==owner, f'{owner} must review this interpretation. Evidence/capture review ownership is a demo control; Arun’s wording and sign-off authority comes from R5.')
        note=str(data.get('note','')).strip()
        require(len(note)>=10,'Provide a review note explaining acceptance or rejection.')
        require(type(data.get('accept')) is bool,'Choose accept or reject.')
        if data['accept']:
            validate_proposal(s,p)
            if p['kind']=='evidence':
                require(data.get('exact') is True if p['finding']=='supported' else True, 'Confirm the source verifies the exact customer-requested behavior.')
                ids=data.get('supersedes',[])
                require(isinstance(ids,list) and all(isinstance(key,str) for key in ids) and len(set(ids))==len(ids), 'Invalid superseded findings.')
                relevant=[e for e in s['evidence'] if e['claim_id']==p['claim_id']]
                for key in ids:
                    e=next((e for e in relevant if e['id']==key),None)
                    require(e and p['record_id']>e['record_id'], 'Only earlier findings for the same claim can be superseded.')
                s['evidence'].append({k:p[k] for k in ('claim_id','finding','record_id','reference','material_version','excerpt','explanation')} | {'id':identifier('e'),'reviewed_by':role,'created_at':now(),'supersedes':ids,'review_note':note})
            elif p['kind']=='capture':
                for c in s['claims']:
                    if not p['claim_id'] or c['id']==p['claim_id']:
                        c.update(clip=p['material_version'],timestamp='',capture_source_id=p['record_id'])
            elif p['kind']=='scope':
                require(data.get('customer_confirmed') is True,'Explicitly confirm that the source is customer confirmation, not an internal suggestion.')
                s['scope_history'].append({'before':scope_ids(s),'after':p['claim_ids'],'record_id':p['record_id'],'actor':role,'note':note,'time':now()})
                for c in s['claims']:
                    c['in_scope']=c['id'] in p['claim_ids']
                    c['source_ids']=sorted(set(c['source_ids']+[p['record_id']]))
            elif p['kind']=='materials':
                s['materials'].append({'id':identifier('m'),'wording':p['wording'],'claim_ids':p['claim_ids'],
                                       'coverage_assessed':True,'state':'existing','source_ids':[p['record_id']],
                                       'created_at':now(),'assessed_by':role})
            p['state']='accepted'
            r=next(r for r in s['records'] if r['id']==p['record_id'])
            r['review_state']='pending' if any(x['record_id']==r['id'] and x['state']=='pending' for x in s['proposals']) else 'reviewed'
        else: p['state']='rejected'
        p.update(reviewed_by=role,review_note=note,reviewed_at=now())
        sources=[p['record_id'],5]; event=f'{"Accepted" if data["accept"] else "Rejected"} {p["kind"]} interpretation from R{p["record_id"]}: {note}'
    elif action=='dismiss_record':
        r=next((r for r in s['records'] if r['id']==data.get('record_id')),None)
        require(r and r['review_state']=='pending','Record is not pending.')
        require(role=={'test':'Dev','capture':'Mira'}.get(r['kind'],'Arun'),'The responsible owner must review this record.')
        note=str(data.get('note','')).strip()
        require(len(note)>=10,'Explain why this record makes no accepted change or needs no further action.')
        r.update(review_state='reviewed',review_note=note,reviewed_by=role)
        for p in s['proposals']:
            if p['record_id']==r['id'] and p['state']=='pending': p['state']='dismissed'
        sources=[r['id'],5]; event=f'Reviewed R{r["id"]} without changing accepted facts: {note}'
    elif action=='prepare_materials':
        wording='Northgate demo — proposed presentation\n'+'\n'.join('• '+c['title'] for c in s['claims'] if c['in_scope'])
        require(not any(m['state']=='proposed' and m['wording']==wording for m in s['materials'][-1:]),'This wording is already awaiting review.')
        s['materials'].append({'id':identifier('m'),'wording':wording,'claim_ids':scope_ids(s),
                              'coverage_assessed':True,'state':'proposed','source_ids':sorted({i for c in s['claims'] if c['in_scope'] for i in c['source_ids']}),
                              'created_at':now(),'prepared_by':role})
        event='Prepared an internal proposed materials snapshot; no customer-facing wording changed.'; sources=[1,5]
    elif action=='approve_materials':
        require(role=='Arun','Only Arun may approve changes to customer-facing wording [R5].')
        m=active_material(s)
        require(data.get('material_id')==m['id'] and m['state']=='proposed','Review the current exact proposed wording.')
        require(set(m['claim_ids'])==set(scope_ids(s)),'Materials must reflect the current confirmed scope.')
        require(data.get('confirm') is True,'Confirm approval of the displayed wording.')
        m.update(state='approved',approved_by=role,approved_at=now())
        s['approvals'].append({'id':identifier('a'),'kind':'materials','content_id':m['id'],'wording':m['wording'],
                               'actor':role,'time':now(),'state':'approved','source_ids':[1,5]})
        event='Arun approved the exact proposed wording. Evidence and final sign-off remain separate gates.'; sources=[1,5]
    elif action=='task_update':
        t=next((t for t in s['tasks'] if t['id']==data.get('task_id')),None)
        require(t and t['status']!='resolved','Task is not open.')
        require(role in (t['owner'],'Arun'),'Only the owner or Arun can update this task.')
        note=str(data.get('note','')).strip()
        require(len(note)>=5,'Add a meaningful progress note.')
        require(data.get('status') in ('open','in_progress','waiting'),'Tasks resolve from reviewed evidence, not a manual done flag.')
        t['status']=data['status']; t['updates'].append({'actor':role,'note':note,'time':now()})
        event=f'Updated task: {t["title"]}. {note}'; sources=t['source_ids']
    elif action=='simulate_action':
        d=decision(s); next_action=d['next_action']
        external=data.get('external') is True
        if external:
            require(role=='Arun','Only Arun handles external communication [R5].')
            require(d['signed'],'Customer-ready simulation requires final sign-off in this demo.')
            draft='Aditi — The Northgate demo is ready for the agreed session. Proposed demo content:\n'+active_material(s)['wording']
            recipient='Aditi (Northgate)'; fp=digest({'external':draft,'signoff':s['signoff']['id']})
            kind='external'
        else:
            require(next_action and next_action['type']=='internal','There is no new internal follow-up to simulate.')
            require(data.get('fingerprint')==next_action['fingerprint'],'The action changed; review the latest draft.')
            draft=next_action['draft']; recipient=next_action['recipient']; fp=next_action['fingerprint']; kind='internal'
        require(data.get('confirm') is True,'Human approval of the exact draft is required for simulation.')
        require(not any(a['fingerprint']==fp for a in s['actions']),'This exact action has already been simulated.')
        s['actions'].append({'id':identifier('x'),'kind':kind,'recipient':recipient,'draft':draft,'fingerprint':fp,
                             'approved_by':role,'time':now(),'state':'simulated','source_ids': [1,5] if external else next_action['source_ids']})
        event=f'{role} approved a local {kind} message simulation to {recipient}. No message was sent.'
    elif action=='signoff':
        require(role=='Arun','Only Arun may give final sign-off [R5].')
        require(decision(s)['eligible'],'Final sign-off requires reviewed evidence for every claim, scope-aligned materials, and no pending source reviews.')
        require(not decision(s)['signed'],'This goal is already signed off.')
        require(data.get('fingerprint')==dependencies(s) and data.get('confirm') is True,'Review and confirm the current exact work record before sign-off.')
        s['signoff']={'id':identifier('a'),'actor':role,'time':now(),'state':'approved','fingerprint':dependencies(s)}
        event='Arun gave final sign-off for the current evidence, scope, and materials.'
    elif action=='check_now':
        event='Requested a fresh assistant assessment; accepted evidence remains unchanged.'
    else: raise ValueError('Action is not authorized by the application policy.')
    s['revision']+=1
    reconcile(s)
    s['analysis_requested']=True
    after={'status':decision(s)['status'],'scope':scope_ids(s),'materials':active_material(s)['id'],
           'material_wording': active_material(s)['wording'],
           'claims':{c['id']:assessment(s,c)['finding'] for c in s['claims']},
           'open_tasks':[t['key'] for t in s['tasks'] if t['status']!='resolved']}
    log(s,role,event,{'before':before,'after':after},sources)
    s['work_record'] = work_record(s)
    return s


def analysis_worker():
    if not WORKER.acquire(blocking=False): return
    try:
        while True:
            with LOCK, connect() as db:
                s=json.loads(db.execute('SELECT data FROM state WHERE id=1').fetchone()['data'])
                if not s['analysis_requested']: return
                s['analysis_requested']=False
                run={'id':identifier('run'),'status':'running','started_at':now(),'input_revision':s['revision'], 'provider':ai.public_config()['provider']}
                s['runs'].append(run)
                db.execute('UPDATE state SET data=? WHERE id=1',(json.dumps(s),))
            error=None; result=None
            try:
                result=ai.analyze(s)
                require(isinstance(result,dict) and isinstance(result.get('summary'),str) and isinstance(result.get('proposals'),list),'Invalid model output.')
                require(len(result['summary'])<=6000 and len(result['proposals'])<=20,'Model response exceeds limits.')
                require(all(int(n) in {r['id'] for r in s['records']} for n in re.findall(r'\[R(\d+)\]',result['summary'])),'Model summary cites a nonexistent record.')
                validated=[validate_proposal(s,p) for p in result['proposals']]
            except Exception as exc:
                # Safe local validation errors; never expose unknown provider payloads.
                error=str(exc) if isinstance(exc,(ValueError,RuntimeError)) else 'AI assessment failed. Accepted state is unchanged; retry.'
            with LOCK, connect() as db:
                current=json.loads(db.execute('SELECT data FROM state WHERE id=1').fetchone()['data'])
                current_run=next(r for r in current['runs'] if r['id']==run['id'])
                current_run['finished_at']=now()
                if current['revision']!=run['input_revision']:
                    current_run.update(status='stale',error='Newer state arrived during analysis; a fresh assessment is queued.')
                    current['analysis_requested']=True
                elif error:
                    current_run.update(status='error',error=error)
                    log(current,'Assistant','Assessment could not complete; accepted state preserved.',{'error':error})
                else:
                    current_run.update(status='completed',summary=result['summary'],proposal_count=0)
                    for p in validated:
                        r=next(r for r in current['records'] if r['id']==p['record_id'])
                        if r['review_state']=='pending':
                            old_count=len(current['proposals']); add_proposal(current,p,'Assistant')
                            current_run['proposal_count']+=len(current['proposals'])-old_count
                    current['revision']+=1
                    reconcile(current)
                    log(current,'Assistant','Assessed goal, maintained blockers and prepared cited interpretations. Evidence changes require review.',{'new_proposals':current_run['proposal_count']})
                db.execute('UPDATE state SET data=? WHERE id=1',(json.dumps(current),))
    finally:
        WORKER.release()
        # Avoid losing an event queued between the last read and releasing the worker.
        with LOCK:
            if read_state()['analysis_requested']:
                threading.Thread(target=analysis_worker,daemon=True).start()


def schedule_analysis():
    threading.Thread(target=analysis_worker,daemon=True).start()

class Handler(BaseHTTPRequestHandler):
    server_version='Northgate/2'
    def log_message(self,*args): pass
    def respond(self,code,obj,extra=None):
        raw=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
        for k,v in (extra or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(raw)
    def role(self):
        try:
            cookie=SimpleCookie(self.headers.get('Cookie','')); token=cookie.get('northgate')
            return SESSIONS.get(token.value,'Observer') if token else 'Observer'
        except Exception: return 'Observer'
    def do_GET(self):
        if self.path in ('/api/state','/api/export'):
            s=read_state(); out=snapshot(s,self.role()); out['signoff_fingerprint']=dependencies(s)
            self.respond(200,out,{'Content-Disposition':'attachment; filename="northgate-work-record.json"'} if self.path=='/api/export' else None); return
        paths={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
        if self.path not in paths: self.send_error(404); return
        p=ROOT/'static'/paths[self.path]
        if not p.exists(): self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type',{'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8'}[p.suffix[1:]])
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(p.read_bytes())
    def do_POST(self):
        try:
            require(self.headers.get('Origin') in (None,f'http://{self.headers.get("Host")}'),'Cross-origin action blocked.')
            require(self.headers.get('Content-Type','').split(';')[0]=='application/json','JSON requests are required.')
            n=int(self.headers.get('Content-Length',0)); require(0<n<=50000,'Invalid request size.')
            data=json.loads(self.rfile.read(n)); require(isinstance(data,dict),'Expected a JSON object.')
            if self.path=='/api/session':
                role=data.get('role'); require(role in ROLES,'Invalid demo role.')
                old=SimpleCookie(self.headers.get('Cookie','')).get('northgate')
                if old: SESSIONS.pop(old.value,None)
                token=secrets.token_urlsafe(24); SESSIONS[token]=role
                self.respond(200,{'role':role},{'Set-Cookie':f'northgate={token}; HttpOnly; SameSite=Strict; Path=/'}); return
            require(self.path=='/api/action','Unknown endpoint.')
            with LOCK, connect() as db:
                db.execute('BEGIN IMMEDIATE')
                s=json.loads(db.execute('SELECT data FROM state WHERE id=1').fetchone()['data'])
                mutate(s,data,self.role())
                db.execute('UPDATE state SET data=? WHERE id=1',(json.dumps(s),))
            self.respond(200,{'ok':True,'revision':s['revision']})
            schedule_analysis()
        except (ValueError,TypeError,KeyError) as exc: self.respond(400,{'error':str(exc)})
        except Exception: self.respond(500,{'error':'The request failed; no partial changes were saved.'})

if __name__=='__main__':
    init()
    port=int(os.environ.get('PORT','8000'))
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    print(f'Northgate dashboard: http://127.0.0.1:{port}',flush=True)
    schedule_analysis()
    server.serve_forever()

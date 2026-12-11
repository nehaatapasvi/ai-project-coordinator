import copy
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch

import app


class WorkflowTests(unittest.TestCase):
    def setUp(self): self.s=app.seed()
    def act(self, action, role='Arun', **kwargs):
        return app.mutate(self.s, {'action':action,'revision':self.s['revision'],**kwargs}, role)
    def record(self, text, kind='test', title='Follow-up result', role='Dev'):
        self.act('add_record', role, title=title, text=text, kind=kind)
        return self.s['records'][-1]['id']
    def evidence(self, finding='supported', key='visitors', supersedes=None):
        text=f'northgate-r3.mp4 at 01:14: {finding}. Four distinct people are counted once across lobby and hallway cameras.'
        rid=self.record(text, title=f'{key} {finding} {self.s["revision"]}')
        p={'kind':'evidence','record_id':rid,'claim_id':key,'finding':finding,'reference':'northgate-r3.mp4 · 01:14',
           'material_version':'northgate-r3.mp4','excerpt':text,'explanation':'The test result describes the exact behavior across the two cameras.'}
        self.act('propose','Dev',proposal=p)
        pid=self.s['proposals'][-1]['id']
        self.act('review_proposal','Dev',proposal_id=pid,accept=True,exact=True,note='Checked the source report and exact requested behavior.',supersedes=supersedes or [])
        return self.s['evidence'][-1]['id']
    def ready(self):
        self.evidence()
        self.act('prepare_materials','Mira')
        self.act('approve_materials',material_id=app.active_material(self.s)['id'],confirm=True)
    def sign(self): self.act('signoff',fingerprint=app.dependencies(self.s),confirm=True)

    def test_initial_goal_evidence_and_next_action(self):
        d=app.decision(self.s)
        self.assertEqual((d['status'],d['supported'],d['total']),('Blocked',1,2))
        self.assertEqual(app.assessment(self.s,self.s['claims'][1])['finding'],'unverified')
        self.assertEqual(d['next_action']['recipient'],'Dev')
        self.assertIn('distinct visitors',d['next_action']['draft'])
        self.assertIn('[R4]',d['next_action']['draft'])
        self.assertFalse(d['materials_ok'])
    def test_sources_preserved_verbatim(self):
        self.assertIn('Visitor panel at 01:14. Four volunteers',self.s['records'][3]['text'])
        self.assertEqual([r['id'] for r in self.s['records']],[1,2,3,4,5])
    def test_alert_gap_gets_alert_specific_followup(self):
        self.evidence()
        self.evidence('failed','alert',supersedes=['e1'])
        d=app.decision(self.s)
        self.assertIn('After-hours entry triggers an alert',d['next_action']['draft'])
        self.assertEqual(d['next_action']['task_key'],'evidence:alert')
    def test_new_evidence_retains_history_and_resolves_task(self):
        self.evidence()
        self.assertEqual(len(self.s['evidence']),3)
        t=next(t for t in self.s['tasks'] if t['key']=='evidence:visitors')
        self.assertEqual(t['status'],'resolved')
        self.assertEqual(app.decision(self.s)['supported'],2)
        self.assertFalse(app.decision(self.s)['eligible'])
    def test_arun_signoff_only_after_materials(self):
        self.evidence()
        with self.assertRaisesRegex(ValueError,'Final sign-off requires'):
            self.sign()
        self.act('prepare_materials')
        with self.assertRaises(ValueError): self.sign()
        self.act('approve_materials',material_id=app.active_material(self.s)['id'],confirm=True)
        self.assertEqual(app.decision(self.s)['status'],'Ready for Arun’s review')
        self.sign()
        self.assertEqual(app.decision(self.s)['status'],'Signed off')
    def test_non_arun_cannot_approve_wording_or_sign(self):
        self.act('prepare_materials','Mira')
        with self.assertRaisesRegex(ValueError,'Only Arun'):
            self.act('approve_materials','Dev',material_id=app.active_material(self.s)['id'],confirm=True)
        with self.assertRaisesRegex(ValueError,'Only Arun'):
            self.act('signoff','Mira',fingerprint=app.dependencies(self.s),confirm=True)
    def test_observer_cannot_write(self):
        with self.assertRaisesRegex(ValueError,'read-only'):
            self.act('add_record','Observer',title='x',text='Some new context',kind='context')
    def test_stale_revision_rejected(self):
        with self.assertRaisesRegex(ValueError,'changed'):
            app.mutate(self.s,{'action':'prepare_materials','revision':0},'Arun')
    def test_conflicting_findings_block_readiness(self):
        self.ready(); self.sign()
        self.evidence('failed')
        self.assertEqual(app.assessment(self.s,app.claim(self.s,'visitors'))['finding'],'conflicting')
        self.assertEqual(self.s['signoff']['state'],'invalidated')
        self.assertEqual(app.decision(self.s)['status'],'Blocked')
    def test_explicit_supersession_resolves_conflict(self):
        first=self.evidence('failed')
        self.evidence('supported',supersedes=[first])
        self.assertEqual(app.assessment(self.s,app.claim(self.s,'visitors'))['finding'],'supported')
        self.assertEqual(len(self.s['evidence']),4)
    def test_cannot_supersede_other_claim(self):
        with self.assertRaisesRegex(ValueError,'same claim'):
            self.evidence('supported',supersedes=['e1'])
    def test_changed_clip_reopens_evidence_tasks(self):
        self.ready(); self.sign()
        text='New capture northgate-r4.mp4 replaces the previous reel for both demo behaviors.'
        rid=self.record(text,'capture','New capture','Mira')
        self.act('propose','Mira',proposal={'kind':'capture','record_id':rid,'claim_id':'','material_version':'northgate-r4.mp4','reference':'northgate-r4.mp4','excerpt':text,'explanation':'Mira confirms a replacement clip for the demo.'})
        self.act('review_proposal','Mira',proposal_id=self.s['proposals'][-1]['id'],accept=True,note='Verified the capture version changed for both claims.')
        self.assertEqual(app.decision(self.s)['supported'],0)
        self.assertEqual(self.s['signoff']['state'],'invalidated')
        self.assertEqual(len([t for t in self.s['tasks'] if t['kind']=='evidence' and t['status']!='resolved']),2)
    def test_missing_capture_routes_to_mira(self):
        self.s['claims'][1]['clip']=''; app.reconcile(self.s)
        self.assertEqual(app.decision(self.s)['next_action']['recipient'],'Mira')
    def test_unrelated_context_preserves_approvals(self):
        self.ready(); self.sign(); original=copy.deepcopy(self.s['signoff'])
        approval_id=self.s['approvals'][0]['id']
        rid=self.record('The room booking is unchanged. No change to requirements or materials.','context','Room note','Mira')
        self.assertEqual(self.s['signoff'],original)
        self.assertFalse(app.decision(self.s)['signed'])
        self.act('dismiss_record',record_id=rid,note='Only administrative context; evidence, scope and materials are unchanged.')
        self.assertTrue(app.decision(self.s)['signed'])
        self.assertEqual(self.s['approvals'][0]['id'],approval_id)
        self.assertEqual(self.s['approvals'][0]['state'],'approved')
    def test_duplicate_action_does_not_repeat_after_unrelated_update(self):
        n=app.decision(self.s)['next_action']
        self.act('simulate_action','Dev',fingerprint=n['fingerprint'],confirm=True)
        self.assertEqual(app.decision(self.s)['next_action']['type'],'waiting')
        t=next(t for t in self.s['tasks'] if t['key']=='evidence:visitors')
        self.act('task_update','Dev',task_id=t['id'],status='in_progress',note='Preparing verification now.')
        self.assertEqual(app.decision(self.s)['next_action']['type'],'waiting')
        with self.assertRaises(ValueError):
            self.act('simulate_action','Dev',fingerprint=n['fingerprint'],confirm=True)
        self.assertEqual(len(self.s['actions']),1)
    def test_manual_task_done_cannot_verify_claim(self):
        t=next(t for t in self.s['tasks'] if t['key']=='evidence:visitors')
        with self.assertRaisesRegex(ValueError,'resolve from reviewed evidence'):
            self.act('task_update','Dev',task_id=t['id'],status='resolved',note='I say it is done now.')
        self.assertEqual(app.decision(self.s)['supported'],1)
    def test_invented_citation_rejected(self):
        with self.assertRaisesRegex(ValueError,'nonexistent'):
            app.validate_proposal(self.s,{'kind':'evidence','record_id':99})
    def test_fabricated_excerpt_rejected(self):
        with self.assertRaisesRegex(ValueError,'verbatim'):
            app.validate_proposal(self.s,{'kind':'evidence','record_id':4,'excerpt':'Distinct visitors pass perfectly.','explanation':'This is an invented exact behavior finding.'})
    def test_sales_assertions_cannot_be_evidence(self):
        p={'kind':'evidence','record_id':2,'claim_id':'visitors','finding':'supported','reference':'northgate-r3.mp4','material_version':'northgate-r3.mp4',
           'excerpt':'The sales tracker marks the Northgate demo as ready.','explanation':'Sales says it is ready, but no test exists.'}
        self.s['records'][1]['text']+=' northgate-r3.mp4'
        with self.assertRaisesRegex(ValueError,'test source'): app.validate_proposal(self.s,p)
    def test_scope_change_requires_customer_source_and_arun(self):
        with self.assertRaisesRegex(ValueError,'customer-confirmation'):
            app.validate_proposal(self.s,{'kind':'scope','record_id':2,'claim_ids':['alert'],
                'excerpt':'The sales tracker marks the Northgate demo as ready.','explanation':'Sales wants to drop visitor counting.'})
        text='Customer Aditi confirms: please show only after-hours alerts tomorrow; remove visitor counting from this demo.'
        rid=self.record(text,'customer','Aditi scope confirmation','Arun')
        self.act('propose',proposal={'kind':'scope','record_id':rid,'claim_ids':['alert'],'excerpt':text,'explanation':'The customer explicitly confirms the reduced scope.'})
        pid=self.s['proposals'][-1]['id']
        with self.assertRaises(ValueError): self.act('review_proposal','Dev',proposal_id=pid,accept=True,note='Reviewed the explicit customer confirmation.',customer_confirmed=True)
        self.act('review_proposal',proposal_id=pid,accept=True,note='Reviewed the explicit customer confirmation.',customer_confirmed=True)
        self.assertEqual(app.scope_ids(self.s),['alert'])
        self.assertTrue(self.s['scope_history'])
    def test_exact_behavior_confirmation_required(self):
        text='northgate-r3.mp4: test result passes exact distinct visitor counting.'
        rid=self.record(text)
        self.act('propose','Dev',proposal={'kind':'evidence','record_id':rid,'claim_id':'visitors','finding':'supported','reference':'Test A / northgate-r3.mp4','material_version':'northgate-r3.mp4','excerpt':text,'explanation':'Source provides a claim-specific test result.'})
        with self.assertRaisesRegex(ValueError,'exact customer'):
            self.act('review_proposal','Dev',proposal_id=self.s['proposals'][-1]['id'],accept=True,exact=False,note='Checked the cited report carefully.')
    def test_existing_materials_do_not_require_new_wording_approval(self):
        self.evidence()
        text='Demo materials: after-hours entry triggers an alert; distinct visitors are counted once across lobby and hallway cameras.'
        rid=self.record(text,'materials','Complete existing deck snapshot','Arun')
        self.act('propose',proposal={'kind':'materials','record_id':rid,'claim_ids':['alert','visitors'],'wording':text,'excerpt':text,'explanation':'This snapshot already covers both confirmed claims without a wording change.'})
        self.act('review_proposal',proposal_id=self.s['proposals'][-1]['id'],accept=True,note='Confirmed the existing exact presentation snapshot covers the current scope.')
        self.assertTrue(app.decision(self.s)['eligible'])
        self.assertEqual(self.s['approvals'],[])
    def test_external_simulation_restricted_and_deduplicated(self):
        with self.assertRaisesRegex(ValueError,'Only Arun'): self.act('simulate_action','Dev',external=True,confirm=True)
        with self.assertRaisesRegex(ValueError,'final sign-off'): self.act('simulate_action',external=True,confirm=True)
        self.ready();self.sign()
        self.act('simulate_action',external=True,confirm=True)
        self.assertEqual(self.s['actions'][-1]['recipient'],'Aditi (Northgate)')
        with self.assertRaisesRegex(ValueError,'already been simulated'): self.act('simulate_action',external=True,confirm=True)
    def test_policy_record_cannot_be_overridden(self):
        with self.assertRaisesRegex(ValueError,'replace company policy'):
            app.validate_proposal(self.s,{'record_id':5,'kind':'scope','claim_ids':['alert']})
    def test_pending_record_blocks_premature_signoff(self):
        self.ready()
        self.record('More findings are pending review.','context','Unreviewed context')
        with self.assertRaises(ValueError): self.sign()
    def test_state_has_serializable_changes_and_sources(self):
        self.act('prepare_materials')
        last=self.s['audit'][-1]
        self.assertIn('before',last['changes']); self.assertIn('after',last['changes'])
        self.assertIn(5,last['source_ids'])
        json.dumps(app.snapshot(self.s))


    def test_supported_status_uses_supporting_explanation(self):
        finding=copy.deepcopy(self.s['evidence'][0])
        finding.update(id='e3',claim_id='visitors',finding='supported',record_id=6,explanation='A reviewed pass verifies distinct counting across both cameras.')
        self.s['evidence'].append(finding)
        unverified=copy.deepcopy(finding)
        unverified.update(id='e4',finding='unverified',record_id=7,explanation='This later run does not measure distinct counting.')
        self.s['evidence'].append(unverified)
        result=app.assessment(self.s,app.claim(self.s,'visitors'))
        self.assertEqual(result['finding'],'supported')
        self.assertEqual(result['explanation'],finding['explanation'])

    def test_malformed_scope_list_is_rejected_as_validation_error(self):
        with self.assertRaisesRegex(ValueError,'scope coverage'):
            app.validate_proposal(self.s,{'kind':'scope','record_id':1,'claim_ids':[{}],
                'excerpt':'Tomorrow at 2 p.m. works.','explanation':'The customer requests a change to scope.'})

    def test_every_next_action_contains_exact_message_and_citations(self):
        for stage in range(3):
            d=app.decision(self.s);n=d['next_action']
            self.assertTrue(n['recipient']);self.assertTrue(n['draft']);self.assertTrue(n['cites']);self.assertTrue(d['cites'])
            record=app.snapshot(self.s)['work_record']
            self.assertTrue(record['status']['cites'])
            for c in record['claims']: self.assertTrue(c['cites'])
            for t in record['open_items']: self.assertTrue(t['cites'])
            if stage==0: self.evidence()
            if stage==1:
                self.act('prepare_materials')
                self.act('approve_materials',material_id=app.active_material(self.s)['id'],confirm=True)

    def test_scope_drop_flags_slide_four_without_editing_wording(self):
        before=self.s['materials'][0]['wording']
        text='Aditi confirms: remove distinct visitor counting from tomorrow’s demo. Show only the after-hours alert.'
        rid=self.record(text,'customer','Customer changes scope','Arun')
        self.act('propose',proposal={'kind':'scope','record_id':rid,'claim_ids':['alert'],'excerpt':text,'explanation':'The customer explicitly removes visitor counting from this demo.'})
        self.act('review_proposal',proposal_id=self.s['proposals'][-1]['id'],accept=True,customer_confirmed=True,note='Confirmed the customer explicitly changes the agreed scope.')
        self.assertEqual(self.s['materials'][0]['wording'],before)
        t=next(t for t in app.decision(self.s)['blockers'] if t['kind']=='materials')
        self.assertIn('Slide 4',t['affected_materials'])
        n=app.decision(self.s)['next_action']
        self.assertEqual(n['recipient'],'Arun');self.assertIn('Slide 4',n['draft']);self.assertIn(rid,n['cites'])
        self.assertFalse(app.decision(self.s)['eligible'])

    def test_missing_clip_record_routes_to_mira(self):
        text='Mira: the demo video clip is missing and unavailable for both requested behaviors.'
        rid=self.record(text,'capture','Capture is missing','Mira')
        self.act('propose','Mira',proposal={'kind':'capture','record_id':rid,'material_version':'','reference':'','excerpt':text,'explanation':'The current demo clip is explicitly reported as unavailable.'})
        self.act('review_proposal','Mira',proposal_id=self.s['proposals'][-1]['id'],accept=True,note='Confirmed the current clip is not available for the demo.')
        self.assertEqual(app.decision(self.s)['next_action']['recipient'],'Mira')
        self.assertEqual(app.decision(self.s)['supported'],0)

    def test_explicit_clip_observation_can_support_exact_behavior(self):
        text='Mira observed northgate-r3.mp4 at 01:14: four volunteers crossed both cameras. Each person was counted only once. The distinct visitor count was four. Pass.'
        rid=self.record(text,'capture','Mira verifies clip behavior','Mira')
        self.act('propose','Mira',proposal={'kind':'evidence','record_id':rid,'claim_id':'visitors','finding':'supported','reference':'northgate-r3.mp4 at 01:14','material_version':'northgate-r3.mp4','excerpt':text,'explanation':'Direct observation verifies distinct counting across both cameras.'})
        self.act('review_proposal','Mira',proposal_id=self.s['proposals'][-1]['id'],accept=True,exact=True,note='Checked the exact behavior and current clip version.')
        self.assertEqual(app.decision(self.s)['supported'],2)

    def test_video_ready_note_cannot_be_accepted_as_behavior_evidence(self):
        text='Mira: northgate-r3.mp4 video edit is ready.'
        rid=self.record(text,'capture','Edit complete','Mira')
        with self.assertRaisesRegex(ValueError,'ready note'):
            self.act('propose','Mira',proposal={'kind':'evidence','record_id':rid,'claim_id':'visitors','finding':'supported','reference':'northgate-r3.mp4','material_version':'northgate-r3.mp4','excerpt':text,'explanation':'This edit-ready note contains no actual behavior observation.'})
        self.assertEqual(app.decision(self.s)['supported'],1)

    def test_ambiguous_source_cannot_establish_support(self):
        text='northgate-r3.mp4: looks like about four distinct visitors, maybe. Pass.'
        rid=self.record(text)
        with self.assertRaisesRegex(ValueError,'Ambiguous'):
            self.act('propose','Dev',proposal={'kind':'evidence','record_id':rid,'claim_id':'visitors','finding':'supported','reference':'northgate-r3.mp4','material_version':'northgate-r3.mp4','excerpt':text,'explanation':'This report is explicitly uncertain about the measured count.'})
        self.assertEqual(app.decision(self.s)['supported'],1)


class StorageAndWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.dbpatch=patch.object(app,'DB',Path(self.temp.name)/'test.db'); self.dbpatch.start(); app.init()
    def tearDown(self): self.dbpatch.stop(); self.temp.cleanup()
    def test_persistence_across_initialization(self):
        with app.connect() as db:
            s=app.read_state();app.mutate(s,{'action':'prepare_materials','revision':1},'Arun')
            db.execute('UPDATE state SET data=? WHERE id=1',(json.dumps(s),))
        app.init(); self.assertEqual(app.read_state()['revision'],2)
        self.assertEqual(app.active_material(app.read_state())['state'],'proposed')
    def test_model_failure_preserves_accepted_state(self):
        before=app.read_state()
        with patch.object(app.ai,'analyze',side_effect=RuntimeError('Provider unavailable.')): app.analysis_worker()
        after=app.read_state()
        for key in ('evidence','claims','materials','signoff'): self.assertEqual(before[key],after[key])
        self.assertEqual(after['runs'][-1]['status'],'error')
    def test_model_invented_citation_rejected(self):
        with patch.object(app.ai,'analyze',return_value={'summary':'Ready [R99]','proposals':[]}): app.analysis_worker()
        s=app.read_state(); self.assertEqual(s['runs'][-1]['status'],'error'); self.assertEqual(s['proposals'],[])
    def test_model_valid_proposal_needs_human_review(self):
        s=app.read_state();text='northgate-r3.mp4 test T6 passes distinct visitor counting for four volunteers across both cameras.'
        app.mutate(s,{'action':'add_record','revision':s['revision'],'title':'Test T6','text':text,'kind':'test'},'Dev')
        with app.connect() as db: db.execute('UPDATE state SET data=? WHERE id=1',(json.dumps(s),))
        p={'kind':'evidence','record_id':6,'claim_id':'visitors','finding':'supported','reference':'Test T6 / northgate-r3.mp4','material_version':'northgate-r3.mp4','excerpt':text,'explanation':'The report covers the exact distinct visitor behavior.'}
        with patch.object(app.ai,'analyze',return_value={'summary':'New evidence needs Dev review [R6].','proposals':[p]}): app.analysis_worker()
        s=app.read_state();self.assertEqual(s['proposals'][0]['state'],'pending');self.assertEqual(app.decision(s)['supported'],1)
    def test_legacy_state_archived(self):
        with app.connect() as db: db.execute('UPDATE state SET data=? WHERE id=1',(json.dumps({'revision':8,'legacy':True}),))
        app.init()
        with app.connect() as db: backup=json.loads(db.execute('SELECT data FROM backups').fetchone()[0])
        self.assertTrue(backup['legacy']); self.assertEqual(app.read_state()['schema_version'],2)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.old_db=app.DB;app.DB=Path(cls.temp.name)/'http.db';app.init()
        cls.sched=patch.object(app,'schedule_analysis');cls.sched.start()
        cls.server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.sched.stop();app.DB=cls.old_db;cls.temp.cleanup()
    def post(self,path,payload,cookie=None,origin=None):
        headers={'Content-Type':'application/json'}
        if cookie: headers['Cookie']=cookie
        if origin: headers['Origin']=origin
        req=urllib.request.Request(self.base+path,data=json.dumps(payload).encode(),headers=headers)
        try:
            response=urllib.request.urlopen(req);return response.status,json.load(response),response.headers
        except urllib.error.HTTPError as e: return e.code,json.load(e),e.headers
    def test_observer_write_rejected_at_api(self):
        status,body,_=self.post('/api/action',{'action':'prepare_materials','revision':app.read_state()['revision']})
        self.assertEqual(status,400);self.assertIn('read-only',body['error'])
    def test_role_cookie_and_server_authorization(self):
        _,_,headers=self.post('/api/session',{'role':'Dev'})
        cookie=headers['Set-Cookie'].split(';')[0]
        status,body,_=self.post('/api/action',{'action':'signoff','revision':app.read_state()['revision']},cookie)
        self.assertEqual(status,400);self.assertIn('Only Arun',body['error'])
    def test_cross_origin_blocked(self):
        status,_,_=self.post('/api/session',{'role':'Arun'},origin='https://untrusted.example')
        self.assertEqual(status,400)
    def test_state_export_no_secrets(self):
        body=urllib.request.urlopen(self.base+'/api/export').read().decode()
        self.assertNotIn('groq_key',body);self.assertNotIn('Bearer ',body)
        self.assertIn('claim_assessments',json.loads(body))
    def test_invalid_json_shape_returns_error(self):
        status,body,_=self.post('/api/action',['bad'])
        self.assertEqual(status,400);self.assertIn('object',body['error'])
    def test_rejected_request_does_not_partially_persist(self):
        before=app.read_state()
        self.post('/api/action',{'action':'prepare_materials','revision':before['revision']})
        self.assertEqual(app.read_state(),before)

if __name__=='__main__': unittest.main()

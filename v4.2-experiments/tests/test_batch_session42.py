"""Only one final reading may speak for an overlapping set of first-pass drafts."""
from copy import deepcopy
from unittest import TestCase

from lab.scenario42 import sandbox
from tests.test_batch_sources42 import A, B, PLAN, RULE, setup
from tests.test_initiative42 import combine
from tests.test_draft42 import create
from vaks.batch42 import BatchSession
from vaks.initiative42 import follow_sync
from vaks.learning import hash_text
from vaks.notebook import Book
from vaks.workspace import Workspace

SKIP = dict(action='skip', reason='缺少明确依据。')
PRIVATE_IDEA = '绝对能参观，这是初稿。'
FINAL = '原预约虽曾成功，但检修通知明确取消了本周六的原预约。'
OTHER = '山河社周日的书法课程改在室内。'
UPDATE = '陶艺馆修复设备，可重新申请，原预约不恢复。'


def read(packet):
    materials=packet['materials']
    if packet['stage']=='source':
        if materials['C']['text'] not in (A,B):
            return SKIP
        # Each initial answer intentionally ignores the opposing peer.
        story=PRIVATE_IDEA if materials['C']['text']==A else '完全不能参观，这是另一份初稿。'
        tag=next(i for i,row in materials.items() if row['text']==RULE)
        return dict(combine(tag),idea=story)
    chosen=[i for i,row in materials.items() if i!='C' and row['text'] in (A,B,PLAN,RULE)]
    apart={k:'其他项目。' for k in materials if k.startswith('P') and k not in chosen}
    return dict(combine(*chosen),idea=FINAL,apart=apart)


def run(s, reader=read, extra=False, max_docs=8):
    setup(s)
    s.put('a', A)
    s.put('b', B)
    if extra:
        s.put('other',OTHER)
    return follow_sync(s.notes,s.run,s.domain,s.domain,reader,max_docs=max_docs)


def judgement(verdict='hold', quote='原预约不恢复', affected=None):
    return dict(verdict=verdict,quote=quote,reason='核对是否恢复。',
                affected=affected if affected is not None else (['D'] if verdict=='hold' else []))


class JointRead(TestCase):
    def test_an_unresolved_dispute_keeps_both_anchors_without_a_winner(self):
        with sandbox() as s:
            def dispute(p):
                peer=next(t for t in p['materials'] if t.startswith('P'))
                return dict(action='conflict',basis={'C':'原文一',peer:'原文二'},
                            reason='还需确认两张通知的先后及适用范围。')
            out=run(s,dispute)
            self.assertEqual(len(out['groups']),1)
            d=out['groups'][0]
            self.assertTrue(d['conflict'])
            self.assertEqual(d['status'],'paused')
            self.assertNotIn('idea',d)
            self.assertEqual({row['text'] for row in d['evidence'].values()},{A,B})

    def test_independent_subjects_can_remain_separate_even_in_compact_mode(self):
        with sandbox() as s:
            s.put('history','海报要五份。')
            s.put('rule',RULE)
            s.sync()
            s.put('a',A)
            s.put('b','海报已经印好三份。')
            def decide(p):
                rows=p['materials']
                subject='海报' if '海报' in rows['C']['text'] else '陶艺馆'
                tag=next(k for k,v in rows.items() if k.startswith('N') and subject in v['text'])
                answer=combine(tag)
                if p['stage']=='joint':
                    answer['apart']={k:'不同项目。' for k in rows if k not in answer['basis']}
                return answer
            out=follow_sync(s.notes,s.run,s.domain,s.domain,decide)
            self.assertEqual([d['status'] for d in out['groups']],['pending_review']*2)
            self.assertEqual([set(r['doc_id'] for r in d['evidence'].values())
                              for d in out['groups']],[{'a','rule'},{'b','history'}])

    def test_one_fresh_joint_read_not_two_opposite_drafts(self):
        with sandbox() as s:
            received=[]
            def decide(p):
                self.assertNotIn('初稿。',str(p))
                self.assertNotIn('doc_id',str(p))
                self.assertNotIn('.md',str(p))
                received.append(p['stage'])
                return read(p)
            r=run(s,decide,extra=True)
            self.assertEqual(received,['source']*3+['joint'])
            self.assertEqual(r['status'],'complete')
            self.assertNotIn('初稿。',str(r))
            self.assertEqual(len(r['groups']),1)
            d=r['groups'][0]
            self.assertEqual(d['status'],'pending_review')
            self.assertEqual(d['idea'],FINAL)
            self.assertEqual(set(d['apart']),set(d['considered']))
            self.assertEqual({v['text'] for v in d['evidence'].values()},{A,B,PLAN,RULE})
            self.assertFalse(d['usable_now'] or d['fact_authority'] or d['semantic_support_checked'])
            self.assertFalse(s.call('status')['cards'])
            self.assertNotIn(FINAL,str(s.call('pending')))
            self.assertEqual(r['reviews']['a']['group'],r['reviews']['b']['group'])

    def test_no_joint_proposal_from_an_unaccounted_peer_or_fake_label(self):
        for mode in ('ignore','invent','skip','offline'):
            with self.subTest(mode=mode),sandbox() as s:
                def bad(p):
                    if p['stage']=='source':
                        return read(p)
                    if mode=='skip':
                        return SKIP
                    if mode=='offline':
                        raise TimeoutError('不可泄露的文字')
                    reply=read(p)
                    if mode=='ignore':
                        reply['apart']={}
                    else:
                        reply['basis']['draft1']='杜撰事实。'
                    return reply
                r=run(s,bad,extra=True)
                self.assertEqual(r['groups'][0]['status'],'paused')
                self.assertNotIn('不可泄露的文字',str(r))
                self.assertNotIn(PRIVATE_IDEA,str(r))
                self.assertFalse(s.call('status')['cards'])

    def test_page_continuation_sees_unscheduled_original_no_premature_conclusion(self):
        with sandbox() as s:
            setup(s)
            s.put('a',A)
            s.put('b',B)
            revision=s.sync()['revision']
            with Workspace.open(s.run,semantic='off') as ws:
                batch=BatchSession(Book(ws,s.domain),revision)
                calls=[]
                def decide(p):
                    calls.append(deepcopy(p))
                    return read(p)
                v=batch.advance(decide,max_docs=1)
                self.assertEqual(v['status'],'reading')
                self.assertIn(B,str(calls[0]))
                self.assertEqual(v['groups'],[])
                self.assertEqual(v['deferred'],['b'])
                self.assertNotIn(PRIVATE_IDEA,str(v))
                v['reviews'].clear()
                result=batch.advance(decide,max_docs=1)
                self.assertEqual(len(calls),3)
                self.assertEqual(result['groups'][0]['idea'],FINAL)
                with self.assertRaises(ValueError):
                    batch.advance(decide)
            self.assertEqual(s.call('status')['revision'],revision)

    def test_unsynced_edit_during_final_read_or_between_pages_drops_all(self):
        for mode in ('final','between'):
            with self.subTest(mode=mode),sandbox() as s:
                def change(p):
                    if p['stage']=='joint':
                        s.put('a','已经改变。')
                    return read(p)
                if mode=='final':
                    r=run(s,change)
                    self.assertNotIn('proposals',r['sync'])
                else:
                    setup(s)
                    s.put('a',A)
                    s.put('b',B)
                    event=s.sync()
                    with Workspace.open(s.run,semantic='off') as ws:
                        batch=BatchSession(Book(ws,s.domain),event['revision'])
                        batch.advance(read,max_docs=1)
                        s.remove('b')
                        r=batch.advance(self.fail)
                self.assertEqual(r['status'],'stale_batch')
                self.assertFalse(r['groups'] or r['reviews'])
                self.assertNotIn(A,str(r))
                self.assertNotIn(B,str(r))

    def test_failed_reader_does_not_erase_sync_or_produce_a_clean_group(self):
        with sandbox() as s:
            def offline(p):
                if p['materials']['C']['text']==B:
                    raise TimeoutError('不得显示错误中的内容。')
                return read(p)
            r=run(s,offline)
            self.assertEqual(r['status'],'incomplete')
            self.assertEqual(r['groups'],[])
            self.assertNotIn('不得显示错误中的内容',str(r))
            self.assertEqual(r['sync']['revision'],s.call('status')['revision'])

    def test_reverse_pointer_from_a_skipped_reader_can_supply_missing_source(self):
        with sandbox() as s:
            setup(s,9)
            s.put('a',A)
            for i,name in enumerate(('大海','岩松','星光','青草','白云')):
                s.put(f'm{i}',A.replace('星河',name))
            s.put('z',B)
            seen={}
            def decide(p):
                c=p['materials']['C']['text']
                if p['stage']=='joint':
                    seen['joint']=str(p['materials'])
                    return SKIP
                if c==A:
                    seen['first']=str(p['materials'])
                    return combine(next(k for k in p['materials'] if k!='C'))
                if c==B:
                    seen['reverse']=str(p['materials'])
                return SKIP
            # Exercise the reverse pointer in isolation from the crowding fix.
            follow_sync(s.notes,s.run,s.domain,s.domain,decide,diversify=False,method='active')
            self.assertNotIn(B,seen['first'])
            self.assertIn(A,seen['reverse'])
            self.assertIn(B,seen['joint'])


class SubsequentChanges(TestCase):
    def test_every_new_item_must_match_its_own_text(self):
        with sandbox() as s:
            draft=run(s,extra=True)['groups'][0]
            s.put('e',UPDATE)
            s.put('z','星河社读书活动延期。')
            s.sync()
            view=s.call('draft-impact',draft=draft)
            self.assertEqual([v['text'] for k,v in view['packet']['premises'].items()
                              if k.startswith('P')],[B])
            self.assertIn(OTHER,str(view['packet']['considered']))
            self.assertEqual(set(view['packet']['updates']),{'E1','E2'})
            args=dict(draft=draft,ticket=view['ticket'])
            keep=judgement('keep','读书活动延期')
            for checks in ({'E1':judgement()},{'E1':keep,'E2':judgement()},
                           {'E1':judgement(affected=['P8']),'E2':keep}):
                with self.assertRaises(ValueError):
                    s.call('draft-impact',**args,reply=dict(checks=checks))
            for v,expected in [('hold','paused'),('unknown','paused'),('keep','pending_review')]:
                d=s.call('draft-impact',**args,reply=dict(checks={'E1':judgement(v),'E2':keep}))
                self.assertEqual(d['status'],expected)
                self.assertEqual(d['checks']['E1']['citation']['doc_id'],'e')
                self.assertEqual(d['checks']['E2']['citation']['doc_id'],'z')
                self.assertFalse(d['usable_now'] or d['fact_authority'])
            self.assertEqual(s.call('status')['cards'],[])
            s.put('z','不同版本。')
            with self.assertRaises(ValueError):
                s.call('draft-impact',**args,reply=dict(checks={'E1':judgement(),'E2':keep}))

    def test_wrong_reindexed_role_cannot_be_laundered_through_a_checksum(self):
        with sandbox() as s:
            draft=run(s)['groups'][0]
            s.put('e',UPDATE)
            s.sync()
            self.assertEqual(s.call('draft-impact',draft=draft)['packet']['E']['text'],UPDATE)
            for tag in ('C',next(t for t in draft['basis'] if t.startswith('N'))):
                bad=deepcopy(draft)
                links=bad['evidence']
                peer=next(k for k in links if k.startswith('P'))
                links[peer],links[tag]=links[tag],links[peer]
                bad['checksum']=hash_text({k:v for k,v in bad.items() if k!='checksum'})
                self.assertIsNone(s.call('draft-impact',draft=bad)['packet'])

    def test_added_private_or_removed_source_does_not_yield_partial_packet(self):
        for mode in ('hide','edit','delete','oversize'):
            with self.subTest(mode=mode),sandbox() as s:
                draft=run(s)['groups'][0]
                s.put('e',UPDATE)
                if mode=='hide':
                    s.put('x','电话 test@example.net。')
                elif mode=='delete':
                    s.remove('plan')
                elif mode=='edit':
                    s.put('b','通知变更。')
                else:
                    for i in range(8):
                        s.put('x'+str(i),str(i)+'份其他公告。')
                s.sync()
                out=s.call('draft-impact',draft=draft)
                self.assertEqual(out['status'],'paused')
                self.assertIsNone(out['packet'])
                self.assertNotIn(UPDATE,str(out))

    def test_multi_change_for_legacy_proposals_is_explicit(self):
        with sandbox() as s:
            draft=create(s)
            s.put('e',UPDATE)
            s.put('z',OTHER)
            s.sync()
            self.assertIsNone(s.call('draft-impact',draft=draft)['packet'])
            v=s.call('draft-impact',draft=draft,batch=True)
            self.assertEqual(len(v['packet']['updates']),2)

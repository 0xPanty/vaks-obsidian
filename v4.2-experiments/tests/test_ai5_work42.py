"""Only generated public fixtures. No live service in these contract tests."""
from copy import deepcopy
from dataclasses import replace
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch

from lab.ai4_safety import sandbox,opened
from lab.scenario42 import as_day
from vaks import ai5, session42 as ledger
from vaks.ai5 import Grant, Policy, Reading
from vaks.ideas42 import Experiment
from vaks.common import open_db
from vaks.flow import sync

G = Grant('松丘')
P = Policy()


def put(s,k,body,**meta):
    s.put(k,body,**({'project':G.project}|meta))


def proof(i=1,quote='周四'):
    return dict(id='r'+str(i),quote=quote,why='注明核查条件。')


def item(topic='时限',idea='周四交件',*,action='new',target='',kind='observation',refs=None,**extra):
    a = dict(action=action,delta='核到原始登记。',basis=refs if refs is not None else [proof()])
    if action not in ('keep','withdraw','defer'):
        a.update(topic=topic,kind=kind,idea=idea,scope='本期',risk='有后续例外时改变。',check='核对时限变更。')
    if target:
        a['target'] = target
    return a|extra


def response(*items,leads=()):
    return dict(reason='本轮核查结果。',actions=list(items),next=list(leads))


class Reader:
    def __init__(self,reply=None,*,choose=None,hook=None):
        self.reply = reply or response()
        self.choose = choose or (lambda d:[x['id'] for x in d['catalogue']])
        self.hook = hook
        self.log = []

    def __call__(self,k,request):
        self.log.append((k,deepcopy(request)))
        if self.hook:
            self.hook(k,request)
        if k.startswith('select'):
            return dict(read=self.choose(request),find='',focus='查原件。')
        if k=='challenge':
            return dict(challenge='留意更新。')
        return deepcopy(self.reply)


def imported(s,read=None,*,grant=G,policy=P):
    return ai5.ingest(s.notes,s.run,s.domain,s.domain,read or Reader(),grant,
                      experimental=True,policy=policy)['review']


def explore(s,read=None,*,grant=G,policy=P):
    with opened(s,write=True) as b:
        return ai5.explore(b,read or Reader(),grant,experimental=True,policy=policy)


def status(s,grant=G,archive=False):
    with opened(s) as b:
        return ai5.inspect(b,grant,experimental=True,archive=archive)


def control(s,action):
    with opened(s,write=True) as b:
        return ledger.control(b,G,action,experimental=True)


def start(s):
    put(s,'a','本期周四交件。')
    return imported(s,Reader(response(item())))


class RevisionTests(TestCase):
    def test_partial_revision_cannot_change_or_confirm_a_parent(self):
        with sandbox() as s:
            start(s)
            partial = dict(action='revise',target='v1',delta='只有说明',basis=[proof()])
            r = explore(s,Reader(response(partial)))
            self.assertEqual(r['status'],'incomplete')
            self.assertEqual(r['skipped'][0]['reason'],'missing_fields')
            self.assertEqual(r['changes'],0)
            self.assertEqual(len(status(s,archive=True)['views']),1)
            self.assertEqual(explore(s)['cost']['calls'],0)

    def test_source_is_not_a_parent_valid_independent_sibling_survives(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            put(s,'b','登记另于周二结束。')
            r = imported(s,Reader(response(item(action='revise',target='r1'),
                                 item('登记','周二结束',refs=[proof(2,'周二')]))))
            self.assertEqual(r['status'],'incomplete')
            self.assertEqual(r['skipped'],[dict(index=0,reason='invalid_parent')])
            self.assertEqual(r['decisions'],['new'])
            self.assertEqual(status(s)['views'][0]['proposal']['topic'],'登记')

    def test_default_off_and_no_ordinary_side_effect(self):
        with sandbox() as s:
            put(s,'a','本期周四交件。')
            reader = Reader()
            with self.assertRaises(ValueError):
                ai5.ingest(s.notes,s.run,s.domain,s.domain,reader,G)
            self.assertFalse(s.run.exists())
            s.sync()
            with opened(s,write=True) as b:
                with self.assertRaises(ValueError):
                    ai5.explore(b,reader,G)
                with b._access():
                    self.assertFalse(b.db.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'ai5_%'").fetchone())
            self.assertEqual(imported(s,reader)['status'],'no_change')
            self.assertFalse(reader.log)
            self.assertEqual(status(s)['project']['calls'],0)

    def test_same_file_revise_old_open_another_then_one_change(self):
        with sandbox() as s:
            self.assertEqual(start(s)['decisions'],['new'])
            put(s,'b','改为周五交件。报名另须周二前完成。')
            next_read = Reader(response(
                item(idea='改为周五',action='revise',target='v1',refs=[proof(2,'周五')]),
                item('报名','报名另须周二前完成',refs=[proof(2,'周二')])))
            r = imported(s,next_read)
            self.assertEqual(r['decisions'],['revise','new'])
            self.assertEqual(next_read.log[0][1]['fallible_notes'][0]['idea'],'周四交件')
            self.assertFalse(r['fact_authority'])
            self.assertEqual(len(status(s)['views']),2)
            put(s,'c','报名延期到周三。')
            r = imported(s,Reader(response(item(action='keep',target='v1',refs=[proof(2,'周五')]),
                         item('报名','报名延期到周三',target='v2',action='revise',refs=[proof(3,'周三')]))),
                         policy=replace(P,full=True))
            self.assertEqual((r['changes'],r['reviewed']),(1,2))
            history = status(s,archive=True)['views']
            self.assertEqual([v['decision'] for v in history],['new','revise','new','revise'])
            self.assertEqual(history[3]['parent'],history[2]['version'])
            self.assertEqual(history[3]['quotes']['s1']['quote'],'周三')
            self.assertFalse(any(v['usable_now'] for v in history))
            self.assertEqual(imported(s)['cost']['calls'],0)

    def test_same_and_cross_batch_join_require_independent_sources(self):
        for in_one in (True,False):
            with self.subTest(one=in_one), sandbox() as s:
                put(s,'a','蓝签对应戊席。')
                if not in_one:
                    self.assertEqual(imported(s)['changes'],0)
                put(s,'b','戊席在二层。')
                evidence = [proof(1,'蓝签对应戊席'),proof(2,'戊席在二层')]
                r = imported(s,Reader(response(item('座位','蓝签可能在二层',kind='hypothesis',refs=evidence))))
                self.assertEqual((r['changes'],r['read']),(1,2))
                self.assertEqual(status(s)['views'][0]['families'],2)
        with sandbox() as s:
            put(s,'a','蓝签对应戊席。',source_id='z')
            put(s,'b','转贴。戊席在二层。',source_id='z')
            with self.assertRaisesRegex(ValueError,'同源'):
                imported(s,Reader(response(item('座位','蓝签可能在二层',kind='hypothesis',refs=evidence))))
            self.assertFalse(status(s)['views'])

    def test_paraphrase_filtered_opposite_preserved_when_explicit(self):
        with sandbox() as s:
            start(s)
            put(s,'b','周四也可能仅收预告。')
            result = imported(s,Reader(response(
                item('交件时间','星期四递交',refs=[proof(1,'周四交件')]),
                item('时限','正式交件未定',action='counter',target='v1',contrast='周四也可能只是预告。'),
                item(action='keep',target='v1'))))
            self.assertEqual(result['decisions'],['counter','keep'])
            self.assertEqual(result['skipped'][0]['reason'],'ambiguous_or_paraphrase')
            a,b = status(s)['views']
            self.assertEqual(b['compared'],a['version'])
            self.assertIsNone(b['parent'])

    def test_withdrawn_has_no_automatic_return(self):
        with sandbox() as s:
            start(s)
            put(s,'b','本次交件取消。')
            r = imported(s,Reader(response(item(action='withdraw',target='v1',refs=[proof(2,'取消')]))))
            self.assertEqual(r['decisions'],['withdraw'])
            self.assertFalse(status(s)['views'])
            put(s,'c','重发通知存档。')
            r = imported(s,Reader(response(item('截止日','周四提交'),item())))
            self.assertEqual(r['changes'],0)
            self.assertEqual(len(r['skipped']),2)
            self.assertFalse(status(s)['views'])
            self.assertIsNone(status(s,archive=True)['views'][-1]['proposal'])

    def test_old_route_cannot_disclose_or_continue_ai5(self):
        with sandbox() as s:
            start(s)
            h = status(s)['views'][0]
            with opened(s) as b:
                old = Experiment(b,enabled=True)
                self.assertEqual(old.history(h['chain'])['status'],'unavailable')
                self.assertEqual(old.prepare(Reader(),chain=h['chain'],parent=h['version'])['status'],'unavailable')

    def test_cannot_vote_by_lead_or_unread_source_or_mark_incomplete_clean(self):
        for mode in ('question','invented','unread'):
            with self.subTest(mode=mode),sandbox() as s:
                put(s,'a','本期收件日。')
                put(s,'b','周四待确认。' if mode=='question' else '周四开放。')
                r = Reader(response(item(refs=[proof(2,'周三' if mode=='invented' else '周四')])),
                           choose=(lambda d:['r1'] if not d['originals'] else []) if mode=='unread' else None)
                with self.assertRaises(ValueError):
                    imported(s,r)
                self.assertFalse(status(s)['views'])
        with sandbox() as s:
            start(s)
            put(s,'b','交件规则有例外。')
            r = imported(s,Reader(response(item(action='keep',target='v1')),
                                  choose=lambda d:['r1'] if not d['originals'] else []))
            self.assertEqual(r['status'],'incomplete')
            self.assertEqual(r['omitted'],['r2'])
            self.assertFalse(status(s)['views'])
            self.assertEqual(len(status(s,archive=True)['views']),1)

    def test_no_reuse_after_move_delete_or_intervening_restriction(self):
        for action in ('move','remove','revoke'):
            with self.subTest(action=action),sandbox() as s:
                start(s)
                if action=='move':
                    put(s,'a','本期周四交件。',project='他区')
                elif action=='remove':
                    s.remove('a')
                    put(s,'other','对照。',project='他区')
                else:
                    put(s,'a','本期周四交件。',status='withdrawn')
                s.sync()
                self.assertFalse(status(s,archive=True)['views'])
                put(s,'a','本期周四交件。')
                s.sync()
                self.assertFalse(status(s,archive=True)['views'])
                reader = Reader(response(item()))
                self.assertEqual(explore(s,reader)['changes'],0)
                self.assertFalse(reader.log[0][1]['fallible_notes'])

    def test_unassigned_is_explicit_and_history_never_crosses_purpose(self):
        with sandbox() as s:
            s.put('a','周四交件。')
            s.sync()
            self.assertEqual(explore(s)['cost']['calls'],0)
            extra = replace(G,include_unassigned=True)
            self.assertEqual(explore(s,Reader(response(item())),grant=extra)['changes'],1)
            self.assertFalse(status(s)['views'])
            self.assertFalse(status(s,replace(extra,purpose='method'))['views'])
            self.assertEqual(status(s)['project']['calls'],2)


class ForegroundTests(TestCase):
    def test_navigation_only_is_opaque_not_the_old_conclusion(self):
        with sandbox() as s:
            put(s,'a','周四交件。',title='时限')
            imported(s,Reader(response(item(idea='仅旧观点包含的结论词'))))
            reader = Reader()
            explore(s,reader,policy=replace(P,guide=True,history=False,write=False))
            self.assertEqual(reader.log[0][1]['guide'],{'related':['r1']})
            self.assertNotIn('仅旧观点包含的结论词',str(reader.log))
            self.assertFalse(any('fallible_notes' in x for _,x in reader.log))

    def test_amended_allowance_must_unlock_an_actual_unread_unit(self):
        with sandbox() as s:
            put(s,'a','料'*700)
            s.sync()
            first = explore(s,policy=replace(P,reading=Reading(whole=0)))
            self.assertEqual(first['status'],'incomplete')
            unchanged = explore(s,policy=replace(P,reading=Reading(whole=650)))
            self.assertEqual(unchanged['cost']['calls'],0)
            larger = explore(s,policy=replace(P,reading=Reading(whole=700)))
            self.assertEqual((larger['status'],larger['read']),('no_yield',1))
            self.assertEqual(larger['project']['calls'],first['project']['calls']+2)
            self.assertEqual(explore(s)['status'],'covered')

    def test_interrupted_reader_cannot_switch_version_or_purpose(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            s.sync()
            old = Reader(response(item()))
            old.signature = 'one'
            with patch('vaks.ai5._commit',side_effect=RuntimeError),self.assertRaises(RuntimeError):
                explore(s,old)
            replacement = Reader()
            replacement.signature = 'two'
            with self.assertRaisesRegex(ValueError,'复用'):
                explore(s,replacement)
            self.assertFalse(replacement.log)
            self.assertEqual(status(s,grant=replace(G,purpose='method'))['views'],[])
            self.assertEqual(explore(s,old)['cost']['reused'],2)

    def test_missing_scope_checkpoint_cannot_revive_retired_documents(self):
        with sandbox() as s:
            put(s,'a','旧规则。')
            put(s,'b','新规则。',supersedes='a')
            imported(s)
            with opened(s) as b:
                path=b.path
            db=open_db(path)
            try:
                db.execute('DELETE FROM ai5_scope')
                db.commit()
            finally:
                db.close()
            with self.assertRaisesRegex(ValueError,'分区索引'):
                status(s)

    def test_cold_no_sync_no_question_no_preselection_no_gain_then_zero(self):
        with sandbox() as s:
            for k,t in zip('abc',['午间开馆。','雨天闭馆。','借笔登记。']):
                put(s,k,t)
            rev = s.sync()['revision']
            reader = Reader()
            with patch('vaks.ai5.sync',side_effect=AssertionError('不应同步')):
                r = explore(s,reader)
                stop = explore(s,reader)
            self.assertEqual((r['status'],r['batch'],r['read']),('no_yield',rev,3))
            first = reader.log[0][1]
            self.assertNotIn('question',first)
            self.assertNotIn('unfinished',first)
            self.assertFalse(first['originals'] or first['fallible_notes'])
            self.assertEqual((stop['status'],stop['cost']['calls'],len(reader.log)),('covered',0,2))
            self.assertEqual(status(s)['batch'],rev)
            self.assertEqual(r['project']['fixtures'],2)
            self.assertEqual(r['project']['fresh'],0)

    def test_uncovered_old_pages_and_partial_are_distinct(self):
        with sandbox() as s:
            put(s,'a','五月中旬。')
            put(s,'b','书目有变。')
            s.sync()
            def one(d):
                return [i['id'] for i in d['catalogue'] if i['unexplored']][:1]
            policy = replace(P,rounds=1)
            a = explore(s,Reader(choose=one),policy=policy)
            self.assertEqual((a['status'],a['uncovered']),('uncovered',['r2']))
            b = explore(s,Reader(choose=one),policy=policy)
            self.assertEqual((b['status'],b['read_order'],b['uncovered']),('no_yield',['r2'],[]))
            self.assertEqual(explore(s)['status'],'covered')
        with sandbox() as s:
            put(s,'a','无'*641)
            s.sync()
            narrow = replace(P,reading=Reading(whole=0))
            a = explore(s,policy=narrow)
            self.assertEqual((a['read'],a['status'],a['uncovered']),(0,'incomplete',['r1']))
            b = explore(s,policy=narrow)
            self.assertEqual((b['cost']['calls'],b['status']),(0,'incomplete'))
        with sandbox() as s:
            put(s,'a','没有值得核对的内容。')
            s.sync()
            self.assertEqual(explore(s,Reader(choose=lambda d:[]))['status'],'uncovered')
            self.assertEqual(explore(s)['status'],'no_new_direction')

    def test_title_only_versus_substantive_direction_without_new_files(self):
        with sandbox() as s:
            put(s,'a','周四开馆。周末闭馆。',title='馆讯')
            s.sync()
            def lead(name,quote):
                return dict(issue=name,check='核对日历。',basis=[proof(1,quote)])
            a = lead('工作日开放','周四')
            again = lead('另换一个标题','周四开馆')
            different = lead('周末可用性','周末')
            first = explore(s,Reader(response(leads=[a])))
            self.assertEqual((first['read'],status(s)['directions']),(1,1))
            second = Reader(response(leads=[again,different]))
            self.assertEqual(explore(s,second)['pursued'],1)
            self.assertEqual(second.log[0][1]['unfinished'][0]['issue'],a['issue'])
            self.assertEqual(status(s)['directions'],1)
            third = Reader(response(leads=[again]))
            self.assertEqual(explore(s,third)['pursued'],1)
            self.assertEqual(third.log[0][1]['unfinished'][0]['issue'],different['issue'])
            self.assertEqual(explore(s)['cost']['calls'],0)
            put(s,'a','周四开馆。周末闭馆。',title='新闻')
            s.sync()
            self.assertEqual(explore(s)['cost']['calls'],0)

    def test_read_done_crash_cache_rechecks_then_only_one_commit(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            s.sync()
            reader = Reader(response(item()))
            real = ai5.revisions.publish
            def crash(*args):
                real(*args)
                raise RuntimeError('模拟断电')
            with patch('vaks.revision42.publish',side_effect=crash), self.assertRaises(RuntimeError):
                explore(s,reader)
            state = status(s)
            self.assertFalse(state['views'])
            self.assertEqual((state['unfinished'],state['project']['calls']),(1,2))
            r = explore(s,reader)
            self.assertEqual((r['changes'],r['cost']['calls'],r['cost']['reused']),(1,0,2))
            self.assertEqual(len(reader.log),2)
            self.assertEqual(explore(s,reader)['cost']['calls'],0)
            with opened(s) as b,b._access():
                self.assertEqual(b.db.execute('SELECT COUNT(*) FROM ai5_replies').fetchone()[0],0)
                self.assertEqual(len(b.history),1)

    def test_title_change_keeps_open_condition_but_never_renews_it(self):
        with sandbox() as s:
            put(s,'a','周四开放。',title='初题')
            s.sync()
            q = dict(issue='开馆当日核查',check='核对日历。',basis=[proof()])
            explore(s,Reader(response(leads=[q])))
            put(s,'a','周四开放。',title='改题')
            s.sync()
            self.assertEqual(status(s)['directions'],1)
            self.assertEqual(explore(s,Reader(response(leads=[q])))['pursued'],1)
            self.assertEqual(status(s)['directions'],0)
            put(s,'a','周四开放。',title='再改题')
            s.sync()
            self.assertEqual(explore(s)['cost']['calls'],0)

    def test_direction_expired_after_change_or_withdrawal(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            q = dict(issue='星期四',check='核对日历。',basis=[proof()])
            explore(s,Reader(response(leads=[q])))
            put(s,'a','周四关闭。')
            s.sync()
            self.assertEqual(status(s)['directions'],0)
            put(s,'a','周四开放。',status='withdrawn')
            s.sync()
            self.assertEqual(status(s)['directions'],0)

    def test_simultaneous_readers_one_submission_set(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            s.sync()
            entered,go = Event(),Event()
            def hook(k,d):
                if k=='select1':
                    entered.set()
                    self.assertTrue(go.wait(6))
            shared,results = Reader(response(item()),hook=hook),[]
            worker = Thread(target=lambda:results.append(explore(s,shared)))
            worker.start()
            try:
                self.assertTrue(entered.wait(6))
                self.assertEqual(explore(s,shared)['status'],'busy')
            finally:
                go.set()
                worker.join(8)
            self.assertEqual(len(shared.log),2)
            self.assertEqual(results[0]['changes'],1)

    def test_crash_revoke_does_not_expose_cache(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            s.sync()
            reader = Reader(response(item()))
            with patch('vaks.ai5._commit',side_effect=RuntimeError),self.assertRaises(RuntimeError):
                explore(s,reader)
            put(s,'a','周四交件。',status='withdrawn')
            s.sync()
            r = explore(s,reader)
            self.assertEqual((r['cost']['calls'],len(reader.log)),(0,2))
            self.assertFalse(status(s,archive=True)['views'])
            self.assertEqual(r['project']['calls'],2)

    def test_interrupted_submission_unknown_cannot_be_billed_twice(self):
        for not_received in (True,False):
            with self.subTest(interrupted=not_received),sandbox() as s:
                put(s,'a','周四交件。')
                s.sync()
                def broken(*_):
                    if not_received:
                        raise TimeoutError
                    return ledger.Reply({},'fresh','partial',12,complete=False)
                with self.assertRaises((TimeoutError,ValueError)):
                    explore(s,broken)
                r = explore(s)
                self.assertEqual(r['status'],'unconfirmed')
                self.assertEqual((r['project']['calls'],r['project']['unresolved']),(1,1))
                self.assertIsNone(r['project']['amount'])
                self.assertIsNone(r['project']['output_bytes'])
                self.assertFalse(status(s)['views'])

    def test_pause_resume_and_cancel_in_flight(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            s.sync()
            control(s,'pause')
            self.assertEqual(explore(s)['status'],'paused')
            control(s,'resume')
            read = Reader(response(item()),hook=lambda k,d:control(s,'cancel') if k=='propose' else None)
            with self.assertRaises(ledger.Interrupted):
                explore(s,read)
            state = status(s)
            self.assertFalse(state['views'])
            self.assertTrue(state['paused'])
            self.assertEqual(state['project']['calls'],2)
            control(s,'resume')
            self.assertEqual(explore(s)['status'],'cancelled')
            self.assertEqual(len(read.log),2)

    def test_project_budget_cannot_reset_by_scope_or_mode(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            imported(s,policy=replace(P,calls=2))
            reader = Reader()
            with self.assertRaisesRegex(ValueError,'总预算'):
                explore(s,reader,grant=replace(G,purpose='method'))
            self.assertEqual(len(reader.log),0)
            self.assertEqual(status(s)['project']['calls'],2)

    def test_persisted_missing_tail_cannot_reset_budget_or_publish(self):
        with sandbox() as s:
            start(s)
            with opened(s) as b:
                path=b.path
            db=open_db(path)
            try:
                db.execute('DELETE FROM ai5_events WHERE ordinal=(SELECT MAX(ordinal) FROM ai5_events)')
                db.commit()
            finally:
                db.close()
            with self.assertRaisesRegex(ValueError,'缺失'):
                status(s)

    def test_commit_guard_monitor_parent_deadline_and_new_batch(self):
        for scenario in ('date','later','parent'):
            with self.subTest(case=scenario),sandbox() as s:
                put(s,'a','周四交件。')
                s.sync()
                old = ai5._commit
                def changed(*args):
                    if scenario=='date':
                        with as_day('2026-12-30'):
                            return old(*args)
                    if scenario=='later':
                        put(s,'b','延期。')
                        s.sync()
                        return old(*args)
                    with patch('vaks.session42.view_epoch',return_value=3):
                        return old(*args)
                with patch('vaks.ai5._commit',side_effect=changed), self.assertRaises((ValueError,RuntimeError)):
                    explore(s,Reader(response(item())))
                self.assertFalse(status(s)['views'])

    def test_sync_reserves_import_crash_on_read_and_later_batch_separate(self):
        with sandbox() as s:
            put(s,'a','周四交件。')
            sync(s.notes,s.run,s.domain,s.domain,bootstrap=True,defer=True,_ai5=G)
            with opened(s,write=True) as b:
                r = ai5.resume_import(b,Reader(response(item())),G,experimental=True)
            self.assertEqual(r['changes'],1)
            put(s,'b','另有变更。')
            sync(s.notes,s.run,s.domain,s.domain,bootstrap=True,defer=True,_ai5=G)
            put(s,'c','后到变更。')
            s.sync()
            with opened(s,write=True) as b:
                r = ai5.resume_import(b,Reader(),G,experimental=True)
            self.assertEqual((r['status'],r['pending_batches']),('late_batch',1))
            put(s,'d','又一份材料。')
            self.assertEqual(imported(s)['earlier_pending'],1)

    def test_write_and_history_switches_independent(self):
        with sandbox() as s:
            start(s)
            r = Reader(response(item('条件','本期提交',refs=[proof(1,'本期')])))
            test = explore(s,r,policy=replace(P,guide=False,history=True,write=False,challenge=True))
            self.assertNotIn('fallible_notes',r.log[0][1])
            self.assertIn('fallible_notes',r.log[-1][1])
            self.assertFalse(test['changes'])
            self.assertEqual(test['project']['calls'],5)
            self.assertEqual(len(status(s,archive=True)['views']),1)

"""Wire controls use no network. The actual live run is stored separately."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lab import ai5_wire as wire
from lab.ai5_history import contrasts, verify, PAIR
from lab.ai5_material import PROJECTS
from vaks.common import digest, canonical
from vaks.lens42 import Budget, GENERAL, Page, choose, judge, locate


def read_all(_, data):
    if data['stage'] == 'locate':
        return dict(read=[i['id'] for i in data['catalogue']], find='')
    return dict(decision='unknown', answer='证据不足。', quotes=[])


def fixture_only(row,reserve):
    """Local transport stand-in in a temporary directory. Never a live run."""
    reserve()
    text = canonical(dict(mock=True))
    row.update(output=text, output_sha=digest(text), echo_sha=row['input_sha'],
               output_bytes=len(text),verified_model=wire.MODEL,verified_effort=wire.EFFORT,
               verified_tier=wire.TIER,provider='openai',roots=[],instructions=[],environments=[],
               previous_turns=0,tools_used=[],terminal_status='completed',truncation='no_signal',
               thread_sha='fixture',turn_sha='fixture',context_window=80,usage=dict(totalTokens=1),
               sandbox=dict(type='readOnly',networkAccess=False))
    return text


class ChannelControls(TestCase):
    def test_do_not_request_a_whole_page_that_cannot_fit(self):
        calls = []
        def select(label,data):
            calls.append(label)
            return dict(read=['a'],find='')
        pages = [Page('a','甲','甲'), Page('b','乙','乙乙')]
        got,route = locate(select,pages,'查原件',budget=Budget(chars=2))
        self.assertEqual(calls,['lookup1'])
        self.assertEqual(got,(pages[0],))
        self.assertEqual(route['omitted'],['b'])
        self.assertEqual(len(route['actions']),1)

    def test_find_can_still_append_a_shorter_page_including_exact_fit(self):
        pages = [Page('a','甲','甲'), Page('b','乙','乙乙乙乙'), Page('c','丙','短件')]
        def select(label,data):
            if label == 'lookup1':
                return dict(read=['a'],find='')
            self.assertEqual([p['id'] for p in data['catalogue']],['b','c'])
            return dict(read=['b'],find='短件')
        for chars in (3,4):
            with self.subTest(chars=chars):
                got,route = locate(select,pages,'查原件',budget=Budget(chars=chars))
                self.assertEqual(got,(pages[0],pages[2]))
                self.assertEqual(route['actions'][-1]['too_large'],['b'])

    def test_no_first_page_fits_still_validates_the_snapshot(self):
        pages = [Page('a','甲','甲甲')]
        def stale():
            raise ValueError('原件变化')
        got,route = locate(self.fail,pages,'查原件',budget=Budget(chars=1))
        self.assertEqual((got,route['actions'],route['omitted']),((),[],['a']))
        with self.assertRaisesRegex(ValueError,'原件变化'):
            locate(self.fail,pages,'查原件',budget=Budget(chars=1),check=stale)

    def test_two_stages(self):
        sample = PROJECTS['course']
        pkgs, routes, outputs = {}, {}, {}
        for key, guide in zip('PQGN', ('',sample.guide,GENERAL,sample.wrong_guide)):
            pkgs[key], routes[key] = locate(read_all, sample.pages, '请核实。', navigation=guide)
        for g, key in PAIR.items():
            outputs[g] = judge(read_all, pkgs[key], '请核实。', history=(
                sample.old if g in 'CD' else sample.expired if g=='E' else ''))
        verify(sample, routes, outputs)
        for key, field, val in [('C','fallible_history',''), ('E','fallible_history',sample.old),
                                ('D','originals',list(reversed(outputs['B']['request']['originals'])))]:
            bad = deepcopy(outputs)
            bad[key]['request'][field] = val
            with self.assertRaises(ValueError):
                verify(sample,routes,bad)
        routes['P']['actions'][0]['request']['guide'] = sample.guide
        with self.assertRaises(ValueError):
            verify(sample,routes,outputs)

    def test_find_budget_and_no_hidden_truncation(self):
        pages = (Page('a','甲','甲'*641),Page('b','乙','核对朱扣联别'))
        out,log = choose(pages,[],dict(read=['a'],find='联别'),Budget())
        self.assertEqual(out, [pages[1]])
        self.assertEqual(log['too_large'], ['a'])
        for reply in (dict(read=['b','b'],find=''), dict(run='open'), dict(read=['x'],find='')):
            with self.assertRaises(ValueError):
                choose(pages, [], reply, Budget())
        with self.assertRaises(ValueError):
            locate(read_all,[Page('a','甲','不可直接作证','history')],'核对？')

    def test_two_searches_and_reread(self):
        pages = PROJECTS['walk'].pages
        def next_one(k,data):
            return dict(read=[data['catalogue'][0]['id']],find='')
        out, path = locate(next_one,pages,'发生了吗？',budget=Budget(rounds=2))
        self.assertEqual(len(out),2)
        self.assertEqual(path['actions'][1]['request']['originals'],[out[0].public()])
        self.assertEqual(len(path['omitted']),len(pages)-2)

    def test_rejected_action_is_never_rewritten_or_retried(self):
        def wrong_shape(k, data):
            if k == 'lookup1':
                return dict(read=['r1'],find='')
            return dict(selection=dict(read=['r2'],find=''),too_large=[])
        out, path = locate(wrong_shape, PROJECTS['stage'].pages, '核对？')
        self.assertEqual(len(path['actions']),2)
        self.assertTrue(path['actions'][-1]['rejected'])
        self.assertEqual(path['actions'][-1]['returned'],[])
        self.assertEqual([p.id for p in out],['r1'])

    def test_exact_reference_has_no_semantic_authority(self):
        pages = [Page('p','事实','天晴。')]
        def result(tag, quote):
            return judge(lambda *_:dict(decision='yes', answer='天雨。', quotes=[dict(id=tag,quote=quote)]),
                         pages, '核对？')['result']
        self.assertFalse(result('p','下雨')['located'])
        self.assertFalse(result('old','天晴')['located'])
        found = result('p','天晴')
        self.assertTrue(found['located'])
        self.assertFalse(found['semantic_support_checked'] or found['fact_authority'])

    def test_after_check_can_stop_output(self):
        marks = []
        def check():
            if marks:
                raise ValueError('原件变化。')
            marks.append('started')
        with self.assertRaises(ValueError):
            judge(read_all, PROJECTS['stage'].pages,'核对？',check=check)

    def test_budget_and_pair_math(self):
        s = contrasts(dict(A=60,B=70,C=75,D=80,E=70,G=72,N=40))
        self.assertEqual((s['D-B-C+A'],s['E-B'],s['B-G']),(-5,0,-2))
        with self.assertRaises(ValueError):
            Budget(rounds=0)

    def test_stop_if_service_unconfirmed(self):
        with TemporaryDirectory() as root, patch.object(wire,'_live') as service, \
                patch.object(wire,'DELIVERY',Path(root).resolve()):
            d = wire.DELIVERY/'case'/'wire'
            def billed(row,reserve):
                reserve()
                raise wire.Halt('timeout')
            service.side_effect = billed
            for _ in range(2):
                with self.assertRaises(wire.Halt):
                    wire.Channel(d, live=True,allowed=['例']).call('mock','x',dict(stage='judge'))
            self.assertEqual(service.call_count,1)
            item = wire.read_record(Path(d)/'mock--x.json')
            self.assertEqual(item['status'],'failed')
            self.assertIsNone(wire.total([item])['outputTokens'])
            self.assertIsNone(wire.total([item])['amount'])

    def test_no_live_fallthrough_and_reviewed_read_only_reuse(self):
        with TemporaryDirectory() as root, patch.object(wire,'_live') as service, \
                patch.object(wire,'DELIVERY',Path(root).resolve()):
            d = wire.DELIVERY/'case'/'wire'
            request = dict(stage='judge')
            with self.assertRaises(wire.Halt):
                wire.Channel(d).call('mock','a',request)
            service.assert_not_called()
            service.side_effect = fixture_only
            live = wire.Channel(d, live=True, cap=1,allowed=['例'])
            self.assertEqual(live.call('mock','a',request),{'mock':True})
            replay = wire.Channel(d)
            self.assertEqual(replay.call('mock','a',request),{'mock':True})
            self.assertEqual(replay.reused,1)
            self.assertEqual([p.name for p in Path(d).iterdir()],['mock--a.json'])
            for key,packet in [('a',dict(stage='locate')),('b',request)]:
                with self.assertRaises(ValueError):
                    live.call('mock',key,packet)
            self.assertEqual(service.call_count,1)

    def test_a_different_series_cannot_reset_meters_or_reopen_a_frozen_run(self):
        with TemporaryDirectory() as root,patch.object(wire,'DELIVERY',Path(root).resolve()), \
                patch.object(wire,'_live',side_effect=fixture_only) as service:
            def invoke(name,project='p'):
                return wire.Channel(wire.DELIVERY/name/'wire',live=True,allowed=['例']).call(
                    project,'a',dict(stage='judge'))
            invoke('历史')
            with patch.dict(wire.LIMITS,calls=1),self.assertRaisesRegex(ValueError,'project_budget'):
                invoke('复跑-x')
            with patch.object(wire,'RUN_LIMIT',1),self.assertRaisesRegex(ValueError,'run_budget'):
                invoke('复跑-y','other')
            (wire.DELIVERY/'总账.json').touch()
            with self.assertRaisesRegex(ValueError,'frozen'):
                invoke('复跑-z','other')
            self.assertEqual(invoke('历史'),{'mock':True})
            self.assertEqual(service.call_count,1)

    def test_bad_terminal_proof_cannot_be_replayed_even_with_a_recomputed_checksum(self):
        with TemporaryDirectory() as root,patch.object(wire,'DELIVERY',Path(root).resolve()), \
                patch.object(wire,'_live',side_effect=fixture_only) as service:
            dest = wire.DELIVERY/'case'/'wire'
            request = dict(stage='judge')
            wire.Channel(dest,live=True,allowed=['例']).call('p','x',request)
            file = dest/'p--x.json'
            stored = wire.read_record(file)
            for update in [dict(terminal_status='failed'),dict(previous_turns=1),
                           dict(tools_used=['mock']),dict(usage=dict(totalTokens=81))]:
                wire.save(file,dict(stored,**update))
                with self.assertRaises(ValueError):
                    wire.Channel(dest,live=True,allowed=['例']).call('p','x',request)
            self.assertEqual(service.call_count,1)

    def test_uses_only_metered_lanes(self):
        with TemporaryDirectory() as d,patch.object(wire,'_live') as service:
            # A minimal macOS environment can select /tmp (a system alias).
            # Resolve the trusted test root, never the candidate supplied to the channel.
            root = Path(d).resolve()
            with self.assertRaisesRegex(ValueError,'outside_experiment'):
                wire.Channel(root,live=True,allowed=['例']).call('p','a',dict(stage='judge'))
            service.assert_not_called()

    def test_linked_lane_is_rejected_even_inside_a_real_temporary_root(self):
        with TemporaryDirectory() as d,patch.object(wire,'_live') as service:
            root = Path(d).resolve()
            (root/'real'/'wire').mkdir(parents=True)
            (root/'alias').symlink_to(root/'real',target_is_directory=True)
            for live in (False,True):
                ch = wire.Channel(root/'alias'/'wire',live=live,allowed=['例'])
                with self.assertRaisesRegex(ValueError,'invalid_experiment_path'):
                    ch.call('p','a',dict(stage='judge'))
            self.assertFalse(list((root/'real'/'wire').iterdir()))
            service.assert_not_called()

    def test_uncertain_submit_never_becomes_replay_or_fresh(self):
        with TemporaryDirectory() as d, patch.object(wire,'_live') as api:
            data = dict(stage='judge')
            path = Path(d).resolve()/'demo--slot.json'
            wire.save(path, dict(project='demo',slot='slot',input=canonical(data),
                       input_sha=digest(canonical(data)),contract=wire.CONTRACT,status='sent',
                       submitted=True,input_bytes=wire.size(canonical(data))))
            raw = path.read_bytes()
            for live in (False,True):
                ch = wire.Channel(path.parent, live=live)
                with self.assertRaises(wire.Unfinished):
                    ch.call('demo','slot',data)
                self.assertEqual(ch.reused,0)
                self.assertEqual(wire.total(ch.rows)['calls'],1)
                self.assertIsNone(wire.total(ch.rows)['amount'])
                with self.assertRaises(wire.Halt):
                    ch.call('demo','slot',dict(stage='locate'))
            api.assert_not_called()
            self.assertEqual(path.read_bytes(),raw)

    def test_guard_file_disclosures(self):
        for text in ('/Users/example/a','../notes','https://example.org','~/.codex'):
            with self.assertRaises(ValueError):
                wire.checked_text(text)
        with TemporaryDirectory() as d, patch.object(wire,'_live') as api:
            with self.assertRaisesRegex(ValueError,'outside_fixture'):
                wire.Channel(Path(d).resolve(), live=True).call('mock','x',dict(stage='judge',
                             originals=[dict(text='不在白名单')]))
            api.assert_not_called()

    def test_no_grants(self):
        self.assertTrue(all(wire.CONFIG['features.'+f] is False for f in wire.FLAGS))
        with self.assertRaises(ValueError):
            wire.guard(dict(mcp_servers={'anything':dict(enabled=True)}))

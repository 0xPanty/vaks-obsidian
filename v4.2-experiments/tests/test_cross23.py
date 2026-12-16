"""Cross-file first-contact checks on isolated temporary notes."""
from pathlib import Path
import tempfile
import unittest
from vaks.indexing import index
from vaks.workspace import Workspace
from vaks.common import IntegrityError
from vaks.mcp import Bridge


class CrossSources(unittest.TestCase):
    def setup_docs(self,notes):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw=Path(tmp.name)/'data'
        self.run=Path(tmp.name)/'index'
        for key,body in notes.items():
            p=self.raw/(key+'.md')
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(body)
        index(self.raw,self.run,frozen=False,semantic=False,space='园艺')
        self.w=Workspace.open(self.run,semantic='off',read_only=False)
        self.addCleanup(self.w.close)

    def ask(self,**kwargs):
        return self.w.invoke('search',dict(question='琥珀果园开放日免门票吗，有例外吗？',**kwargs))

    def linked(self,link='[[附页]]',target='持借阅证者须在前一天预约。'):
        notes={'开放日':'琥珀果园开放日免门票。请见'+link,'附页':target}
        self.setup_docs(notes)
        return self.ask(cross_sources=True)

    def test_visible_link_adds_new_receipted_reference(self):
        p=self.linked()
        initial=self.ask(cross_sources=False)
        self.assertEqual(len(initial["hits"]),1)
        self.assertEqual(initial["hits"],p["hits"][:1])
        self.assertEqual(len(p['hits']),2)
        h=p['hits'][1]
        self.assertEqual((h['supplement'],h['linked_from']),('linked','S1'))
        self.assertEqual(self.w.desk.resolve(p['packet_id'],dict(ref='S2'))['text'],h['text'])
        with self.assertRaises(IntegrityError):
            self.w.desk.resolve(initial['packet_id'],dict(ref='S2'))
        (self.raw/'附页.md').write_text('新版本。')
        with self.assertRaises(IntegrityError):
            self.w.desk.resolve(p['packet_id'],dict(ref='S2'))
        self.assertEqual(len(self.ask(cross_sources=True)['hits']),1)

    def test_no_unauthorized_target(self):
        for field in ('domain: 其他','status: expired','status: retracted','status: draft',
                      'kind: draft','valid_from: 2070-01-01','valid_to: 2003-01-01'):
            with self.subTest(field=field):
                p=self.linked(target='---\n'+field+'\n---\n证件须现场出示。')
                self.assertEqual([h['relative_path'] for h in p['hits']],['开放日.md'])

    def test_no_hidden_or_disallowed_edges(self):
        for link in ('%%[[附页]]%%','<!--[[附页]]-->','~~[[附页]]~~','\x60[[附页]]\x60','[[附页#不存在]]'):
            with self.subTest(link=link):
                self.assertEqual(len(self.linked(link=link)['hits']),1)
        self.setup_docs({'主':'琥珀果园开放日免门票。[[附页]]','甲/附页':'工人须登记。','乙/附页':'家属须登记。'})
        self.assertEqual(len(self.ask(cross_sources=True)['hits']),1)

    def test_restrict_no_recursion_no_history_no_journal(self):
        self.setup_docs({'主':'琥珀果园开放日免门票。[[附页]]','附页':'出示证件。[[第三页]]','第三页':'不可食用。'})
        p=self.ask(cross_sources=True)
        self.assertEqual(len(p['hits']),2)
        d=p['hits'][0]['doc_id']
        self.assertEqual(len(self.ask(cross_sources=True,restrict_to=[d])['hits']),1)
        self.assertEqual(len(self.ask(cross_sources=True,mode='history')['hits']),1)
        self.assertFalse((self.run/'personal.sqlite').exists())

    def test_linked_section_and_cap(self):
        self.setup_docs({'主':'琥珀果园开放日免门票。[[附页#来宾]] [[登记]] [[清单]] [[安保]]',
                         '附页':'普通说明\n'+'冬季不宜采摘。\n'*140+'## 来宾\n持证出示。',
                         '登记':'提前预约。','清单':'携带证件。','安保':'柜台取证。'})
        p=self.ask(cross_sources=True,supplement=True)
        added=[h for h in p['hits'] if h.get('supplement')]
        self.assertEqual(len(added),3)
        self.assertLessEqual(sum(len(h['text']) for h in added),1560)
        self.assertTrue(all(h['linked_from']=='S1' for h in added))
        q=self.ask(cross_sources=True,restrict_to=[d for d,n in self.w.snapshot.notes.items() if n.path in ('主.md','附页.md')])
        self.assertIn('来宾',q['hits'][-1]['text'])

    def test_mcp_opt_out_and_type(self):
        self.linked()
        bridge=Bridge(self.run,opener=lambda **kw:Workspace.open(semantic="off",**kw))
        self.addCleanup(bridge.close)
        for wrong in (None,1,'true',{}):
            self.assertTrue(bridge._call('search',dict(question='琥珀果园',cross_sources=wrong))['isError'])
        for state,expected in [(True,2),(False,1)]:
            ans=bridge._call('search',dict(question='琥珀果园',cross_sources=state))['structuredContent']
            self.assertEqual(len(ans['hits']),expected)
            self.assertEqual(ans['diagnostics']['memory_state'],'off')

    def test_exact_initial_order_and_single_budget(self):
        notes={n:body for n,body in [('票价','琥珀果园成人票价十元。'),('补遗','琥珀果园更正，居民免费。')]}
        notes.update({str(i):'琥珀公园开放日免门票吗，有例外吗？'+str(i) for i in range(9)})
        self.setup_docs(notes)
        base=self.ask(cross_sources=False)
        p=self.ask(cross_sources=True)
        self.assertEqual(p['hits'][:len(base['hits'])],base['hits'])
        self.assertLessEqual(len(p['hits'])-len(base['hits']),3)
        self.assertIn('补遗.md',{h['relative_path'] for h in p['hits']})
        self.assertIn('票价.md',{h['relative_path'] for h in p['hits']})
        self.assertEqual(len(p['hits']),len({h['ref'] for h in p['hits']}))


    def test_active_marks_are_not_replaced(self):
        self.linked()
        p=self.ask(cross_sources=False)
        self.w.invoke('mark',dict(packet_id=p['packet_id'],kind='prefer',confirmed=True,sources=[dict(ref='S1')]))
        m=self.ask(cross_sources=True,use_memory=True)
        self.assertTrue(m['diagnostics'].get('cross_skipped'))
        self.assertTrue(m['diagnostics']['memory'])
        self.assertFalse(any(h.get('supplement') in ('cross','linked') for h in m['hits']))

    def test_registered_replacement_blocks_legacy_cross_result(self):
        from tests.test_history22 import History22
        case=History22()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.chain()
        before=case.ask("花展目前的集合地点和例外是什么？","requirements",cross_sources=False)
        p=case.ask("花展目前的集合地点和例外是什么？","requirements",cross_sources=True)
        self.assertEqual(before['hits'],p['hits'])
        self.assertTrue(p['diagnostics']['cross_skipped'])
        self.assertEqual(p['reviewed'][0]['value'],'南厅')

    def test_auto_does_not_change_explicit_opt_out(self):
        self.linked()
        self.w.auto_cross=True
        self.assertTrue(self.ask()['diagnostics']['cross_sources']['automatic'])
        self.assertEqual(len(self.ask(cross_sources=False)['hits']),1)
        self.assertEqual(len(self.ask(supplement=False)['hits']),1)
        self.assertEqual(len(self.ask(brief=True)['hits']),1)

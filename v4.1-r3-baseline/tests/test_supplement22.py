"""Synthetic end-to-end checks. No private notes or network."""
import tempfile
import unittest
from pathlib import Path
from vaks.common import IntegrityError
from vaks.vault import properties
from vaks.indexing import index
from vaks.workspace import Workspace, state
from extensions.collect.app import Collector


Q = '水仙花展义工领取围裙有什么规定'


class Scope22(unittest.TestCase):
    def test_long_valid_headers_and_overflow(self):
        for length in (258,259,261,401):
            text='---\ndomain: 园艺\nstatus: expired\ntags:\n'+'  - x\n'*(length-5)+'---\n正文'
            meta,end=properties(text)
            self.assertEqual(end,length)
            self.assertEqual(meta["status"],"expired")
            self.assertEqual(meta["domain"],"园艺")
        for header in ('---\ndomain: 其他\n','---\nstatus: expired\n',
                       '---\nignored: '+'界'*12000+'\n---\n正文'):
            with self.assertRaises(IntegrityError):
                properties(header)
        self.assertEqual(properties('---\n普通正文'),({},0))


class Complete22(unittest.TestCase):
    def setup_notes(self,contents):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)/'md'
        self.run=Path(t.name)/'idx'
        self.root.mkdir()
        for k,txt in contents.items():
            (self.root/f'{k}.md').write_text(f'---\nvaks_id: {k}\nkind: original\n---\n'+txt+'\n')
        index(self.root,self.run,space='园艺',frozen=False,semantic=False)
        self.open()

    def open(self):
        self.w=Workspace.open(self.run,semantic='off',read_only=False)
        self.addCleanup(self.w.close)

    def search(self,**kwargs):
        return self.w.invoke('search',dict(question=Q,method='fast',**kwargs))

    def mark(self,positions):
        tool=Collector(self.w)
        src=[]
        for k,i in positions:
            p=tool.invoke('search',dict(question=Q,doc_id=k,start=i))
            src.append(dict(packet_id=p['packet_id'],ref=p['ref'],start=i,end=i))
        p=tool.invoke('preview',dict(sources=src))
        self.assertTrue(tool.invoke('mark',dict(packet_id=p['packet_id'],confirmed=True))['saved'])

    def longdoc(self):
        lines=['水仙花展义工领取围裙，先去主会场。']+['其余是一般说明。'*4]*573
        lines[240]='临时人员须另行报到。'
        lines[573]='更正，次日直接入场。'
        self.setup_notes({'orchid':'\n'.join(lines)})

    def test_mark_gap_after_restart_and_joint_receipt(self):
        self.longdoc()
        self.mark([('orchid',n) for n in (5,245,578)])
        self.w.close()
        self.open()
        base=self.search(use_memory=True,supplement=False)
        self.assertEqual(base['diagnostics']['memory'][0]['complete_positions'],2)
        self.assertEqual(self.search()['diagnostics']['memory_state'],'off')
        now=self.search(use_memory=True)
        self.assertEqual(now['hits'][:2],base['hits'])
        self.assertEqual(now['diagnostics']['memory'][0]['complete_positions'],3)
        h=now['hits'][-1]
        self.assertEqual((h['start'],h['end'],h['supplement']),(578,578,'marked'))
        claim=dict(item=now['checklist'][0]['item'],status='supported',text='需要核对更正与条件。',
                   sources=[dict(ref=x['ref']) for x in now['hits']])
        report=self.w.invoke('check',dict(packet_id=now['packet_id'],claims=[claim]))
        self.assertEqual(len(report['items'][0]['sources']),3)
        self.assertFalse(report['semantic_verified'])
        with self.assertRaises(IntegrityError):
            self.w.invoke('check',dict(packet_id=base['packet_id'],claims=[claim]))
        (self.root/'orchid.md').write_text('旧原文已变化。')
        with self.assertRaises(IntegrityError):
            self.w.invoke('check',dict(packet_id=now['packet_id'],claims=[claim]))

    def test_revoke_prevents_supplements(self):
        self.longdoc()
        self.mark([('orchid',n) for n in (5,245,578)])
        r=self.w.invoke('marks',{})['active'][0]
        self.w.invoke('revoke',dict(id=r['id'],revision=r['revision'],confirmed=True))
        p=self.search(use_memory=True)
        self.assertEqual(p['diagnostics']['memory'],[])
        self.assertFalse(any(h.get("supplement") for h in p['hits']))

    def test_conflicting_avoid_removes_bonus_and_cannot_trigger_read(self):
        self.longdoc()
        self.mark([('orchid',n) for n in (5,245,578)])
        with state(self.run,self.w.snapshot,write=True) as (fb,_):
            fb.remember(Q,[self.w.snapshot.notes['orchid'].anchor(578,578)],domain='园艺',kind='avoid',confirmed=True)
        p=self.search(use_memory=True,supplement=True)
        self.assertFalse(any(h.get("supplement") and h['start']<=578<=h['end'] for h in p['hits']))
        r=next(m for m in p["diagnostics"]["memory"] if m["kind"]=="prefer")
        self.assertEqual(r["excluded_count"],1)

    def test_same_text_two_marks_coverage_is_not_vote_count(self):
        files={k:'水仙花展义工领取围裙。' for k in ['one','two']}
        files.update({f'lead-{i}':(Q+'。')*4 for i in range(4)})
        self.setup_notes(files)
        for k in ['one','two']:
            self.mark([(k,5)])
        p=self.search(use_memory=True)
        self.assertEqual(len(p['diagnostics']['memory']),1)
        r=p['diagnostics']['memory'][0]
        self.assertEqual((r['positions'],r['retained_positions'],r['complete_positions']),(2,1,1))
        self.assertFalse(r['excluded_coverage'][0]['can_expand'])
        self.assertIn('另查',''.join(p['warnings']))

    def test_cross_file_cap_and_displayed_only(self):
        files={f'file{i}':f'水仙花展义工领取围裙规定，编号 {i}。' for i in range(11)}
        self.setup_notes(files)
        self.mark([(k,5) for k in files])
        r=self.search(use_memory=True)
        m=r['diagnostics']['memory'][0]
        self.assertEqual((m['positions'],m['complete_positions']),(11,8))
        self.assertEqual(len({x["ref"] for x in r["hits"]}),8)
        self.assertEqual(len([x for x in m['coverage'] if x['can_expand']]),0)
        self.assertEqual(sum(x['can_retrieve'] for x in m['coverage']),3)
        restricted=self.search(use_memory=True,restrict_to=['file1'])
        self.assertFalse(restricted['diagnostics']['memory'])
        self.assertTrue(all(h['doc_id']=='file1' for h in restricted['hits']))

    def test_bounded_related_keeps_initial_hits(self):
        self.longdoc()
        a=self.search()
        b=self.search(supplement=True)
        self.assertEqual(a['hits'],b['hits'][:len(a['hits'])])
        d=b['diagnostics']['supplement']
        self.assertTrue(0<d['added']<=3)
        self.assertLessEqual(d['characters'],1560)
        seen=set()
        for h in b['hits']:
            lines=set(range(h['start'],h['end']+1))
            self.assertFalse(seen & lines)
            seen |= lines
        with self.assertRaises(ValueError):
            self.search(supplement='true')

    def test_eligible_twin_survives_withdrawal(self):
        from vaks.reviewed import ReviewMap
        from vaks.planning import Request
        text='水仙花展义工领取围裙。'
        self.setup_notes({'a':text,'b':text})
        self.mark([('a',5)])
        self.mark([('b',5)])
        with state(self.run,self.w.snapshot) as (fb,tl):
            v=ReviewMap(tl,Request(Q))
            v.blocked['a'].append(dict(doc_id='a',start=5,end=5))
            r=v.memory(fb).recall(Q,domain="园艺",diagnostics=True)
            self.assertEqual([x["doc_id"] for row in r for x in row["anchors"]],["b"])
            self.assertEqual(r[0]["excluded_anchors"],[])

    def numbered(self):
        # Distinct positions. Identical passages are excluded from voting separately.
        lines=['水仙花展义工领取围裙，先去主会场。']+[f'一般说明第{i}项。'*4 for i in range(573)]
        lines[573]='更正，次日直接入场。'
        self.setup_notes({'orchid':'\n'.join(lines)})

    def test_priority_and_fresh_pages(self):
        wanted=(5,81,159,245,400,578)
        orders=[]
        for nums in (wanted,wanted[::-1],(578,*wanted[:-1])):
            self.numbered()
            self.mark([('orchid',i) for i in nums])
            self.w.close()
            self.open()
            p=self.search(use_memory=True)
            report=p["diagnostics"]["supplement"]
            self.assertEqual((report["page"],report["pages"],report["added"]),(1,2,3))
            def shown(v):
                return {i for h in v['hits'] for i in wanted if h['start']<=i<=h['end']}
            orders.append(shown(p))
            self.assertIn(578,shown(p))
            self.assertEqual(len(shown(p)),5)
            cursor=report['next_page']
            more=self.search(use_memory=True,mark_cursor=cursor)
            self.assertEqual(shown(p)|shown(more),set(wanted))
            self.assertEqual(more['diagnostics']['supplement']['added'],1)
            self.assertIsNone(more['diagnostics']['supplement']['next_page'])
            self.assertNotEqual(p['packet_id'],more['packet_id'])
            self.assertEqual(self.search(use_memory=True,mark_cursor=more['diagnostics']['supplement']['previous_page'])['hits'],p['hits'])
            for override in (dict(use_memory=False),dict(supplement=False),dict(mark_cursor='b'*64),
                             dict(mark_cursor=True),dict(brief=True),dict(terms='冬季'),dict(restrict_to=['orchid'])):
                with self.assertRaises((IntegrityError,ValueError)):
                    self.search(**{**dict(use_memory=True,mark_cursor=cursor),**override})
            other=Workspace.open(self.run,semantic='off',read_only=False)
            with other:
                r=other.invoke("marks",{})['active'][0]
                other.invoke("revoke",dict(id=r['id'],revision=r['revision'],confirmed=True))
            with self.assertRaises(IntegrityError):
                self.search(use_memory=True,mark_cursor=cursor)
        self.assertEqual(orders,[orders[0]]*len(orders))

    def test_all_sixteen_positions_across_pages(self):
        self.numbered()
        wanted=[5+i*38 for i in range(15)]+[578]
        self.mark([('orchid',n) for n in wanted])
        actual=set()
        extra=set()
        args=dict(use_memory=True)
        for idx in range(1,6):
            p=self.search(**args)
            report=p['diagnostics']['supplement']
            self.assertEqual((report['page'],report['pages']),(idx,5))
            self.assertLessEqual(report['characters'],1560)
            for h in p['hits']:
                lines=set(range(h['start'],h['end']+1))
                actual.update(lines)
                if h.get('supplement'):
                    self.assertFalse(extra & lines)
                    extra.update(lines)
            args['mark_cursor']=report['next_page']
        self.assertIsNone(args['mark_cursor'])
        self.assertTrue(set(wanted)<=actual)

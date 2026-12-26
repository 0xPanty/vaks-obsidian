"""Synthetic journal and Markdown fixtures, always under a temporary HOME."""
import json
import unittest
from unittest.mock import patch

import test_worklog as fixtures
import worklog as w


event = fixtures.event


class Recall(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.Journal()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.get, self.save = self.fixture.get, self.fixture.save

    def test_range_inclusive_with_gaps(self):
        self.save(*(event(i, '正文' if i % 2 else '不可串读', session='a' if i % 2 else 'b')
                    for i in range(1,11)))
        page = self.get('range', session='a', from_pos=2, to_pos=7, limit=2)
        self.assertEqual([r['pos'] for r in page['rows']], [3,5])
        self.assertTrue(page['more'])
        self.assertEqual(page['next_pos'],7)
        self.assertNotIn('不可串读', json.dumps(page,ensure_ascii=False))
        last = self.get('range', session='a', from_pos=page['next_pos'], to_pos=7)
        self.assertEqual([r['pos'] for r in last['rows']], [7])
        self.assertFalse(last['more'])
        self.assertIsNone(last['next_pos'])
        empty = self.get('range', session='a', from_pos=10)
        self.assertEqual(empty['rows'],[])
        self.assertFalse(empty['more'])

    def test_range_cap_and_default(self):
        self.save(*(event(i) for i in range(61)))
        page = self.get('range', session='a', from_pos=1, limit=200)
        self.assertEqual((len(page['rows']), page['next_pos'], page['limit']), (60,61,60))
        self.assertTrue(page['capped'])
        page = self.get('range', session='a', from_pos=1)
        self.assertEqual((len(page['rows']), page['next_pos'], page['limit']), (20,21,20))
        self.assertFalse(page['capped'])

    def test_range_char_budget_and_lossless_read(self):
        bodies = ['序'] + ['🙂'*4096 + str(i) for i in range(6)] + ['丙'*32768]
        self.save(*(event(i,body) for i,body in enumerate(bodies)))
        cursor, recovered = 1,[]
        while cursor is not None:
            page = self.get('range',session='a',from_pos=cursor,through=len(bodies))
            self.assertTrue(page['rows'])
            self.assertLessEqual(sum(len(r['text']) for r in page['rows']),24576)
            if cursor==1:
                self.assertEqual(page['next_pos'],7)
            cursor = page['next_pos']
            for row in page['rows']:
                self.assertEqual(row['start'],0)
                text = row['text']
                while row['next_start'] is not None:
                    self.assertEqual(row['next_start'],len(text))
                    row, = self.get('read',id=row['id'],start=row['next_start'],
                                    radius=0,through=page['through'])['rows']
                    self.assertTrue(0 < len(row['text']) <= 4096)
                    text += row['text']
                recovered.append(text)
        self.assertEqual(recovered,bodies)

    def test_through_and_correction_visibility(self):
        self.save(event(1,'紅牌'),event(2,'改用白牌',kind='correction',replaces='x1',session='b'),
                  event(3,'取消',kind='withdraw',replaces='x2',session='c'),event(4,'未來紅牌'))
        for through,link,withdrawn in [(1,None,False),(2,'x2',False),(3,'x3',True)]:
            for op,field,args in [('range','rows',dict(session='a',from_pos=1)),
                                  ('search','hits',dict(terms=['红'],order='relevance'))]:
                page = self.get(op,through=through,**args)
                row, = page[field]
                self.assertEqual((row['id'],row['updated_by'],row['withdrawn']),('x1',link,withdrawn))
                self.assertEqual(page['notes'],0)
                self.assertNotIn('未來', json.dumps(page,ensure_ascii=False))
                self.assertNotIn('白牌', json.dumps(page,ensure_ascii=False))

    def test_markdown_range_and_scope(self):
        note, = self.get('search',terms=['线索'],only='notes',order='relevance')['hits']
        args = dict(op='range',session=note['session'],from_pos=1)
        page = self.get(**args)
        self.assertEqual([r['pos'] for r in page['rows']], [1,2])
        self.assertEqual(page['rows'][-1]['id'],note['id'])
        self.assertEqual(self.get(through=0,**args)['rows'],[])
        self.assertEqual(w.history(self.fixture.v,'personal',args)['rows'],[])
        self.assertFalse(self.fixture.directory.exists())

    def test_list_preview_is_opt_in_bounded_and_filtered(self):
        self.save(event(1,'日期不符',day='2025-01-01'),event(2,'角色不符',role='tool'),
                  event(3,'类型不符',kind='decision'),event(4,'🙂'*120+'不可溢出'),
                  event(5,'同组后文'),event(6,'未来',session='b'))
        args = dict(role='user',kind='message',since='2026-01-01',through=5)
        base = self.get('list',**args)
        self.assertEqual(self.get('list',preview=False,**args),base)
        self.assertNotIn('preview',base['sessions'][0])
        row, = self.get('list',preview=True,**args)['sessions']
        self.assertEqual((row['first_pos'],row['total'],row['preview_id']), (4,2,'x4'))
        self.assertEqual(row['preview'],'🙂'*120)
        self.assertTrue(row['preview_truncated'])
        self.assertFalse(self.get('list',preview=True,source='manual',only='notes')['sessions'])
        note, = self.get('list',preview=True,source='markdown',since='2026-12-20')['sessions']
        self.assertIn('后续',note['preview'])
        self.assertNotIn('初稿',note['preview'])
        self.assertFalse(note['preview_truncated'])
        self.assertEqual(note['preview'],self.get('read',id=note['preview_id'],radius=0)['rows'][0]['text'])
        for value in [None,1,'true',[]]:
            with self.assertRaises(w.Invalid):
                self.get('list',preview=value)
        with self.assertRaises(w.Invalid):
            self.get('search',terms=['笔'],preview=True)

    def test_relevance_short_terms_across_sources(self):
        self.fixture.m.write_text('## 2026-01-01 紅牌\n藍牌')
        self.save(event(1,'藍牌'*50,day='2026-12-31'),event(2,'蓝红'),event(3,'蓝红',role='tool'))
        args = dict(terms=['藍','蓝','红'],match='any')
        recent = self.get('search',**args)['hits']
        self.assertEqual(recent,self.get('search',order='recent',**args)['hits'])
        self.assertEqual(recent[0]['id'],'x1')
        self.assertNotIn('score',recent[0])
        ranked = self.get('search',order='relevance',**args)['hits']
        self.assertEqual([r['id'] for r in ranked],['x3','x2',recent[-1]['id'],'x1'])
        self.assertEqual([r['matched_count'] for r in ranked],[2,2,2,1])
        self.assertEqual([r['score'] for r in ranked],[223,223,220,120])
        self.assertEqual([r['source'] for r in ranked],['manual','manual','markdown','manual'])
        self.assertEqual(self.get('search',terms=args['terms'],order='relevance')['hits'],ranked[:3])

    def test_exclude_is_literal_folded_and_combined_with_filters(self):
        self.fixture.m.write_text('## 2026-12-11 藍牌\n新版演練')
        self.save(event(1,'蓝牌演练'),event(2,'藍牌 Ａ％'),event(3,'藍牌 aX'),event(4,'蓝牌',role='tool'))
        args = dict(terms=['蓝牌'],exclude=['演練','a%'],since='2026-12-11')
        for order in ('recent','relevance'):
            rows = self.get('search',order=order,**args)['hits']
            self.assertEqual([r['id'] for r in rows],['x4','x3'])
            self.assertEqual(self.get('search',order=order,role='user',**args)['hits'],rows[1:])
        self.assertFalse(self.get('search',terms=['蓝牌'],exclude=['藍'])['hits'])

    def test_relevance_after_candidate_filter_and_before_paging(self):
        self.fixture.m.write_text('## 2026-12-20 記錄\n合約正本與收據編號')
        self.save(*(event(i,'合約正本' + (' 收據編號'*min(i,4)) + '尾'*i) for i in range(9)))
        args = dict(terms=['合约正本','收据编号'],order='relevance',match='any',exclude=['尾'*7])
        all_hits = self.get('search',**args)['hits']
        self.assertEqual(len(all_hits),8)
        self.assertEqual(all_hits[-1]['id'],'x0')
        self.assertEqual(all_hits[0]['id'],'x3')
        with patch.object(w,'indexed',return_value=False):
            self.assertEqual(self.get('search',**args)['hits'],all_hits)
        offset,rows = 0,[]
        while offset is not None:
            page = self.get('search',limit=2,offset=offset,**args)
            rows.extend(page['hits'])
            offset = page['next_offset']
        self.assertEqual(rows,all_hits)

    def test_describe_limits_and_validation(self):
        desc = self.get()
        self.assertIn('range',desc['operations'])
        for key,value in dict(range=60,range_chars=24576,terms=12,exclude=12,term_chars=96).items():
            self.assertEqual(desc['limits'][key],value)
        for key in ('range','search'):
            self.get(**desc['examples'][key])
        for args in [dict(session='a'),dict(from_pos=1),dict(session='',from_pos=1),
                     dict(session='a',from_pos=0),dict(session='a',from_pos=2,to_pos=1),
                     dict(session='a',from_pos=True),dict(session='a',from_pos=1,limit=0),
                     dict(session='a',from_pos=1,to_pos=2**63),dict(session='a',from_pos=1,offset=2)]:
            with self.subTest(args=args),self.assertRaises(w.Invalid):
                self.get('range',**args)
        for exclude in ['a',None,[''],[None],['a'*97],['a']*13,['a\n']]:
            with self.subTest(exclude=exclude),self.assertRaises(w.Invalid):
                self.get('search',terms=['纸'],exclude=exclude)
        with self.assertRaises(w.Invalid):
            self.get('search',terms=['纸'],order='future')
        with self.assertRaises(w.Invalid):
            self.get('list',order='relevance')


if __name__=='__main__':
    unittest.main()

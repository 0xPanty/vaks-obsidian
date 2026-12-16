"""Tests for association triage, independent of review or fact approval."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vaks.association import discover
from vaks.common import IntegrityError
from vaks.indexing import index
from vaks.relations import assess
from vaks.workspace import Workspace


class Relations41(TestCase):
    def notes(self, docs):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        notes = root / 'notes'
        notes.mkdir()
        for key, entry in docs.items():
            meta, text = entry if isinstance(entry,tuple) else ('',entry)
            (notes/f'{key}.md').write_text(f'---\nvaks_id: {key}\n{meta}\n---\n{text}\n')
        index(notes,root/'index',space='garden',semantic=False,frozen=False)
        self.ws = Workspace.open(root/'index',semantic='off',read_only=True)
        self.addCleanup(self.ws.close)

    def proposal(self,docs):
        self.notes(docs)
        p, = discover(self.ws,'garden',['seed'])['proposals']
        return p

    def check(self,docs):
        p = self.proposal(docs)
        earlier = deepcopy(p)
        result = assess(self.ws,'garden',p)
        self.assertEqual(p['related'], [r for r,item in zip(earlier['related'],result['links']) if item['keep']])
        self.assertEqual(p['primary_count'],len(p['related']))
        self.assertEqual(result['emit'],bool(p['related']))
        self.assertFalse(result['semantic_support_checked'] or result['fact_authority'])
        self.assertTrue(all(link['reasons'] for link in result['links']))
        return result,p

    def test_evidence_is_only_candidate(self):
        r,_ = self.check({'seed':'森海堂入场资格 [[a]]。','a':'森海堂入场资格凭票核实。'})
        self.assertEqual(r['kind'],'evidence_candidate')

    def test_reject_both_without_filling_quota(self):
        r,p = self.check({'seed':'织梦协会周末讲座集合地点和费用。',
                          'a':'花城协会周末讲座集合地点为门岗。','b':'花城协会周末讲座费用为零。'})
        self.assertEqual(len(r['links']),2)
        self.assertFalse(r['emit'])
        self.assertEqual(p['primary_count'],0)

    def test_cross_period_analogy_does_not_become_evidence(self):
        r,_ = self.check({'seed':'比较春季与夏季学费。[[a]] [[b]]',
                          'a':'春季入门课程免费。','b':'夏季入门课程九元。'})
        self.assertEqual(r['kind'],'analogy')
        self.assertTrue(all(item['keep'] for item in r['links']))

    def test_link_to_different_period_is_not_automatic_support(self):
        r,p = self.check({'seed':'风车社冬季游园的凭证。[[a]] [[b]]',
                          'a':'风车社冬季游园需铜牌。','b':'风车社秋季游园需银牌。'})
        self.assertEqual([x['doc_id'] for x in p['related']],['a'])
        self.assertEqual(r['kind'],'gap')
        self.assertNotIn('《b》',p['question'])

    def test_wrong_period_correction_remains_a_conflict(self):
        r,_ = self.check({'seed':'灯夜节2028年入场方式。[[a]]',
                          'a':'灯夜节更正，凭证仅限2026年有效，其他年份需验票。'})
        self.assertEqual(r['kind'],'conflict')
        self.assertTrue(r['emit'])

    def test_change_declared_in_properties(self):
        r,_ = self.check({'seed':('supersedes: a','金属工房第三版押金结算。[[a]]'),
                          'a':'金属工房第二版，押金当日取回。'})
        self.assertTrue(r['emit'])
        self.assertEqual(r['kind'],'conflict')

    def test_rare_exception_survives_missing_attachment_and_unmatched_label(self):
        r,p = self.check({'seed':'清风展南区纪念品申领见 [[a]] 与 [[missing]]。',
                          'a':'北区通行证是例外，免交副本。附件缺失。'})
        self.assertEqual(r['kind'],'gap')
        self.assertEqual(len(p['related']),1)

    def test_alias_prevents_false_external_org_rejection(self):
        r,_ = self.check({'seed':'星海社借用公章。[[a]]',
                          'a':('aliases: [星海社]','星辰海洋社公章登记请到前台。')})
        self.assertTrue(r['emit'])
        self.assertEqual(r['kind'],'clue')

    def test_course_metadata_formatting(self):
        r,p = self.check({'seed':('course: XB 4312','舞台美术评核。[[a]] [[b]]'),
                          'a':('course: xb-4312','舞台美术评核含色彩。'),
                          'b':('course: zb-4312','舞台美术评核含听力。')})
        self.assertEqual([x['doc_id'] for x in p['related']],['a'])
        self.assertTrue(any('属性中的课程不同' in x['reasons'] for x in r['links']))

    def test_range_with_two_years_not_single_year_exclusion(self):
        r,_ = self.check({'seed':'2026年画展资格。[[a]]',
                          'a':'画展入会规则仅限2025年至2027年有效。'})
        self.assertTrue(r['emit'])

    def test_english_date_is_not_course_id(self):
        r,_ = self.check({'seed':'Orchid Park in 2027. [[a]]',
                          'a':'Orchid Park was founded in 2026.'})
        self.assertTrue(r['emit'])

    def test_all_primaries_excluded_but_one_context_survives(self):
        p=self.proposal({'seed':'灵泉东区押金。[[a]]','a':'灵泉西区收十元。',
                         'b':'蓝牌持有者是例外。'})
        p['primary_count']=len(p['related'])
        note=self.ws.snapshot.notes['b']
        p['related'].append(dict(note.anchor(5,5),relative_path=note.path))
        p['signals'].append('fast_context')
        r=assess(self.ws,'garden',p)
        self.assertTrue(r['emit'])
        self.assertEqual(p['primary_count'],0)
        self.assertEqual([x['doc_id'] for x in p['related']],['b'])
        self.assertIn('fast_context',p['signals'])

    def test_invalid_anchor_or_domain_does_not_mutate_input(self):
        p=self.proposal({'seed':'夜虹入场价格见 [[a]]。','a':'夜虹入场免费。'})
        for key,value in [('source_sha256','0'*64),('excerpt_sha256','f'*64),('end',50)]:
            bad=deepcopy(p)
            bad['related'][0][key]=value
            original=deepcopy(bad)
            with self.assertRaises(IntegrityError):
                assess(self.ws,'garden',bad)
            self.assertEqual(original,bad)
        with self.assertRaises(IntegrityError):
            assess(self.ws,'work',p)

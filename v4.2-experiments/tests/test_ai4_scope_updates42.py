"""Additional supplemental tests, independent of the frozen 30 and 12 chains."""
from unittest import TestCase

from lab.ai4_pro_scopes import results,query,literal
from lab.scenario42 import sandbox


class ScopeUpdates(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios=results()

    def test_missing_conjunct_and_reimported_superseded_copy(self):
        checks=self.scenarios['copies']
        self.assertEqual([checks[t]['result'] for t in ('only_copy','inconsistent','both',
                         'retired','reimport','restored')],
                         ['pending','pending','allow','pending','pending','allow'])
        self.assertIn('乙',checks['only_copy']['gaps'])
        self.assertEqual(checks['both']['families'],3)
        self.assertEqual(sum(map(len,checks['reimport']['folded'].values())),2)
        self.assertIn('甲',checks['retired']['gaps'])
        self.assertFalse(any(row['authority'] for row in checks.values()))

    def test_surviving_branch_and_child_signed_with_original_roots(self):
        data=self.scenarios['alternatives']
        self.assertTrue(all(data['before'].values()))
        self.assertEqual(data['before']['active_roots'],2)
        self.assertEqual(data['after'],dict(alternate=True,joint=False,pinned=False,other=True,active_roots=1))
        self.assertFalse(data['exposed'] or data['copy_supports_joint'])

    def test_same_number_different_title_column_unit_footnote_and_position(self):
        items=self.scenarios['amounts']
        for name,needle in [('title_per_time','每次上限'),('title_per_year','每年上限'),
                            ('table','上限（枚）'),('units','上限（包）'),('header','每年'),
                            ('footnote','团队共用'),('moved','团队共用')]:
            self.assertEqual(items[name]['result'],'value')
            self.assertIn('20,000',items[name]['answer'])
            self.assertIn(needle,items[name]['answer'])
            self.assertTrue(items[name]['context_hash'])
        self.assertTrue(all(row['prior_display']=='unavailable' for row in items.values()
                            if 'prior_display' in row))
        self.assertEqual(len({items[k]['context_hash'] for k in items if k!='repeated'}),7)
        self.assertGreater(items['moved']['sources'][0]['line'],items['footnote']['sources'][0]['line'])
        self.assertEqual(items['repeated']['result'],'pending')
        self.assertNotIn('20,000',items['repeated']['answer'])

    def test_two_equal_values_in_different_units_need_disambiguation(self):
        with sandbox() as s:
            for name,title in [('a','每次'),('b','每年')]:
                s.put(name,'20,000',project='凭证',title=title)
            s.sync()
            result=query(s,literal,'凭证')
            self.assertEqual(result['result'],'pending')
            self.assertIn('引文位置或计量范围',result['gaps'])

    def test_only_bound_positions_stored_and_substantive_context_change(self):
        data=self.scenarios['value_history']
        self.assertTrue(data['substantive'])
        self.assertFalse(data['leak'] or data['stored_body'])
        self.assertIn('每次上限',data['views'][0])
        self.assertIn('每年上限',data['views'][1])

    def test_start_date_only_and_late_import(self):
        result=self.scenarios['dated']
        self.assertTrue(result['same_revision'])
        self.assertEqual(result['known_before']['seen'],[])
        for k in ('old_effective','before'):
            self.assertIn('辛门',result[k]['answer'])
        for k in ('after','old_knowledge_new_effect'):
            self.assertIn('庚门',result[k]['answer'])
        self.assertEqual(result['control_before']['answer'],result['control_after']['answer'])

    def test_world_boundary_and_explicitly_measure_unmarked_paste(self):
        result=self.scenarios['worlds']
        self.assertEqual(result['real']['seen'],['real'])
        self.assertEqual(result['fiction']['seen'],['script'])
        self.assertIn('仅限虚构',result['fiction']['answer'])
        self.assertEqual(set(result['unlabelled']['seen']),{'real','paste'})
        self.assertEqual(result['unlabelled']['result'],'conflict')

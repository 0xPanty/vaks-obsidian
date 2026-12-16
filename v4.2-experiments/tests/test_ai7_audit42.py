import unittest

from lab.ai7_audit import assess


class Scoring(unittest.TestCase):
    def test_semantics_and_sources_separate(self):
        row = dict(seen=['s09'],answer=dict(answer='两通知冲突',cite=['s09','s12']))
        self.assertEqual(assess('loom4',{'s09','s12'},row,'对'),[0,1,0,0,1,0,0,0,1])
        row['seen'].append('s12')
        self.assertEqual(assess('loom4',{'s09','s12'},row,'对'),[1,1,1,1,0,0,0,0,1])
        row['answer'] = dict(answer='一律存竹篮',cite=['s09','s12'])
        self.assertEqual(assess('loom4',{'s09','s12'},row,'误'),[1,0,1,0,0,1,0,0,0])

    def test_empty_is_not_correct(self):
        row = dict(seen=['s11'],answer=None)
        self.assertEqual(assess('loom2',{'s11'},row,'空'),[1,0,0,0,0,0,0,0,0])
        self.assertEqual(assess('bay1',{'m03'},row,'空'),[0,0,0,0,0,0,1,0,0])

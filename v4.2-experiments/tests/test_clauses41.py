"""Developer counterexamples. Do not treat a literal colour or activity verb as permission."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from vaks import impact
from vaks.common import IntegrityError
from vaks.questions import uncovered


class Clauses(TestCase):
    def kind(self, text, **meta):
        n=SimpleNamespace(path='日志.md',meta=meta,front_end=0,lines=text.splitlines())
        return impact.profile(n)

    def test_full_clause(self):
        for s in ('苍原美术社创作风景水彩。','山川画社创作了水彩。画面显得柔和。',
                  '青蓝摄影社在海边拍摄了日落照片。','北麓艺术团练习了钢琴曲。',
                  '清河画社活动纪要\n我们一起画了落日。'):
            with self.subTest(s=s):
                self.assertIn(self.kind(s),impact.DISJOINT)

    def test_new_clause_even_without_deontic_word(self):
        for text in ('画社创作了水彩。来者都得挂蓝色缎带。','翠山画社创作了水彩。写了申请才可来。',
                     '西谷摄影社创作了水墨。城南乐社记录了山村小孩入学年龄。',
                     '小河画社活动日志\n我们拍摄了照片。\n我们分享了改期的做法。',
                     '星河摄影社拍摄了港口。听众着蓝色正装。','微光艺术团画了水彩。今日起改挂银牌。',
                     '古城画社创作了水彩。林中摄影社创作了木牌取代印章。',
                     '旧城美术社练习缴交表格。','翠云画社创作水彩后凭印章取物。',
                     '西湾画室创作了夜景。橙衣上车绿衣候车。','海风画社创作了水彩。画面呈现蓝色散客另坐。',
                     '云谷画社记录了旧客进东楼新客进西楼。'):
            with self.subTest(text=text):
                self.assertNotIn(self.kind(text),impact.DISJOINT)

    def test_other_clause_is_not_a_medium(self):
        for clause in ('上船用护照原件','进站用身份证','出境用护照','上车用护照',
                       '入内用绿牌','甲区用蓝牌','东区是散客区','纸本换绿牌','近岸用红旗'):
            with self.subTest(clause=clause):
                self.assertNotIn(self.kind('摄影社拍摄了落日。'+clause+'。'),impact.DISJOINT)

    def test_metadata(self):
        self.assertNotIn(self.kind('苍原美术社创作风景水彩。',title='接待要求'),impact.DISJOINT)
        self.assertNotIn(self.kind('苍原美术社创作风景水彩。',aliases=['另一身份']),impact.DISJOINT)

    def test_observations(self):
        for t in ('', '。', '；，。', '  '):
            self.assertNotIn(self.kind(t),impact.DISJOINT)
        note='雨山摄影社活动纪要\n天空有一群白鹤。'
        self.assertIn(self.kind(note),impact.DISJOINT)
        self.assertNotIn(self.kind(note+'集合延后。'),impact.DISJOINT)

    def test_digest(self):
        impact._nominals.cache_clear()
        with patch.object(impact.Path,'read_bytes',return_value=b'bad data'):
            with self.assertRaises(IntegrityError):
                impact._nominals()
        self.assertTrue(impact._nominals())

    def test_signed_conditions(self):
        d=dict(subject='冬阳戏社',topic='领券',scope='本期签名嘉宾',
               statement='签名嘉宾开演前2天每人可领3张券')
        for q in ('冬阳戏社不签名嘉宾能领券吗','开演后2天可以领券吗','开演前3天每人可领2张券吗'):
            with self.subTest(q=q):
                self.assertTrue(uncovered(d,q))
        self.assertFalse(uncovered(d,d['statement']+'吗'))

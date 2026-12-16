"""Check the original and displayed index spaces using invented notes only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vaks.common import canonical
from vaks.indexing import index
from vaks.relations import _different_teams, _edition_pair, _text, assess
from vaks.workspace import Workspace


class Alignment41(TestCase):
    def assess(self, trigger, texts, *, primary=1, aliases=None):
        with TemporaryDirectory(prefix='relation-alignment-') as tmp:
            root = Path(tmp)
            notes = root/'notes'
            notes.mkdir()
            for key,body in {'seed':trigger,'page':'\n'.join(texts)}.items():
                meta = f'aliases: [{aliases}]\n' if key=='page' and aliases else ''
                (notes/f'{key}.md').write_text(f'---\nvaks_id: {key}\n{meta}---\n{body}\n',encoding='utf8')
            index(notes,root/'db',space='music',semantic=False,frozen=False)
            with Workspace.open(root/'db',semantic='off',read_only=True) as ws:
                def anchor(key,offset):
                    note=ws.snapshot.notes[key]
                    line=note.front_end+1+offset
                    return dict(note.anchor(line,line), relative_path=note.path)
                original = [anchor('page',i) for i in range(len(texts))]
                p=dict(trigger=anchor('seed',0),related=list(original),primary_count=primary,
                       signals=['fast_context'] if primary<len(texts) else [])
                result=assess(ws,'music',p)
                shown=0
                for i,row in enumerate(result['links']):
                    self.assertEqual(row['index'],i)
                    self.assertEqual((row['doc_id'],row['start'],row['end']),
                                     tuple(original[i][k] for k in ('doc_id','start','end')))
                    if row['keep']:
                        self.assertEqual(row['related_index'],shown)
                        self.assertEqual(p['related'][shown],original[i])
                        ws.snapshot.verify(p['related'][shown])
                        shown+=1
                    else:
                        self.assertIsNone(row['related_index'])
                self.assertEqual(shown,len(p['related']))
                self.assertEqual(p['primary_count'],sum(r['keep'] for r in result['links'][:primary]))
                self.assertEqual(result['emit'],bool(shown))
                self.assertEqual(result['read_chars'],len(trigger)+sum(map(len,texts)))
                return result

    def test_index_holes_and_repeated_same_file(self):
        result=self.assess('第十届玉笛节甲队报到。',
            ['第九届玉笛节甲队报到在广场。','第十届玉笛节甲队在河边报到。',
             '第十届玉笛节乙队另设报到点。','甲队有三名迟到者。'])
        self.assertEqual([r['related_index'] for r in result['links']],[None,0,None,1])
        for row in result['links']:
            without = {k:v for k,v in row.items() if k!='related_index'}
            self.assertLessEqual(len(canonical(row).encode())-len(canonical(without).encode()),21)

    def test_none_retained(self):
        result=self.assess('海沙社A队报到。',['海沙社B队报到。','海沙社C队报到。'])
        self.assertFalse(result['emit'])
        self.assertEqual([r['related_index'] for r in result['links']],[None,None])

    def test_team_names_numbers_and_traditional_writing(self):
        for a,b,wrong in [('第十二分队','第12分队',False),('第三队','Team 4',True),
                          ('队伍排队','甲队',False),('团队 A','团队 B',True),('队别：A','Ｂ隊',True),
                          ('A隊','Team A',False),('紅隊','藍隊',True),
                          ('乙队','甲队和乙队',False),('晴岚队','清岚队',True),
                          ('听雨社潮音队','潮音队',False),('听雨社2026年潮音队','听雨社2026年潮茵队',True),('一队员','二队员',False)]:
            with self.subTest(a=a,b=b):
                self.assertEqual(_different_teams(_text(a),_text(b)),wrong)

    def test_edition_labels_and_mixed_number_forms(self):
        result=self.assess('第十二屆风铃节证件。',
                           ['第 12 届风铃节可用纸票。','第十一届风铃节可用电子票。'])
        self.assertEqual([r['keep'] for r in result['links']],[True,False])

    def test_year_prefix_and_suffix(self):
        for a,b in [('2025年荷声会','2026年度荷声会'),('荷声会2025年度','荷声会2026年'),
                    ('2025 年度 荷声会','荷声会（2026年）')]:
            self.assertTrue(_edition_pair(_text(a),_text(b)))
        for b in ['荷声会于2026年发布','荷声会2026年3月召开','2026年度荷声会沿用往年规定',
                  '2026年荷声会至2028年有效','2026年竹声会']:
            self.assertFalse(_edition_pair('荷声会2025年',_text(b)))

    def test_year_rollover_and_exception(self):
        result=self.assess('2027年度晨风营器具领取。',[
            '2025年度晨风营器具领取原规定继续沿用。','2025年度晨风营器具领取须排队。',
            '2025年度晨风营有罕见例外。','2025年度晨风营领取地点更正为操场。'])
        self.assertEqual([r['keep'] for r in result['links']],[True,False,True,True])
        self.assertEqual(result['links'][3]['kind'],'conflict')

    def test_near_name_aka_and_correction(self):
        result=self.assess('晴岚队凭证。',['清岚队凭证。','清岚队凭证已更正。'])
        self.assertEqual([r['keep'] for r in result['links']],[False,True])
        result=self.assess('晴岚队凭证。',['清岚队凭证。'],aliases='晴岚队')
        self.assertEqual(result['links'][0]['kind'],'clue')
        self.assertTrue(result['emit'])

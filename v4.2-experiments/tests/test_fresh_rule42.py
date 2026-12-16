"""A different file, newly assigned date or extra quotation is not a ruling."""
from unittest import TestCase
from lab.scenario42 import sandbox, REVIEWER

FIELD=dict(subject='海曦天文台',topic='望远镜使用',scope='海曦天文台的普通访客',aliases=[])
PUBLIC='海曦天文台的普通访客可使用主镜。'
HELD='海曦天文台主镜如今专供研究员，普通访客无使用权。'
OLD='海曦天文台管理处正式裁定，普通访客可使用主镜。'
TODAY='2026-12-29'
ORIGINAL='2026-12-01'


def signed(s,*args,**kw):
    draft=s.draft(*args,**kw)
    p=s.call('preview',draft)
    extra=p['resolution']['additional_explanations_for']
    if extra:
        draft['change_notes']={uid:'已核对材料，沿用所列原文。' for uid in extra}
        p=s.call('preview',draft)
    return s.call('approve',decision=p['decision'],token=p['token'],reviewer=REVIEWER)['card']['id']


class PendingLimits(TestCase):
    def test_preexisting_permission_even_with_new_date_and_justification(self):
        for path in ('copy','date','official','joint','joint_other'):
            with self.subTest(path=path),sandbox() as s:
                source=OLD if path=='official' else PUBLIC
                s.put('base',source,valid_from=ORIGINAL)
                s.sync()
                k=s.approve(statement=PUBLIC,since=ORIGINAL,**FIELD)
                s.put('memo',HELD if path!='joint_other' else '海曦天文台的普通访客无权使用主镜。')
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                doc='base' if path=='date' else 'notice'
                s.put(doc,source,valid_from=TODAY if path!='copy' else ORIGINAL)
                s.sync()
                args=[doc]
                if path in ('joint','joint_other'):
                    args.append('memo')
                with self.assertRaises(ValueError):
                    signed(s,*args,replaces=k,statement=PUBLIC,
                           since=ORIGINAL if path=='official' else TODAY,**FIELD)
                self.assertFalse(s.card(k)['valid'])
                q=s.ask('海曦天文台的普通访客可以使用主镜吗？',**{n:FIELD[n] for n in ('subject','topic','scope')})
                self.assertNotIn('statement',q['knowledge'])

    def test_statements_with_a_new_verb_are_compared_in_full(self):
        data=dict(subject='谷雨影像馆',topic='底片翻拍',scope='谷雨影像馆的普通会员',aliases=[])
        old='谷雨影像馆的普通会员可翻拍展柜照片。'
        new='谷雨影像馆的普通会员可翻拍馆藏底片。'
        for ok,text in [(True,'普通会员可翻拍馆藏底片。'),(False,'普通会员禁止翻拍馆藏底片。'),
                        (False,'馆员可翻拍馆藏底片。'),(False,'普通会员可翻拍海报。'),
                        (False,'普通会员可翻拍馆藏底片。\n仅限金卡会员。'),
                        (False,'普通会员可翻拍馆藏底片的封面。')]:
            with self.subTest(text=text),sandbox() as s:
                s.put('base',old)
                s.sync()
                key=s.approve(statement=old,**data)
                s.put('ruling','谷雨影像馆管理处正式更正，'+text)
                s.sync()
                kw=dict(replaces=key,statement=new,**data)
                if ok:
                    self.assertTrue(s.card(signed(s,'ruling',**kw))['valid'])
                else:
                    with self.assertRaises(ValueError):
                        signed(s,'ruling',**kw)
                self.assertFalse(s.card(key)['valid'])

    def test_later_fresh_confirmation_can_restore_using_a_new_version_only(self):
        with sandbox() as s:
            s.put('base',PUBLIC)
            s.sync()
            k=s.approve(statement=PUBLIC,since=ORIGINAL,**FIELD)
            s.put('memo',HELD)
            s.sync()
            s.put('ruling','海曦天文台管理处复核后裁定，普通访客可使用主镜。')
            s.sync()
            n=signed(s,'ruling',replaces=k,statement=PUBLIC,since=TODAY,**FIELD)
            self.assertNotEqual(n,k)
            self.assertFalse(s.card(k)['valid'])
            self.assertTrue(s.card(n)['valid'])

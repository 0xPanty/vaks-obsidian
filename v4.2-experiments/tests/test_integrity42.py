"""Public counterexamples for complete, fresh authority and signed scope."""
from unittest import TestCase

from lab.scenario42 import sandbox, CLAIM
from tests.test_resolution42 import ALT, FINAL
from tests.test_revision42 import FIXED, SETTLE

COUNTER='松湾展览社管理处裁定，北馆普通展板收件以十五点为准。'
FIELD=dict(subject='汀岚客运中心',topic='普通旅客携带物品',scope='普通旅客',aliases=[])
OLD='汀岚客运中心的普通旅客可携带饮料。'
NEW='汀岚客运中心的普通旅客可携带矿泉水。'
ORDER='汀岚客运中心管理处正式裁定，普通旅客可携带矿泉水。'


def register(s):
    s.put('base',OLD)
    s.sync()
    return s.approve(statement=OLD,**FIELD)


def disposition(s,key,doc,line=4,verdict='conflict'):
    s.sign(s.action(key,verdict,'需核清规则后处理。',citation=dict(doc_id=doc,line=line)))


class FullSource(TestCase):
    def test_declarations_have_a_bound_action_object_and_modality(self):
        for route in ('direct','affected','conflict'):
            for expected,source,meta in (
                    (True,ORDER,{}),
                    (False,ORDER.replace('旅客','职员'),{}),
                    (False,ORDER.replace('矿泉水','重型乐器'),{}),
                    (False,ORDER.replace('可携带','不可携带'),{}),
                    (False,ORDER.replace('携带','领取'),{}),
                    (False,ORDER,dict(title='培训练习题')),
                    (False,ORDER+'\n仅限换乘客。',{})):
                with self.subTest(source=source,route=route),sandbox() as s:
                    k=register(s)
                    extra={}
                    if route=='conflict':
                        s.put('conflict','汀岚客运中心通知，普通旅客不得携带饮料。')
                        s.sync()
                        disposition(s,k,'conflict')
                        extra['settlement']=SETTLE
                    s.put('ruling',source,**meta)
                    s.sync()
                    if route=='affected':
                        disposition(s,k,'ruling',4+len(meta),'affected')
                    kw=dict(statement=NEW,replaces=k,**FIELD,**extra)
                    if expected:
                        a=s.approve('ruling',**kw)
                        self.assertTrue(s.card(a)['valid'])
                    else:
                        with self.assertRaises(ValueError):
                            s.approve('ruling',**kw)
                    self.assertFalse(s.card(k)['valid'])

    def test_filename_can_be_the_only_restriction(self):
        for path in ('经查系误传','not_in_force','周末停发','仅周六办理','练习题','suspended'):
            with self.subTest(path=path),sandbox() as s:
                k=s.start()
                s.put('ruling',FINAL)
                (s.notes/'ruling.md').rename(s.notes/(path+'.md'))
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve('ruling',replaces=k,statement=FIXED)

    def test_two_different_rulings_are_not_decided_by_line_order(self):
        for body,offset in ((COUNTER+'\n'+FINAL,2),(FINAL+'\n'+COUNTER,1),
                            (ALT.replace('十六','十五')+'\n'+FINAL,2)):
            with self.subTest(body=body),sandbox() as s:
                k=s.start()
                s.put('ruling',body)
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve(s.ref('ruling',offset),replaces=k,statement=FIXED)

    def test_adding_a_contradictory_source_does_not_make_a_joint_proof(self):
        for clause in (COUNTER,'松湾展览社的北馆普通展板在十五点停止收件。',
                       '松湾展览社的北馆普通展板在十六点停止收件。\n节假日限十五点。'):
            with self.subTest(clause=clause),sandbox() as s:
                k=s.start()
                s.put('ruling',FINAL)
                s.put('extra',clause)
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve('ruling','extra',replaces=k,statement=FIXED)

    def test_added_exception_or_alias_is_not_in_the_source(self):
        with sandbox() as s:
            k=s.start()
            s.put('ruling',FINAL)
            s.sync()
            for change in (dict(exceptions='节庆期间可延至十八点。'),dict(aliases=['其他展馆'])):
                with self.subTest(change=change),self.assertRaises(ValueError):
                    s.approve('ruling',replaces=k,statement=FIXED,**change)

    def test_earlier_uncited_edition_cannot_settle_a_new_dispute(self):
        for state in ('kept','removed','overwritten','removed_before'):
            with self.subTest(state=state),sandbox() as s:
                s.put('base',CLAIM)
                s.put('elsewhere',FINAL)
                s.sync()
                if state=='removed_before':
                    s.remove('elsewhere')
                    s.sync()
                k=s.approve()
                s.put('news',ALT)
                s.sync()
                disposition(s,k,'news')
                if state=='removed':
                    s.remove('elsewhere')
                if state=='overwritten':
                    s.put('elsewhere','该记录现已移出。')
                s.put('ruling',FINAL)
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve('ruling',statement=FIXED,replaces=k,settlement=SETTLE)
                self.assertFalse(s.card(k)['valid'])

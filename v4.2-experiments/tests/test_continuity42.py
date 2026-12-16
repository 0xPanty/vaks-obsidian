"""New controlling text alone does not establish the rest of an old proof."""
from unittest import TestCase

from lab.scenario42 import sandbox,as_day
from tests.test_resolution42 import conflict, FINAL, ALT
from tests.test_revision42 import FIXED, SETTLE

LATTER='松湾展览社管理处复核后裁定，北馆普通展板依旧以十六点为收件时限。'
LIST='本次记录中的普通展板属于常规收件批次。'
NEW_LIST='核对名册，本次送达的展板全都登记为普通展板。'


def ready(s):
    k=conflict(s)
    s.put('ruling',FINAL)
    s.put('scope',LIST)
    s.sync()
    b=s.approve('ruling','scope',statement=FIXED,replaces=k,settlement=SETTLE)
    leaves=s.call('trace',target=b)['items'][0]['historical']['evidence']
    old=next(r['leaf'] for r in leaves if r['doc_id']=='scope')
    s.put('later',LATTER)
    s.sync()
    return b,old


class ContinuousEvidence(TestCase):
    def test_rebind_new_roster_under_same_ruling_then_keep_it(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('ruling',FINAL)
            s.put('list',LIST)
            s.sync()
            b=s.approve('ruling','list',statement=FIXED,replaces=k,settlement=SETTLE)
            old=next(row['leaf'] for row in s.call('trace',target=b)['items'][0]['historical']['evidence']
                     if row['doc_id']=='list')
            s.put('list',NEW_LIST)
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('ruling','list',statement=FIXED,replaces=b)
            c=s.approve('ruling','list',statement=FIXED,replaces=b,
                        evidence_updates=[dict(prior=old,replacement='S2',grounds='新名册证实分类不变。')])
            self.assertTrue(s.card(c)['valid'])
            self.assertFalse(s.card(b)['valid'])
            d=s.approve('ruling','list',statement=FIXED,replaces=c,reason='新名册已复核。')
            self.assertTrue(s.card(d)['valid'])
            with self.assertRaises(ValueError):
                s.approve('ruling',statement=FIXED,replaces=d)

    def test_parent_rebinding_needs_a_verified_same_claim_successor(self):
        for same in (True,False):
            with self.subTest(same=same),sandbox() as s:
                k=conflict(s)
                s.put('ruling',FINAL)
                s.put('parent','西岭场务组确认本次名单上的展板均为普通展板。')
                s.put('other','西岭场务组留存当日签收单。')
                s.sync()
                fields=dict(subject='西岭场务组',topic='名册核验',scope='本批名册',
                            statement='本次名单上的展板均为普通展板。',aliases=[])
                p=s.approve('parent',**fields)
                b=s.approve('ruling',branches=[['S1',p]],statement=FIXED,replaces=k,settlement=SETTLE)
                if not same:
                    fields['statement']='只收到部分名册。'
                new=s.approve('parent','other',**fields,replaces=p)
                self.assertFalse(s.card(b)['valid'])
                request=dict(statement=FIXED,replaces=b,branches=[['S1',new]])
                with self.assertRaises(ValueError):
                    s.approve('ruling',**request)
                request.update(evidence_updates=[dict(prior=p,replacement=new,grounds='重新核实名单与证明。')])
                if same:
                    updated=s.approve('ruling',**request)
                    self.assertTrue(s.card(updated)['valid'])
                    s.call('withdraw',target=new,revision=s.call('status')['revision'],reason='撤回上游')
                    self.assertFalse(s.card(updated)['valid'])
                else:
                    with self.assertRaises(ValueError):
                        s.approve('ruling',**request)

    def test_scheduled_correction_survives_intervening_annotations(self):
        with sandbox() as s:
            a=s.start()
            s.put('n',ALT)
            s.sync()
            b=s.approve('n',statement=FIXED,replaces=a)
            future='松湾展览社管理处更正，北馆普通展板十五点停止收件。'
            s.put('future',future,valid_from='2027-01-01')
            s.sync()
            date_key=s.item(b)['changes'][0]['key']
            with self.assertRaises(ValueError):
                s.approve('n',statement=FIXED,replaces=b)
            c=s.approve('n',statement=FIXED,replaces=b,reason='复看现行时限。',
                        change_notes={date_key:'只涉及将来生效的时限，届时再核。'})
            d=s.approve('n',statement=FIXED,replaces=c,reason='再补一条备注。')
            self.assertEqual(s.ask()['knowledge']['statement'],FIXED)
            with as_day('2027-01-01'):
                self.assertFalse(s.card(d)['valid'])
                new=s.approve('future',statement='松湾展览社的北馆普通展板在十五点停止收件。',
                              since='2027-01-01',replaces=d)
                self.assertTrue(s.card(new)['valid'])
                self.assertFalse(s.card(d)['valid'])
                self.assertIn('十五点',s.ask()['knowledge']['statement'])

    def test_a_fresh_ruling_still_needs_its_independent_premise(self):
        with sandbox() as s:
            b,old=ready(s)
            with self.assertRaises(ValueError):
                s.approve('later',statement=FIXED,replaces=b)
            with self.assertRaises(ValueError):
                s.approve('later','scope',statement=FIXED,replaces=b,branches=[['S1','S2'],['S1']])
            c=s.approve('later','scope',statement=FIXED,replaces=b)
            self.assertTrue(s.card(c)['valid'])
            self.assertIn(old,s.card(c)['roots'])
            d=s.approve('later','scope',statement=FIXED,replaces=c,reason='只改备注。')
            self.assertTrue(s.card(d)['valid'])
            with self.assertRaises(ValueError):
                s.approve('later',statement=FIXED,replaces=d)
            s.call('withdraw',target=old,revision=s.call('status')['revision'],reason='名册依据撤回。')
            self.assertFalse(s.card(d)['valid'])

    def test_changed_premise_requires_explicit_separate_grounding(self):
        with sandbox() as s:
            b,old=ready(s)
            rel=dict(prior=old,replacement='S2',grounds='新版名册逐项确认了本批展板的分类。')
            s.put('updated',NEW_LIST)
            s.sync()
            for extra in ({},dict(evidence_updates=[]),dict(evidence_updates=[rel|dict(prior='unknown')]),
                          dict(evidence_updates=[rel|dict(grounds='')]),dict(evidence_updates=[rel,rel]),
                          dict(evidence_updates=[rel|dict(replacement='S1')])):
                with self.subTest(extra=extra),self.assertRaises(ValueError):
                    s.approve('later','updated',statement=FIXED,replaces=b,**extra)
            c=s.approve('later','updated',statement=FIXED,replaces=b,evidence_updates=[rel])
            self.assertTrue(s.card(c)['valid'])
            with self.assertRaises(ValueError):
                s.approve('later',statement=FIXED,replaces=c)
            s.remove('updated')
            s.sync()
            self.assertFalse(s.card(c)['valid'])

    def test_unrelated_assertions_cannot_inject_a_premise_mapping(self):
        with sandbox() as s:
            a=s.start()
            with self.assertRaises(ValueError):
                s.approve(replaces=a,evidence_updates=[dict(prior='L1',replacement='S1',grounds='没核过')])
            with self.assertRaises(ValueError):
                s.approve(topic='另一条',evidence_updates=[])

    def test_one_complete_independent_route_is_enough(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('ruling',FINAL)
            s.put('scope',LIST)
            s.put('independent',NEW_LIST)
            s.sync()
            b=s.approve('ruling','scope','independent',statement=FIXED,replaces=k,
                        branches=[['S1','S2'],['S1','S3']],settlement=SETTLE)
            s.put('later',LATTER)
            s.sync()
            c=s.approve('later','independent',statement=FIXED,replaces=b)
            self.assertTrue(s.card(c)['valid'])

    def test_no_mixing_partial_routes(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('ruling',FINAL)
            for key,body in {'a':LIST,'b':'第一份记录的签收单。','c':NEW_LIST,'d':'第二份记录的签收单。'}.items():
                s.put(key,body)
            s.sync()
            b=s.approve('ruling','a','b','c','d',statement=FIXED,replaces=k,
                        branches=[['S1','S2','S3'],['S1','S4','S5']],settlement=SETTLE)
            s.put('later',LATTER)
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('later','a','d',statement=FIXED,replaces=b)
            c=s.approve('later','c','d',statement=FIXED,replaces=b)
            self.assertTrue(s.card(c)['valid'])

    def test_scheduled_marker_cannot_survive_a_withdrawal(self):
        with sandbox() as s:
            a=s.start()
            s.put('n',ALT)
            s.sync()
            b=s.approve('n',statement=FIXED,replaces=a)
            s.put('future','松湾展览社管理处更正，北馆普通展板十五点停止收件。',valid_from='2027-01-01')
            s.sync()
            ref=s.item(b)['changes'][0]['key']
            d=s.approve('n',statement=FIXED,replaces=b,change_notes={ref:'已核日后生效，届时再审。'})
            s.call('withdraw',target=d,revision=s.call('status')['revision'],reason='撤回现行安排。')
            with as_day('2027-01-01'):
                with self.assertRaises(ValueError):
                    s.approve('future',statement='松湾展览社的北馆普通展板在十五点停止收件。',
                              since='2027-01-01',replaces=d)
                self.assertNotIn('statement',s.ask()['knowledge'])

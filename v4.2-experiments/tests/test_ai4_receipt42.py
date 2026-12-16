"""Only disposable fictional imports. Exercise real pre/post-COMMIT exits."""
from unittest import TestCase
from unittest.mock import patch

from lab.ai4_pro_adapter import local
from lab.ai4_pro_material import GROUPS,MAIN,first,start
from lab.ai4_receipt_probe import CASES,inspect_bank,run
from lab.ai4_safety import opened
from lab.scenario42 import sandbox
from vaks import continuity42 as trial,progress42


START=[[2,'started']]
DONE=START+[[2,'finished']]


def prepare(s):
    a,b,c=first()
    s.put('glass',a,project=MAIN)
    s.put('brush',b,project=MAIN)
    s.sync()
    with opened(s) as book:
        path=book.path
    s.put('bamboo',c,project=MAIN)
    return path


def ingest(s,read):
    return trial.ingest(s.notes,s.run,s.domain,s.domain,read,experimental=True)['review']


class Receipt(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows={case:run(case) for case in CASES}

    def test_first_intent_is_durable_without_running_discovery(self):
        for name,r in self.rows.items():
            with self.subTest(case=name):
                self.assertEqual(r['approved'],0)
                self.assertFalse(r['final']['source_in_check'])
                if name in ('normal','plain','before'):
                    continue
                self.assertEqual(r['exit_code'],75)
                self.assertEqual(r['reopened']['revision'],2)
                self.assertEqual(r['reopened']['openings'],START)
                self.assertFalse(r['reopened']['versions'])
                self.assertFalse(r['reopened']['source_in_check'])
                self.assertEqual(r['before_retry']['paused'],1)
                self.assertEqual(r['before_retry']['items'],0)

    def test_no_request_or_no_commit_cannot_create_an_opening(self):
        p=self.rows['plain']
        self.assertEqual(p['exit_code'],75)
        self.assertEqual(p['reopened']['revision'],2)
        self.assertEqual(p['final']['revision'],3)
        self.assertEqual(p['calls'],0)
        f=self.rows['before']
        self.assertEqual(f['exit_code'],74)
        self.assertEqual(f['reopened']['revision'],1)
        self.assertEqual(f['ordinary_retry']['revision'],2)
        for snapshot in (p['reopened'],p['final'],f['reopened'],f['ordinary_retry']):
            self.assertEqual(snapshot['openings'],[])
            self.assertEqual(snapshot['versions'],0)
        for r in (p,f):
            self.assertEqual(r['before_retry']['paused'],0)
        self.assertEqual(f['final']['openings'],DONE)

    def test_same_batch_retry_and_simultaneous_writers_commit_only_once(self):
        for name in ('resume','redeliver','race','normal'):
            with self.subTest(case=name):
                r=self.rows[name]
                self.assertEqual([v for o in r['reports'] for v in o['saved']],[2])
                self.assertEqual(r['reports'][-1]['calls'],0)
                self.assertEqual(r['final']['openings'],DONE)
                self.assertEqual(r['final']['versions'],1)
                self.assertTrue(r['visible']['original'])
                self.assertEqual(r['visible']['paused'],0)
        race=self.rows['race']['reports']
        self.assertEqual(sorted(r['status'] for r in race[:-1]),['checked','pending'])
        old=self.rows['resume']
        self.assertEqual(old['reopened']['stored_bytes']+old['reports'][0]['opening_bytes'],
                         self.rows['normal']['reports'][0]['opening_bytes'])

    def test_later_sync_day_or_access_change_never_renumbers_the_request(self):
        for name in ('later','withdraw','tomorrow','other','withdraw_other'):
            with self.subTest(case=name):
                r=self.rows[name]
                self.assertEqual(r['before_call']['openings'],START)
                self.assertFalse(r['visible']['original'])
                self.assertEqual(r['visible']['paused'],1)
                for result in r['reports']:
                    self.assertEqual(result['status'],'pending')
                    self.assertEqual(result['pending'],[dict(phase='initial_gap',batch=2)])
                if name.endswith('other'):
                    self.assertTrue(r['visible']['other'])
                    self.assertEqual(r['final']['versions'],1)
                    self.assertGreater(r['calls'],0)
                else:
                    self.assertEqual(r['calls'],0)
                    self.assertEqual(r['final']['openings'],START)
                if name.startswith('withdraw'):
                    self.assertFalse(r['source_sent'] or r['visible']['contains_source'])

    def test_late_ingest_cannot_claim_intervening_plain_sync(self):
        with sandbox() as s:
            path=prepare(s)
            sync=trial.sync
            def intervene(*args,**kwargs):
                receipt=sync(*args,**kwargs)
                start(s,GROUPS[1])
                return receipt
            with patch.object(trial,'sync',side_effect=intervene):
                result=ingest(s,self.fail)
            self.assertEqual(result['status'],'pending')
            self.assertEqual(result['pending'][0]['batch'],2)
            self.assertEqual(result['cost']['calls'],0)
            self.assertEqual(inspect_bank(path)['openings'],START)

    def test_failed_marker_rolls_back_sync_and_plain_retry_stays_plain(self):
        with sandbox() as s:
            path=prepare(s)
            save=progress42.opening
            def broken(b):
                save(b)
                self.assertTrue(b.db.in_transaction)
                raise OSError('synthetic failure before commit')
            with patch.object(progress42,'opening',side_effect=broken),self.assertRaises(OSError):
                ingest(s,self.fail)
            self.assertEqual(inspect_bank(path)['revision'],1)
            self.assertFalse(inspect_bank(path)['openings'])
            s.sync(defer=False)
            self.assertFalse(inspect_bank(path)['openings'])

    def test_successful_redelivery_has_no_new_reader_or_write(self):
        with sandbox() as s:
            path=prepare(s)
            self.assertEqual(ingest(s,local)['status'],'checked')
            before=inspect_bank(path)
            result=ingest(s,self.fail)
            self.assertEqual(result['status'],'checked')
            self.assertEqual(result['cost']['calls'],0)
            self.assertEqual(result['cost']['stored_bytes'],0)
            self.assertEqual(before,inspect_bank(path))

    def test_second_ingest_while_first_is_reading_closes_same_receipt_once(self):
        with sandbox() as s:
            path=prepare(s)
            second=[]
            def interleave(packet):
                answer=local(packet)
                if packet.get('stage')=='inspect':
                    self.assertEqual(inspect_bank(path)['openings'],START)
                    second.append(ingest(s,local))
                return answer
            first_return=ingest(s,interleave)
            self.assertEqual([r['status'] for r in second],['checked'])
            self.assertEqual(first_return['status'],'pending')
            self.assertFalse(first_return['events'])
            self.assertEqual(inspect_bank(path)['openings'],DONE)
            self.assertEqual(inspect_bank(path)['versions'],1)
            self.assertEqual(ingest(s,self.fail)['cost']['calls'],0)

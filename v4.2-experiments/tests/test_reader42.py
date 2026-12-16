"""The same local API is available to a host with no long-running reader."""
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from lab.scenario42 import Sandbox, sandbox
from tests.test_initiative42 import A,B,C,combine
from tests.test_draft42 import E,reply
from vaks.reader42 import READERS


def cli(s,verb,payload):
    result=subprocess.run([sys.executable,'-B','-m','vaks.flow','--run',str(s.run),
                           '--domain',s.domain,verb],input=json.dumps(payload,ensure_ascii=False),
                          text=True,capture_output=True,check=True)
    return json.loads(result.stdout)


def turn(view,decision):
    return dict(packet_sha256=view['packet_sha256'],action=decision)


class ReaderAPI(TestCase):
    def test_small_packet_through_real_cli_then_later_change(self):
        # The child process has its own clock, so do not patch the parent day.
        with TemporaryDirectory() as folder:
            s=Sandbox(folder)
            s.put('a',A)
            s.put('b',B)
            s.sync()
            s.put('c',C)
            event=s.sync()
            args=dict(doc_id='c',revision=event['revision'])
            p=cli(s,'inquire',args)
            self.assertEqual(p['strategy'],'compact')
            self.assertEqual(p['request']['searches_left'],0)
            self.assertEqual(set(p['request']['materials']),{'C','N1','N2'})
            d=cli(s,'inquire',dict(args,turns=[turn(p,combine('N1','N2'))]))
            self.assertFalse(d['usable_now'])
            self.assertEqual(d['status'],'pending_review')
            s.put('e',E)
            after=s.sync()
            v=cli(s,'draft-impact',dict(draft=d))
            self.assertEqual(v['packet']['E']['text'],E)
            out=cli(s,'draft-impact',dict(draft=d,ticket=v['ticket'],reply=reply()))
            self.assertEqual(out['status'],'paused')
            self.assertEqual(s.call('status')['revision'],after['revision'])
            self.assertEqual(s.call('status')['cards'],[])

    def test_partial_search_is_rebuilt_from_current_sources(self):
        with sandbox() as s:
            for n in range(8):
                s.put('doc'+str(n),f'楼下住户编号{n}在排队。')
            s.put('study',B)
            s.sync()
            s.put('c',C)
            event=s.sync()
            start=dict(doc_id='c',revision=event['revision'])
            first=s.call('inquire',start)
            self.assertEqual(first['strategy'],'search')
            t1=turn(first,dict(action='search',query='错题的例外条件？'))
            mid=s.call('inquire',dict(start,turns=[t1]))
            self.assertIn(B,str(mid['request']))
            t2=turn(mid,dict(action='skip',reason='仍缺另一项前提。'))
            result=s.call('inquire',dict(start,turns=[t1,t2]))
            self.assertEqual(result['status'],'skipped')
            for turns in ([t2],[t1,t2,t2],[dict(t1,action=dict(action='approve'))]):
                with self.assertRaises(ValueError):
                    s.call('inquire',dict(start,turns=turns))
            s.put('extra','资料发生变化。')
            s.sync()
            with self.assertRaises(ValueError):
                s.call('inquire',dict(start,turns=[t1,t2]))

    def test_review_is_advice_only_and_no_approval_action_exists(self):
        self.assertEqual(set(READERS),{'inquire','change-advice','draft-impact'})
        with sandbox() as s:
            key=s.start()
            s.put('memo','松湾展览社的北馆今日改为十五点停止收件。')
            s.sync()
            self.assertFalse(s.card(key)['valid'])
            view=s.call('change-advice',target=key)
            self.assertTrue(view['packet'])
            post=s.call('change-advice',target=key,ticket=view['ticket'],
                        reply=dict(verdict='keep',quote='十五点停止收件',reason='模拟错误判断。'))
            self.assertEqual(post['status'],'suggestion_only')
            self.assertFalse(post['usable_now'] or post['fact_authority'])
            self.assertFalse(s.card(key)['valid'])

"""Regression for triggers outside the literal object of a new obligation."""
from unittest import TestCase

from lab import operations42 as ops
from lab.scenario42 import REVIEWER, sandbox
from vaks.common import IntegrityError


BRIDGES = (
    '本社[[memo]]实施后普通学员试航预约立即暂停。',
    '教练登记期间暂停试航预约。',
    '云舷帆船社办事规程有改动时，普通学员本月暂停试航预约。',
    '普通学员试航预约以[[memo.md#登记|当日办理]]实施时间为截止。',
    '试航预约在[新流程](./%6demo.md#登记)生效后停止。',
    '[[base]]的规定在[[memo]]施行后暂停。',
    '本社所有业务一经[[memo]]生效即暂停。',
    '本社[[memo]]一生效，其他全部业务暂停。',
    '本社[[memo]]一生效，暂停一切业务。',
    '本社[[memo]]一生效，全社停业。',
    r'普通学员试航预约在[[memo\|新令]]生效后停止。',
    r'普通学员试航预约在[新令](./memo\.md)生效后停止。',
)


def exercise(bridge, *, inline=False, route='resolve', extra='', meta=None):
    p=ops.PAIRS[1]
    with sandbox(day=ops.DAY,domain=p['domain']) as s:
        s.put('base',p['source'])
        s.put('bridge',bridge)
        if extra:
            s.put('schedule',extra,**(meta or {}))
        s.sync()
        key=s.approve('base',**p['claim'])
        assert ops.inspect_answer(s,key,p)['accurate']
        s.put('memo','云舷帆船社值班教练领用工装前需登记。' if inline else p['keep']['body'])
        s.sync()
        item=s.item(key)
        assert not s.card(key)['valid']
        try:
            if route=='resolve':
                s.sign(s.action(key,'irrelevant',ops.REASON,
                                citation=dict(doc_id='memo',line=4 if inline else 5)))
            else:
                token=s.call('recheck',target=key)['token']
                s.call('recheck',target=key,token=token,reason=ops.REASON,reviewer=REVIEWER)
        except IntegrityError as error:
            if str(error) not in ('当前状态不允许该动作，请查复核台',
                                  '不能用无关确认解除这项变动，请核对冲突并另立修订',
                                  '同主体变更须在复核台标明核对过的原句'):
                raise
        return item, ops.inspect_answer(s,key,p)


class ChangeTrigger(TestCase):
    def test_prior_rule_is_not_lost_between_scope_and_review(self):
        for bridge in BRIDGES:
            for inline in (False,True):
                with self.subTest(bridge=bridge,inline=inline):
                    row,result=exercise(bridge,inline=inline)
                    self.assertNotIn('irrelevant',row['next_actions'])
                    self.assertFalse(result['exposed'] or result['valid'])
                    trace=next(iter(row['check_connections'].values()))
                    self.assertNotIn(bridge,str(trace))
                    self.assertEqual([r['doc_id'] for r in trace['files']],['bridge'])

    def test_recheck_and_multi_hop(self):
        row,result=exercise('试航预约根据[[schedule]]调整。',extra='[[memo]]一生效即暂停。')
        self.assertFalse(result['exposed'] or result['valid'])
        trace=next(iter(row['check_connections'].values()))
        self.assertEqual([r['doc_id'] for r in trace['files']],['bridge','schedule'])
        for b in BRIDGES:
            with self.subTest(bridge=b):
                _,result=exercise(b,route='recheck')
                self.assertFalse(result['exposed'] or result['valid'])

    def test_actual_graph_edges_include_aliases_and_ids(self):
        for name,meta in [('告示甲',dict(aliases='[告示甲]')),('告示乙',dict(alias='告示乙')),
                          ('MR71',dict(source_id='MR71'))]:
            with self.subTest(meta=meta):
                row,result=exercise('普通学员试航预约按[['+name+']]决定。',
                                    extra='办理细节见[[memo]]。',meta=meta)
                self.assertFalse(result['exposed'] or result['valid'])
                chain=next(iter(row['check_connections'].values()))
                self.assertEqual([x['doc_id'] for x in chain['files']],['bridge','schedule'])

    def test_ordinary_third_documents_still_allow_specific_review(self):
        for note in ('本社教练昨日领取工装。','教练登记后领取钥匙。','试航预约的柜台在东侧。',
                     '本社当天的天气观测记录。','新制服的图案见[[memo]]。'):
            with self.subTest(note=note):
                _,result=exercise(note)
                self.assertTrue(result['accurate'])

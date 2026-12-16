"""Public development ranking panel. Frozen before changing the history scorer.

All records compete in a single pool, with later approvals winning ties.
The intended record is the item on the same line as each free-form inquiry.
No topic, subject or scope argument is supplied to the search.
"""
from unittest import TestCase

from vaks.language import norm
from vaks.trace import _rank


PANEL = (
    ('溪谷合唱团', '溪团', (
        ('开放报名', '秋季班从九月一号开始接受报名。', '溪团秋季班啥时候能开始报？'),
        ('停止报名', '秋季班九月十五号截止报名。', '溪团的秋季班，最晚哪天能报上？'),
        ('集合时间', '排练在下午两点开始，提前十分钟集合。', '溪团平常练歌，几时要到？'),
        ('排练结束', '排练到下午五点结束。', '溪团一般要练到几点才散呀？'),
        ('报名费用', '秋季班学费每位二百元。', '帮忙查一下，溪团的秋季班得花多少钱？'),
    )),
    ('新溪谷合唱团', '新溪团', (
        ('秋季报名日期', '秋季班在十月初开放登记。', '新溪团的秋季班几号开始收人？'),
        ('报名截止日', '十月底停止接受报名。', '我想看新溪团当时报名是啥时候截止的。'),
        ('排练地点', '成员到二楼礼堂参加排练。', '新溪团去哪里练歌？'),
        ('排练时间', '每周二傍晚七时开始排练。', '新溪团练歌几点开场？'),
        ('秋季班收费', '报名后在柜台缴费，每人三百元。', '新溪团秋季班多少钱一个人？'),
    )),
    ('南岛寄存处', '南岛柜', (
        ('包裹寄存时限', '大件包裹最多可存放三天。', '南岛柜大包能放多久来着？'),
        ('寄存费用', '寄存包裹按小时收费，每小时两元。', '南岛柜放个包一小时得付多少钱？'),
        ('寄存位置', '携带包裹到东门柜台办理寄存。', '南岛柜放东西要去哪个地方办？'),
        ('取件手续', '领取包裹须出示本人身份证和寄存票。', '去南岛柜把包拿走要带什么证件？'),
        ('代人取件', '他人代领包裹须提交委托书。', '南岛柜要是让朋友帮我拿呢，需要准备啥？'),
    )),
    ('光岬接驳线', '光线巴士', (
        ('东岸出发', '东岸到西岸的班车在钟楼前上车。', '光线巴士，从東岸去西岸在哪上車？'),
        ('西岸出发', '西岸到东岸的班车在石桥旁上车。', '光线巴士，从西岸去东岸在哪上车？'),
        ('发车时刻', '首班车六点出发。', '光线巴士最早一趟几点开？'),
        ('收班时刻', '末班车在二十二点离站。', '光线巴士最晚一趟是什么时间？'),
        ('乘车凭证', '乘客凭当日车票上车。', '搭光线巴士要给司机看什么？'),
    )),
    ('青山图书站', '山图站', (
        ('彩色复印单价', '彩色复印每页两元。', '山图站，想印彩色的，一张多少钱？'),
        ('黑白复印单价', '黑白复印每页五角。', '山图站黑白的印一页要几块？'),
        ('自助复印地点', '自助复印机设在三楼。', '山图站复印文件得去几楼？'),
        ('复印服务时间', '每天下午六点停止复印服务。', '山图站复印到几点收工？'),
        ('复印数量上限', '每人每天最多复印二十页。', '山图站一天能复印多少页？'),
    )),
    ('墨池剧场', '墨池场', (
        ('成人入场票价', '成人票每张八十元。', '之前墨池场说大人看一场多少钱啊？'),
        ('儿童入场票价', '儿童票每张四十元。', '墨池场小朋友看一场得花多少？'),
        ('儿童入场条件', '儿童须由成人陪同入场。', '墨池场小孩能自己进去吗？'),
        ('换票地点', '观众到正门服务台换领纸票。', '墨池场的纸票到哪里去拿？'),
        ('检票时间', '演出开始前半小时检票。', '墨池场开演之前多早查票？'),
    )),
    ('岩松工坊', '岩工坊', (
        ('学员借用工具', '普通学员每人最多借用两套工具。', '岩工坊学员一次能借几套工具？'),
        ('导师借用工具', '导师每人可借五套工具。', '岩工坊老师可借多少套工具？'),
        ('作品交付', '成品应由学员交给导师。', '岩工坊学员交给老师的是什么？'),
        ('材料发放', '材料应由导师交给学员。', '岩工坊老师交给学员的是什么？'),
        ('归还期限', '工具用完后两日内归还。', '岩工坊借了工具几天之内得还回去？'),
    )),
)


def panel():
    records, expected = [], []
    for who, alias, topics in PANEL:
        for topic, text, q in topics:
            expected.append((q, len(records)))
            records.append(dict(subject=who, aliases=[alias], topic=topic, statement=text,
                                scope=who, reason='复核过公告。', exceptions='例外须单独核对。'))
    # No missing candidate can be recovered by ranking alone.
    expected.extend([('小朋友可单独进去吗？', 27), ('最晚一趟几点走？', 18)])
    return records, expected


def positions(records, expected, rank=_rank):
    result = []
    for query, target in expected:
        ranked = [(value[0], i) for i, d in enumerate(records)
                  if (value := rank(d, norm(query), None, None)) is not None]
        order = [i for _,i in sorted(ranked, reverse=True)]
        result.append((order.index(target)+1 if target in order else None, order))
    return result


def counts(rows):
    return tuple(sum(r is not None and r <= cutoff for r,_ in rows)
                 for cutoff in (1, 3, float('inf')))


class HistoryRank(TestCase):
    def test_public_panel_size(self):
        records, expected = panel()
        self.assertEqual((len(records),len(expected)), (35,37))
        self.assertEqual(len(set((r['subject'],r['topic']) for r in records)),len(records))

    def test_one_pool_no_missing_rows_no_new_rows(self):
        from vaks.transfer import mention, tokens
        records, expected = panel()
        rows = positions(records, expected)
        # At 7691777 the same rows scored 29 / 36 / 36. The last inquiry
        # has no eligible record, regardless of how its intent is parsed.
        self.assertEqual(counts(rows), (36, 36, 36))
        self.assertIsNone(rows[-1][0])
        for (query, _), (_, order) in zip(expected, rows, strict=True):
            q = norm(query)
            pool = set()
            for i, d in enumerate(records):
                named = any(mention(s,q) for s in [d['subject'], *d['aliases']])
                exact = bool(mention(d['topic'],q))
                fields = ('statement','scope','reason','exceptions')
                if (named or exact or tokens(q) & tokens(d['topic']) or
                        tokens(q) & tokens(' '.join(d[k] for k in fields))):
                    pool.add(i)
                    score, _ = _rank(d,q,None,None)
                    self.assertEqual(score//100, 10*named+exact)
            self.assertEqual(set(order),pool)

    def test_filter_and_tiers_override_all_soft_signals(self):
        records, _ = panel()
        d = records[0]
        self.assertIsNone(_rank(d,'溪团报名', '新溪团',None))
        self.assertIsNone(_rank(d,'溪团报名', None,'报名费用'))
        self.assertEqual(_rank(d,'', '溪团','开放报名')[0]//100, 11)
        q = '溪团开放报名要付多少钱在哪里交什么时候交给谁开证明'
        self.assertGreater(_rank(d,q,None,None)[0], _rank(records[4],q,None,None)[0])
        self.assertGreater(_rank(records[4],q,None,None)[0], _rank(records[9],q,None,None)[0])

    def test_public_replays_lexical_only(self):
        from unittest.mock import patch
        from lab import competition42

        # Run the published fixture builders, replacing the two-method
        # comparison with just the model-free list and a separate ID read.
        def trial(s, label, q, target, source):
            packet = s.call('trace', question=q, limit=40)
            self.assertEqual((packet['omitted'], packet['reranked']), (0,0))
            self.assertFalse(packet['usable_now'] or packet['applicability_checked'])
            self.assertTrue(all('historical' not in row and 'statement' not in row
                                for row in packet['items']))
            ids = [r['id'] for r in packet['items']]
            if ids and ids[0] == target:
                review = s.call('trace', target=target)
                self.assertFalse(review['usable_now'] or review['fact_authority'])
                self.assertEqual(review['items'][0]['historical']['evidence'][0]['text'], source)
            return (ids.index(target)+1 if target in ids else None), ids

        with patch.object(competition42, 'trial', trial):
            groups = competition42.real_competition(), competition42.replay()
        # Old 7691777 positions, including the misses. A net improvement is
        # insufficient if another previously good query was demoted.
        old = ((1,2,2,1,1,1,1,1,2,3,1,1,2,3,2,2),
               (1,2,1,1,1,1,1,1,1,1,1,1,1,2,1,1,1,1,1,1,1,1,1,1))
        for rows, baseline, expected_first in zip(groups, old, (14,23), strict=True):
            self.assertGreaterEqual(counts(rows)[0], expected_first)
            for (position,_), before in zip(rows, baseline, strict=True):
                self.assertIsNotNone(position)
                self.assertLessEqual(position, before)

    def test_bare_alias_does_not_prefer_a_newer_partial_name(self):
        records, _ = panel()
        close = records[0]
        proper = records[5]
        for query in ('新溪团', '新溪谷合唱团', '帮我查一下新溪团'):
            full = _rank(proper, query, None, None)
            partial = _rank(close, query, None, None)
            self.assertGreater(full[0], partial[0])
            self.assertEqual(full[0]//100, partial[0]//100)

    def test_selected_topic_and_normal_answer_skip_the_new_scorer(self):
        from unittest.mock import patch
        from lab.scenario42 import sandbox, SUBJECT, TOPIC
        with sandbox() as s:
            key = s.start()
            with patch('vaks.history_rank.history_score', side_effect=AssertionError):
                self.assertEqual(s.ask()['knowledge']['id'], key)
                q = SUBJECT+'北馆普通展板要付钱吗？'
                result = s.ask(q)
                self.assertNotIn('statement', result['knowledge'])
                # Payment is a different operation from the approved
                # receipt time. Only an unresolved paraphrase merits a hint.
                self.assertNotIn('history_lookup', result)
                result = s.ask(SUBJECT+'北馆普通展板啥时候收稿？')
                self.assertNotIn('statement', result['knowledge'])
                self.assertEqual(result['history_lookup']['items'][0]['id'], key)
                self.assertFalse(result['history_lookup']['usable_now'])
                self.assertEqual(s.call('trace', question=q, topic=TOPIC)['items'][0]['id'], key)

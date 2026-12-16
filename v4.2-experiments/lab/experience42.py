"""Real flow calls on fictional material. No prebuilt statuses or real notes."""
from __future__ import annotations

from .scenario42 import sandbox, as_day, SUBJECT, ROOT, CLAIM, TOPIC, QUESTION
from vaks.learning import clean,require
from vaks.workspace import params

NOTICE='松湾展览社的北馆普通展板节庆期间延长收件到十七点半。'
FALLBACK='节后仍按原办法执行。'
END='2027-01-02'
OTHER='松湾展览社通知，北馆普通展板收件截止改为十六点。'
FINAL='松湾展览社管理处裁定，北馆普通展板收件以十六点为准。'
UPDATED='松湾展览社的北馆普通展板在十六点停止收件。'
EXAMPLES=[
    ('query','松展社上次说的收件时间是什么？'),
    ('query',QUESTION),
    ('query','松湾展览社的南馆普通展板也是这个时间吗？'),
    ('query','松湾展览社下周北馆普通展板也在十七点停止收件吗？'),
    ('notice','油画小组创作了湖边的晚霞。普通展板入馆必须先预约。'),
    ('notice','松林摄影社记录了湖畔晚霞。'),
    ('notice','绘画兴趣小组使用赭石与群青色调创作油画。'),
    ('notice','松湾展览社办公室更换了键盘。'),
    ('notice','松湾展览社办公室更换了键盘。普通展板改在十六点停止收件。'),
]


def ref_view(ref):
    return dict(path=ref['relative_path'],line=ref['start'],end=ref['end'],
                text=ref['text'],sha=ref['source_sha256'],excerpt=ref['excerpt_sha256'])


def record(s, key, **kw):
    packet=s.call('trace',target=key,**kw)
    assert packet['status']=='history_only' and not packet['usable_now']
    row=packet['items'][0]
    h=row['historical']
    return dict(subject=row['subject'],topic=row['topic'],scope=row['scope'],date=row['recorded_day'],
                title=h['statement'],reason=h['reason'],conditions=h['exceptions'],revision=row['revision'],
                state=row['now']['explanation'],known=row['known_status'],late=row['learned_later'],
                date_check=row['date_check'],evidence=[ref_view(e) for e in h['evidence']])


def quote(s, doc, line=1):
    r=s.ref(doc,line)['anchor']
    text=(s.notes/r['relative_path']).read_text().splitlines()[r['start']-1]
    return ref_view(dict(r,text=text))


def route(path):
    if path['diagnosis']['authorizes_use']:
        raise ValueError('导航获得了采用权限')
    return dict(code=path['diagnosis']['code'],stage=path['diagnosis']['stage'],
                hint=bool(path.get('history_lookup')),
                text=path['diagnosis']['explanation'],shown='statement' in path['knowledge'])


def capture(s, k, tab, title, why, docs, *, decision=None, day=None, extras=None):
    current=s.card(k)
    check=route(s.ask())
    if not current['valid'] and current['reason']!='replaced':
        assert not check['shown']
    return dict(tab=tab,title=title,explanation=why,proof=docs,state=current['reason'],
                topic=current['topic'],valid=current['valid'],check=check,decision=decision,day=day,
                extras=extras or [])


def retro():
    steps=[]
    with sandbox('2026-12-28') as s:
        original=s.start(since='2026-12-01')
        then=s.call('status')['revision']
        with as_day('2026-12-30'):
            s.put('correction','松湾展览社管理处正式更正，自十二月二十八日起，北馆普通展板十六点停止收件。')
            s.sync()
            revision=s.approve('correction',replaces=original,statement=UPDATED,since='2026-12-28',
                               reason='同一发布方明确把新时限追溯至十二月二十八日。')
            old=record(s,original,known_revision=then,effective_on='2026-12-28')
            new=record(s,revision,effective_on='2026-12-28')
            assert old['known']=='recorded' and new['late']
            assert not s.call('trace',target=revision,known_revision=then)['items']
            steps.append(capture(s,original,'当时为什么','当时看到的是 17:00',
                '12 月 28 日，系统里只有常规办法。今天能查到当时的理由，同时能看见它后来被更正了。',
                old['evidence'],decision=old,day='12 月 28 日 · 截至当日'))
            steps.append(capture(s,revision,'今天回看','回看那天，应按 16:00',
                '更正到 12 月 30 日才收到，但明确从 28 日起生效。这里把后来知道的内容单列，保留当时的记录。',
                old['evidence']+new['evidence'],decision=new,day='12 月 30 日 · 重看 28 日'))
            assert s.ask()['knowledge'].get('statement')==UPDATED
            steps.append(capture(s,revision,'今天怎么办','现有依据指向 16:00',
                '这条判断只涵盖北馆普通展板。换成南馆、特殊批次或临时活动，仍需查对应原件。',
                new['evidence'],decision=new,day='12 月 30 日 · 查今天'))
    return dict(name='旧判断与今天',short='迟到的更正',lead='同一批展板，为什么能查到两个收件时间？',
                intro='常规办法先入库。两天后，新通知才到，却写明从两天前开始生效。',steps=steps)


def conflict():
    steps=[]
    with sandbox() as s:
        k=s.start()
        s.put('notice',OTHER)
        s.sync()
        s.sign(s.action(k,'conflict','两份文件对同一批次说法相反，缺少裁定。',citation=dict(doc_id='notice',line=4)))
        conflict_docs=[quote(s,'base'),quote(s,'notice')]
        steps.append(capture(s,k,'出现冲突','两个时间，先停用旧判断',
            '一份写十七点，一份写十六点。只知道收到的先后，暂时无法确认谁有权改动截止时间。',
            conflict_docs,day='第 1 步 · 等待裁定'))
        for i in (1,2):
            s.put('copy'+str(i), OTHER)
        s.sync()
        assert not s.card(k)['valid']
        steps.append(capture(s,k,'再来两份转发','三份相同说法，仍未解决冲突',
            '两份转载没有提供独立依据。保留两边的原句，等待能解释哪份规定有效的材料。',
            conflict_docs+[quote(s,'copy1'),quote(s,'copy2')],day='第 2 步 · 同文转载'))
        s.put('ruling',FINAL)
        s.sync()
        extra={c['key']:'已核为同一通知的转发，未提供新的裁定。' for c in s.call('triage')['changes']
               if c['doc_id'] in ('copy1','copy2')}
        b=s.approve('ruling',replaces=k,statement=UPDATED,reason='管理处已正式裁定该批展板的收件时限。',
                    change_notes=extra,
                    settlement=dict(evidence=1,grounds='模拟复核人核对了裁定对象、发布方权限和同一事项。'))
        assert s.card(b)['valid']
        steps.append(capture(s,b,'补到裁定','复核后新建 16:00 的判断',
            '模拟复核人明确选择了裁定原句。新版本保留与上版的关系，每条可用证明都要包含这份裁定。',
            [quote(s,'ruling')],decision=record(s,b),day='第 3 步 · 另立修订'))
        s.call('withdraw',target=b,revision=s.call('status')['revision'],reason='管理处撤回新安排。')
        assert not s.card(b)['valid'] and not s.card(k)['valid']
        steps.append(capture(s,b,'撤回新判断','撤回 16:00，不能推回 17:00',
            '撤回只说明这个版本不能继续用了。没有恢复旧办法的依据，两项都暂停，继续查证。',
            [],day='第 4 步 · 保留空缺',extras=['旧判断已被替代','新判断已撤回']))
    return dict(name='两份通知冲突',short='冲突与撤回',lead='三份转发，能胜过一份旧通知吗？',
                intro='模拟两份互相矛盾的通知，再加入转载、正式裁定和撤回。',steps=steps,
                old_sentence=old_sentence(),roster=roster())


def roster():
    """A new closing hour does not establish which parcels qualify."""
    with sandbox() as s:
        k=s.start()
        s.put('notice',OTHER)
        s.sync()
        s.sign(s.action(k,'conflict','等候正式裁定。',citation=dict(doc_id='notice',line=4)))
        s.put('list','本批送达的展板都登记在普通展板名册中。')
        s.put('ruling',FINAL)
        s.sync()
        first=s.approve('ruling','list',replaces=k,statement=UPDATED,
                        reason='裁定给出时限，名册确认本批属于普通展板。',
                        settlement=dict(evidence=1,grounds='模拟复核人核过裁定权限和适用批次。'))
        s.put('later','松湾展览社管理处再次裁定，北馆普通展板以十五点为收件时限。')
        s.sync()
        args=dict(statement='本批普通展板须在北馆十五点停止收件前交到。',replaces=first,
                  reason='最新裁定把收件改至十五点，原名册仍能证明本批分类。')
        try:
            s.approve('later',**args)
        except ValueError as e:
            assert '配套依据' in str(e)
        else:
            raise AssertionError('错误丢弃名册')
        new=s.approve('later','list',**args)
        refs=s.call('trace',target=new)['items'][0]['historical']['evidence']
        leaf=next(r['leaf'] for r in refs if r['doc_id']=='list')
        assert s.card(new)['valid'] and len(refs)==2
        docs=[quote(s,'later'),quote(s,'list')]
        s.call('withdraw',target=leaf,revision=s.call('status')['revision'],reason='名册需要重核。')
        assert not s.card(new)['valid'] and 'statement' not in s.ask()['knowledge']
        return dict(proof=docs,after=s.card(new)['reason'])


def old_sentence():
    """Replay the same ruling line moved by an edit. It predates the dispute."""
    with sandbox() as s:
        s.put('base',ROOT+'\n'+FINAL)
        s.sync()
        key=s.approve()
        before=quote(s,'base',2)
        s.put('notice',OTHER)
        s.sync()
        s.sign(s.action(key,'conflict','同一文档中也有不同说法，需要补新裁定。',
                        citation=dict(doc_id='notice',line=4)))
        s.put('base',ROOT+'\n页眉版式调整。\n'+FINAL)
        s.sync()
        after=quote(s,'base',3)
        assert before['sha']!=after['sha'] and before['excerpt']==after['excerpt']
        try:
            s.approve(s.ref('base',3),statement=UPDATED,replaces=key,
                      settlement=dict(evidence=1,grounds='试把旧句当作新的裁定依据。'))
        except ValueError as e:
            assert '新裁定' in str(e) and not s.card(key)['valid']
            return dict(proof=[before,after],explanation=str(e))
        raise AssertionError('旧句被当作新证据')


def expiry():
    steps=[]
    with sandbox() as s:
        k=s.start()
        s.put('special',NOTICE+'\n'+FALLBACK,valid_to=END)
        s.sync()
        a=s.action(k,'temporary','查过节庆例外和恢复条款。',citation=dict(doc_id='special',line=5),
                   fallback=dict(doc_id='special',line=6),until=END)
        v=s.call('resolve',actions=[a])
        s.sign(a)
        docs=[quote(s,'base'),ref_view(v['quotes'][k]),ref_view(v['fallbacks'][k])]
        assert s.item(k)['temporary_state']=='active'
        steps.append(capture(s,k,'例外有效','节庆期间，常规判断暂停',
            '临时通知写明节后仍按原办法，截止日为 1 月 2 日，不包含当天。系统记录例外依据并暂停普通时限。',
            docs,day='12 月 29 日 · 例外生效'))
        with as_day(END):
            assert s.item(k)['temporary_state']=='expired_review_required'
            assert not s.card(k)['valid']
            steps.append(capture(s,k,'日期已到','到了 1 月 2 日，仍要再核一次',
                '这一步没有导入任何新文件。系统在读取时发现已过期，开放重核入口，旧判断仍未恢复。',
                docs,day='1 月 2 日 · 尚未签署'))
            s.sign(s.action(k,'resume','已核实常规办法和适用对象未变，且没有其他新通知。'))
            assert s.card(k)['valid']
            steps.append(capture(s,k,'重新签署','复核后，17:00 才重新可查',
                '模拟复核人重新检查了例外、原件、依赖和版本，使用当天的新凭据确认。后台没有自动采用。',
                docs,decision=record(s,k),day='1 月 2 日 · 新凭据'))
    with sandbox() as s:
        k=s.start()
        s.put('special',NOTICE+'\n后续安排另行公布。',valid_to=END)
        s.sync()
        action=s.action(k,'temporary','尝试只凭到期日恢复',citation=dict(doc_id='special',line=5),
                        fallback=dict(doc_id='special',line=6),until=END)
        try:
            s.sign(action)
        except ValueError as e:
            problem=str(e)
        else:
            raise AssertionError('未核实恢复条款')
        with as_day(END):
            steps.append(capture(s,k,'换个条件','只写了到期日，恢复申请被拒',
                '把“节后仍按原办法”换成“后续安排另行公布”。此时要等补充通知，不能推断原办法重新生效。',
                [quote(s,'special'),quote(s,'special',2)],day='另一路径 · 只改一句',extras=[problem]))
    return dict(name='临时例外到期',short='例外与重核',lead='例外结束了，常规办法什么时候能再用？',
                intro='同一截止日，只换一句话，核对系统能否区分到期和恢复。',steps=steps)


def grouping():
    with sandbox() as s:
        s.put('path','松湾展览社从仓库送往北馆的常规路程为四十五分钟。')
        s.put('route','松湾展览社本批展板的目的地为北馆。')
        s.put('clock','松湾展览社本批展板十六点三十分从仓库发车。')
        s.sync()
        route_id=s.approve('route',topic='本批送达地点',scope='本批普通展板',statement='本批展板送到北馆。',
                           reason='送货单列明了收件场馆。')
        path_id=s.approve('path',topic='北馆路程',scope='仓库到北馆',statement='常规路程为四十五分钟。',
                          reason='已核对仓库到北馆的路线记录。')
        late_id=s.approve('clock',topic='本批预计到达',scope='本批次发车计划',statement='预计十七点十五分抵达北馆。',
                          reason='发车时刻加北馆常规路程。',branches=[['S1',route_id,path_id]])
        s.put('dispatch','松湾展览社本批展板改送南馆。')
        s.sync()
        before=s.call('triage')
        assert before['distinct_changes']==1 and before['total']==3
        link=dict(doc_id='dispatch',line=4)
        s.sign(s.action(route_id,'affected','本批目的地改变，需要重新核实。',citation=link),
               s.action(path_id,'irrelevant','旧路程仍描述仓库到北馆，未把它改用于南馆。',citation=link))
        states=[s.card(i) for i in (route_id,path_id,late_id)]
        assert [r['valid'] for r in states]==[False,True,False]
        items=[dict(topic=r['decision']['topic'],actions=r['next_actions']) for r in before['items']]
        return dict(total=before['total'],distinct=before['distinct_changes'],items=items,
                    old=[quote(s,'route'),quote(s,'path')],new=quote(s,'dispatch'),
                    states=[r['reason'] for r in states])


def signature():
    steps=[]
    with sandbox() as s:
        key=s.start()
        text='松湾展览社办公室更换了键盘。'
        s.put('office',text)
        s.sync()
        before=s.item(key)
        assert 'irrelevant' in before['next_actions'] and before['exclusion']['editions'][0]['clauses']==1
        steps.append(capture(s,key,'办公室记录','换键盘也会影响收件吗？',
            '办事机构相同，记录只讲设备维护。系统先把两条原文摆在一起，让人核实有没有漏掉条件。',
            [quote(s,'base'),quote(s,'office')],day='第 1 步 · 需复核'))
        act=s.action(key,'irrelevant','核了办公室的设备记录，只有更换键盘。',citation=dict(doc_id='office',line=4))
        preview=s.call('resolve',actions=[act])
        s.call('resolve',actions=[act],token=preview['token'],reviewer='模拟复核人')
        check=s.call('trace',target=key)['items'][0]['historical']['reviews'][-1]
        assert check['exclusion']['comparison']==before['exclusion']['comparison']
        assert s.ask()['knowledge']['statement']==CLAIM
        steps.append(capture(s,key,'核对后','这一次可以保留 17:00',
            '模拟复核人对照了这份文件的全文和旧判断。记录绑定了所查版本与原句，只覆盖这一次的设备变动。',
            [quote(s,'office')],day='第 2 步 · 排除本次影响',extras=['1 份文件','1 个分句','只对本条生效']))
        s.put('office',text+'普通展板改在十六点停止收件。')
        s.sync()
        assert 'irrelevant' not in s.item(key)['next_actions']
        assert not s.card(key)['valid']
        for action,opts in ((act,dict(token=preview['token'],reviewer='模拟复核人')),
                            (s.action(key,'irrelevant','仍是办公室的事。',citation=act['citation']),{})):
            try:
                s.call('resolve',actions=[action],**opts)
            except ValueError:
                continue
            raise AssertionError('不允许把旧签署套用到新版本')
        steps.append(capture(s,key,'追加一句','还是这份文件，旧签字不再适用',
            '第二句改了收件时间。刚才的签字和再次勾选无关都被拒绝。此时 17:00 已经停用，16:00 也还没有获批。',
            [quote(s,'office'),quote(s,'base')],day='第 3 步 · 重新暂停',
            extras=['原签署已失效','重新误签被拦截']))
    return dict(name='签字后又改了',short='版本变化',lead='核过一次的文件，新版本也能放行吗？',
                intro='同一个办公室、同一份记录。只加一句话，看看上次的签字还能不能用。',steps=steps)


def renewal():
    """Retrieving a later confirmation has a cost. Keep the old item retired."""
    steps=[]
    with sandbox() as s:
        old=s.start()
        memo='会务小组听说这批展板下午四点前就得交，还没查到通告。'
        s.put('memo',memo)
        s.sync()
        assert not s.card(old)['valid']
        s.sign(s.action(old,'uncertain','需要核对是否涉及同一批次的正式时间。'))
        assert s.card(old)['reason']=='uncertain'
        steps.append(capture(s,old,'消息未定','四点和五点都不能直接采用',
            '群里那句话有可能影响收件，但不能据此认定已经改到四点。先记下缺口，等经办方核实同一批次的截止时间。',
            [quote(s,'memo'),quote(s,'base')],day='第 1 步 · 登记待确认',extras=['暂停旧判断','保留原件']))
        s.put('copy',ROOT)
        s.sync()
        try:
            s.approve('copy',replaces=old)
        except ValueError:
            pass
        else:
            raise AssertionError('旧原文的副本不应作为新的确认')
        assert not s.card(old)['valid']
        steps.append(capture(s,old,'复制旧原件','多一份副本，仍然没有新确认',
            '另一份文件只有原来的那句话。展开两份原句的校验值，就能看到引文相同。复制文件不能解决刚才的疑问。',
            [quote(s,'copy'),quote(s,'base')],day='第 2 步 · 核对来源',extras=['未签入']))
        s.put('ruling','松湾展览社管理处正式确认，北馆普通展板在十七点停止收件。')
        s.sync()
        draft=s.draft('ruling',replaces=old)
        check=s.call('preview',draft)
        more=check['resolution']['additional_explanations_for']
        if more:
            draft['change_notes']={p:'已核对所列变化，本次以新收到的正式确认核实同一批次。' for p in more}
            check=s.call('preview',draft)
        assert check['approval_check']['ready_for_signature']
        assert not check['approval_check']['authority_verified']
        new=s.call('approve',decision=check['decision'],token=check['token'],
                   reviewer='模拟复核人')['card']['id']
        answer=s.ask()
        assert new!=old and s.card(old)['reason']=='replaced' and s.card(new)['valid']
        assert answer['knowledge']['id']==new
        assert [r['doc_id'] for r in answer['hits'] if r['origin']=='reviewed_evidence']==['ruling']
        steps.append(capture(s,new,'拿到新原件','仍是 17:00，依据已经换了',
            '这里假设复核人查明管理处有权确认，文件真实且涵盖这批展板。程序能核对新原句，发文权限仍须人来确认。现在查到的是新记录。',
            [quote(s,'ruling')],day='第 3 步 · 另立新判断',extras=['旧记录已被替代','多取一份原件','两次有效签署']))
        s.put('new','松湾展览社北馆普通展板自今日起收件截止改到十五点。')
        s.sync()
        assert not s.card(new)['valid'] and not s.card(old)['valid']
        steps.append(capture(s,new,'再有变化','这份新确认也会过期',
            '又来一条改到三点的通知。刚才确认的五点重新暂停，最早的记录也没有复活。下一次仍要核对依据。',
            [quote(s,'new'),quote(s,'ruling')],day='第 4 步 · 再查',extras=['两版均不可沿用']))
    return dict(name='补到新原件',short='重新取证',lead='原来的时间没变，还需要新依据吗？',
                intro='从一条未核实的消息开始，对照复制旧原件和拿到新确认的区别。',steps=steps)


def experiment(payload):
    params(payload, ('kind','text'), ('method',))
    kind=payload['kind']
    require(kind in ('query','notice'), '无效演示')
    text=clean(payload['text'],350)
    method=payload.get('method','lexical')
    require(method in ('lexical','local'),'未知排序方式')
    with sandbox() as s:
        k=s.start()
        old=quote(s,'base')
        if kind=='query':
            nav=s.call('trace',question=text,method=method)
            q=route(s.ask(text))
            row=record(s,k) if any(item['id']==k for item in nav['items']) else None
            return dict(kind=kind,text=text,check=q,match=row,classification=nav['status'],
                        state=s.card(k)['reason'])
        s.put('incoming',text)
        s.sync()
        queue=s.call('triage',targets=[k])
        item=queue['items'][0]
        diff=queue['changes'][0]
        phrases=[p for d in diff['changes'] for p in d['after']]
        reason=queue['reasons'][item['changes'][0]['signal']]
        return dict(kind=kind,text=text,check=route(s.ask()),old=old,phrases=phrases,
                    state=item['state'],reason=reason,visible=diff['visible'],note=diff['note'],
                    known_mistake=(kind,text)==EXAMPLES[6],
                    can_compare='irrelevant' in item['next_actions'],
                    explanation=next(iter(item['blocker_reasons'].values()),''))


def rooms():
    '''Only an extra old notice distinguishes the two otherwise identical updates.'''
    from lab import joint42 as j
    steps=[]
    def add(s,key,tab,title,why,docs,expect,day):
        state=s.card(key)
        result=s.ask(j.question,subject=j.name,scope=j.scope,topic=j.topic)
        check=route(result)
        observed=j.observe(s,key)
        assert state['valid']==check['shown']==observed['linked']==observed['old']==expect
        assert observed['status']==('reviewed' if expect else 'suspended')
        steps.append(dict(tab=tab,title=title,explanation=why,proof=[quote(s,doc) for doc in docs],
                          state=state['reason'],topic=state['topic'],valid=state['valid'],check=check,
                          decision=None,day=day,extras=[]))
    for counterpart in (False,True):
        with sandbox(domain='教学') as s:
            s.put('base',j.base)
            if not counterpart:
                s.put('policy',j.policy['policy'])
            s.sync()
            k=s.approve('base',subject=j.name,scope=j.scope,topic=j.topic,statement=j.old,aliases=[],
                        exceptions=j.neutral,reason='按当前服务说明核对所列对象和条件。')
            if not counterpart:
                add(s,k,'起初','五号教室可以免费预约',
                    '一份旧细则把三个教室联系起来。当时登记这条判断，只引用了会员说明。旧细则没有列在引文里。',
                    ['base','policy'],True,'旧记录与另一份细则')
                s.put('memo',j.a['memo'])
                s.sync()
                assert not j.review(s,k,True)['signed']
                add(s,k,'六号收费','只变了一间，系统就先停了',
                    '细则要求两间都收费。只收到六号的消息，系统还不能确认七号的情况。在这组设定里，拦得太早，算一次误停。',
                    ['base','policy','memo'],False,'先收到一份通知')
            else:
                s.put('memo',j.a['memo'])
                s.sync()
                assert j.review(s,k,True)['signed']
            s.put('note',j.b['note'])
            s.sync()
            signed=j.review(s,k,True)['signed']
            assert signed==counterpart
            if not counterpart:
                add(s,k,'七号也收费','这次确实不能再说免费',
                    '两份通知都没提五号。但按旧细则，五号也受影响。即使逐条勾选无关，问答也不再附上原来的免费判断。新收费结论仍需另行核对。',
                    ['base','policy','memo','note'],False,'两项条件都出现')
            else:
                add(s,k,'对照组','去掉旧细则，复核后仍能查到免费',
                    '另起一份资料，起初就没有那份联动细则。六号和七号的通知完全相同，逐份核对后，五号的原判断和出处仍然可查。没有模拟删除已经生效的文件。',
                    ['base','memo','note'],True,'另一组独立资料')
    return dict(name='三间教室的旧细则',short='跨文件核对',lead='六号和七号改收费，五号还能免费吗？',
                intro='同样两份新通知，对比有无另一份旧细则时，系统给出的不同结果。',steps=steps)


def arrival():
    """Three separate partitions. Same final files, different receipt histories."""
    from .onset42 import ANNOUNCE, DAY, NEW
    from .scenario42 import REVIEWER
    from vaks.common import IntegrityError
    from vaks.edition_history import UNCONFIRMED
    from vaks.indexing import index

    steps=[]
    final=None
    for variant in ('complete','redated','innocent'):
        with sandbox() as s:
            s.put('base',ROOT)
            s.put('office','后勤组给盆栽浇了水。')
            earlier=None
            if variant=='redated':
                s.put('notice',ANNOUNCE,valid_from='2026-12-01')
            if variant=='complete':
                s.sync()
            else:
                index(s.notes,s.run,space=s.domain,frozen=False)
                if variant=='redated':
                    earlier=quote(s,'notice')|dict(label='早期通知')
            s.put('notice',ANNOUNCE,valid_from=DAY)
            s.sync()
            shown={p.name:p.read_bytes() for p in s.notes.glob('*.md')}
            if final is not None and shown!=final:
                raise RuntimeError('历史对照的最终文件不一致')
            final=shown
            k=s.approve('base',since='2026-12-01')
            assert s.ask()['knowledge'].get('id')==k
            if variant=='complete':
                steps.append(capture(s,k,'生效前','现在仍按 17:00 收件',
                    '12 月 29 日，办公室已经收到次年 1 月 1 日生效的新通知。旧判断有原文，时间还没有到。',
                    [quote(s,'base'),quote(s,'notice')],decision=record(s,k),
                    day='完整记录 · 12 月 29 日',extras=['预告生效日　1 月 1 日']))
            with as_day(DAY):
                assert not s.card(k)['valid'] and not s.ask()['knowledge'].get('statement')
                try:
                    draft=s.draft('notice',statement=NEW,since=DAY,replaces=k)
                    v=s.call('preview',draft)
                    key=s.call('approve',decision=v['decision'],token=v['token'],reviewer=REVIEWER)['card']['id']
                except IntegrityError as exc:
                    if variant=='complete' or str(exc)!=UNCONFIRMED:
                        raise
                else:
                    packet=s.ask()
                    assert variant=='complete' and packet['knowledge'].get('id')==key
                    assert any(h.get('origin')=='reviewed_evidence' and h['text']==ANNOUNCE
                               for h in packet['hits'])
                    steps.append(capture(s,key,'到期核准','核对后改为 16:00',
                        '第一批目录已有同步记录，第二批才收到预告。核对新原件并签字后，普通提问能查到新判断和对应原句。',
                        [quote(s,'notice')],decision=record(s,key),day='完整记录 · 1 月 1 日'))
                    continue
                if variant=='redated':
                    assert earlier['sha']!=quote(s,'notice')['sha'] and earlier['excerpt']==quote(s,'notice')['excerpt']
                    steps.append(capture(s,k,'改过日期','同一句通知，不能证明是新决定',
                        '另起一组。早期目录里的通知早已生效，后来有人把日期改到 1 月 1 日。改期前只建过索引，没留下判断记录。系统核不清来历，拒绝更正。下方的早期版本由实验预先保留，日常问答读不到这份缺失记录。',
                        [earlier,quote(s,'notice')|dict(label='改期版')],day='改期组 · 1 月 1 日',
                        extras=['早期版　12 月 1 日','改期版　1 月 1 日','正文相同，整份文件不同']))
                else:
                    steps.append(capture(s,k,'误拒对照','只多过一条浇水记录，也会被拒',
                        '第三组里，第一批只有常规办法和浇水记录，旧通知确实不存在。但那一批只建了索引，缺少同步历史。系统仍拒绝更正。这次误拒单列为代价。',
                        [quote(s,'office'),quote(s,'notice')],day='无关记录组 · 1 月 1 日',extras=['旧判断也不会恢复']))
    return dict(name='旧通知换了日期',short='历史连续性',lead='1 月 1 日起，能改成 16:00 吗？',
                intro='三组最终文件完全相同。看一看，过去多了一条记录，或少记了一次同步，会怎样影响结果。',steps=steps)


def snapshot():
    return dict(stories=[retro(),conflict(),expiry(),signature(),renewal(),rooms(),arrival()],group=grouping(),
                examples=[experiment(dict(kind=kind,text=q)) for kind,q in EXAMPLES])

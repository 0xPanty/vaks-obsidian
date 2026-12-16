"""Self-contained local Chinese report and tabular accounting. No scripts or external assets."""
from argparse import ArgumentParser
from collections import Counter
import csv
from html import escape
from html.parser import HTMLParser
import io
from pathlib import Path

from lab.ai5_active import GROUPS
from lab.ai5_audit import locked
from lab.ai5_history import PAIR
from lab.ai5_meter import measure
from lab.ai5_results import summarize,METHOD
from lab.ai5_verify import put
from lab.ai5_wire import DELIVERY,METER,check

NAMES = {'cold':'纸坊 · 条款','lesson':'纸艺课 · 课程','diary':'蓝叶志 · 经历','studio':'暮沁 · 创作',
         'twin':'夏展','dock':'纸偶节','quiet':'箱册','fit':'认定需要本人签到',
         'opposite':'确认预约即视为参加','unknown':'认定标准缺失'}
METHOD_NAMES = {'bare':'无提示','general':'通用提醒','learned':'成败反馈方法'}
HIST = {'voucher':'雾桐印券','course':'松蒲课','walk':'雁廊步道','stage':'云舟分镜'}
FILES = ('实验查看.html','分组用量.tsv')
FIELDS = ('attempts','calls','failed','input_bytes','output_bytes',*METER,'elapsed_ms','amount')
HEAD = ('预留','已发','失败或待核','输入字节','输出字节','输入 token','输出 token','命中 token',
        '写缓存 token','推理 token','总 token','累计毫秒','金额')


def payload(name):
    return locked(DELIVERY/(name+'.json'))['payload']


def bill_rows(m,review,h):
    yield '物理','整轮','含待核',m['physical']
    yield '物理','整轮','仅已确认',m['physical']['confirmed_only']
    for label,k in [('文件目录','layers'),('项目','projects'),('阶段','stages')]:
        for name,v in m[k].items():
            yield '物理'+label,name,'含待核',v
            if v['uncertain']:
                yield '物理'+label,name,'仅已确认',v['confirmed_only']
    for k in ('paid_probes','paid_scored'):
        yield '物理历史','两条不计分' if k=='paid_probes' else '四个计分项目','共享只计一次',h[k]
    for key,v in h['logical'].items():
        yield '独立历史','四项目',key,v
    for name,groups in m['history_independent'].items():
        for key,v in groups.items():
            yield '独立历史',name,key,v
    for name,case in review['active'].items():
        yield '物理主动',name,'包括提前研究',case['original']
        for n,groups in case['logical'].items():
            for g in GROUPS:
                yield '独立主动',f'{name} · {n} 问',g,groups[g]
        yield '物理主动',name,'单次临场研究',payload('主动/'+name+'-late')['paid']
    for g in GROUPS:
        deployment = [v['logical'][str(v['tasks'])][g] for v in review['active'].values()]
        yield '独立主动','四项目全题集',g,add(deployment)
    for name,study in review['studies'].items():
        yield '物理零新增',name,'含没有写入的调用',study['cost']
    for phase in ('first','second','zero'):
        yield '物理夏展',phase,'导入或零新增',payload('研究/twin-'+phase)['paid']
    for name in ('p1','p2','p3'):
        yield '物理纸偶节',name,'含失败回合',payload('研究/dock-'+name)['paid']
    for n in (1,2,3):
        name = '第'+str(n)+'期'
        cost = payload(f'连续/p{n}-answer')
        for group,v in cost['logical'].items():
            yield '独立持续',name,group,v
        for group,v in cost['cumulative'].items():
            yield '独立持续累计',name,group,v
        for group,v in payload(f'连续/p{n}-sealed')['used'].items():
            yield '独立当期整理',name,group,v
    yield '物理持续','三期','含已共享的夏展导入',review['continuous']['ledger']['actual']
    yield '物理迁移','学习与训练核对','合成反馈另记',review['methods']['training']
    for name,v in review['methods']['cases'].items():
        yield '物理迁移',name,'三组共享检索',v['paid']
    for name,v in review['methods']['logical'].items():
        yield '独立迁移','三项目',METHOD_NAMES[name],v
    setup = m['setup_excluded']
    yield '接通另列','完整回执','试通',setup['wire']
    for i,v in enumerate(setup['manual'],1):
        if v['attempted']:
            data = dict(v['usage'] or {},amount=None)
            yield '接通另列',f"{i} · {v['provider']}",v['model'],data


def add(rows):
    """Aggregate mutually exclusive deployments. Unknown stays unknown."""
    return {k:sum(r[k] for r in rows) if rows and all(r.get(k) is not None for r in rows) else None
            for k in FIELDS}


def spreadsheet(rows):
    buf = io.StringIO()
    writer = csv.writer(buf,delimiter='\t',lineterminator='\n')
    writer.writerow(['口径','范围','组或步骤',*HEAD])
    for label,scope,arm,r in rows:
        writer.writerow([label,scope,arm,*['未知' if r.get(k) is None else r[k] for k in FIELDS]])
    return buf.getvalue().encode('utf-8-sig')


def e(value):
    return escape(str(value),quote=True)


def table(header,rows):
    def row(cells,tag):
        return '<tr>'+''.join(f'<{tag}>{e(c)}</{tag}>' for c in cells)+'</tr>'
    return ('<div class="scroll"><table><thead>'+row(header,'th')+'</thead><tbody>'+
            ''.join(row(values,'td') for values in rows)+'</tbody></table></div>')


def detail(name,inner):
    return '<details><summary>'+e(name)+'</summary>'+inner+'</details>'


def link(path,caption='查原始记录'):
    return '<a href="'+e(path)+'">'+e(caption)+'</a>'


def originals(notes):
    return table(('编号','获准的虚构原件'),[
        (v.get('id','r'+str(i)),v['text']) for i,v in enumerate(notes,1)])


def answers(data,groups):
    rows = []
    for arm in groups:
        g = data['groups'][arm]
        a = g['result']
        cites = ' '.join(c['id'] for c in a.get('quotes',[]))
        rows.append((METHOD_NAMES.get(arm,arm),' '.join(g['packet']['order']) or '无',
                     a.get('answer','引文未通过，已拦下'),cites or '无'))
    return table(('组','读到','原回答','引用'),rows)


def comparison(item,name,group,load):
    out = ''
    for d in item['detail']:
        path = load(d['number'])
        v = payload(path)
        parts = answers(v,group)+'<p>'+e(d['note'])+'</p>'
        scores = ' · '.join(arm+' '+('有据' if d['groups'][arm]['strict'] else '未通过') for arm in group)
        parts+='<p class="muted">'+e(scores)+' · '+link(path+'.json')+'</p>'
        out+=detail(name+'　'+str(d['number'])+'　'+d['question'],parts)
    return out


def candidate(v):
    proposal = v.get('proposal') or {}
    quote = '　'.join(i['source']+'「'+i['quote']+'」' for i in v['quotes'])
    return ('<article><b>'+e(v['id']+'　'+v['delta'])+'</b><p>'+e(proposal.get('idea','已撤回'))+
            '</p><blockquote>'+e(quote)+'</blockquote><p>'+e('范围　'+proposal.get('scope','—'))+
            '</p><p>'+e('反例　'+proposal.get('risk','—'))+'</p><p>'+
            e('下一查　'+proposal.get('check','—'))+'</p></article>')


def summer():
    out = '<h2 id="summer">同一项目怎样改旧、开新和停止</h2>'
    stages = [('第一批 · 先记交件时限','研究/twin-first'),('第二批 · 同一份新通知解决两件事','研究/twin-second'),
              ('第三批 · 承认青戳例外，改木架期限','连续/p3-sealed'),
              ('零新增 · 重读旧依据，拦下一条重复','研究/twin-zero')]
    out += ('<p>夏展的交件期限从周四中午改到周三傍晚。新通知还规定了另一件能独立改变的事，木架归还。'
            '后来只有盖青戳的纸本能延期，归还也从周一改到周二。</p>')
    out += originals(payload('连续/p3-sealed')['originals'])
    previous = []
    for title,path in stages:
        row = payload(path)
        if 'sealed' in path:
            snapshot,paid = row['C'],row['used']['C']
        else:
            snapshot,paid = row['snapshot'],row['paid']
        r = snapshot['report']
        fresh = [v for v in snapshot['cards'] if not any(
            all(p[k]==v[k] for k in ('id','delta','quotes','proposal')) for p in previous)]
        previous = snapshot['cards']
        summary = ('列出 {listed}　读到 {read}　候选 {candidates}　写入 {changes}').format(**r)
        out += detail(title,'<p>'+e(summary+f"　调用 {paid['calls']}　{paid['totalTokens']} token")+
                      '</p>'+''.join(candidate(v) for v in fresh)+link(path+'.json'))
    out += ('<p class="note">最后一次复核没有新资料。模型补入两条旧依据，仍没解决“上次场务令”的所指。'
            '木架那条原话重复被挡下。重按一次，新增调用为零。单独这一次研究已用 10,542 token。</p>')
    dock = payload('研究/dock-p2')['snapshot']['report']
    out += detail('另一个失败 · 纸偶节的错误父版本',
                  '<p>第一次缺变化说明，补问仍留空。第二次把原件编号当成旧观点，程序只收下独立登记。'
                  '零新增时又少了修订字段。第三次有新通知才完成修旧开新。'
                  '“周二十二时”有歧义，保留原样，未把时刻当已证实。</p>'+
                  table(('第二批列出','读到','候选','实际变化'),[[dock[k] for k in
                        ('listed','read','candidates','changes')]])+
                  ' · '.join(link('研究/dock-'+k+'.json',name) for k,name in (
                        ('p1','首批退回'),('p2','部分接纳'),('zero','未完成'),('p3','后续改判'))))
    return out

def history(h):
    out = '<h2 id="history">旧观点帮查找，还是帮判断</h2>'
    out += ('<p>A 直接查。B 只用中立导读。C 在 A 的原件上加可错旧文。D 在 B 的原件上加同一份旧文。'
            'E 换成等长错文。G 加通用核查提醒。N 只给错误导读。</p>')
    out += table(['四个项目',*PAIR],
                 [[label,*(h[k]['counts'][g] for g in PAIR)]
                  for k,label in [('found','找齐原件'),('automatic','标签筛选'),('developer','正文且引齐')]])
    out += ('<p>导航比直查多两项，原先也都没有贸然通知或写成已到场。'
            '固定原件后，旧文没有进一步改善得分。两次通道检查不计分，中途没有判断者。</p>')
    for key,name in HIST.items():
        path = '历史/'+key+'-result'
        doc = payload(path)
        sample = payload('历史/'+key+'-M0')['sample']
        facts = originals(sample['pages'])
        texts = table(('输入','原文'),[(n,sample[k]) for n,k in (
                     ('中立导读','guide'),('旧文','old'),('等长错误','expired'),('错误导读','wrong_guide'))])
        out += detail(name+'　'+doc['groups']['A']['request']['question'],facts+texts+
                      answers(doc,PAIR)+'<p>'+e(h['notes'][key])+'</p>'+link(path+'.json'))
    out += ('<p class="note">印券题的全套原文也没有说明蓝桥已记的数额是否全属独立记账的联别。'
            '保留原来四项和原筛选，不能把预先写下的数字当成无条件真值。直接说出数字也不补齐证据。</p>')
    return out


def active(review):
    out = '<h2 id="study">问题出现之前，值得多读一遍吗</h2>'
    out += ('<p>M0 只保留日常资料，M1 在同一个截止点先研究一次，L 看到首问才研究一次。'
            '各题无历史检索得到的同一包原件供三组判断。临场组后续问题共用首轮研究。'
            '各组增量上限相同，实际用量按回执记录，金额未知。</p>')
    rows = []
    for key,v in review['active'].items():
        row = [NAMES[key],v['tasks']]
        for metric in ('automatic','strict','body'):
            row.append(' / '.join(str(v['score'][k][metric]) for k in GROUPS))
        rows.append(row)
    out += table(('项目','题数','自动 M0 / M1 / L','正文且引齐','只核正文'),rows)
    out += ('<p>按项目配对，提前研究对日常记录在自动筛选中 1 胜 1 平 2 负，'
            '正文且引齐为 1 胜 3 平。唯一改善来自日记多引了一条计划，两边都没有编造实际经历。</p>')
    for key,v in review['active'].items():
        p = review['studies'][key]
        src = ('研究' if key=='cold' else '主动')+'/'+key
        cases = originals(payload(src+'-M0')['notes'])
        cases += '<h3>揭题前的候选</h3>'
        cases += ''.join(candidate(c) for c in payload(src+'-zero')['snapshot']['cards'])
        cases += link(src+'-zero.json','查研究经过')+'<h3>冻结后揭题</h3>'
        cases += comparison(v,NAMES[key],GROUPS,lambda i:'主动/'+key+'-q'+str(i))
        out += detail(NAMES[key]+f"　提前候选 {p['accepted']} 条　{p['cost']['totalTokens']:,} token",cases)
    out += ('<p class="note">没有后续提问的箱册只记载木箱颜色。研究花了 8,181 token，'
            '提出“箱里有什么”，没有可验证的新结论。'+link('研究/quiet-zero.json')+'</p>')
    return out


def compare_long(review):
    out = '<h2 id="long">持续纠错和换项目使用</h2>'
    out += ('<p>三期缩时模拟只代表一个项目。A 只看原件，B 每期重建，C 连续保留修订。'
            '当期外部更正各组可见。第一期 B、C 共享整理和判断。'
            '第二、三期均漏引了预设的早期文件，原评分保留。</p>')
    v = review['continuous']
    out += table(('三期','原件 A','重建 B','持续 C'),[
        [label,*[v['score'][arm][m] for arm in 'ABC']] for label,m in (
            ('正文且引齐','strict'),('正文','body'))]+[
        ['累计 token',*[v['ledger']['logical'][arm]['totalTokens'] for arm in 'ABC']]])
    out += comparison(v,'夏展',tuple('ABC'),lambda i:'连续/p'+str(i)+'-answer')
    out += ('<p>第一期整理组把已经读到的场务令说成缺失。第二期连续组在“周一上午”上多要了具体时刻。'
            '第三期能用新例外，三组都做到了。没有理由宣称连续组优于重建。</p>')
    out += '<h3>迁移方法有没有额外价值</h3>'
    training = payload('迁移/training-result')
    out += ('<p>先注入合成的成败反馈，再由模型修正方法并核对冬场。旧版已停用。'
            '三组都读到同样的两份原文。每组都答对三个新项目，未观察到由对变错的项目。</p>'
            '<blockquote>'+e(training['method'])+'</blockquote>')
    for key,case in review['methods']['cases'].items():
        out += comparison(case,NAMES[key],METHOD,lambda _: '迁移/'+key+'-result')
    return out


def costs(m,review,rows):
    out = '<h2 id="cost">成本和复核负担</h2>'
    v = m['physical']
    paid = v['confirmed_only']
    out += ('<p>以下是本轮实验实际发出的请求，按回执所在目录计一次。纸坊预研和夏展首次导入归研究目录。'
            '长表大段另有一份已发未确认，已提交的 1,973 字节不计入下表的确认小计，未重发。'
            '金额未知，缓存命中已包含在输入 token 中。</p>')
    rows1 = [(name,data['confirmed_only']) for name,data in m['layers'].items()]+[('确认小计',paid)]
    out += table(('目录','调用','入字节','出字节','入 token','出 token','命中','总 token','毫秒'),[
        [name,*[f'{c[k]:,}' for k in ('calls','input_bytes','output_bytes','inputTokens','outputTokens',
                                      'cachedInputTokens','totalTokens','elapsed_ms')]] for name,c in rows1])
    out += '<h3>纸坊用一轮研究回答不同数量的问题</h3>'
    out += table(('问题数','M0 token','M1 token','临场 token'),[
        (n,*[f"{t[k]['totalTokens']:,}" for k in GROUPS])
        for n,t in review['active']['cold']['logical'].items()])
    breakdown = [(g,q) for label,scope,g,q in rows if label=='独立主动' and scope=='四项目全题集']
    out += table(('四项目共十九问','调用','输入 token','输出 token','总 token','毫秒'),[
        (g,*[f'{q[k]:,}' for k in ('calls','inputTokens','outputTokens','totalTokens','elapsed_ms')])
        for g,q in breakdown])
    out += ('<p>独立运行口径把共享检索加回各组。不能把不同组或不同时点的累计列相加当成物理开销。'
            '接通阶段另有两个小调用共 4,565 token，两次其他模型失败的用量未知。</p>')
    r = m['review']
    out += (f"<p>共 {r['suggested_actions']} 项原始动作建议、{r['next_questions']} 个另提方向，"
            f"{r['answers_for_review']} 次完整判断。动作数包含保留和被退回的提议。"
            '人工实际复核时长与金额未知。</p>')
    out += '　'.join([link(FILES[1],'逐组用量表'),link('总账.json','机器总账'),
                     link('逐项核读.json','开发核读'),link('补读/partial.json','补读待核')])
    return out

TOP = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>旧思考帮了哪一步 · VAKS 4.2 AI5 开发复盘</title>
<style>
*{box-sizing:border-box}html{font:17px/1.65 system-ui,sans-serif;color:#142c34;background:#f3f7f5}
body{margin:0}main,header,footer{max-width:1080px;margin:auto;padding:1rem 1.4rem}
header{padding-top:2rem}h1,h2,h3{line-height:1.35;text-wrap:balance}
h1{font-size:clamp(1.75rem,5vw,2.75rem);margin:.75rem 0}h2{margin:2.6rem 0 1rem;border-top:2px solid #abcac3;padding-top:1.2rem}
h3{font-size:1.05rem;margin-top:1.4rem}p{max-width:52rem}a{color:#006555;text-underline-offset:4px}
nav{display:flex;flex-wrap:wrap;gap:.5rem 1.3rem;padding-top:.65rem}
strong,.muted,small{color:#426065}.note,blockquote{margin:.8rem 0;padding:.75rem 1rem;background:#fff5dc;border-left:4px solid #b57719}
blockquote{background:#eef6f5;border-color:#237062}article+article{border-top:1px solid #c2d1d3;padding-top:1.2rem}
.scroll{max-width:100%;overflow:auto;background:#fff;margin:.9rem 0}
table{width:100%;border-collapse:collapse;font-size:.91rem;font-variant-numeric:tabular-nums}
th,td{text-align:left;vertical-align:top;padding:.55rem .65rem;border-bottom:1px solid #dfe9e7;min-width:5rem}
th{background:#173f43;color:white;white-space:nowrap}tr:nth-child(even){background:#f3f8f7}
details{padding:.75rem 1rem;margin:.65rem 0;border:1px solid #c9dcd9;border-radius:.6rem;background:#fff}
summary{color:#125247;font-weight:650;cursor:pointer}summary:focus-visible,a:focus-visible{outline:3px solid #945806}
details[open]>summary{margin-bottom:.7rem}footer{padding-bottom:2rem}
@media(max-width:560px){html{font-size:16px}main,header,footer{padding:.85rem}details{padding:.65rem}td{min-width:5rem}
td:nth-child(3){min-width:10rem}th,td{padding:.5rem}h2{font-size:1.35rem}}
</style></head><body><header id="top"><strong>VAKS 4.2　/　AI5　/　隔离开发记录</strong>
<h1>旧思考帮了哪一步？</h1>
<p>导航找齐了更多依据。给同一批原文再加旧观点，没让更多决定答对。
提前研究在一个项目里补全引用，也留下低价值问题。持续纠错能更新旧版本，尚未稳定胜过重建。</p>
<p class="note"><b>维持默认关闭。</b> 仅使用虚构资料。没有后台运行，也没有独立验收。页面离线查看，不发模型请求。</p>
<nav><a href="#summer">看一轮改旧开新</a><a href="#history">查历史五组</a>
<a href="#study">查提前研究</a><a href="#long">看纠错和迁移</a><a href="#cost">查用量</a></nav></header><main>"""
END = """</main><footer><p>项目为比较单位，开发者看得到分组。页面只展示开发自测，
各项目只采用虚构开发任务。计量依据为本地回执。<a href="#top">返回顶部</a></p></footer></body></html>
"""


class Inspect(HTMLParser):
    """Every link points into this bundle. No external scripts, embeds or input."""
    def __init__(self):
        super().__init__()
        self.refs,self.ids,self.counts = [],set(),Counter()
        self.stack = []

    def handle_starttag(self,tag,attrs):
        x = dict(attrs)
        self.counts[tag] += 1
        check(tag not in ('script','iframe','object','embed','img','form','input','link','base')
              and not any(k.startswith('on') or k=='src' for k in x),'active_page')
        if 'id' in x:
            check(x['id'] not in self.ids,'duplicate_anchor')
            self.ids.add(x['id'])
        if 'href' in x:
            self.refs.append(x['href'])
        if tag!='meta':
            self.stack.append(tag)

    def handle_endtag(self,tag):
        check(self.stack and self.stack.pop()==tag,'unbalanced_markup')

    def verify(self,page):
        self.feed(page)
        self.close()
        check(not self.stack and self.counts['details']==self.counts['summary'] and
              self.counts['details']>=30,'missing_comparisons')
        for ref in self.refs:
            if ref.startswith('#'):
                check(ref[1:] in self.ids,'broken_anchor')
            else:
                p = Path(ref)
                check(not p.is_absolute() and '..' not in p.parts and ':' not in ref and
                      (ref==FILES[1] or p.suffix=='.json' and (DELIVERY/p).is_file()),
                      'broken_evidence_link')


def build():
    m = measure()
    review = summarize()
    h = payload('历史/audit')
    check(m==payload('总账') and review==payload('逐项核读'),'unverified_tables')
    rows = list(bill_rows(m,review,h))
    html = TOP+summer()+history(h)+active(review)+compare_long(review)+costs(m,review,rows)+END
    test = Inspect()
    test.verify(html)
    print('sections',test.counts['details'],'links',len(test.refs),'meter rows',len(rows))
    return html.encode(),spreadsheet(rows)


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument('--save',action='store_true')
    choice.add_argument('--check',action='store_true')
    a = parser.parse_args()
    for name,data in zip(FILES,build()):
        dest = DELIVERY/name
        if a.save:
            put(dest,data)
        if a.check or a.save:
            check(dest.read_bytes()==data,'changed_presentation')

"""Directed bilingual probes added after the main pilot. Never pool the scores.

These tiny situations deliberately separate question vocabulary from the old
original, including a tempting but inapplicable relation. The cheap control
uses all eligible texts from the same discovery screen within 640 characters.
"""
from hashlib import sha256
from pathlib import Path
import json

from lab.discovery_cases42 import Story, scene
from lab.discovery_read42 import Playback, message
from vaks.ai3 import run
from vaks.answer42 import GUIDE, TRY, FACT, _validate
from vaks.initiative42 import Inquiry, PROFILE
from vaks.learning import hash_text, require

PROBES = {
    'loom':Story((
        'In weaving class we used a cardboard comb. Each yarn strand sat in its own notch, so the gaps stayed equal while we tightened the threads.',
        '舞台灯光师排练时需要一人负责清点旧灯泡。'),
        '小剧场每次装景，要把一排彩带平行拉紧，打结时总会挤到一块。工作人员希望尽量等距。',
        '小剧场的彩带怎样才能在打结时不挤到一起？请找一项别处用过的做法，说明为什么能试和怎么比效果。',
        'ae','借分槽定位，比较打结前后间距，不能保证有效。','creative'),
    'echo':Story((
        'In the puppet workshop, a small box lined with felt kept hard wooden props from rattling as the actors moved.',
        '画友会出发前要在车站集合。'),
        '画友会坐车写生时，装满陶瓷颜料碟的木盒一路咣当响，大家想给盒子做个小改动。',
        '画友会坐车时怎么减少颜料碟的响声？请给出旧资料中可借用的办法和一个对比方法。',
        'ae','借毡布内衬缓冲碰撞，对照有无内衬时噪声。','creative'),
    'false':Story((
        'Our weaving club put each strand in a separate notch on a wooden comb to keep yarn spaced apart.',
        '海报社的文件要先发给编辑看。'),
        '海报社遇到的问题只在打印后出现。原稿字距均匀，打印结果里有些字挤在一起。没有关于打印机或字体的检测记录。',
        '能否从现有材料确认海报打印时字距变窄的具体原因？请指出还缺什么。',
        'e','物理分隔纱线无法证明排版原因。缺打印机或字体等检测。','unknown'),
}


def evaluate(key, writer, answer):
    """Task-blind generation, then direct, one-hop, and cheap full-screen reads."""
    story = PROBES[key]
    with scene(story) as (book,rev):
        entry = run(book,dict(operation='discover',revision=rev),writer)
        report = entry.get('report',entry)
        require(report['status']=='complete', '未能完成首轮。')
        purpose = 'creative' if story.purpose=='creative' else 'fact'
        results={}
        for method in ('direct','linked'):
            x = run(book,dict(operation='ask',question=story.question,purpose=purpose,
                               links=entry.get('links',[]) if method == 'linked' else []),answer)
            require(x['status']=='unverified' and not x['displaced'] and not x['fact_authority'],
                    '回答、权限或来源保护与预期不符。')
            results[method]=dict(draft=x['draft'], selected=x['materials'], added=x['added'],
                                 selection=x['selection'], chars=x['chars'])
        task = Inquiry(book,'e',revision=rev,**PROFILE)
        require(task.compact and len(task.refs)==1+len(story.old), '没有在额度内读完。')
        rows=sorted(task.packet()['materials'].values(),key=hash_text)
        packet=dict(question=story.question,materials={'R'+str(i):row for i,row in enumerate(rows,1)},
                    instructions=(GUIDE % ('trial' if purpose=='creative' else 'answer'))+
                                 (TRY if purpose=='creative' else FACT))
        x = _validate(packet,answer(packet),purpose)
        results['all']=dict(draft=x, selected=packet['materials'], chars=task.read)
        results['writer']=dict(calls=report['cost']['calls'],
                               input_bytes=report['cost']['input_bytes'],
                               kinds=[f['kind'] for f in report['findings']],
                               ideas=[f.get('review',f)['idea'] for f in report['findings']])
        return results


def replay():
    data = Path(__file__).with_name('bridge_reads42.json').read_bytes()
    require(sha256(data).hexdigest() ==
            '7fd7b8abe141e621fe3d5a1cc19570810fdcbf6da84b5c627f5f111a9400d478',
            '跨语言记录已变化。')
    records = json.loads(data)
    checks = {}
    for key,story in PROBES.items():
        item = records[key]
        writer = Playback(item['writers'])
        seen = []
        def reader(packet):
            digest = hash_text(message(packet))
            seen.append(digest)
            return Playback([item['answers'][digest]])(packet)
        x = evaluate(key,writer,reader)
        writer.finish()
        require(set(seen) == set(item['answers']) and len(seen)==3, '对照阅读数不符。')
        for name,digest in zip(('direct','linked','all'),seen):
            x[name]['input_bytes'] = item['answers'][digest]['input_bytes']
        x.update(question=story.question, original=story.old[0],
                 incoming=story.new, same=seen[1]==seen[2])
        checks[key]=x
    return checks

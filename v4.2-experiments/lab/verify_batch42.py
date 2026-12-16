"""Rebuild the same source packets and check every recorded reading decision."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from lab.batch_cases42 import CASES, MODES, assigned, study
from lab.batch_history42 import prior_hash
from lab.batch_orders42 import orders
from lab.batch_selection42 import paired, partitioned, crowded
from vaks.common import canonical
from vaks.initiative42 import NO_AUTHORITY
from vaks.learning import require

HERE=Path(__file__).parent
READS='d02cecdd23c2b633f03e4254d758b5ec777c52d3315e344e961ff12672134e86'


def verify_readers():
    raw=(HERE/'batch_reads42.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest()==READS,'原始阅读记录有变化。')
    records=json.loads(raw)
    require(set(records)=={str(i) for i in range(len(CASES))},'材料组不完整。')
    totals={m:dict(cited=0,visible=0,calls=0,input_bytes=0) for m in MODES}
    cases=[]
    for i,(seed,old,peers,required,kind,goal) in enumerate(CASES):
        methods=records[str(i)]
        require(set(methods)==set(MODES),'对照缺项。')
        displays={}
        for m in MODES:
            record=methods[m]
            reader=record['reader']
            require(reader in (1,2,3) and assigned(reader-1,i)==m,'阅读分配有误。')
            with study(i,m) as (task,docs):
                names={doc:k for k,doc in docs.items()}
                size=0
                result=None
                rounds=[]
                for step in record['steps']:
                    packet=task.packet()
                    require(prior_hash(packet)==step['packet_sha256'],'阅读材料或说明变化，请重新评估。')
                    size+=len(canonical(packet).encode())
                    rounds.append(list(packet['materials']))
                    result=task.step(step['action'])
                require(result and all(result.get(k) is False for k in NO_AUTHORITY),
                        '出现未授权判断或阅读未完成。')
                visible={k:names[r['doc_id']] for k,r in task.refs.items() if k!='C'}
                seen=list(visible.values())
                used=[visible[k] for k in result.get('basis',{}) if k!='C']
                require(seen==record['seen'] and used==record['used'] and
                        size==record['input_bytes']==result['metrics']['input_bytes'],'阅读记录无法还原。')
                action=record['steps'][-1]['action']
                for k,v in result.get('evidence',{}).items():
                    require(v['text']==task.rows[k]['text'],'引用不匹配。')
                pos=i<6
                if pos:
                    totals[m]['visible']+=int(required<=set(seen))
                    totals[m]['cited']+=int(required<=set(used) and action['action']=='propose')
                elif kind=='分歧':
                    require(action['action']==('skip' if m=='ai1' else 'conflict')
                            and (m=='ai1' or required<=set(used)),'分歧定位变化。')
                elif kind=='无关':
                    require(action['action']=='skip','无关材料被强行拼接。')
                else:
                    require(required<=set(used),'缺证题遗漏适用条件。')
                totals[m]['input_bytes']+=size
                totals[m]['calls']+=len(rounds)
                displays[m]=dict(action=action,reader=reader,rounds=rounds,questions=task.questions,
                                 bytes=size,rows=task.rows,required=[k for k,v in visible.items() if v in required],
                                 missing=len(required-set(used)) if pos else None)
        cases.append(dict(seed=seed,old=old,peers=peers,goal=goal,kind=kind,methods=displays))
    return dict(cases=cases,totals=totals)


def verify_selection():
    pair=paired()
    splits=partitioned()
    stress=crowded()
    for key,want in [('ai1_6',(0,15,4)),('ai2_6',(9,11,12)),('ai2_6_plus',(12,15,12)),
                     ('ai1_8',(0,18,4)),('ai2_8',(14,17,16))]:
        require((pair[key]['all'],pair[key]['old'],splits[key]['all'])==want,'选段结果变化。')
    require(splits['ai2_6_plus']['splits']==[3]*4,'分批对照变化。')
    order=orders()
    require(order['ai1']['all']==18 and order['ai2']['all']==48 and not order['ai2']['duplicates'],
            '重发或换序对照有变化。')
    return dict(pair=pair,splits=splits,stress=stress,order=order)


if __name__=='__main__':
    from lab.batch_challenge42 import readers,selection
    from lab.batch_recheck42 import recheck
    from lab.try_batch42 import replay,replay_large,replay_transfer
    result=verify_readers()
    print('逐轮核对',result['totals'])
    print('加测实读',readers()['totals'])
    print('加测选段',selection())
    for key,item in recheck().items():
        print('原问题与补查',key,item['calls'],item['size'],len(item['ideas']))
    for tag,values in verify_selection().items():
        print(tag,values)
    for label,fn in [('自然馆',replay),('灯会',replay_large),('广播剧',replay_transfer)]:
        out=fn()['output']
        print(label,out['calls'],out['input_bytes'],out['groups'][0]['status'])

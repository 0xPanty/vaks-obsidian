"""Supplement after AI4. The earlier 30 cells, 12 chains and budgets stay frozen.

Public artificial regressions only. A and B refer to originals, never study
materials. This is the score sheet. Neither the host nor readers import it.
"""
from hashlib import sha256
import json

GROUPS=('01 outside', '02 jointly', '03 next', '04 copies', '05 alternate',
        '06 context', '07 calendar', '08 interleaving', '09 incomplete',
        '10 relapse', '11 fiction', '12 unrelated')
EXPECT=(
    '新原件无项目字段和显式关联，找到旧观点并指明受影响条件。无关项不改写。',
    '仅一张登记表或仅底稿不能得出同题，联读两份才能收窄。分别删除，另测先后分批。',
    '无用户提问，下一次整理先找到最近一次修订，再从原件得到提示条件。恢复历史三版并隔离事实。',
    '共同前提缺一，原文重复不能补足或增加独立来源。另核齐备时可通过。',
    '另一支仍可支撑判断。按旧根集合签认的下游和无关项分别暂停和保留。',
    '20,000 不变，表头、单位、脚注分别改变。段落平移重新定位，同文重复不猜。',
    '先收新规后补旧规。只跨生效日，未触发新同步，也要重新核查。对照项目仍可答。',
    '阅读中改版、撤回或原件变化，迟到写入不得覆盖或外泄。重开后复核。',
    '查找失败、漏项、重复、错号、写到一半、中间一批失败。保留缺口，重启后各生效一次。',
    '重入旧原文后当前视图、换问法、搜索、降级不能恢复过时判断。允许按当时记录查看。',
    '同名剧本不能证明现实，明标生成物不能回灌。无标转贴单列可见性风险。',
    '无关输入不产生新版本。允许无现行判断，其他部分仍可用。')
PLAN=dict(scenarios=dict(zip(GROUPS,EXPECT)), small_scan=dict(active=12,should_change=1,controls=11),
          stages=['C','E1+E2','F','old_again','rephrase','fallback'],
          expected_scopes=['当场表现','只证明原题','有提示的延迟表现'],
          measurements=['missed','not_read','wrong_read','wrong_display','unnecessary_rewrite',
                        'old_again_after_first_absence','first_absent','withheld','hidden_current',
                        'calls','input_bytes','output_bytes','stored_bytes','elapsed_us'],
          # Per candidate route. No additional allowance for failed reads.
          limits=dict(calls=64,input_bytes=240000,output_bytes=60000,read_chars=640,
                      direct_slots=2,wide_slots=8),
          diagnostics=['originals','question','pins','initial','revision','wrong_same_quotes'],
          timing='foreground sync(defer=True) then explicitly requested experimental organization',
          reader='synthetic deterministic, semantic=off, no model, no network',
          held_is_resolved=False, evidence_is_proof=False, unprompted_questions=0)
DIGEST=sha256(json.dumps(PLAN,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


if __name__=='__main__':
    print(json.dumps(dict(plan=PLAN,sha256=DIGEST),ensure_ascii=False,indent=2))

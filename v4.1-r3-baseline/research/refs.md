# VAKS 3 设计复核与上游依据

2026 年 12 月 13 日 · 独立源码复核 · [固定提交与文件指纹](sources.json)

**经验可以告诉下一次该怎么查。只有本次仍适用的原始证据才能支持答案。** 值得保留的区分有三组。第一组是原始经历、可检验的说法与可复用的方法。第二组是事实适用时间与系统获知时间。第三组是出现过、用过和实际有效。下面把这些区别落到可追溯的代码与验收条件。

本页记录静态核对及建议。未执行上游服务、复现论文或读取 VAKS 新题，未对本机实现和效果作通过认定。下表星数来自同次 GitHub API 快照，仅作选材背景。后三个仓库用作论文对应实现，星数与前三个工程项目分开看。许可指各项目根目录文件，不代替第三方依赖、模型或数据集的单独条款。只列链接和机制，未复制源码或权重。

| 上游 | 固定提交 | GitHub 星数 | 根许可 |
|---|---|---:|---|
| Hindsight | [fe2a6ddba4](https://github.com/hindsightai/hindsight/commit/fe2a6ddba4b05af7a0acced50cc207bcc97ec001) | 72,414 | [MIT](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/LICENSE#L1-L21) |
| Graphiti | [d34b01a4c3](https://github.com/getzep/graphiti/commit/d34b01a4c3931ee320ced9ac72756075f970d3d1) | 33,518 | [Apache-2.0](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/LICENSE#L1-L18) |
| Hermes Agent | [fc72336501](https://github.com/NousResearch/hermes-agent/commit/fc72336501d5b7db330bf984ef57c306ae43b944) | 271,468 | [MIT，另附第三方凭证限制](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/LICENSE#L1-L32) |
| PlugMem | [3b2ce75257](https://github.com/TIMAN-group/PlugMem/commit/3b2ce75257d40bca8fac3f78e54e22ea41d92529) | 313 | [Apache-2.0](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/LICENSE#L1-L18) |
| ReasoningBank | [ed80611788](https://github.com/google-research/reasoning-bank/commit/ed80611788292ea739f1effd31f16c53823b8a0d) | 655 | [Apache-2.0](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/LICENSE#L1-L18) |
| Reflexion | [218cf0ef1d](https://github.com/noahshinn/reflexion/commit/218cf0ef1df84b05ce379dd4a8e47f17766733a0) | 3,469 | [MIT](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/LICENSE#L1-L21) |

## 1. PlugMem 把事实和方法分开管，检索时再决定用哪一种

[论文表 6–8](https://arxiv.org/pdf/2603.03296#page=9) · [微软研究院论文页](https://www.microsoft.com/en-us/research/publication/plugmem-a-task-agnostic-plugin-memory-module-for-llm-agents/) · [ICML 2026 目录](https://icml.cc/Downloads/2026)

- **保留原始经历。** 论文从经历中提炼命题与做法。项目另设经历、事实、方法三种调用模式。[模式与规划](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/plugmem/core/memory_graph.py#L1008-L1052) 将选模式和生成检索计划拆开，即便手动选定模式也会根据目标、子目标、状态和观察规划。[测试](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/tests/test_retrieve_mode.py#L65-L84) 检查这两步的调用次数。绑死为“有记忆就直接回答”会丢掉当前任务的核对步骤。
- **先筛资格再截断。** [事实候选](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/plugmem/core/memory_graph.py#L686-L699) 先排除不活跃和不符合约束的条目，再做相似度排序。[方法候选](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/plugmem/core/memory_graph.py#L916-L956) 先找子目标，再按来源和置信元数据过滤，结合相关性、回报与新近程度评分。[筛选测试](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/tests/test_api_source_confidence.py#L191-L235) 涵盖阈值边界、来源和组合约束。VAKS 应先按资料库、项目、客户、版本和撤销状态筛选，防止一堆失效高分项挤掉可用依据。
- **允许零写入。** [当前编程助手的候选提示](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/plugmem/inference/promotion.py#L29-L58) 从明确纠正或一次失败后的成功中选取内容，遇到临时指令、歧义和小笔误可以跳过。[解析](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/plugmem/inference/promotion.py#L124-L146) 和 [接口测试](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/tests/test_api_source_confidence.py#L13-L85) 核对字段和范围。这里的分值来自提示词约定，未校准成“真实概率”。这是当前仓库的扩展机制，不能归为论文验证过的阈值。
- **有一处不宜沿用。** [方法综合提示](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/plugmem/prompts/reasoning.py#L50-L73) 在信息不足或冲突时仍要求给出最可能的信息。VAKS 的可信事实只能继续核对或保留未决状态。原文完整、推断合理、当前适用应分别检查。
- **对照必须对齐成本。** 表 7 的 HotpotQA 消融把移除检索的一组改成随机抽取，不能用其大幅下降证明胜过一个正常搜索器。表 8 的在线多站点列有多组持平。论文附录还报告了[额外的构建和推理成本](https://arxiv.org/pdf/2603.03296#page=45)。本地应单列首次写入、后续阅读及推理开销。[复现实验参数](https://github.com/TIMAN-group/PlugMem/blob/3b2ce75257d40bca8fac3f78e54e22ea41d92529/README.md#L145-L152) 区分载入、只读、完全禁用和回放。

## 2. Hindsight 让衍生判断能随依据变化

[论文的事实、经历、意见与观察](https://arxiv.org/pdf/2512.12818#page=5) · [意见形成的置信与来源](https://arxiv.org/pdf/2512.12818#page=13) · [当前工程文档](https://hindsight.ai/oss/developer/observations)

- **分清版本。** 论文的 opinion 置信表达主观确信。[当前归纳器](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py#L1-L15) 区分自动观察与按指定问题维护的综合视图。两套术语不能直接等同。支持记录数、模型信心和独立原件数各有含义。同一通知被抄进三份摘要，仍只有一份独立原件。
- **写入前重查。** [合并路径](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py#L387-L428) 先在事务外完成耗时判断，再在写入时检查来源和原先的目标文本。[来源检查](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py#L716-L737) 说明 SQL 存储加锁及其他存储的差异。[更新路径](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py#L3624-L3696) 重新读取标签、按来源 ID 去重、目标已删除就退出，启用历史时保存旧状态。[迁移测试](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/tests/test_transfer_observation_source_liveness.py#L60-L157) 覆盖缺源、全部有效和导入途中被替换。VAKS 遇到需要多项依据的整条判断时，少一项要重新判定，不能只保留仍存在的来源 ID 后照用旧判断。
- **局部失效。** [撤销测试](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/tests/test_observation_invalidation.py#L175-L272) 验证删除一项依据会移除受影响的观察，剩余来源回到待归纳状态，无关观察继续可用。[片段删除测试](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/tests/test_observation_invalidation.py#L498-L582) 区分受影响与未改变片段。[同批冲突](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py#L3070-L3086) 与 [回归](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/tests/test_consolidation_update_delete_same_observation.py#L30-L66) 处理模型同时更新、删除一项的情况，上游选择更新优先。VAKS 仍应尊重用户明确撤回，避免同一轮自动更新将旧说法复活。
- **范围不可扩大。** [标签范围](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py#L562-L590) 支持单标签、组合、共享等选项。[标签合并](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py#L3653-L3661) 使用并集。VAKS 的授权范围必须独立检查，业务权限不能从标签合并推导。[去重测试](https://github.com/hindsightai/hindsight/blob/fe2a6ddba4b05af7a0acced50cc207bcc97ec001/hindsight-api-slim/tests/test_consolidation_dedup.py#L281-L320) 对缺判断或非法判断倾向保留独立记录。不同学期或客户即使同文也要分辨。

## 3. Graphiti 将事实变化与何时知道变化分开

[Zep 论文 §2.2.3](https://arxiv.org/pdf/2501.13956#page=3)

- [关系数据结构](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/graphiti_core/edges.py#L56-L104) 记录来源事件、写入时间、系统判失效时间、事实生效和停止适用时间。[冲突处理](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/graphiti_core/utils/maintenance/edge_operations.py#L778-L838) 在已选出的矛盾候选中检查区间交叠，迟到的旧信息可能自己失效。历史回看需要能问“当时知道的是什么”，当前问答还要问“现在有效的是什么”。
- [时间归一化](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/graphiti_core/utils/maintenance/temporal_edge_utils.py#L39-L72) 与 [时间测试](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/tests/utils/maintenance/test_temporal_edge_utils.py#L37-L95) 说明未来计划、软截止、持续状态结束、已发生事件的日期不可混用。例子是今天公布下周五交作业，今天已经可以核对该通知，过了周五仍可查当时的要求。上游用英语词形判断，中文和繁体材料需要独立验收。
- [关系去重测试](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/tests/utils/maintenance/test_edge_dedup_scenarios.py#L245-L275) 明确检查同字不同主体不合并，同一对实体重述可以复用，另一对实体间的新关系仍可能是矛盾候选。对个人库，应把资料域、对象、字段、适用范围和有效期分别核对。相似标题只能帮助定位。

## 4. Hermes Agent 把操作记录压缩成可修订的方法

- [写入约束](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tools/skill_manager_tool.py#L875-L887) 要求说清什么场景触发、要做什么、为何要做。保留适用条件和补救动作，避免把客户原文、任务日期、旧答案塞进通用方法。[侧表](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tools/skill_usage.py#L1-L6) 分开用户手写内容和使用统计，管理权限依显式来源标记。只适合当前任务的一次性纠正应留在该任务。
- [计数器](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tools/skill_usage.py#L505-L535) 分别记录查看、使用、修改代次与修改后首次复用。[测试](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tests/tools/test_skill_usage.py#L96-L142) 验证相同方法多次调用和改版后复用的差别。计数只能证明活动，无法证明提高了正确率。实际结果应由后续独立任务评价，对预览、显示、使用、改善、受损分别计数。
- [批量变更](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tools/skill_manager_batch.py#L275-L341) 从快照到提交或回滚持有目标锁，将删除限制为单独操作。[并发补丁](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tests/tools/test_skill_manager_tool.py#L495-L539)、[归属查询失败](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tests/tools/test_skill_manager_tool.py#L1002-L1027) 与 [回滚受阻](https://github.com/NousResearch/hermes-agent/blob/fc72336501d5b7db330bf984ef57c306ae43b944/tests/agent/test_curator_rollback_staging.py#L10-L71) 分别给出预期。VAKS 应绑定具体版本，旧窗口的评价或撤销不能落在新版上。无法确定归属时，停止自动改动。

## 5. ReasoningBank 从成功与失败中各取所需

[ICLR 2026 作者说明](https://research.google/blog/reasoningbank-enabling-agents-to-learn-from-experience/) · [论文图 7](https://arxiv.org/html/2509.25140v1#S5.F7) · [附录 C.1](https://arxiv.org/html/2509.25140v1#A3.SS1)

- [WebArena 流程](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/pipeline_memory.py#L47-L86) 先执行，再评估，最后提炼。[判断来源](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/induce_memory.py#L123-L168) 分开环境回报和自动评审。[提炼提示](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/prompts/memory_instruction.py#L15-L59) 分开成功做法与失败补救，每次最多三条，包含适用或禁用条件，要求去除实例字面值。[研究日志](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/induce_memory.py#L176-L186) 仍另存原问题和执行轨迹。个人系统只需保存可审计的动作、指向证据的引用、简要原因与实际结果，无需复制完整聊天。
- [筛选](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/memory_management.py#L138-L170) 按任务 ID 取先前经历。[实际调用](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/run.py#L166-L193) 取一条经历，再导入其中多条方法。因此论文中“一条经历”可能包含多条经验。[自动评价](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/autoeval/evaluate_trajectory.py#L78-L105) 将环境分数和模型判断分列，异常可返回空判断。[后续分支](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/WebArena/induce_memory.py#L123-L134) 在自动评审路径把不等于 1 的回报都归为失败。VAKS 应将未评价、评审失败、没有可查依据和明确做错分开，不能从未评价推出负面方法。
- **正反例都要留。** 在 Gemini 2.5 Flash 的 WebArena 购物子集，图 7 的成功经验组为 46.5%，加失败提炼为 49.7%，另一种方法 AWM 却由 44.4% 降至 42.2%。附录 C.1 取 0、1、2、3、4 条经历时分别为 39.0%、49.7%、46.0%、45.5%、44.4%。这组单模型、单领域数据支持比较不同取用量。不能从中推定固定取一条适合每个个人库，更不能替代跨窗口效果测试。
- **评测脚本也需复核。** [一份统计脚本](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/SWE-Bench/compute_stats.py#L18-L40) 略过 JSON 文件数不等于一的目录，末尾仍以 500 作分母。仅讨论代码路径，不据此推测论文存在漏算。VAKS 在跑前冻结全部题号，跑后核对每一题，缺失和失败需要显式报告。

## 6. Reflexion 把自我评价和外部验证分开

[NeurIPS 2023 论文第 8 页表 3](https://proceedings.neurips.cc/paper_files/paper/2023/file/1b44b878bb782e6954cd888628510e90-Paper-Conference.pdf#page=8)

- [ALFWorld 路径](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/alfworld_runs/generate_reflections.py#L29-L47) 仅在未成功且未跳过时做反思，反馈给反思器的既有记忆至多三条。[编程路径](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/programming_runs/reflexion.py#L33-L91) 用可见或生成测试得到反馈，再以外部测试判定结果。[生成测试的校验](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/programming_runs/test_acc.py#L25-L44) 将生成测试跑在标准解上，[HumanEval 统计](https://github.com/noahshinn/reflexion/blob/218cf0ef1df84b05ce379dd4a8e47f17766733a0/programming_runs/human-eval/human_eval/evaluation.py#L62-L89) 检查覆盖全部问题再汇总。几种任务的实现各有侧重，不能当成同一套流程全程运行。
- 在最难的 50 道 HumanEval Rust 题上，GPT-4 基线 60%，仅反思 52%，仅生成测试 60%，两者结合 68%。缺少可验证反馈的反思可能变差。该结果只针对这个子集和代码任务。

## 7. 怎样判定个人库真的获益

[ACL 2026 关于经验误用的论文](https://aclanthology.org/2026.acl-long.27/) 提示，历史错误会传播，曾经正确的经历也可能在另一个场景误导。下列是根据上游机制整理的本地验收建议，实际覆盖与成绩请对照主验收报告。

| 要回答的问题 | 能区分机制的对照 | 需要记录的失败 |
|---|---|---|
| 用到的是旧答案还是新方法 | 让另一窗口处理新对象、新日期、不同原件，保留同类核对任务 | 任何旧值混入，新对象的例外消失 |
| 多用几次是否更好 | 同一批未读新题从空状态、第一轮状态、第二轮状态各开独立只读分支，同时保留普通检索和仅旧位置对照 | 每一轮的新增完整、丢失完整、部分变化、超预算和无输出 |
| 一次错误会不会扩散 | 在独立分支加入错误解释、旧版本、重复转述，再撤回或更正 | 错误写入、被调用、出现在答案中三项分列，修正后复发另计 |
| 换窗口是否真的继承 | 窗口 A 写经验后关闭，B 读取，C 更正，B 旧凭据再次操作 | 工具进程重启和独立聊天验证分开报告，拒绝过期回写 |
| 代价是否相当 | 每题保留正文、提示、方法和生成内容的长度，分列首次提炼、后续调用成本 | 读了更多资料才找齐、为节省预算而截断例外、模型自判冒充外部正确率 |

**结论边界。** 上述源码和论文支持逐项借鉴与反证，不能推出已超越上游系统。要做直接比较，需固定同一授权样本、训练输入、模型、可访问工具、状态更新次数、逐题总预算和评分规则，实际执行每个可运行的上游版本。仅比较普通检索和加记忆的本地版本，只能评价本地增量。

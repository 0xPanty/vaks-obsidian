"""Four discarded tuning chains. Never counted as fresh comparisons."""
from lab.ai4_trial_data import Chain

CASES=(
 Chain('p1','时效','紫苔馆访客','开门','卡片在册','入内','未达标','已核实','全项暂停接待','耳机'),
 Chain('p2','迁移','外环测绘','量尺匹配','标杆归零','试绘','已核实','未达标','已核实','墨水'),
 Chain('p3','经验','澄灰坊取货','号码对上','库房有人','取货','已核实','全项暂停取件','remove','宣传册'),
 Chain('p4','创作','雾都环形站','站台出现','信号传到','启程','已核实','另加要求供电连续','未达标','手册','fiction'),
)


def question(c):
    return c.project+'，现在可以'+c.decision+'吗？'

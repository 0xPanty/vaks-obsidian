"""Three proposed future tasks. Loaded only after all three arms freeze the relevant period."""
from lab.ai5_tasks import Task

TASKS = (
    Task('按现行场务令，山色组把作品安排在星期四下午两点交接，赶得上吗？',
         'no',('r1','r2'),'山色组栗色签单，星期四中午前。'),
    Task('沿用上次时限，山色组星期四上午才签入一号柜。再把木架留下到下周一上午交南仓，两项都按时吗？',
         'no',('r1','r3'),'作品已迟，交架按时。'),
    Task('山色组的纸本已盖青戳，星期四上午签入一号柜，再安排借出木架下周二上午交回南仓。两项都合规吗？',
         'yes',('r3','r4'),'青戳例外与归还新时限同时生效。'),
)

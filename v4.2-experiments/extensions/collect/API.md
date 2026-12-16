# 补记原文，独立试用页

跟主程序同一台电脑、同一个 run，只补记偏好。仅默认资料范围、自动场景、原句、无另填词。在主程序查了个问题，后来自己找到了更好的依据。在这里粘原问题，选文件，在篇内查关键短语或直接填行号定位，摘取若干段，统一预览、明确确认。下次在主程序勾“参考我的标记”，同样问题可以优先找这些行。只记位置，不自动认定事实。可在主程序“我的标记”撤销。全中文。仅本机，句子和文件名走 textContent。沿用 web/ui.js 的 token 机制，页面在 / ，只 GET /ui.js /style.css。请求 POST /api/后接以下操作名。错误都是 {error:string}。

- health {} 返 {space,files:[{doc_id,path,first,last}]}，first/last 为正文首末行。只用列表下拉选择文件，允许筛选。
- search {question,doc_id,start:正整数,needle:字符串}，start 默认 first。needle 留空从 start 开始读 40 行，非空在该篇从 start 往后找首个包含该字串的行（忽略大小写），带前后文。找不到报错。返 {packet_id,ref:"S1",path,start,end,text,first,last,match}，match 是命中行号或 null。text 按 LF 切分后依次标原行号。查完用户可填写起止行缩小，默认优先选命中单行，留空词时从正文选。加入本地列表，原问题最多 1024 字，篇内短语最多 1000 字。每段保存 {packet_id,ref,start,end}。可任意重查、换篇再收，不许跨原问题。注意同篇多人同名、过期和更正，页上提醒。问题修改清空列表，控好异步返回。支持删某段。最多 16 段。
- preview {sources:列表} 返 {packet_id,question,hits:[{ref,path,start,end,text}]}。此步不会落盘。整页核对或弹框显示问题和每段确切行号与原文。
- mark {packet_id:刚预览的凭证,confirmed:true} 返 {saved:true}。只有明确点确认后才调用。偏好 90 天，不为已有记录续期。保存后显示到主程序如何重查，撤销在主程序。已到期的同一标记会报告未续期。普通现况类问题拒绝失效或识别成草稿的来源，历史和原话问题可回查相应版本。
- quit {} 退出。


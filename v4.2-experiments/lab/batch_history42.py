"""Verify pre-clarification packets against their recorded SHA-256, in the lab only.

The old source instruction offered a search even when no action remained.
Reconstruct only that sentence for historical costs and checksums. Never accept
a historical hash as a live host turn. Live actions always use the current guide.
"""
from vaks.learning import hash_text, require


def prior_hash(packet):
    if packet.get('stage')=='source' and packet['searches_left']==0:
        old='如缺少前提或反例，可用 search 自己问一次。'
        current='本轮不能补查。关键依据缺失时请返回 skip。'
        require('search' not in packet['actions'] and packet['instructions'].count(current)==1
                and len(current.encode())==len(old.encode()),'补查提示或可用动作变化。')
        packet=dict(packet,instructions=packet['instructions'].replace(current,old))
    return hash_text(packet)

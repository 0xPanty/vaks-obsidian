"""Compare shared vs repeated scope payloads on 14 artificial cards. No production data."""
import json
from tests.test_inventory4 import Inventory, payload_bytes

def main():
    fixture=Inventory()
    try:
        fixture.setUp()
        for i in range(320):
            (fixture.notes/f'标本{i}.md').write_text(f'标本标签为绿叶 {i}。')
        fixture.sync()
        app=fixture.open(bank='cost')
        for i in range(14):
            app.invoke(fixture.request(app,topic=f'事项{i}',outcome='candidate'))
        journal=app.journal
        items=list(journal.rows('花园'))
        assert len(items)==14 and all(len(c['inventory'])==336 for c,_ in items)
        assert fixture.count(app)==1
        before,after=payload_bytes(journal)
        print(json.dumps(dict(docs_in_scope=336,cards=14,inventories=1,inline_json_bytes=before,
                              shared_json_bytes_including_keys=after,reduction=round(1-after/before,4)),
                         indent=2))
    finally:
        fixture.doCleanups()

if __name__=='__main__':
    main()

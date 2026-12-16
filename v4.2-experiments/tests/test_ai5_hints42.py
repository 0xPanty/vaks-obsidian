"""Fiction-only history boundaries. No service or persistent bank."""
from unittest import TestCase

from lab.ai4_safety import opened
from lab.ai5_hints import PAST, extract, menu, prior, project
from vaks.folio42 import Grant
from vaks.inquiry5 import snapshot


HINT = [dict(method='核对接收环节。',refs=['r1'])]


def visible(s,old,name=None,transfer=False):
    with opened(s) as b:
        ctx = snapshot(b,Grant(name or old.grant.project,'fiction'),experimental=True)
        return menu(b,old,ctx,HINT,transfer=transfer)


class Hints(TestCase):
    def test_original_ids_do_not_survive_catalogue_reordering(self):
        with project() as s:
            old = prior(s,'pocket')
            s.put('a','今晚可借。',title='开放记录',project=old.grant.project,type='script')
            s.sync()
            self.assertEqual(visible(s,old)['h1']['refs'],['r2'])
            s.put('b','所有画册改用新牌。',project=old.grant.project,type='script',supersedes='p10')
            s.sync()
            self.assertFalse(visible(s,old))

    def test_unquoted_input_retracted_or_changed_suppresses_whole_call(self):
        name,docs = PAST['pocket']
        n = docs[-1]
        for change in ['withdraw','move','edit','delete']:
            with self.subTest(change=change), project() as s:
                old = prior(s,'pocket')
                if change=='delete':
                    s.remove(n.tag)
                else:
                    s.put(n.tag,n.text+'改。' if change=='edit' else n.text,title=n.label,type='script',
                          project='另一组' if change=='move' else name,
                          status='withdrawn' if change=='withdraw' else 'active')
                s.sync()
                self.assertFalse(visible(s,old))
                s.put(n.tag,n.text,title=n.label,project=name,type='script')
                s.sync()
                self.assertFalse(visible(s,old))

    def test_cross_project_needs_method_permission_and_never_passes_positions(self):
        with project() as s:
            old = prior(s,'move')
            s.put('a','西湖的水位。',type='script',project='异地')
            s.sync()
            self.assertFalse(visible(s,old,'异地'))
            self.assertEqual(visible(s,old,'异地',True),{'h1':dict(method=HINT[0]['method'],refs=[])})

    def test_sources_must_be_unique_original_quotes(self):
        with project() as s:
            pages = [x.page for x in prior(s,'pocket').sheets]
            self.assertEqual(extract(dict(hints=[]),pages),[])
            for quotes in [[],[dict(id='r2',quote=pages[0].text)],[dict(id='r1',quote='虚构假引文')]]:
                with self.assertRaises(ValueError):
                    extract(dict(hints=[dict(method='核对。',quotes=quotes)]),pages)

"""An echoed host action must still pass the original, strict read boundary."""
from unittest import TestCase

from lab.ai4_safety import opened, sandbox
from vaks.common import parse_message
from vaks.folio42 import Grant
from vaks.inquiry5 import search, snapshot
from vaks.lens42 import Budget, Page, locate


class SecondRead(TestCase):
    def attempt(self, second, budget=Budget(rounds=2)):
        pages = tuple(Page(c,c,c*3) for c in 'abc')
        first = dict(read=['a'],find='')
        steps = iter([first,second])
        found,log = locate(lambda *_:next(steps),pages,'哪一件？',budget=budget,allow_echo=True)
        self.assertEqual(len(log['actions']),2)
        return [p.id for p in found],log['actions'][-1]

    def test_two_observed_envelopes_preserve_original_and_budget(self):
        command = dict(read=['a','b','c'],find='')
        for wrapper in [dict(selection=command),dict(selection=command,too_large=[])]:
            for budget in (Budget(chars=6,rounds=2),Budget(slots=2,rounds=2)):
                ids,entry = self.attempt(wrapper,budget)
                self.assertEqual(ids,['a','b'])
                self.assertEqual(entry['selection'],command)
                self.assertEqual(entry['raw_selection'],wrapper)
                self.assertEqual((entry['already_read'],entry['too_large']),(['a'],['c']))
        ids,entry = self.attempt(dict(selection=dict(read=[],find=''),too_large=[]))
        self.assertEqual(ids,['a'])
        self.assertFalse(entry.get('rejected'))
        self.assertEqual(self.attempt(dict(selection=dict(read=[],find='bbb')))[0],['a','b'])

    def test_no_guessing_on_conflicts_unauthorized_ids_or_invalid_content(self):
        read = dict(read=['b'],find='')
        for cmd in [dict(selection=read,read=['c']), dict(selection=read,too_large=['b']),
                    dict(selection=read,too_large=None),dict(selection=read,run='open'),
                    dict(selection=dict(selection=read)),dict(selection=None),
                    dict(selection=dict(read=['b'])),dict(selection=dict(read=['b','x'],find='')),
                    dict(selection=dict(read=['c','c'],find='')),dict(selection=dict(read=1,find='')),
                    dict(selection=dict(read=[],find='x'*121)),dict(selection=dict(read=[],find='x\ny')),
                    dict(selection=dict(read=[],find='x',extra=read))]:
            with self.subTest(cmd=cmd):
                ids,entry = self.attempt(cmd)
                self.assertEqual(ids,['a'])
                self.assertTrue(entry['rejected'])
                self.assertEqual(entry['selection'],cmd)
        with self.assertRaises(ValueError):
            parse_message('{"selection":{"read":["a"],"find":"","read":["b"]}}')

    def test_not_a_first_turn_protocol_or_an_authorization(self):
        pages = (Page('a','甲','资料'),)
        echo = dict(selection=dict(read=['a'],find=''))
        self.assertTrue(locate(lambda *_:echo,pages,'核实',allow_echo=True)[1]['actions'][0]['rejected'])
        with sandbox() as s:
            s.put('a','第一份。',project='甲组')
            s.put('b','第二份。',project='甲组')
            s.put('c','别的组。',project='乙组')
            s.sync()
            with opened(s) as b:
                ctx = snapshot(b,Grant('甲组'),experimental=True)
                def reply(k,d):
                    if k=='lookup1':
                        return dict(read=['r1'],find='')
                    return dict(selection=dict(read=['r2','r3'],find=''))
                pkt = search(b,ctx,'核对',reply,allow_echo=True)
                self.assertEqual(pkt.route['packet']['order'],['r1'])
                self.assertTrue(pkt.route['actions'][1]['rejected'])
                def change(k,d):
                    if k=='lookup1':
                        return reply(k,d)
                    s.put('b','第二份。',project='甲组',status='withdrawn')
                    s.sync()
                    return dict(selection=dict(read=['r2'],find=''))
                with self.assertRaises((RuntimeError,ValueError)):
                    search(b,ctx,'核对',change,allow_echo=True)

"""A successful preview may still require a new source or a named reviewer."""
from unittest import TestCase

from lab.scenario42 import sandbox, REVIEWER, CLAIM
from vaks.common import IntegrityError
from tests.test_resolution42 import ALT
from tests.test_revision42 import FIXED


class ApprovalPreview(TestCase):
    def assert_blocked(self, s, preview, code):
        check=preview['approval_check']
        self.assertFalse(check['ready_for_signature'])
        self.assertFalse(check['authority_verified'])
        self.assertEqual(check['problems'][0]['code'],code)
        revision=preview['revision']
        with self.assertRaises(IntegrityError) as exc:
            s.call('approve',decision=preview['decision'],token=preview['token'],reviewer=REVIEWER)
        self.assertEqual(str(exc.exception),check['problems'][0]['detail'])
        self.assertEqual(s.call('status')['revision'],revision)

    def test_untraceable_subject_before_signature(self):
        with sandbox() as s:
            s.put('base','本馆今日闭馆。')
            s.sync()
            self.assert_blocked(s,s.call('preview',s.draft('base')),'missing_subject')

    def test_old_receipt_and_unexplained_changes(self):
        with sandbox() as s:
            key=s.start()
            s.put('rev',ALT)
            s.sync()
            p=s.call('preview',s.draft('base',replaces=key,statement=CLAIM))
            self.assert_blocked(s,p,'explain_changes')
            notes={k:'我读过当前版本并核对了这次变化。' for k in
                   p['approval_check']['problems'][0]['changes']}
            q=s.call('preview',s.draft('base',replaces=key,statement=CLAIM,change_notes=notes))
            self.assert_blocked(s,q,'missing_support')

    def test_ready_is_not_the_identity_or_a_future_approval(self):
        with sandbox() as s:
            key=s.start()
            s.put('rev',ALT)
            s.sync()
            p=s.call('preview',s.draft('rev',replaces=key,statement=FIXED))
            self.assertTrue(p['approval_check']['ready_for_signature'])
            self.assertFalse(p['approval_check']['authority_verified'])
            self.assertFalse(s.card(key)['valid'])
            s.put('rev',ALT+'本周除外。')
            s.sync()
            with self.assertRaises(ValueError):
                s.call('approve',decision=p['decision'],token=p['token'],reviewer=REVIEWER)
            self.assertFalse(s.card(key)['valid'])

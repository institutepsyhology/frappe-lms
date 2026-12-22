import unittest

from hold_resets import reviewed_resets


def row(**values):
    return dict(dict(name="A", status="Not Sent", age=7200, reset=1, sender_ok=1,
                     recipients=1, pending=1, scheduled=0, linked=0, redacted_on_send=1), **values)


class HoldResets(unittest.TestCase):
    def test_only_reviewed_expired_messages(self):
        self.assertEqual(reviewed_resets([row(), row(name="B")], 2, 1200), ["A", "B"])

    def test_mixed_queue_blocks_the_whole_operation(self):
        for change in (dict(age=1200), dict(age=60), dict(reset=0), dict(sender_ok=0),
                       dict(status="Sending"), dict(status="Partially Sent"), dict(pending=0),
                       dict(recipients=2), dict(linked=1), dict(scheduled=1), dict(redacted_on_send=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                reviewed_resets([row(), row(name="B", **change)], 2, 1200)

    def test_changed_queue_or_no_expiry_blocks_the_operation(self):
        for count, expiry in [(1, 1200), (2, 0), (2, -1)]:
            with self.subTest(count=count, expiry=expiry), self.assertRaises(ValueError):
                reviewed_resets([row(), row(name="B")], count, expiry)

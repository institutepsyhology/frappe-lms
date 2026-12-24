import unittest
from email.message import EmailMessage
from types import SimpleNamespace

from hold_resets import reviewed_resets, sender_scope, verify_placeholder


def row(**values):
    return dict(dict(name="A", status="Not Sent", age=7200, reset=1, sender_ok=1,
                     recipients=1, pending=1, scheduled=0, linked=0, redacted_on_send=1), **values)


class HoldResets(unittest.TestCase):
    def test_placeholder_requires_explicit_mode_and_no_active_sender(self):
        active = [SimpleNamespace(name="School", email_id="school@example.org",
                                  default_outgoing=1, awaiting_password=0)]
        self.assertEqual(sender_scope([], True), ("", "notifications@example.com"))
        self.assertEqual(sender_scope(active, False), ("School", "school@example.org"))
        with self.assertRaises(RuntimeError):
            sender_scope(active, True)
        with self.assertRaises(RuntimeError):
            sender_scope([], False)

    def test_placeholder_requires_expected_headers_and_both_reset_bodies(self):
        url = "https://school.example.org/update-password?key=dummy"
        msg = EmailMessage()
        msg["From"] = "School <notifications@example.com>"
        msg["Subject"] = "Восстановление пароля — School"
        msg.set_content(url)
        with self.assertRaises(ValueError):
            verify_placeholder(msg.as_string(), "school.example.org", "School")
        msg.add_alternative(f"<p>{url}</p>", subtype="html")
        verify_placeholder(msg.as_string(), "school.example.org", "School")
        for domain, school in [("other.example.org", "School"), ("school.example.org", "Other")]:
            with self.assertRaises(ValueError):
                verify_placeholder(msg.as_string(), domain, school)
        msg.replace_header("From", "school@example.org")
        with self.assertRaises(ValueError):
            verify_placeholder(msg.as_string(), "school.example.org", "School")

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

"""Minimal integration with the installed version of the recipient-aware SMTP renderer."""
import hashlib

BASE = "ec207ed0842ef71ebe12203f63b01f3798f12490213aeb6811a003811273f6b0"


def patch(source: bytes) -> bytes:
    if hashlib.sha256(source).hexdigest() != BASE:
        raise ValueError("Review changes to the installed Email Queue before patching")
    text = source.decode()
    old = '\t\ttracker_url = ""\n\t\tif self.queue_doc.get("email_read_tracker_url"):'
    sent = '\t\trecipient.update_db(status="Sent", commit=True)'
    if text.count(old) != 1 or text.count(sent) != 1:
        raise ValueError("Unexpected renderer")
    text = text.replace(old, (
        '\t\tif frappe.conf.get("mail_open_tracking") == 1 and not self.queue_doc.get("email_read_tracker_url"):\n'
        '\t\t\tfrom lms.lms.mail_open import tracking_html\n'
        '\t\t\treturn tracking_html(self, recipient_email)\n' + old
    )).replace(sent, (
        '\t\tmark = getattr(self, "_mq_mark", None)\n'
        '\t\tif mark and mark[0] == recipient.recipient:\n'
        '\t\t\trecipient.update_db(status="Sent", custom_mq_token_hash=mark[1], commit=True)\n'
        '\t\telse:\n' + '\t' + sent + '\n'
        '\t\tself._mq_mark = None'
    ))
    compile(text, "email_queue.py", "exec")
    return text.encode()

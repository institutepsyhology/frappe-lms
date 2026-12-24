"""End-to-end probe with a new synthetic queue row. No SMTP session or user links."""
import argparse
from email import policy
from email.parser import BytesParser, Parser
import json
from pathlib import Path
import time
from unittest.mock import patch
from urllib.parse import urlsplit

import frappe
from bs4 import BeautifulSoup
import requests
from frappe.email.doctype.email_queue.email_queue import EmailQueue, SendMailContext
from lms.lms.mail_open import PIXEL, summary


def verify(site):
    if site in ("",".","..") or Path(site).name!=site or not Path(site,"site_config.json").is_file():
        raise ValueError("Unknown site")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    name=None
    addresses=["alpha@example.org","beta@example.org"]
    try:
        assert frappe.conf.host_name=="https://"+site and frappe.conf.get("mail_open_tracking")==1
        frappe.flags.mute_emails=True
        with patch.object(EmailQueue,"send",side_effect=RuntimeError("Unexpected delivery")):
            q=frappe.sendmail(recipients=addresses,subject="Local check",message="<p>Local check</p>",
                              add_unsubscribe_link=0,now=False,delayed=True)
            assert q and sorted(r.recipient for r in q.recipients)==addresses and not q.communication
            frappe.db.set_value("Email Queue",q.name,"status","Sent")
            name=q.name
            ctx=SendMailContext(q)
            ctx.email_account_doc=q.get_email_account(raise_error=True)
            links=[]
            for rec in q.recipients:
                raw=ctx.build_message(rec.recipient)
                msg=(BytesParser(policy=policy.default).parsebytes(raw) if isinstance(raw,bytes)
                     else Parser(policy=policy.default).parsestr(raw))
                html=msg.get_body(preferencelist=("html",)).get_content()
                images=BeautifulSoup(html,"html.parser").find_all("img")
                assert len(images)==1
                url=images[0]["src"]
                parts=urlsplit(url)
                assert parts.scheme=="https" and parts.netloc==site and parts.path==PIXEL
                assert len(parts.query)==34 and parts.query.startswith("t=") and "@" not in url
                links.append(url)
                ctx.update_recipient_status_to_sent(rec)
        assert len(set(links))==2

        def state():
            frappe.db.rollback()
            return summary(json.dumps([name]))[0]

        def request(url):
            try:
                r=requests.get(url,timeout=9,allow_redirects=False)
            except requests.RequestException:
                raise RuntimeError("Image request failed") from None
            assert r.status_code==200 and r.headers["Content-Type"]=="image/png"
            assert r.content==frappe.utils.get_imaginary_pixel_response()["filecontent"]

        before=state()
        assert before["tracked_count"]==2 and before["open_count"]==0
        request(frappe.conf.host_name+PIXEL+"?t=invalid")
        assert state()["open_count"]==0
        for index,expected in [(0,1),(0,1),(1,2)]:
            request(links[index])
            for _ in range(20):
                current=state()
                if current["open_count"]==expected:
                    break
                time.sleep(.15)
            print("expected",expected,"measured",current["open_count"],flush=True)
            assert current["open_count"]==expected
            if index==0 and "first" not in locals():
                first=current["opened_at"]
            assert first and current["opened_at"]==first and current["last_sent"]==before["last_sent"]
    finally:
        frappe.db.rollback()
        if name and frappe.db.exists("Email Queue",name):
            if (frappe.db.get_value("Email Queue",name,"status")=="Sent" and
                    sorted(frappe.get_all("Email Queue Recipient",filters={"parent":name},pluck="recipient"))==addresses):
                frappe.db.delete("Email Queue Recipient",{"parent":name,"parenttype":"Email Queue"})
                frappe.db.delete("Email Queue",{"name":name,"status":"Sent"})
                frappe.db.commit()
            assert not frappe.db.exists("Email Queue",name)
            print("Temporary records cleared")
        frappe.destroy()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("site")
    verify(parser.parse_args().site)

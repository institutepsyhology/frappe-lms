"""Rollback-only integration probe. No existing contacts, SMTP, external images or HTTP."""
import argparse
from email import policy
from email.parser import BytesParser, Parser
import json
from pathlib import Path
import secrets
from unittest.mock import patch

import frappe
from bs4 import BeautifulSoup
from frappe.email.doctype.email_queue.email_queue import EmailQueue,SendMailContext
from frappe.utils import now_datetime


def check(site,candidate):
    if candidate:
        import lms.lms
        lms.lms.__path__.insert(0,str(Path(__file__).resolve().parent))
    from lms.lms import school_mail as m
    from lms.lms.mail_content import DT, parse_payload
    frappe.init(site=site,sites_path=".")
    frappe.connect()
    try:
        assert frappe.conf.host_name=="https://"+site
        if candidate:
            frappe.conf.school_mailings=1
        frappe.flags.mute_emails=True
        assert frappe.are_emails_muted()
        with patch.object(EmailQueue,"send",side_effect=AssertionError("No SMTP")), patch.object(
                frappe.db,"commit",side_effect=AssertionError("Rollback only")):
            groups=[secrets.token_hex(12) for _ in range(3)]
            users=[secrets.token_hex(8)+"@example.org" for _ in range(5)]
            for g,u,off in ((0,0,0),(1,0,0),(1,1,0),(1,2,0),(2,2,0),(1,3,1),(0,4,0)):
                frappe.db.sql("""INSERT INTO `tabEmail Group Member` (name,email_group,email,unsubscribed)
                              VALUES (%s,%s,%s,%s)""",(secrets.token_hex(8),groups[g],users[u],off))
            frappe.db.sql("INSERT INTO __school_unsubscribe (email,unsubscribed_at,delivery) VALUES (%s,%s,%s)",
                           (users[4],now_datetime(),secrets.token_hex(16)))
            payload=dict(groups=groups[:2],exclude_groups=[groups[2]],track_clicks=True,web_version=True,
                         html='<p style="padding:16px">Привет, {email}!</p><a href="https://example.org/news">Читать</a>',
                         blocks='[{"id":"example"}]',sender=m.info()["senders"][0]["name"])
            subject="Проверка • {email}"
            def new(p):
                doc=frappe.get_doc(dict(doctype=DT,subject=subject,payload_json=json.dumps(p,ensure_ascii=False))).insert()
                assert json.loads(frappe.get_doc(DT,doc.name).payload_json)==p
                return doc.name
            def inspect(p):
                return m.inspect_mail(json.dumps(p),subject)
            template=new(dict(payload,is_template=True))
            assert any(r.name==template for r in m.info()["templates"])
            first=inspect(payload)
            assert first["total"]==2 and first["duplicates"]==1 and first["excluded"]==2, (first["total"],first["excluded"])
            assert not first["warnings"] and "{email}" not in first["html"]
            assert inspect(dict(payload,groups=[]))["total"]==0
            assert inspect(dict(payload,html='<a href="javascript:void(0)">x</a>'))["warnings"]
            assert inspect(dict(payload,html='<img src="file:///x">'))["warnings"]
            print("audience, exclusions, duplicate, opt-out, template, validation OK", flush=True)
            for opens,clicks in ((False,False),(True,False),(False,True),(True,True)):
                p=dict(payload,track_clicks=clicks,track_opens=opens,utm_campaign="campaign")
                name=new(p)
                try:
                    m.launch(name,"bad")
                except frappe.ValidationError:
                    pass
                else:
                    raise AssertionError("Stale preview accepted")
                m.test_mail(name,users[0])
                assert m.info(name)["status"]=="Draft"
                m.launch(name,inspect(p)["proof"])
                try:
                    m.launch(name,inspect(p)["proof"])
                except frappe.ValidationError:
                    pass
                else:
                    raise AssertionError("Second launch accepted")
                assert m.process_run(name,10)==2
                rows=frappe.db.sql("SELECT email,queue_id FROM __school_delivery WHERE campaign=%s",(name,))
                assert len(rows)==2
                for email,queue in rows:
                    q=frappe.get_doc("Email Queue",queue)
                    assert len(q.recipients)==1 and q.status=="Not Sent"
                    ctx=SendMailContext(q)
                    ctx.email_account_doc=q.get_email_account(raise_error=True)
                    raw=ctx.build_message(email)
                    msg=(BytesParser(policy=policy.default).parsebytes(raw) if isinstance(raw,bytes)
                         else Parser(policy=policy.default).parsestr(raw))
                    result=msg.get_body(preferencelist=("html",)).get_content()
                    page=BeautifulSoup(result,"html.parser")
                    assert email in result and email in str(msg["Subject"]) and all(u not in result for u in users if u!=email)
                    assert len(page.find_all("img"))==int(opens)
                    assert (".click?t=" in result)==clicks
                    assert ".unsubscribe?t=" in result and ".web?t=" in result
                    assert "utm_campaign=campaign" in result or clicks
                    assert "frappe" not in result.lower() and not page.find("script")
                assert len(m.overview(json.dumps([name])))==1
                assert m.info(name)["stats"]["total"]==2
                frappe.db.sql("UPDATE __school_delivery SET status='Sent',sent_at=%s WHERE campaign=%s",(now_datetime(),name))
                frappe.db.sql("UPDATE __school_delivery SET opened_at=%s WHERE campaign=%s AND email=%s",(now_datetime(),name,users[0]))
                m.process_run(name,2)
                assert m.info(name)["status"]=="Completed"
                if opens:
                    assert inspect(dict(p,unopened_of=name,groups=[]))["total"]==1
                assert inspect(dict(p,frequency_hours=2))["total"]==0
                print("MIME, individual recipients, opens, clicks",opens,clicks,"OK",flush=True)
            p=dict(payload,send_at="2099-01-01 10:00:00")
            name=new(p)
            assert m.launch(name,inspect(p)["proof"])["status"]=="Scheduled"
            assert m.process_run(name,2)==0
            assert m.cancel(name)["status"]=="Cancelled"
            assert not frappe.db.sql("SELECT 1 FROM __school_delivery WHERE campaign=%s AND queue_id IS NOT NULL",(name,))
            print("Schedule and cancellation OK",flush=True)
        frappe.db.rollback()
        assert not frappe.db.exists(DT,template)
        assert not frappe.db.exists("Email Queue",queue)
        print("Rollback verified, no outgoing mail.")
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("site")
    args.add_argument("--candidate",action="store_true")
    opts=args.parse_args()
    check(opts.site,opts.candidate)

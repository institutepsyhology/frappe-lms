"""Install only for the selected site and outgoing account. No SMTP operations."""
import argparse
import hashlib
import json
from pathlib import Path

CLIENT = "Email Queue - Mail Summary"
DT = "Email Queue"
CHILD = "Email Queue Recipient"
FLAG = "mail_open_tracking"
FIELDS = [
    dict(fieldname="custom_mq_token_hash", label="Идентификатор метки открытия",
         fieldtype="Data", length=64, search_index=1, hidden=1, insert_after="error"),
    dict(fieldname="custom_mq_opened_at",label="Первое открытие",fieldtype="Datetime",
         in_list_view=1, columns=2, insert_after="status")
]


def digest(value):
    return hashlib.sha256(value.strip().encode()).hexdigest()


def run(site, account, mode, js, previous=None):
    import frappe
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    from frappe.installer import update_site_config
    from lms.lms.mail_open import summary

    if not site or site in (".", "..") or Path(site).name != site or not Path(site,"site_config.json").is_file():
        raise ValueError("Specify a single site in the sites directory")
    if mode not in ("prepare","check","apply","verify","disable"):
        raise ValueError("Invalid mode")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    try:
        if frappe.session.user != "Administrator" or not frappe.has_permission(DT, "read"):
            raise PermissionError("Requires a bench administrator")
        if frappe.db.db_type != "mariadb" or frappe.__version__ != "16.53.0":
            raise RuntimeError("Review compatibility first")
        if frappe.conf.host_name!="https://"+site or frappe.conf.get(FLAG) not in (None,0,1):
            raise RuntimeError("Review site URL and tracking configuration")
        sender=frappe.get_doc("Email Account",account)
        if not (sender.enable_outgoing and sender.default_outgoing):
            raise RuntimeError("Review the selected outgoing account")
        if frappe.db.count("Client Script", {"dt": DT, "view":"List", "enabled":1, "name":["!=",CLIENT]}):
            raise RuntimeError("Review custom list scripts")
        existing=bool(frappe.db.exists("Client Script",CLIENT))
        if not existing and (sender.track_email_status or mode in ("verify","disable")):
            raise RuntimeError("Review existing installation or tracking flag")
        if mode=="prepare":
            if existing or frappe.conf.get(FLAG):
                raise RuntimeError("Already active")
            for spec in FIELDS:
                field=frappe.get_meta(CHILD).get_field(spec["fieldname"])
                if field and (field.fieldtype!=spec["fieldtype"] or not field.read_only):
                    raise RuntimeError("Unexpected field")
            create_custom_fields({CHILD: [dict(f,read_only=1,no_copy=1,print_hide=1) for f in FIELDS]},update=False)
            frappe.db.commit()
            frappe.clear_cache(doctype=CHILD)
        meta=frappe.get_meta(CHILD,cached=False)
        for spec in FIELDS:
            field=meta.get_field(spec["fieldname"])
            if not (field and field.fieldtype==spec["fieldtype"] and field.read_only and field.no_copy):
                raise RuntimeError("Missing tracking fields")
        if not any(r[4]=="custom_mq_token_hash" for r in frappe.db.sql("show index from `tabEmail Queue Recipient`")):
            raise RuntimeError("Missing token index")
        if mode=="prepare":
            print("Fields and index ready")
            return
        client=frappe.get_doc("Client Script",CLIENT) if existing else frappe.get_doc(dict(
            doctype="Client Script",name=CLIENT,dt=DT,view="List",enabled=1,script=js,module="Email"))
        if client.dt!=DT or client.view!="List":
            raise RuntimeError("Different existing script")
        if digest(client.script)!=digest(js):
            if mode not in ("apply","check") or not previous or digest(client.script)!=previous:
                raise RuntimeError("Script modified since last check")
            client.script=js
        if mode=="verify":
            if not (client.enabled and sender.track_email_status and frappe.conf.get(FLAG)==1):
                raise RuntimeError("Not enabled")
        elif mode in ("disable","apply","check"):
            active=int(mode!="disable")
            client.enabled=active
            if not existing:
                client.insert()
            elif digest(frappe.db.get_value("Client Script",CLIENT,"script"))!=digest(js) or client.has_value_changed("enabled"):
                client.save()
            if sender.track_email_status!=active:
                frappe.db.set_value("Email Account",account,"track_email_status",active)
                frappe.clear_document_cache("Email Account",account)
        if mode!="disable":
            old=frappe.conf.get(FLAG)
            frappe.conf[FLAG]=1
            ids=frappe.get_list(DT,pluck="name",order_by="creation desc",limit_page_length=100)
            rows=summary(json.dumps(ids))
            frappe.conf[FLAG]=old
            if len(rows)!=len(ids) or {r["queue_id"] for r in rows}!=set(ids):
                raise RuntimeError("Projection differs from queue")
            for row in rows:
                if not 0<=row["open_count"]<=row["tracked_count"]<=row["sent_count"]<=row["recipient_count"]:
                    raise RuntimeError("Inconsistent recipient counts")
            print("Rows",len(rows),"headings",sum(bool(r["subject"]) for r in rows))
        if mode in ("apply","disable"):
            frappe.db.commit()
            if frappe.conf.get(FLAG)!=active:
                update_site_config(FLAG,active)
            frappe.clear_cache(doctype=DT)
            frappe.clear_document_cache("Email Account",account)
        print(mode,"OK",digest(js))
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("site")
    parser.add_argument("account")
    parser.add_argument("mode",choices=["prepare","check","apply","verify","disable"])
    parser.add_argument("--previous",help="Expected SHA256 of the previous JS for an update")
    args=parser.parse_args()
    run(args.site,args.account,args.mode,Path(__file__).with_name("mail_queue.js").read_text(encoding="utf-8").strip(),args.previous)

"""Run with bench Python from sites. Explicit per-site opt in and safe UI updates."""
import argparse
import hashlib
from pathlib import Path

import frappe
from frappe.installer import update_site_config
from frappe.core.doctype.scheduled_job_type.scheduled_job_type import insert_single_event

HERE=Path(__file__).resolve().parent
DT="School Mailing"
EVENT="lms.lms.school_mail.dispatch"
FLAG="school_mailings"


def schema():
    from lms.lms import mail_links
    frappe.db.sql("""CREATE TABLE IF NOT EXISTS __school_run (
        campaign VARCHAR(140) NOT NULL PRIMARY KEY,
        subject VARCHAR(140) NOT NULL, sender VARCHAR(140) NOT NULL, source VARCHAR(140) NOT NULL,
        status VARCHAR(16) NOT NULL, send_at DATETIME(6) NOT NULL,
        payload_json MEDIUMTEXT NOT NULL, track_opens TINYINT DEFAULT 0, track_clicks TINYINT DEFAULT 0,
        KEY due (status,send_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""")
    frappe.db.sql("""CREATE TABLE IF NOT EXISTS __school_delivery (
        name VARCHAR(32) NOT NULL PRIMARY KEY, campaign VARCHAR(140) NOT NULL,
        email VARCHAR(254) NOT NULL, queue_id VARCHAR(140), status VARCHAR(16) NOT NULL,
        queued_at DATETIME(6), sent_at DATETIME(6), opened_at DATETIME(6), clicked_at DATETIME(6),
        clicks BIGINT UNSIGNED NOT NULL DEFAULT 0, unsubscribed_at DATETIME(6), complaint_at DATETIME(6),
        is_test TINYINT NOT NULL DEFAULT 0, UNIQUE KEY single_delivery (campaign,email),
        KEY pending (campaign,status,name), KEY synced (status,queue_id), KEY recipient (email,sent_at),
        UNIQUE KEY queue_link (queue_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""")
    mail_links.install()
    frappe.db.commit()
    for tab in ("__school_run","__school_delivery","__school_link","__school_unsubscribe"):
        collation=frappe.db.sql("SELECT table_collation FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=%s",(tab,))[0][0]
        if collation!="utf8mb4_unicode_ci":
            if frappe.db.sql(f"SELECT 1 FROM {tab} LIMIT 1"):
                raise RuntimeError("Review nonempty table before collation change")
            frappe.db.sql(f"ALTER TABLE {tab} CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            if tab=="__school_link":
                frappe.db.sql("ALTER TABLE __school_link MODIFY digest CHAR(64) CHARACTER SET ascii NOT NULL, MODIFY target_hash CHAR(64) CHARACTER SET ascii")
    if not frappe.db.exists("DocType",DT):
        frappe.get_doc(dict(doctype="DocType",name=DT,custom=1,module="Custom",autoname="hash",
            title_field="subject",show_title_field_in_link=1,search_fields="subject",sort_field="modified",
            sort_order="DESC",quick_entry=0,allow_rename=0,track_changes=0,
            fields=[
                dict(fieldtype="Data",fieldname="subject",label="Тема",hidden=1,in_list_view=1),
                dict(fieldtype="Code",fieldname="payload_json",options="JSON",label="Настройки письма",hidden=1),
                dict(fieldtype="Data",fieldname="campaign_state",label="Состояние",read_only=1,hidden=1,default="Draft",no_copy=1),
                dict(fieldtype="HTML",fieldname="studio",label="Рассылка")],
            permissions=[dict(role="System Manager",read=1,write=1,create=1,select=1,report=1)]
            )).insert()
        frappe.db.commit()
        frappe.clear_cache(doctype=DT)
    meta=frappe.get_meta(DT,cached=False)
    if (not meta.custom or not all(meta.get_field(k) and meta.get_field(k).fieldtype==v for k,v in
        dict(subject="Data",payload_json="Code",campaign_state="Data",studio="HTML").items())
        or {p.role for p in meta.permissions}!={"System Manager"}):
        raise RuntimeError("Unexpected mailing schema or permissions")
    for kind in ("Contact","User"):
        if not frappe.get_meta(kind).has_field("custom_no_marketing_email"):
            raise RuntimeError("Missing opt-out field")
    print("Schema verified")


def text(filename):
    return (HERE/filename).read_text(encoding="utf-8").strip()


def scripts():
    yield (DT,"Form","(function(){\n"+text("blocks.js")+"\n"+text("compose.js")+"\n})();")
    yield (DT,"List",text("mailings_list.js"))
    for dt,view,key,label in [
        ("Email Queue","List","","Очередь писем"),("Contact","Form","contacts","Карточка контакта"),
        ("Contact","List","contacts","Выборка контактов"),("Email Group","Form","groups","Группа подписчиков"),
        ("LMS Course","Form","courses","Курс"),("LMS Batch","Form","batches","Поток")
    ]:
        yield (dt,view,text("mail_entry.js").replace("__DOC__",dt).replace("__MODE__",view)
               .replace("__KEY__",key).replace("__ORIGIN__",label))


def checksum(js):
    return hashlib.sha256(js.strip().replace("\r\n","\n").encode()).hexdigest()


def install_ui(mode):
    from frappe.desk.doctype.custom_sidebar.custom_sidebar import add_site_sidebar_item, get_customization
    if mode=="apply":
        add_site_sidebar_item("Email",dict(type="Link",label="Рассылки",link_type="DocType",
                                           link_to=DT,icon="send",open_in_new_tab=0))
        if not frappe.db.exists("Translation",{"language":"ru","source_text":DT}):
            frappe.get_doc(dict(doctype="Translation",language="ru",source_text=DT,
                                translated_text="Рассылка")).insert()
    if mode=="verify":
        sidebar=get_customization("Email",None)
        if not sidebar or not any(r.link_to==DT and not r.hidden for r in sidebar.sidebar_items):
            raise RuntimeError("Mailings navigation missing")
    previous=dict(frappe.conf.get("school_mail_scripts") or {})
    current={}
    changed=[]
    if mode=="disable" and frappe.db.sql("SELECT 1 FROM __school_run WHERE status IN ('Running','Scheduled') LIMIT 1"):
        raise RuntimeError("Stop outstanding campaigns before disabling")
    for dt,view,js in scripts():
        name="Рассылки школы - "+dt+" "+view
        exists=frappe.db.exists("Client Script",name)
        doc=frappe.get_doc("Client Script",name) if exists else frappe.get_doc(
            dict(doctype="Client Script",name=name,dt=dt,view=view,script=js,module="Custom",enabled=1))
        sig=checksum(js)
        if doc.dt!=dt or doc.view!=view or checksum(doc.script) not in (sig,previous.get(name)):
            raise RuntimeError("Review changed script "+name)
        if mode=="verify":
            if not exists or not doc.enabled or checksum(doc.script)!=sig:
                raise RuntimeError("Script not installed "+name)
        else:
            enabled=int(mode!="disable")
            if not exists or (doc.enabled!=enabled or sig!=checksum(doc.script)):
                doc.update(dict(enabled=enabled,script=js))
                doc.save() if exists else doc.insert()
                changed.append(dt)
        current[name]=sig
    if mode=="apply":
        insert_single_event("Cron",EVENT,"* * * * *")
    job=frappe.db.get_value("Scheduled Job Type",{"method":EVENT},["name","stopped","cron_format"],as_dict=True)
    if not job or job.cron_format!="* * * * *":
        raise RuntimeError("Scheduler missing")
    if mode=="verify":
        from lms.lms.school_mail import info
        if job.stopped or not info()["senders"]:
            raise RuntimeError("Missing worker or sender")
    else:
        active=int(mode!="disable")
        frappe.db.set_value("Scheduled Job Type",job.name,"stopped",1-active)
        frappe.db.commit()
        if previous!=current:
            update_site_config("school_mail_scripts",current)
        if frappe.conf.get(FLAG)!=active:
            update_site_config(FLAG,active)
        for dt in set(changed+[DT,"Scheduled Job Type"]):
            frappe.clear_cache(doctype=dt)
        frappe.clear_cache()
    print(mode,len(current),"client scripts verified")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("site")
    parser.add_argument("mode",choices=("prepare","apply","verify","disable"))
    parser.add_argument("--candidate",action="store_true")
    args=parser.parse_args()
    if args.candidate:
        assert args.mode=="prepare"
        import lms.lms
        lms.lms.__path__.insert(0,str(HERE))
    assert Path(args.site).name==args.site and Path(args.site,"site_config.json").is_file()
    frappe.init(site=args.site,sites_path=".")
    frappe.connect()
    try:
        assert frappe.session.user=="Administrator" and frappe.__version__=="16.53.0"
        assert frappe.db.db_type=="mariadb" and frappe.conf.host_name=="https://"+args.site
        assert frappe.get_system_settings("time_zone")=="Europe/Moscow"
        if args.mode=="prepare":
            schema()
        else:
            install_ui(args.mode)
    finally:
        frappe.db.rollback()
        frappe.destroy()

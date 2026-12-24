"""School newsletters. Editable Desk drafts are never themselves authority to send."""
import json
import secrets
from datetime import datetime

import frappe
from frappe.utils import now_datetime
from lms.lms import mail_links
from lms.lms.mail_audience import COLUMNS, audience, batches, people, proof as audience_proof
from lms.lms.mail_content import (DT, VARIABLES, context, design, parse_payload, personalize,
                                  require, valid_address)

POST = ["POST"]
TEST_PERSON = dict(first_name="Анна", middle_name="Ивановна", last_name="Примерова",
                   full_name="Примерова Анна Ивановна", email_id="example@example.org")


def allowed():
    if not (frappe.conf.get("school_mailings")==1 and frappe.conf.host_name=="https://"+frappe.local.site
            and "System Manager" in frappe.get_roles() and frappe.has_permission(DT,"write")):
        raise frappe.PermissionError


def senders():
    return [dict(name=r.name,email=r.email_id) for r in frappe.get_all(
        "Email Account",filters={"enable_outgoing":1},fields=["name","email_id","always_bcc"],
        order_by="default_outgoing desc") if not r.always_bcc and valid_address(r.email_id)]


def get_sender(p):
    sender = next((r for r in senders() if r["name"]==p["sender"]),None)
    require(sender,"Выберите действующего отправителя без скрытых копий.")
    return sender["email"]


def load_draft(name):
    require(isinstance(name,str) and name and len(name)<=140,"Сначала сохраните письмо.")
    doc = frappe.get_doc(DT,name,for_update=True)
    doc.check_permission("write")
    require(not frappe.db.sql("SELECT campaign FROM __school_run WHERE campaign=%s FOR UPDATE",(name,)),
            "Рассылка уже запускалась. Для повтора создайте копию.")
    p = parse_payload(doc.payload_json)
    require(not p["is_template"],"Для отправки создайте письмо из шаблона.")
    subject = (doc.subject or "").strip()
    p["html"],_,_ = design(subject,p,True)
    get_sender(p)
    require(personalize(subject,"",context(p),{"email_id":"test@example.org"})[0],
            "Добавьте текст в тему на случай, если имя получателя неизвестно.")
    return subject,p


def stats(names):
    if not names:
        return {}
    rows = frappe.db.sql("""
        SELECT d.campaign, COUNT(*) total,
        SUM(d.status='Sent' OR q.status='Sent') sent,
        SUM(d.status='Skipped') skipped,
        SUM(d.status='Error' OR q.status='Error') errors,
        SUM(d.opened_at IS NOT NULL) opens, SUM(d.clicked_at IS NOT NULL) unique_clicks,
        SUM(d.clicks) clicks, SUM(d.unsubscribed_at IS NOT NULL) unsubscribes,
        SUM(d.complaint_at IS NOT NULL) complaints
        FROM __school_delivery d LEFT JOIN `tabEmail Queue` q ON d.queue_id=q.name
        WHERE d.campaign IN %s AND d.is_test=0 GROUP BY d.campaign
    """,(names,),as_dict=True)
    result={}
    for row in rows:
        key=row.pop("campaign")
        item={k:int(v or 0) for k,v in row.items()}
        item["pending"]=max(0,item["total"]-sum(item[k] for k in ("skipped","sent","errors")))
        item["complaints"]=item["complaints"] or None  # no provider feedback feed
        result[key]=item
    return result


def template_choices():
    return frappe.db.sql("""
        SELECT name,subject FROM `tabSchool Mailing`
         WHERE JSON_VALID(payload_json) AND JSON_VALUE(payload_json,'$.is_template') IN ('true','1')
         ORDER BY modified DESC LIMIT 200
    """,as_dict=True)


@frappe.whitelist(methods=POST)
def info(name: str=""):
    allowed()
    data=dict(senders=senders(),templates=template_choices(),variables=VARIABLES,now=now_datetime(),
              status="Draft",error="",stats={},links=[])
    if name:
        frappe.get_doc(DT,name).check_permission("read")
        run=frappe.db.sql("SELECT status,subject,payload_json,track_opens,track_clicks FROM __school_run WHERE campaign=%s",(name,),as_dict=True)
        if run:
            data.update(run[0])
            data.update(stats=stats([name]).get(name,{}),links=mail_links.link_stats(name))
            if data["status"]=="Error":
                data["error"]="Подготовка остановлена. Проверьте настройки отправителя и журнал ошибок."
    return data


@frappe.whitelist(methods=POST)
def overview(names: str):
    allowed()
    names=json.loads(names)
    require(isinstance(names,list) and len(names)<=200 and all(isinstance(n,str) and len(n)<=140 for n in names),"Уточните выбор.")
    if not names:
        return []
    metrics=stats(names)
    rows=frappe.db.sql("""
        SELECT d.name, COALESCE(r.subject,d.subject) AS subject, r.status,
               COALESCE(r.send_at,d.modified) AS stamp,
               COALESCE(r.sender,JSON_VALUE(d.payload_json,'$.sender')) AS sender,
               JSON_VALUE(d.payload_json,'$.is_template') AS is_template,
               r.track_opens,r.track_clicks, r.source
        FROM `tabSchool Mailing` d LEFT JOIN __school_run r ON d.name=r.campaign
        WHERE d.name IN %s
    """,(names,),as_dict=True)
    for r in rows:
        r["stats"]=metrics.get(r.name)
        r["is_template"]=str(r.is_template).lower() in ("true","1") and not r.status
    return rows


@frappe.whitelist(methods=POST)
def history(contact: str):
    allowed()
    person=frappe.get_doc("Contact",contact)
    person.check_permission("read")
    if not person.email_id:
        return []
    return frappe.db.sql("""
        SELECT r.subject,r.source,d.campaign,d.status,d.sent_at,d.opened_at,d.clicked_at,d.clicks,
               d.unsubscribed_at,d.complaint_at
        FROM __school_delivery d JOIN __school_run r ON d.campaign=r.campaign
        WHERE d.email=%s AND d.is_test=0 ORDER BY r.send_at DESC LIMIT 100
    """,(person.email_id.strip().lower(),),as_dict=True)


@frappe.whitelist(methods=POST)
def inspect_mail(payload: str, subject: str="", contact: str=""):
    allowed()
    p=parse_payload(payload)
    body,warnings,links=design(subject,p)
    p["html"]=body
    addresses,excluded,duplicates=audience(p)
    person=TEST_PERSON
    if contact:
        doc=frappe.get_doc("Contact",contact)
        doc.check_permission("read")
        person={key:doc.get(key) for key in COLUMNS}
    title,rendered=personalize(subject,body,context(p),person)
    if not p["track_opens"] and p["track_clicks"]:
        warnings.append("Открытия будут видны только по переходам.")
    if body and "{unsubscribe_link}" not in body:
        rendered+='<p>Отписаться от рассылок</p>'
    if p["web_version"] and "{webversion_url}" not in body:
        rendered='<p>Открыть в браузере</p>'+rendered
    return dict(total=len(addresses),excluded=excluded,duplicates=duplicates,subject=title,
                html=rendered,warnings=warnings,links=links,proof=audience_proof(subject,p,addresses))


def queue_one(name, key, email, subject, p, fields, person, test=False):
    title,body=personalize(subject,p["html"],fields,person)
    opts={k:p[k] for k in ("track_opens","track_clicks","web_version")}
    opts["utm"]={k:p[k] for k in ("utm_source","utm_medium","utm_campaign") if p[k]}
    # Explicit service destinations must stay direct regardless of their path.
    opts["direct_urls"]=[fields[k] for k in ("url_personal","order_url","payment_url") if fields[k]]
    content=mail_links.prepare(key,email,body,opts)
    require(title and not any(k in content for k in ("{{","{%","{#","<!--email_open_check-->")),
            "Проверьте переменные и тему письма.")
    sender=get_sender(p)
    q=frappe.sendmail(recipients=[email],sender=sender,subject=("[Тест] " if test else "")+title,
                      message=content,raw_html=True,add_css=False,reference_doctype=DT,
                      reference_name=name,add_unsubscribe_link=0,now=False,delayed=True)
    require(q and q.email_account==p["sender"] and [r.recipient.lower() for r in q.recipients]==[email],
            "Адресат или отправитель изменился. Письмо не поставлено в очередь.")
    frappe.db.sql("UPDATE __school_delivery SET queue_id=%s,queued_at=%s,status='Queued' WHERE name=%s",
                  (q.name,now_datetime(),key))
    return q


@frappe.whitelist(methods=POST)
def test_mail(name: str, email: str):
    allowed()
    subject,p=load_draft(name)
    address=email.strip().lower()
    require(valid_address(address),"Укажите один адрес тестового получателя.")
    key=secrets.token_hex(16)
    frappe.db.sql("""INSERT INTO __school_delivery (name,campaign,email,status,is_test)
                     VALUES (%s,%s,%s,'Pending',1)""",(key,'test-'+key,address))
    queue_one(name,key,address,subject,p,context(p),{**TEST_PERSON,"email_id":address},True)
    return {"status":"Queued"}


def set_state(name,state):
    frappe.db.sql("UPDATE __school_run SET status=%s WHERE campaign=%s",(state,name))
    frappe.db.set_value(DT,name,"campaign_state",state,update_modified=False)


@frappe.whitelist(methods=POST)
def launch(name: str, proof: str):
    allowed()
    subject,p=load_draft(name)
    addresses,_,_=audience(p)
    require(addresses,"Нет доступных получателей.")
    require(secrets.compare_digest(proof, audience_proof(subject,p,addresses)),
            "Состав получателей или письмо изменились. Пересчитайте аудиторию и подтвердите заново.")
    now=now_datetime()
    due=datetime.fromisoformat(p["send_at"]) if p["send_at"] else now
    require(due>=now,"Дата отправки уже прошла. Скорректируйте время или выберите отправку сейчас.")
    status="Scheduled" if due>now else "Running"
    frappe.db.sql("""INSERT INTO __school_run
        (campaign,status,send_at,subject,sender,source,payload_json,track_opens,track_clicks)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (name,status,due,subject,p["sender"],p["source"] or "Рассылка",
         json.dumps(p,ensure_ascii=False),int(p["track_opens"]),int(p["track_clicks"])))
    for chunk in batches(addresses):
        frappe.db.sql("INSERT INTO __school_delivery (name,campaign,email,status) VALUES " +
                      ",".join(["(%s,%s,%s,'Pending')"]*len(chunk)),
                      tuple(v for email in chunk for v in (secrets.token_hex(16),name,email)))
    set_state(name,status)
    return {"status":status}


@frappe.whitelist(methods=POST)
def cancel(name: str):
    allowed()
    frappe.get_doc(DT,name).check_permission("write")
    row=frappe.db.sql("SELECT status FROM __school_run WHERE campaign=%s FOR UPDATE",(name,))
    require(row and row[0][0] in ("Scheduled","Running","Error"),"Рассылку уже нельзя остановить.")
    frappe.db.sql("UPDATE __school_delivery SET status='Skipped' WHERE campaign=%s AND status='Pending'",(name,))
    set_state(name,"Cancelled")
    return {"status":"Cancelled"}


def process_run(name,limit):
    active=frappe.db.sql("""SELECT subject,payload_json FROM __school_run
              WHERE campaign=%s AND status IN ('Scheduled','Running') AND send_at<=%s FOR UPDATE""",
              (name,now_datetime()),as_dict=True)
    if not active:
        return 0
    p=parse_payload(active[0].payload_json)
    require(frappe.db.exists(DT,name),"Документ не найден.")
    get_sender(p)
    fields=context(p)
    pool=frappe.db.sql("""SELECT name,email FROM __school_delivery WHERE campaign=%s
                  AND status='Pending' ORDER BY name LIMIT %s FOR UPDATE""",(name,limit),as_dict=True)
    if pool:
        emails=[d.email for d in pool]
        eligible=set(audience(p,emails)[0])
        profiles=people(emails)
        for d in pool:
            if d.email not in eligible:
                frappe.db.sql("UPDATE __school_delivery SET status='Skipped' WHERE name=%s",(d.name,))
                continue
            queue_one(name,d.name,d.email,active[0].subject,p,fields,
                      profiles.get(d.email,{"email_id":d.email}))
    pending=frappe.db.sql("""SELECT name FROM __school_delivery WHERE campaign=%s
                      AND status IN ('Queued','Pending') LIMIT 1""",(name,))
    set_state(name,"Running" if pending else "Completed")
    return len(pool)


def sync_queue():
    frappe.db.sql("""
        UPDATE __school_delivery d JOIN `tabEmail Queue` q ON q.name=d.queue_id
          SET d.status=q.status,d.sent_at=IF(q.status='Sent',q.modified,NULL)
        WHERE d.status IN ('Queued','Error') AND q.status IN ('Sent','Error') AND d.status!=q.status
    """)


def dispatch():
    """No public endpoint. Serial batches and a fresh suppression check before queueing."""
    if frappe.conf.get("school_mailings")!=1:
        return
    allowed()
    sync_queue()
    frappe.db.commit()
    if frappe.are_emails_muted() or frappe.utils.cint(frappe.db.get_default("suspend_email_queue")):
        return
    budget=frappe.utils.cint(frappe.conf.get("school_mailing_batch_size")) or 25
    budget=max(1,min(budget,100))
    for name in frappe.db.sql_list("""SELECT campaign FROM __school_run
            WHERE status IN ('Scheduled','Running') AND send_at<=%s ORDER BY send_at""",(now_datetime(),)):
        try:
            budget-=process_run(name,budget)
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            row=frappe.db.sql("SELECT status FROM __school_run WHERE campaign=%s FOR UPDATE",(name,))
            if row and row[0][0] in ("Scheduled","Running"):
                set_state(name,"Error")
            frappe.log_error(title="Подготовка рассылки",reference_doctype=DT,reference_name=name)
            frappe.db.commit()
        if budget<=0:
            break

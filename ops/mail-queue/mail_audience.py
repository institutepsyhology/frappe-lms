"""Resolve explicitly selected sources and exclusions. Never default to all contacts."""
from datetime import timedelta
import hashlib
import json
import frappe
from frappe.utils import now_datetime
from lms.lms.mail_content import require, valid_address, SOURCES

COLUMNS = ["email_id", "first_name", "middle_name", "last_name", "full_name"]
READERS = {
    "contacts": "SELECT email_id FROM `tabContact` WHERE name IN %s",
    "groups": "SELECT email FROM `tabEmail Group Member` WHERE email_group IN %s AND COALESCE(unsubscribed,0)=0",
    "courses": """SELECT u.email FROM `tabLMS Enrollment` e JOIN tabUser u ON u.name=e.member
                  WHERE e.course IN %s AND e.member_type='Student' AND u.enabled=1""",
    "batches": """SELECT u.email FROM `tabLMS Batch Enrollment` e JOIN tabUser u ON u.name=e.member
                  WHERE e.batch IN %s AND u.enabled=1""",
}


def batches(values, n=1000):
    for start in range(0,len(values),n):
        yield values[start:start+n]


def selection(p, prefix="", scope=None):
    for key, query in READERS.items():
        for chunk in batches(p[prefix+key]):
            extra = ""
            args = (chunk,)
            if scope:
                field = {"contacts":"email_id","groups":"email"}.get(key,"u.email")
                extra = " AND " + field + " IN %s"
                args += (scope,)
            for email in frappe.db.sql_list(query+extra, args):
                yield (email or "").strip().lower()


def blocked(addresses, hours):
    result = set()
    for chunk in batches(addresses):
        emails = frappe.db.sql_list("""
            SELECT email FROM __school_unsubscribe WHERE email IN %s
            UNION ALL SELECT email FROM `tabEmail Unsubscribe` WHERE email IN %s AND global_unsubscribe=1
            UNION ALL SELECT email_id FROM tabContact WHERE email_id IN %s
                AND (custom_no_marketing_email=1 OR unsubscribed=1)
            UNION ALL SELECT c.custom_avo_source_email FROM tabContact c
                WHERE (c.custom_no_marketing_email=1 OR c.unsubscribed=1) AND c.custom_avo_source_email IN %s
            UNION ALL SELECT a.email_id FROM `tabContact Email` a JOIN tabContact c ON c.name=a.parent
                WHERE a.parenttype='Contact' AND a.email_id IN %s AND (c.custom_no_marketing_email=1 OR c.unsubscribed=1)
            UNION ALL SELECT email FROM tabUser WHERE email IN %s
                AND (custom_no_marketing_email=1 OR unsubscribed=1 OR enabled=0)
            UNION ALL SELECT email FROM `tabEmail Group Member` WHERE email IN %s AND unsubscribed=1
        """,(chunk,)*7)
        if hours:
            emails += frappe.db.sql_list("""
                SELECT email FROM __school_delivery
                 WHERE email IN %s AND is_test=0 AND status IN ('Sent','Queued')
                   AND COALESCE(sent_at,queued_at)>%s
            """,(chunk,now_datetime()-timedelta(hours=hours)))
        result.update(s.strip().lower() for s in emails)
    return result


def audience(p, scope=None):
    seen = set()
    duplicates = missing = 0
    for email in selection(p, scope=scope):
        if not valid_address(email):
            missing += 1
        elif email in seen:
            duplicates += 1
        else:
            seen.add(email)
    if p["unopened_of"]:
        previous = frappe.db.sql("""
            SELECT track_opens FROM __school_run WHERE campaign=%s AND status='Completed'
        """,(p["unopened_of"],))
        require(previous and previous[0][0],"Повтор доступен после завершения рассылки с учётом открытий.")
        args = (p["unopened_of"],)
        stmt = """SELECT email FROM __school_delivery WHERE campaign=%s AND is_test=0
                  AND status='Sent' AND opened_at IS NULL"""
        if scope:
            args += (scope,)
            stmt += " AND email IN %s"
        old = set(frappe.db.sql_list(stmt,args))
        if any(p[k] for k in SOURCES):
            seen.intersection_update(old)
        else:
            seen = old
    before = len(seen)
    if seen:
        seen.difference_update(selection(p,"exclude_",scope))
        seen.difference_update(blocked(list(seen),p["frequency_hours"]))
    return sorted(seen), before-len(seen)+missing, duplicates


def proof(subject, p, addresses):
    canonical = json.dumps([subject.strip(),p,addresses],sort_keys=True,separators=(",",":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def people(emails):
    if not emails:
        return {}
    rows = frappe.db.sql("""SELECT email_id, first_name, middle_name, last_name, full_name
                           FROM tabContact WHERE email_id IN %s ORDER BY creation DESC""",(emails,),as_dict=True)
    result = {}
    for r in rows:
        email = r.email_id.strip().lower()
        if email in result:
            # Shared mailboxes must not receive somebody else's profile data.
            result[email] = {"email_id":email}
        else:
            result[email] = r
    return result

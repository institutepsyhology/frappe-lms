// Template for Desk form/list client scripts. No data is sent by these buttons.
(() => {
    const dt="__DOC__", mode="__MODE__", key="__KEY__", source="__ORIGIN__";
    if (!frappe.user.has_role("System Manager")) return;
    const list=()=>frappe.set_route("List","School Mailing");
    const create=ids=>{
        if (key && !ids.length) return frappe.msgprint("Отметьте получателей в списке контактов.");
        return frappe.new_doc("School Mailing",{payload_json:JSON.stringify({source,...(key?{[key]:ids}:{})})});
    };
    const history=async frm=>{
        const rows=(await frappe.call({method:"lms.lms.school_mail.history",type:"POST",
            args:{contact:frm.doc.name}})).message||[];
        if (!rows.length) return frappe.msgprint("Для этого адреса пока нет писем из раздела рассылок.");
        const dialog=new frappe.ui.Dialog({title:"История рассылок",size:"large",fields:[{fieldtype:"HTML",fieldname:"items"}]});
        const holder=dialog.fields_dict.items.$wrapper[0];
        const date=value=>value?frappe.datetime.str_to_user(value):"—";
        for(const r of rows) {
            const entry=document.createElement("div");
            entry.style.cssText="padding:12px 0;border-bottom:1px solid var(--border-color);overflow-wrap:anywhere";
            const a=document.createElement("a");
            a.href=frappe.utils.get_form_link("School Mailing",r.campaign);
            a.textContent=r.subject; a.style.fontWeight="600";
            const metrics=document.createElement("div");
            const state={Skipped:"Исключено",Pending:"Ожидает",Queued:"В очереди",Sent:"Отправлено",Error:"Ошибка"};
            metrics.textContent=[r.source,state[r.status]||"",r.sent_at?date(r.sent_at):"",
                r.opened_at?"Первое открытие "+date(r.opened_at):"",
                r.clicked_at?"Первый переход "+date(r.clicked_at)+" · Всего "+r.clicks:"",
                r.unsubscribed_at?"Отписка "+date(r.unsubscribed_at):"",
                r.complaint_at?"Жалоба "+date(r.complaint_at):""].filter(Boolean).join(" · ");
            entry.append(a,metrics);holder.append(entry);
        }
        dialog.show();
    };
    if(mode==="Form") {
        frappe.ui.form.on(dt,{refresh(frm){
            if(frm.is_new()) return;
            frm.add_custom_button("Написать письмо",()=>create([frm.doc.name]),"Рассылки");
            if(dt==="Contact") frm.add_custom_button("История писем",()=>history(frm),"Рассылки");
            frm.add_custom_button("Все рассылки",list,"Рассылки");
        }});
    } else {
        const cfg=frappe.listview_settings[dt] ||= {};
        if(cfg.schoolEntry) return;
        cfg.schoolEntry=true;
        const old=cfg.onload;
        cfg.onload=function(lv){
            old?.call(this,lv);
            lv.page.add_inner_button("Рассылки",list);
            if(key) lv.page.add_action_item("Написать выбранным",()=>create(lv.get_checked_items(true)));
            else lv.page.add_inner_button("Новое письмо",()=>create([]));
        };
    }
})();

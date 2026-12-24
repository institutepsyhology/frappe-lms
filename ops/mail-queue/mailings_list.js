// One row per mailing, irrespective of the number of SMTP deliveries.
(() => {
    "use strict";
    const dt="School Mailing";
    const labels=["Тема и отправитель","Дата, МСК","Отправлено","Открыли","Клики","Отписки","Ошибки","Жалобы"];
    const state={Draft:"Черновик",Running:"Отправляется",Scheduled:"Запланировано",Error:"Ошибка",
        Completed:"Завершено",Cancelled:"Отменено"};
    const fmt=n=>n==null?"—":Number(n).toLocaleString("ru-RU");
    const when=t=>String(t||"").slice(0,16).replace(/^(\d{4})-(\d\d)-(\d\d)[ T]/,"$3.$2.$1 ");
    const cfg=frappe.listview_settings[dt] ||= {};
    if(cfg.mailingList) return;
    cfg.mailingList=true;
    cfg.add_fields=["subject","modified","campaign_state"];
    const css=`
    .result.sm-list{container:sm-list/inline-size}
    .sm-list .list-row-container .list-row,.sm-list .list-row-container .list-row-head{height:auto!important;min-height:46px!important;padding:0 8px!important}
    .sm-list .list-row>.level-left,.sm-list .list-row-head>.level-left{flex:1!important;max-width:100%!important;width:100%!important;min-width:0}
    .sm-list .list-row>.level-right,.sm-list .list-row-head>.level-right{display:none!important}
    .sml-row{display:grid;width:100%;min-width:0;align-items:center;gap:6px;grid-template-columns:21px minmax(160px,2.6fr) minmax(80px,1fr) repeat(6,minmax(52px,1fr));text-align:center;font-size:13px;line-height:1.35;padding:11px 0;white-space:normal;font-variant-numeric:tabular-nums}
    .sml-row>span{overflow-wrap:anywhere}
    .sml-row>span:nth-child(2){text-align:left}
    .sml-row .select-like{width:20px!important;padding:0!important;margin:0!important}
    .sml-row small{display:block;color:var(--text-muted);font-size:12px;padding-top:3px}
    .sml-row a{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-weight:600;font-size:14px;color:var(--text-color)}
    .sml-row [data-hot]{color:var(--green-700,#00795a);font-weight:600}
    .sml-headers{font-size:12px;color:var(--text-muted)}
    .sml-legend{color:var(--text-muted);font-size:12px;line-height:1.55;margin:12px}
    @container sm-list (max-width:805px){
        .sml-row{grid-template-columns:20px minmax(100px,1fr) minmax(100px,1fr) 95px;gap:5px}
        .sml-row>span:nth-child(2){grid-column:2/4}
        .sml-row>span:nth-child(4),.sml-row>span:nth-child(7){grid-column:2}
        .sml-row>span[data-caption]{background:var(--subtle-fg);border-radius:6px;padding:5px 1px}
        .sml-row>span[data-caption]::before{display:block;content:attr(data-caption);font-size:11px;color:var(--text-muted);font-weight:400}
        .sml-headers>span:nth-child(n+4){display:none}
    }
    @container sm-list (max-width:390px){
        .sml-row{grid-template-columns:18px minmax(75px,1fr) minmax(70px,1fr) 74px}
    }`;
    function fill(box,r,doc) {
        const el=box.querySelectorAll(":scope > span");
        const a=box.querySelector("a");
        a.textContent=r?.subject||doc?.subject||"Без темы";
        const status=r?.is_template?"Шаблон":state[r?.status||doc?.campaign_state]||"Черновик";
        box.querySelector("small").textContent=[status,r?.sender,r?.source].filter(Boolean).join(" · ");
        el[2].textContent=when(r?.stamp||doc?.modified);
        const s=r?.stats;
        const values=[s?fmt(s.sent)+" из "+fmt(s.total):"—",
            s&&(r.track_opens||s.opens)?fmt(s.opens):"—",
            s&&r.track_clicks?fmt(s.clicks):"—",fmt(s?.unsubscribes),fmt(s?.errors),fmt(s?.complaints)];
        for(let i=0;i<values.length;i++) el[i+3].textContent=values[i];
        if(s?.opens) el[4].setAttribute("data-hot","1");
        if(s&&r.track_clicks) el[5].title="Уникальных получателей с переходами "+fmt(s.unique_clicks);
    }
    cfg.onload=lv=>{
        if(lv.smRows) return;
        lv.smRows=new Map();
        lv.get_no_result_message=()=>{
            const filtered=lv.filter_area?.get()?.length;
            return frappe.ui.empty_state.html({
                icon:"send", title:filtered?"Рассылки не найдены":"Здесь будут ваши рассылки",
                description:filtered?"Измените фильтры или очистите поиск.":
                    "Создайте письмо, выберите аудиторию и проверьте результат перед отправкой.",
                actions:lv.can_create?[{label:"Создать письмо",icon:"plus",css_class:"btn-new-doc"}]:[]
            });
        };
        lv.page.set_title("Рассылки");
        lv.page.add_inner_button("Группы подписчиков",()=>frappe.set_route("List","Email Group"));
        lv.page.add_inner_button("Очередь писем",()=>frappe.set_route("List","Email Queue"));
        lv.page.add_inner_button("Создать шаблон",()=>frappe.new_doc(dt,{payload_json:JSON.stringify({is_template:true})}));
        lv.$result.addClass("sm-list");
        if(!document.getElementById("sml-css")) {
            const style=document.createElement("style");style.id="sml-css";style.textContent=css;document.head.append(style);
        }
        const legend=document.createElement("div");
        legend.className="sml-legend";
        legend.textContent="Открытие отмечается при загрузке метки или переходе по ссылке со счётчиком. Прочерк означает, что данных нет. Жалобы почтовых служб автоматически не поступают.";
        lv.$result.after(legend);
        const checkbox='<span class="select-like"><input type="checkbox" class="list-header-checkbox list-check-all" aria-label="Выбрать все"></span>';
        lv.get_header_html=()=>lv.get_header_html_skeleton('<div class="sml-row sml-headers">'+checkbox+labels.map(l=>"<span>"+l+"</span>").join("")+'</div>','<span class="list-count"></span>');
        lv.get_left_html=doc=>{
            const box=document.createElement("div");
            box.className="sml-row";box.dataset.campaign=doc.name;
            box.innerHTML='<span class="select-like"><input class="list-row-checkbox" type="checkbox" aria-label="Выбрать"></span>'+
                '<span><a data-doctype="School Mailing"></a><small></small></span><span></span>'+
                labels.slice(2).map(l=>'<span data-caption="'+l+'"></span>').join("");
            const a=box.querySelector("a");
            a.dataset.name=box.querySelector("input").dataset.name=doc.name;
            a.setAttribute("href",lv.get_form_link(doc));
            fill(box,lv.smRows.get(doc.name),doc);
            return box.outerHTML;
        };
        lv.get_right_html=()=>"";
    };
    cfg.refresh=async lv=>{
        if(!lv.smRows) return;
        lv.page.set_title("Рассылки");
        lv.page.set_primary_action("Создать письмо",()=>frappe.new_doc(dt),"add");
        const seq=lv.smVersion=(lv.smVersion||0)+1;
        const ids=lv.data.map(r=>r.name);
        const cache=new Map();
        for(let i=0;i<ids.length;i+=200) {
            const res=await frappe.call({method:"lms.lms.school_mail.overview",type:"POST",
                args:{names:JSON.stringify(ids.slice(i,i+200))}});
            if(seq!==lv.smVersion)return;
            for(const row of res.message||[])cache.set(row.name,row);
        }
        lv.smRows=cache;
        lv.$result[0].querySelectorAll("[data-campaign]").forEach(box=>{
            const r=cache.get(box.dataset.campaign);
            if(r)fill(box,r);
        });
    };
})();

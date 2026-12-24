// School Mailing Desk form. Concatenated after mountMailEditor in a single Client Script.
(() => {
    "use strict";
    const DT = "School Mailing";
    const API = "lms.lms.school_mail.";
    const TYPES = {
        groups: ["Email Group", "Группы подписчиков"],
        courses: ["LMS Course", "Курсы"],
        batches: ["LMS Batch", "Потоки"],
        contacts: ["Contact", "Контакты"]
    };
    const STATUS = {
        Draft: "Черновик", Scheduled: "Запланировано", Running: "Отправляется",
        Completed: "Завершено", Cancelled: "Отменено", Error: "Ошибка"
    };
    const LINKS = {
        course_url:"Курс", telegram_url:"Telegram", webinar_url:"Вебинар",
        order_url:"Оформление заказа", payment_url:"Оплата"
    };
    const DESIGN = ["html", "blocks", "sender", ...Object.keys(LINKS)];
    const GROUP_KEYS = Object.keys(TYPES);
    const LISTS = GROUP_KEYS.concat(GROUP_KEYS.map(k => "exclude_" + k));
    const num = n => n == null ? "—" : Number(n).toLocaleString("ru-RU");
    const enc = value => String(value ?? "").replace(/[&<>"']/g, s =>
        ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[s]);
    const asDay = time => time ? time.slice(0,16).replace(/^(\d{4})-(\d\d)-(\d\d)[T ]/,"$3.$2.$1 ")+" МСК" : "Сразу";
    function readPayload(raw) {
        const p = typeof raw === "string" && raw ? JSON.parse(raw) : raw || {};
        if (!p || typeof p !== "object" || Array.isArray(p)) throw new Error("Некорректные настройки письма.");
        const out = {html:"", blocks:"", sender:"", source:"Рассылка", unopened_of:"",
            track_opens:true, track_clicks:false, web_version:false, is_template:false,
            send_at:"", frequency_hours:0, utm_source:"", utm_medium:"", utm_campaign:""};
        for (const key of Object.keys(LINKS)) out[key] = "";
        for (const key of Object.keys(out)) if (p[key] != null) out[key] = p[key];
        for (const key of LISTS) {
            if (p[key] != null && !Array.isArray(p[key])) throw new Error("Не удалось прочитать выбор получателей.");
            out[key] = [...new Set(p[key] || [])];
        }
        return out;
    }
    function applyDesign(p, template) {
        const design = readPayload(template.payload_json);
        for (const key of DESIGN) p[key] = design[key];
        return p;
    }
    function repeatPayload(p, id, subject="") {
        const clone = readPayload(p);
        clone.send_at = "";
        clone.is_template = false;
        if (id) {
            clone.unopened_of = id;
            clone.source = "Повтор без открытия";
            for (const key of GROUP_KEYS) {
                if ((key==="courses" && (subject+p.html).includes("{course}")) ||
                    (key==="batches" && (subject+p.html).includes("{batch}"))) continue;
                clone[key] = [];
            }
        }
        return clone;
    }
    function formatURL(raw) {
        if (/^\{[a-z_]+\}$/.test(raw)) return "Подстановка " + raw;
        if (/^mailto:/i.test(raw)) return "Электронная почта";
        if (/^tel:/i.test(raw)) return "Телефон";
        try {
            const url = new URL(raw);
            if (!/^https?:$/.test(url.protocol)) return "Служебная ссылка";
            return url.host + url.pathname.replace(/[\w-]{25,}/g, "…") + (url.search || url.hash ? "…" : "");
        } catch {
            return "Проверьте адрес";
        }
    }
    // A detached template is inert. Only build an iframe from an allow-list of visual elements.
    // No preview should hit a production pixel, unsubscribe URL, or external image.
    function previewHTML(html) {
        const t = document.createElement("template");
        t.innerHTML = String(html || "");
        const keep = new Set(("A B BIG BLOCKQUOTE BR CAPTION CENTER CODE COL COLGROUP DD DEL DIV DL DT EM FIGCAPTION " +
            "FIGURE FONT H1 H2 H3 H4 H5 H6 HR I IMG INS LI OL P PRE S SMALL SPAN STRIKE STRONG SUB SUP TABLE " +
            "TBODY TD TFOOT TH THEAD TR U UL").split(" "));
        const attrs = new Set(["align","alt","bgcolor","border","cellpadding","cellspacing","color","colspan",
            "dir","face","height","rowspan","size","style","valign","width"]);
        for (const el of t.content.querySelectorAll("*")) {
            if (!keep.has(el.tagName)) {
                el.remove();
                continue;
            }
            for (const attr of [...el.attributes]) {
                if (!attrs.has(attr.name) || /url\s*\(|@import/i.test(attr.value)) el.removeAttribute(attr.name);
            }
        }
        return '<!doctype html><html lang="ru"><head><meta charset="utf-8">' +
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">' +
            '<style>body{font:15px/1.55 system-ui,sans-serif;margin:14px;overflow-wrap:anywhere;color:#232b32}a{color:#127469;text-decoration:underline}img,table{max-width:100%}img{background:#f1f4f6}</style></head><body>' +
            t.innerHTML + '</body></html>';
    }
    async function rpc(method, args) {
        const result = await frappe.call({method:API + method, type:"POST", args});
        if (result.exc || !result.message) throw new Error("Ответ не получен. Проверьте статус рассылки.");
        return result.message;
    }
    const CSS = `
.sm-studio{container:sm / inline-size;--sm-line:var(--border-color,#dde3e8);--sm-accent:#106a61;--sm-surface:var(--card-bg,#fff);--sm-wash:var(--subtle-fg,#f5f7f9);color:var(--text-color,#17252b);font-size:14px;line-height:1.45}
[data-theme=dark] .sm-studio{--sm-accent:#71d7c8}
.sm-studio .sm-section{border:1px solid var(--sm-line);border-radius:13px;padding:17px 18px;background:var(--sm-surface);margin:0 0 13px;min-width:0}
.sm-studio .sm-band,.sm-studio .sm-actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px}
.sm-studio .sm-band{justify-content:space-between;margin:0 0 13px}
.sm-studio .sm-row{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 18px}
.sm-studio .sm-row>*{min-width:0}
.sm-studio .sm-col{display:flex;flex-direction:column;gap:6px;font-size:13px;font-weight:500;margin:0}
.sm-studio .sm-wide{grid-column:1/-1}
.sm-studio .sm-badge,.sm-studio .sm-count{background:color-mix(in srgb,var(--sm-accent) 9%,transparent);color:var(--sm-accent);font-weight:600;font-size:12px;padding:5px 10px;border-radius:12px;overflow-wrap:anywhere}
.sm-studio .sm-title{font-weight:620;font-size:16px;letter-spacing:-.018em;overflow-wrap:anywhere;margin:0}
.sm-studio .sm-note{font-size:12.5px;color:var(--text-muted,#61717a);font-weight:400;line-height:1.45;overflow-wrap:anywhere}
.sm-studio .sm-input{border:1px solid var(--sm-line);padding:8px 11px;border-radius:8px;color:inherit;background:var(--sm-surface);font:inherit;font-weight:400;min-height:38px;width:100%;min-width:0;max-width:100%;box-sizing:border-box}
.sm-studio .sm-subject{font-size:17px;font-weight:520;padding:10px 12px}
.sm-studio .sm-input:focus,.sm-studio .sm-btn:focus-visible,.sm-studio .sm-fold>summary:focus-visible{outline:2px solid var(--sm-accent);outline-offset:1px}
.sm-studio .sm-btn{border:1px solid var(--sm-line);padding:7px 12px;font-size:13px;line-height:20px;font-weight:550;background:var(--sm-surface);color:inherit;border-radius:8px;cursor:pointer}
.sm-studio .sm-btn:hover{border-color:var(--sm-accent);color:var(--sm-accent)}
.sm-studio .sm-btn.sm-main{color:#fff;background:#106a61;border-color:#106a61}
.sm-studio .sm-btn.sm-main:hover{background:#0a554d}
.sm-studio .sm-btn:disabled{cursor:default;opacity:.54}
.sm-studio .sm-fold>summary{display:list-item;font-weight:560;font-size:14px;cursor:pointer;line-height:1.5;color:inherit}
.sm-studio .sm-fold>summary::marker{color:var(--sm-accent)}
.sm-studio .sm-fold>summary+.sm-row,.sm-studio .sm-gap{margin-top:13px}
.sm-studio .sm-check{display:flex;align-items:flex-start;gap:9px;font-size:14px;font-weight:520;cursor:pointer;margin:0}
.sm-studio .sm-check input{margin:3px 0 0;width:16px;height:16px;flex-shrink:0;accent-color:var(--sm-accent)}
.sm-studio .sm-check .sm-note{margin-top:3px;display:block}
.sm-studio .sm-field .form-group{margin-bottom:0}
.sm-studio .sm-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:8px;margin-top:12px}
.sm-studio .sm-card{border-radius:10px;padding:12px;background:var(--sm-wash)}
.sm-studio .sm-card b{display:block;font-size:21px;line-height:1.3;font-weight:590;font-variant-numeric:tabular-nums}
.sm-studio .sm-report{width:100%;margin-top:10px;font-size:13px}
.sm-studio .sm-report td,.sm-studio .sm-report th{padding:8px 5px;border-bottom:1px solid var(--sm-line);text-align:right}
.sm-studio .sm-report td:first-child,.sm-studio .sm-report th:first-child{text-align:left;overflow-wrap:anywhere}
.sm-studio .sm-preview{width:100%;border-radius:8px;border:1px solid var(--sm-line);background:white;height:390px;display:block;margin:10px auto}
.sm-studio .sm-error{color:var(--red-700,#b02933);overflow-wrap:anywhere}
.sm-studio .sm-flex{flex:1 1 190px;min-width:0}
.sm-studio .sm-actions .sm-widebox{min-width:0;max-width:100%;width:260px}
.sm-studio [hidden]{display:none!important}
@container sm (max-width:610px){
 .sm-studio .sm-row{grid-template-columns:minmax(0,1fr);gap:12px}
 .sm-studio .sm-section{padding:13px 11px}
 .sm-studio .sm-btn{padding:7px 10px}
 .sm-studio .sm-band,.sm-studio .sm-actions{gap:8px}
 .sm-studio .sm-btn.sm-main{flex:1 1 auto}
 .sm-studio .sm-actions .sm-widebox{width:100%}
}
`;
    const button = (action, label, accent=false) => `<button type="button" class="sm-btn${accent?" sm-main":""}" data-act="${action}">${label}</button>`;
    function displayPreview(target, html) {
        const frame = document.createElement("iframe");
        frame.className = "sm-preview";
        frame.title = "Предпросмотр письма";
        frame.setAttribute("sandbox","");
        frame.referrerPolicy = "no-referrer";
        frame.srcdoc = previewHTML(html);
        target.replaceChildren(frame);
        return frame;
    }
    function showDialog(title, label, content, proceed) {
        const dialog = new frappe.ui.Dialog({
            title, size:"large", fields:[{fieldtype:"HTML", fieldname:"review"}],
            primary_action_label:label,
            primary_action() {
                if (!dialog.__confirmed) {
                    dialog.__confirmed = true;
                    dialog.hide();
                    proceed?.();
                }
            }
        });
        const shell = document.createElement("div");
        shell.className = "sm-studio";
        shell.innerHTML = content;
        dialog.fields_dict.review.$wrapper[0].replaceChildren(shell);
        dialog.show();
        return shell;
    }
    function renderEditor(s) {
        const {p, root, info} = s;
        const input = (k,title,type="text",extra="") =>
            `<label class="sm-col">${title}<input data-key="${k}" class="sm-input" type="${type}" ${extra}></label>`;
        const check = (k,title,hint="") =>
            `<label class="sm-check"><input type="checkbox" data-key="${k}"><span>${title}<span class="sm-note">${hint}</span></span></label>`;
        const field = key => `<div class="sm-field" data-field="${key}"></div>`;
        const options = (rows, label) => rows.map(r=>`<option value="${enc(r.name)}">${enc(label(r))}</option>`).join("");
        const audienceSet = prefix => GROUP_KEYS.map(key=>field(prefix+key)).join("");
        const templ = (info.templates||[]).filter(t=>t.name!==s.frm.doc.name);
        const senderChoices = options(info.senders || [],r=>r.email && r.email!==r.name ? r.name+" · "+r.email : r.name);
        const templateChoices = options(templ,r=>r.subject || r.name);
        const linksOpen = Object.keys(LINKS).some(key=>p[key]);
        root.innerHTML = `
          <div class="sm-band">
            <div class="sm-actions"><span class="sm-badge" data-ui="state"></span><span class="sm-note">${enc(p.source)}</span></div>
            <div class="sm-actions"><span class="sm-note" data-ui="saved" role="status"></span>${button("save","Сохранить черновик")}</div>
          </div>
          <div class="sm-section">
            <div class="sm-band"><h3 class="sm-title">Письмо</h3>${button("preview","Предпросмотр")}</div>
            <div class="sm-row">
              <label class="sm-col sm-wide">Тема<input type="text" class="sm-input sm-subject" maxlength="140" placeholder="Что увидит получатель" data-key="subject"></label>
              <label class="sm-col">Отправитель<select class="sm-input" data-key="sender"><option value="">${senderChoices ? "Выберите отправителя":"Нет активной почты"}</option>${senderChoices}</select></label>
              <div class="sm-col"><span>Шаблон письма</span><div class="sm-actions">
                <select class="sm-input sm-flex" data-ui="template" aria-label="Шаблон письма"><option value="">${templateChoices ? "Выберите шаблон":"Нет сохранённых шаблонов"}</option>${templateChoices}</select>
                ${button("template","Применить")}
              </div></div>
            </div>
            <div class="sm-gap" data-ui="editor"></div>
            <details class="sm-gap sm-fold" ${linksOpen?"open":""}><summary>Ссылки для подстановки</summary>
              <div class="sm-row">${Object.entries(LINKS).map(([k,v])=>input(k,v+" · {"+k+"}","url",'placeholder="https://"')).join("")}</div>
            </details>
            <div class="sm-gap">${check("is_template","Сохранить как шаблон","Для отправки создайте новое письмо на основе этого шаблона.")}</div>
            <div class="sm-gap" data-ui="from_template">${button("use","Создать рассылку по шаблону",true)}</div>
          </div>
          <div data-ui="recipients" class="sm-section">
            <div class="sm-band"><h3 class="sm-title">Получатели</h3><div class="sm-actions">
               <span class="sm-note" role="status" data-ui="count"></span>${button("count","Рассчитать")}
            </div></div>
            ${p.unopened_of ? `<div class="sm-badge">Только без зарегистрированного открытия · ${enc(p.unopened_of)}</div>` :
                `<div class="sm-row">${audienceSet("")}</div>`}
            <details class="sm-gap sm-fold" ${LISTS.some(k=>k.startsWith("exclude_")&&p[k].length)?"open":""}>
              <summary>Исключить получателей</summary>
              <div class="sm-row">${audienceSet("exclude_")}</div>
            </details>
            <p class="sm-gap sm-note" style="margin-bottom:0">По одному письму на адрес. Исключения и отписки имеют приоритет.</p>
          </div>
          <div class="sm-section" data-ui="options">
            <div class="sm-band"><h3 class="sm-title">Учёт и доставка</h3></div>
            <div class="sm-row">
              ${check("track_opens","Отслеживать открытия","В письмо добавится внешняя картинка 1 × 1. Почтовик может её заблокировать.")}
              ${check("track_clicks","Заменить ссылки на ссылки-счётчики","Только в этой рассылке. Переход засчитывается как открытие.")}
              ${check("web_version","Разрешить веб-версию","Увидеть её сможет любой, у кого есть ссылка.")}
              ${input("frequency_hours","Минимум часов между рассылками","number",'min="0" step="1"')}
            </div>
            <details class="sm-gap sm-fold" ${p.utm_source||p.utm_medium||p.utm_campaign?"open":""}>
              <summary>UTM-метки для аналитики</summary>
              <div class="sm-row">${input("utm_source","Источник · utm_source")}${input("utm_medium","Канал · utm_medium")}${input("utm_campaign","Кампания · utm_campaign")}</div>
              <div class="sm-note sm-gap">Оставьте все поля пустыми, чтобы не добавлять метки.</div>
            </details>
          </div>
          <div class="sm-section" data-ui="delivery">
            <div class="sm-band"><h3 class="sm-title">Проверка и отправка</h3></div>
            <div class="sm-row">
              ${field("preview_contact")}
              <div class="sm-col" data-ui="test"><label for="sm-test-dest">Адрес для теста</label>
                <div class="sm-actions"><input type="email" id="sm-test-dest" data-ui="test_email" placeholder="Один адрес" class="sm-input sm-flex" autocomplete="off">
                ${button("test","Тестовое письмо")}</div>
              </div>
            </div>
            <div class="sm-band sm-gap">
              <div class="sm-actions">${button("preview","Предпросмотр")}<span class="sm-note">Выбранный контакт используется только для просмотра.</span></div>
            </div>
            <div data-ui="launch">
              <div class="sm-row">
                <label class="sm-col">Когда отправить<select class="sm-input" data-ui="timing"><option value="now">Сразу после подтверждения</option><option value="later">По расписанию</option></select></label>
                <div data-ui="schedule">${input("send_at","Дата и время по Москве","datetime-local")}</div>
              </div>
              <div class="sm-actions sm-gap" style="justify-content:flex-end">${button("launch","Проверить и отправить",true)}</div>
            </div>
          </div>
          <div class="sm-error" role="alert" data-ui="failure"></div>`;
        const ui = s.ui;
        const timing = ui("timing");
        timing.value = p.send_at ? "later" : "now";
        function optionsChanged() {
            ui("state").textContent = p.is_template ? "Шаблон" : "Черновик";
            ui("recipients").hidden = ui("launch").hidden = ui("test").hidden = !!p.is_template;
            ui("from_template").hidden = !p.is_template;
            ui("schedule").hidden = timing.value === "now";
            root.querySelector('[data-act="save"]').textContent = p.is_template ? "Сохранить шаблон" : "Сохранить черновик";
            root.querySelector('[data-act="launch"]').textContent = timing.value === "now" ? "Проверить и отправить" : "Проверить и запланировать";
        }
        timing.onchange = () => {
            if (timing.value === "now") {
                p.send_at = "";
                root.querySelector('[data-key="send_at"]').value = "";
            }
            touch(s);
            optionsChanged();
        };
        const enterValue = node => {
            const k = node.dataset.key;
            if (node.type==="checkbox") node.checked=!!p[k];
            else if (k==="subject") node.value=s.subject;
            else if (k==="send_at") node.value=(p[k]||"").slice(0,16).replace(" ","T");
            else node.value=p[k]??"";
            const changed=()=>{
                if (k==="subject") s.subject=node.value;
                else if (k==="send_at") p[k]=node.value?node.value.replace("T"," ")+":00":"";
                else if (node.type==="number") p[k]=Number(node.value)||0;
                else if (node.type==="checkbox") p[k]=node.checked;
                else p[k]=node.value;
                if (k==="is_template") {
                    optionsChanged();
                    if (p[k]) {
                        timing.value="now";
                        timing.onchange();
                    }
                }
                touch(s);
            };
            node.addEventListener(node.type==="checkbox"||node.tagName==="SELECT" ? "change":"input",changed);
        };
        root.querySelectorAll("[data-key]").forEach(enterValue);
        const choices = info.senders||[];
        if (!p.sender && choices.length===1) {
            p.sender=choices[0].name;
            root.querySelector('[data-key="sender"]').value=p.sender;
        }
        for (const el of root.querySelectorAll("[data-field]")) {
            const k=el.dataset.field, preview=k==="preview_contact";
            const [dt,label]=TYPES[preview ? "contacts":k.replace(/^exclude_/,"")];
            const df={fieldtype:preview?"Link":"MultiSelectList",fieldname:"school_mail_"+k,options:dt,
                label:preview?"Контакт для предпросмотра":label,
                placeholder:dt==="Contact"?"Поиск по имени или адресу":"Выберите из списка",
                get_data:txt=>frappe.db.get_link_options(dt,txt,{},40)};
            const control=frappe.ui.form.make_control({parent:$(el),df,render_input:true});
            if (preview) {
                s.previewContact=control;
                continue;
            }
            // Desk 16 defaults to an unlimited lookup and inserts labels as HTML.
            // Limit search results, retain the full selection and escape only at paint time.
            if (control.$list_wrapper) {
                const draw=control.set_selectable_items.bind(control);
                control.set_selectable_items=rows=>draw(rows.map(r=>({...r,label:enc(r.label||r.value),
                    description:enc(r.description||"")})));
                control.set_status=text=>control.$list_wrapper.find(".status-text").text(
                    control.values.length?text:df.placeholder);
                control.$list_wrapper.find(".select-all-options").text("Выбрать показанные");
                control.$list_wrapper.find(".clear-selections").text("Очистить");
            }
            if (p[k].length) control.set_value([...p[k]]);
            if (p[k].length && p[k].length<=40 && control.$list_wrapper && dt!=="Email Group") {
                // A recovered draft otherwise shows only the internal course/contact ID.
                const labelField=dt==="Contact"?"full_name":"title";
                const ids=[...p[k]];
                frappe.db.get_list(dt,{filters:{name:["in",ids]},fields:["name",labelField],
                    limit_page_length:ids.length}).then(rows=>{
                    if (!current(s)||JSON.stringify(control.values)!==JSON.stringify(ids)) return;
                    const names=new Map(rows.map(r=>[r.name,r[labelField]||r.name]));
                    control._selected_values=ids.map(id=>({value:id,label:names.get(id)||id,description:id}));
                    if(ids.length===1) control.set_status(names.get(ids[0])||ids[0]);
                }).catch(()=>{ /* IDs remain visible if the title is unavailable. */ });
            }
            control.df.onchange=()=>{
                const next=[...new Set(control.values||control.get_value()||[])];
                if (JSON.stringify(next)!==JSON.stringify(p[k])) {
                    p[k]=next;
                    touch(s);
                }
            };
        }
        s.editor=mountMailEditor(ui("editor"),{
            html:p.html, blocks:p.blocks, variables:info.variables||{}, readOnly:false,
            onChange(html,blocks) {
                if (p.html===html && p.blocks===blocks) return;
                Object.assign(p,{html,blocks});
                touch(s);
            }
        });
        optionsChanged();
        root.querySelector('[data-act="template"]').disabled=!templ.length;
        ui("template").disabled=!templ.length;
    }
    function renderReport(s) {
        const {info,p,root}=s, stats=info.stats||{}, links=info.links||[];
        const metrics=[
            ["Получателей",stats.total],["Отправлено",stats.sent],["В очереди",stats.pending],["Пропущено",stats.skipped],["Ошибок",stats.errors],
            ["Открыли",p.track_opens||p.track_clicks?stats.opens:null],
            ["Перешли",p.track_clicks?stats.unique_clicks:null],["Всего кликов",p.track_clicks?stats.clicks:null],
            ["Отписались",stats.unsubscribes],["Жалоб",stats.complaints]
        ];
        const repeat=info.status==="Completed" && p.track_opens && stats.sent>stats.opens;
        root.innerHTML=`
          <div class="sm-section">
            <div class="sm-band">
              <span class="sm-badge">${enc(STATUS[info.status]||"Статус неизвестен")}</span>
              <div class="sm-actions">${button("reload","Обновить")}${button("copy","Создать копию")}
              ${repeat?button("repeat","Повторить без открытий"):""}
              ${info.status==="Scheduled"?button("cancel","Отменить отправку"):
                  info.status==="Running"&&stats.pending?button("cancel","Остановить подготовку"):""}</div>
            </div>
            <h3 class="sm-title">${enc(s.subject||"Без темы")}</h3>
            <div class="sm-note sm-gap">${[p.source, p.sender, p.send_at && asDay(p.send_at)].filter(Boolean).map(enc).join(" · ")}</div>
            <div class="sm-error">${enc(info.error||"")}</div>
            <div class="sm-metrics">${metrics.map(([label,n])=>`<div class="sm-card"><span class="sm-note">${label}</span><b>${num(n)}</b></div>`).join("")}</div>
            <div class="sm-note sm-gap">Учитываются зарегистрированные события. Блокировка картинок может скрыть открытие, а почтовые сервисы могут загружать изображения или проверять ссылки автоматически. Прочерк означает отсутствие данных.</div>
            ${links.length ? `<table class="sm-report"><thead><tr><th>Ссылка</th><th>Перешли</th><th>Кликов</th></tr></thead><tbody>${links.map(r=>`<tr><td>${enc(formatURL(r.url))}</td><td>${num(r.unique_clicks)}</td><td>${num(r.clicks)}</td></tr>`).join("")}</tbody></table>`:""}
          </div>
          <details class="sm-section sm-fold"><summary>Исходный макет письма</summary>
            <div class="sm-note sm-gap">Без подстановок, загрузки внешних картинок и переходов.</div>
            <div data-ui="report_body"></div>
          </details>
          <div class="sm-error" role="alert" data-ui="failure"></div>`;
        displayPreview(s.ui("report_body"),p.html);
    }

    function current(s) {
        return s.frm.__mailStudio === s && s.frm.doc.name===s.name && s.root.isConnected;
    }
    function hint(s,value,error=false) {
        const field=s.ui("saved");
        if (field) {
            field.textContent=value;
            field.classList.toggle("sm-error",error);
        }
    }
    function failure(s,e) {
        if (!current(s)) return;
        const message=e instanceof Error ? e.message : "Не удалось выполнить действие. Проверьте данные и соединение.";
        s.ui("failure").textContent=message;
        if (s.frm.is_dirty()) hint(s,"Изменения не сохранены",true);
        frappe.show_alert({message:enc(message),indicator:"red"});
    }
    function sync(s) {
        s.frm.doc.subject=s.subject;
        s.frm.doc.payload_json=JSON.stringify(s.p);
    }
    function touch(s) {
        if (!current(s)||s.info.status!=="Draft") return;
        s.rev++;
        sync(s);
        if (!s.frm.is_dirty()) s.frm.dirty();
        s.ui("count").textContent="";
        s.ui("failure").textContent="";
        hint(s,"Есть изменения");
        clearTimeout(s.timer);
        // Never save an untouched new message or cause network activity from an inactive form.
        s.timer=setTimeout(function autoSave(){
            if (!current(s)||!s.frm.is_dirty()||!s.root.getClientRects().length) return;
            if (s.busy||s.saving) {
                s.timer=setTimeout(autoSave,1000);
                return;
            }
            save(s).catch(e=>failure(s,e));
        },3200);
    }
    async function save(s) {
        clearTimeout(s.timer);
        if (s.saving) await s.saving;
        if (!current(s)) throw new Error("Открыта другая рассылка.");
        const {frm}=s;
        const payload=JSON.stringify(s.p);
        if (frm.doc.subject!==s.subject||frm.doc.payload_json!==payload) {
            sync(s);
            if (!frm.is_dirty()) frm.dirty();
        }
        if (!frm.is_new()&&!frm.is_dirty()) return;
        const before=s.rev;
        hint(s,"Сохраняю…");
        s.saving=Promise.resolve().then(()=>frm.save());
        try {
            await s.saving;
            if (frm.__mailStudio!==s) return;
            s.name=frm.doc.name;
            if (frm.is_new()) throw new Error("Не удалось сохранить рассылку.");
            if (s.rev!==before) {
                sync(s);
                if (!frm.is_dirty()) frm.dirty();
                hint(s,"Есть новые изменения");
                return;
            }
            if (frm.is_dirty()) throw new Error("Изменения не сохранены.");
            s.savedName=frm.doc.name;
            s.savedPayload=frm.doc.payload_json;
            s.justSavedUntil=Date.now()+1800;
            hint(s,"Сохранено");
        } finally {
            s.saving=null;
        }
    }
    function sender(s) {
        return s.info.senders.find(r=>r.name===s.p.sender)?.email || "";
    }
    function assertReady(s,forLaunch) {
        if (!s.subject.trim()) throw new Error("Укажите тему письма.");
        const issues=s.editor.issues?.()||[];
        if (issues.length) throw new Error(issues.join(" "));
        if (!s.p.html.trim()) throw new Error("Добавьте содержимое письма.");
        if (!sender(s)) throw new Error("Выберите доступного отправителя.");
        if (!forLaunch) return;
        if (s.p.is_template) throw new Error("Сначала создайте рассылку на основе шаблона.");
        if (!s.p.unopened_of&&!GROUP_KEYS.some(k=>s.p[k].length)) throw new Error("Выберите получателей.");
        if (s.ui("timing").value==="later"&&!s.p.send_at) throw new Error("Укажите дату и время отправки.");
        if (s.p.frequency_hours<0||s.p.frequency_hours>8760||!Number.isInteger(s.p.frequency_hours)) throw new Error("Укажите целое число часов от 0 до 8760.");
    }
    async function inspect(s,preview=false) {
        const revision=s.rev;
        const response=await rpc("inspect_mail",{
            payload:JSON.stringify(s.p),subject:s.subject,contact:preview?s.previewContact.get_value()||"":""
        });
        if (!current(s)||s.rev!==revision) throw new Error("Настройки изменились. Повторите проверку.");
        s.ui("count").textContent=`Получат ${num(response.total)} · Исключено ${num(response.excluded)} · Дублей ${num(response.duplicates)}`;
        return response;
    }
    function review(s,result,launch) {
        if (launch&&(!result.proof||!Number(result.total))) throw new Error("Нет получателей для отправки.");
        const rev=s.rev;
        const warnings=[...new Set([...(result.warnings||[]),...(s.editor.issues?.()||[])])];
        const urls=result.links||[];
        const caption=s.p.send_at?"Запланировать":"Отправить";
        const summary=`<div class="sm-title">${enc(result.subject||s.subject||"Без темы")}</div>
            <p class="sm-note sm-gap">${enc(sender(s))} · ${enc(asDay(s.p.send_at))}</p>
            ${launch ? `<p><strong>${enc(s.ui("count").textContent)}</strong></p>
                <p class="sm-note">${s.p.track_clicks?"Ссылки заменятся на счётчики":"Без замены ссылок"} · ${s.p.track_opens?"С меткой открытия":"Без метки открытия"}</p>`:""}
            ${warnings.length?`<ul class="sm-error">${warnings.map(w=>`<li>${enc(w)}</li>`).join("")}</ul>`:""}
            <div class="sm-actions">${button("desktop","Компьютер")}${button("mobile","Телефон")}
              <span class="sm-note">Внешние изображения и переходы отключены.</span></div>
            <div data-preview></div>
            ${urls.length?`<details class="sm-fold"><summary>Ссылки в письме · ${num(urls.length)}</summary><ul class="sm-note">${urls.map(url=>`<li>${enc(formatURL(url))}</li>`).join("")}</ul></details>`:""}`;
        const shell=showDialog(launch?"Подтвердите отправку":"Предпросмотр",
            launch?caption+" · "+num(result.total):"Закрыть",summary,launch?()=>{
                invoke(s,async()=>{
                    if (s.rev!==rev||s.frm.is_dirty()) throw new Error("Настройки изменились. Повторите проверку.");
                    assertReady(s,true);
                    await rpc("launch",{name:s.name,proof:result.proof});
                    if (current(s)) await reload(s);
                });
            }:null);
        const frame=displayPreview(shell.querySelector("[data-preview]"),result.html);
        shell.querySelector('[data-act="mobile"]').onclick=()=>{frame.style.maxWidth="375px";};
        shell.querySelector('[data-act="desktop"]').onclick=()=>{frame.style.maxWidth="100%";};
    }
    async function reload(s) {
        s.invalidate=true;
        await s.frm.reload_doc();
    }
    async function invoke(s,fn) {
        if (s.busy||!current(s)) return;
        s.busy=true;
        const buttons=[...s.root.querySelectorAll("button[data-act]:not(:disabled)")];
        buttons.forEach(b=>b.disabled=true);
        s.ui("failure").textContent="";
        try {
            await fn();
        } catch(e) {
            failure(s,e);
        } finally {
            s.busy=false;
            buttons.forEach(b=>b.disabled=false);
        }
    }
    async function action(s,key) {
        const {frm,p}=s;
        if (key==="reload") return reload(s);
        if (key==="copy"||key==="repeat") {
            const payload=repeatPayload(p,key==="repeat"?s.name:"",s.subject);
            const original=readPayload(frm.doc.payload_json);
            if(original.blocks && original.html) {
                payload.blocks=original.blocks;
                payload.html=original.html;
            }
            return frappe.new_doc(DT,{subject:s.subject,payload_json:JSON.stringify(payload)});
        }
        if (key==="cancel"&&["Scheduled","Running"].includes(s.info.status)) {
            showDialog("Остановить рассылку?","Остановить",
                `<p>${enc(s.subject)} · ${enc(asDay(p.send_at))}</p>
                <p>Остановится подготовка новых писем. Письма, уже переданные в очередь отправки, останутся в ней.</p>`,()=>invoke(s,async()=>{
                    await rpc("cancel",{name:s.name});
                    if (current(s)) await reload(s);
                }));
            return;
        }
        if (s.info.status!=="Draft") return;
        if (key==="save") return save(s);
        if (key==="use"&&p.is_template) {
            await save(s);
            if (!current(s)||frm.is_dirty()) throw new Error("Перед созданием письма сохраните шаблон.");
            const design=applyDesign(readPayload(),frm.doc);
            return frappe.new_doc(DT,{subject:s.subject,payload_json:JSON.stringify(design)});
        }
        if (key==="template") {
            const name=s.ui("template").value;
            if (!name) throw new Error("Выберите шаблон.");
            const template=await frappe.db.get_doc(DT,name);
            if (!current(s)||!readPayload(template.payload_json).is_template) throw new Error("Шаблон недоступен.");
            const shell=showDialog("Применить шаблон?","Заменить содержимое",
                `<strong>${enc(template.subject)}</strong><p class="sm-note">Заменятся тема, содержимое, ссылки для подстановки и отправитель. Аудитория и время отправки сохранятся.</p><div data-preview></div>`,()=>{
                    if (!current(s)) return;
                    applyDesign(p,template);
                    s.subject=template.subject||"";
                    s.root.querySelector('[data-key="subject"]').value=s.subject;
                    s.root.querySelector('[data-key="sender"]').value=p.sender;
                    for (const k of Object.keys(LINKS)) s.root.querySelector('[data-key="'+k+'"]').value=p[k];
                    s.editor.setValue(p.html,p.blocks);
                    touch(s);
                });
            displayPreview(shell.querySelector("[data-preview]"),readPayload(template.payload_json).html);
            return;
        }
        if (key==="count") return inspect(s);
        if (key==="preview") return review(s,await inspect(s,true),false);
        if (key==="launch"||key==="test") {
            assertReady(s,key==="launch");
            const target=s.ui("test_email"),email=target.value.trim();
            if (key==="test"&&(!email||!target.checkValidity()||/[;,\s]/.test(email))) throw new Error("Введите один корректный адрес для теста.");
            const rev=s.rev;
            await save(s);
            if (!current(s)||rev!==s.rev||frm.is_dirty()) throw new Error("Настройки изменились. Повторите проверку.");
            if (key==="launch") return review(s,await inspect(s),true);
            showDialog("Отправить тестовое письмо?","Отправить тест",
                `<strong>${enc(s.subject)}</strong><p>От ${enc(sender(s))}</p><p>Только на адрес ${enc(email)}</p>`,
                ()=>invoke(s,async()=>{
                    if (s.rev!==rev||frm.is_dirty()||target.value.trim()!==email) throw new Error("Данные изменились. Повторите проверку.");
                    await rpc("test_mail",{name:s.name,email});
                    frappe.show_alert({message:"Тестовое письмо поставлено в очередь.",indicator:"green"});
                }));
        }
    }

    function dispose(s) {
        if (!s) return;
        clearTimeout(s.timer);
        s.editor?.destroy();
        s.root.remove();
    }
    async function refresh(frm) {
        if (frm.is_new()) frm.page?.set_title?.("Новая рассылка");
        const wrapper=frm.fields_dict.studio.$wrapper[0];
        if (!document.getElementById("sm-compose-css")) {
            const style=document.createElement("style");
            style.id="sm-compose-css";
            style.textContent=CSS;
            document.head.append(style);
        }
        const old=frm.__mailStudio;
        // Desk re-renders fields on save. Preserve the live editor, focus and undo stack.
        const justSaved=old?.savedName===frm.doc.name && old?.savedPayload===frm.doc.payload_json &&
            old.subject===frm.doc.subject && old.justSavedUntil>Date.now();
        if (old && (old.saving||justSaved) && !old.invalidate && old.info &&
            (old.name===frm.doc.name || old.fresh&&!frm.is_new())) {
            old.name=frm.doc.name;
            old.fresh=frm.is_new();
            if (old.root.parentNode!==wrapper) wrapper.replaceChildren(old.root);
            return;
        }
        dispose(old);
        const root=document.createElement("div");
        root.className="sm-studio";
        root.textContent="Загружаю рассылку…";
        wrapper.replaceChildren(root);
        const s = {frm,root,name:frm.doc.name,rev:0,fresh:frm.is_new(),
            ui:k=>root.querySelector('[data-ui="'+k+'"]')};
        frm.__mailStudio=s;
        try {
            const info=await rpc("info",{name:s.fresh?"":s.name});
            if (!current(s)) return;
            s.info=info;
            if (frm.is_new()) frm.page?.set_title?.("Новая рассылка");
            const route=s.fresh ? frm.route_options||{} : {};
            const draft=info.status==="Draft";
            const raw=draft ? frm.doc.payload_json || route.payload_json : info.payload_json || frm.doc.payload_json;
            s.p=readPayload(raw);
            s.subject=draft ? frm.doc.subject || route.subject || "" : info.subject || frm.doc.subject || "";
            if (draft) renderEditor(s);
            else renderReport(s);
            root.addEventListener("click",event=>{
                const el=event.target.closest("button[data-act]");
                if (!el||el.disabled||!root.contains(el)||el.closest('[data-ui="editor"]')) return;
                event.preventDefault();
                void invoke(s,()=>action(s,el.dataset.act));
            });
            root.addEventListener("keydown",event=>{
                if (event.key==="Enter"&&event.target.matches(".sm-input")&&event.target.tagName==="INPUT") event.preventDefault();
            });
        } catch (err) {
            if (!current(s)) return;
            root.textContent=err instanceof Error ? err.message : "Не удалось загрузить настройки. Обновите страницу.";
            root.classList.add("sm-error");
        }
    }
    frappe.ui.form.on(DT,{
        refresh,
        validate(frm) {
            const s=frm.__mailStudio;
            if (!s || !current(s) || s.info?.status!=="Draft" || !s.p || !s.editor) {
                frappe.throw("Изменять можно только загруженный черновик.");
            }
            clearTimeout(s.timer);
            sync(s);
        }
    });
})();

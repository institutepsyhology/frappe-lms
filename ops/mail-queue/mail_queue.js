// One row per Email Queue document. All changes are scoped to this list instance.
(() => {
    "use strict";
    const DT = "Email Queue";
    const LABELS = {
        "Sent": "Отправлено", "Sending": "Отправляется", "Not Sent": "В очереди",
        "Partially Sent": "Отправлено частично", "Error": "Ошибка", "Expired": "Срок истёк"
    };

    function stamp(value) {
        const m = /^(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d)/.exec(value || "");
        return m ? [m[3]+"."+m[2]+"."+m[1], m[4]+":"+m[5]] : ["—",""];
    }
    function model(row) {
        const total = Number(row.recipient_count);
        const sent = Number(row.sent_count);
        // A single Communication may cover many recipients or several queue documents.
        // Don't multiply a global event by the size of a mailing.
        const event = flag => Number(flag) === 1 && sent > 0
            ? (total === 1 ? "1" : "≥1") : "—";
        const tracked = Number(row.tracked_count), opens = Number(row.open_count);
        let opened = event(row.has_open);
        if (tracked > 0 && tracked === sent) opened = String(opens);
        else if (opens > 0) opened = "≥" + opens;
        return {
            subject: row.subject || "Без темы",
            date: stamp(row.created_at),
            status: Number(row.expired_reset) ? "Срок истёк" : (LABELS[row.queue_status] || "Нет статуса"),
            tone: Number(row.expired_reset) ? "expired" : row.queue_status === "Sent" ? "sent" :
                row.queue_status === "Error" ? "failed" : "pending",
            sent: sent+" из "+total,
            opened,
            spam: event(row.has_complaint)
        };
    }

    const CSS_TEXT = `
.result.mail-queue { container: mq / inline-size; }
.mail-queue .list-row-container .list-row, .mail-queue .list-row-container .list-row-head {
    padding: 0 10px !important; margin: 0 !important; width:100% !important;
    min-height: 0 !important; height:auto !important; display:flex !important;
}
.mail-queue .list-row > .level-left, .mail-queue .list-row-head > .level-left {
    width:100% !important; min-width:0 !important; max-width:none !important;
    flex:1 1 100% !important; padding:0 !important; margin:0 !important;
}
.mail-queue .list-row > .level-right, .mail-queue .list-row-head > .level-right { display:none !important; }
.mail-queue .list-row-head { background:var(--subtle-fg); }
.mail-queue .list-row-head .checkbox-actions { min-height:46px; }
.mail-queue .mq-grid {
    display:grid; align-items:center; width:100%; flex:1 1 auto; gap:6px;
    grid-template-columns: 23px minmax(0,1fr) minmax(83px,14%) minmax(88px,14%) minmax(84px,13%) minmax(65px,11%);
    font-variant-numeric:tabular-nums; text-align:center; line-height:1.33; min-width:0;
}
.mail-queue .mq-grid > .select-like {display:flex !important; align-items:center; justify-content:center; width:23px !important; margin:0 !important; padding:0 !important}
.mail-queue .mq-grid input {margin:0 !important}
.mail-queue .mq-labels {height:46px; font-size:12px; font-weight:500; color:var(--text-muted)}
.mail-queue .mq-labels span:nth-child(2) {text-align:left}
.mail-queue .mq-labels .mq-date {cursor:pointer;text-decoration:underline dotted; text-underline-offset:4px}
.mail-queue .mq-entry {min-height:72px; padding:8px 0; color:var(--text-color); font-size:14px}
.mail-queue .mq-main.list-subject {
    min-width:0 !important;display:flex !important; flex-flow:column !important; align-items:flex-start !important;
    justify-content:center; text-align:left; width:100% !important; max-width:none !important;
    padding:0 !important; margin:0 !important; gap:4px; height:auto !important;
}
.mail-queue .mq-title {white-space:normal !important; color:var(--text-color) !important; font-weight:550;
    overflow-wrap:anywhere; font-size:14px; display:-webkit-box !important; -webkit-line-clamp:2;
    -webkit-box-orient:vertical; overflow:hidden; line-height:1.32; width:100%; }
.mail-queue .mq-title:hover {text-decoration:underline}
.mail-queue .mq-entry .mq-date {font-size:13px}
.mail-queue .mq-date small {display:block;color:var(--text-muted); font-size:12px; margin-top:3px}
.mail-queue .mq-read small {display:block;font-size:11px; color:var(--text-muted); margin-top:2px; font-weight:400}
.mail-queue .mq-read.has-open {font-weight:600;color:var(--green-700,#197250)}
.mail-queue .mq-state {font-size:12px; font-weight:500; color:var(--text-muted)}
.mail-queue .mq-state::before {content:""; display:inline-block; height:6px; width:6px; border-radius:50%; background:currentColor; margin:0 6px 2px 0}
.mail-queue [data-tone=sent] .mq-state {color:var(--green-700,#197250)}
.mail-queue [data-tone=expired] .mq-state {color:var(--orange-700,#995415)}
.mail-queue [data-tone=failed] .mq-state,.mail-queue .mq-flag {color:var(--red-700,#b02933)}
.mail-queue .mq-sent {font-weight:550}
.mq-legend {font-size:12px; line-height:1.5; padding:9px 12px; color:var(--text-muted)}
.mq-legend .list-count {font-weight:550; display:block; margin-bottom:2px}
@container mq (max-width:595px) {
    .mail-queue .mq-entry {grid-template-columns:24px minmax(0,1fr) 86px; gap:6px 4px; padding:11px 0}
    .mail-queue .mq-entry .mq-main {grid-column:2}
    .mail-queue .mq-entry .mq-date {grid-column:3}
    .mail-queue .mq-labels {grid-template-columns:24px minmax(0,1fr) 86px; height:38px}
    .mail-queue .mq-labels span:nth-child(n+4) {display:none}
    .mail-queue .mq-entry > [data-label] {grid-column:2/4; display:flex;justify-content:space-between;gap:6px;
        font-size:13px; padding:0 5px 0 0}
    .mail-queue .mq-entry > [data-label]::before {content:attr(data-label);color:var(--text-muted);font-weight:400}
}
.mail-queue [data-virtual-row="1"] .mq-entry {min-height:0; height:100%;padding-block:0}
.mail-queue [data-virtual-row="1"] .mq-title {-webkit-line-clamp:1}
.mail-queue [data-virtual-row="1"] .mq-read small {display:none}
`;
    const cfg = frappe.listview_settings[DT];
    if (!cfg || cfg.mailQueueSummary) return;
    cfg.mailQueueSummary = true;
    const priorLoad = cfg.onload, priorRefresh = cfg.refresh;
    cfg.add_fields = [...new Set([...(cfg.add_fields || []), "status", "creation"])];
    cfg.onload = function (lv) {
        priorLoad?.call(this, lv);
        if (lv.mailSummary) return;
        const cache = new Map();
        lv.mailSummary = {cache, sequence: 0};
        if (!document.getElementById("mail-queue-css")) {
            const style = document.createElement("style");
            style.id = "mail-queue-css";
            style.textContent = CSS_TEXT;
            document.head.append(style);
        }
        lv.$result.addClass("mail-queue");
        const helper = document.createElement("div");
        helper.className = "mq-legend";
        helper.innerHTML = '<span class="list-count"></span><span>Прочерк — нет данных. «Прочитано» показывает число получателей, у которых загрузились картинки. Жалобы видны, если почтовый сервис их передал.</span>';
        lv.$result.after(helper);
        lv.mailSummary.helper = helper;
        lv.get_header_html = () => lv.get_header_html_skeleton(
            '<div class="mq-grid mq-labels"><span class="select-like"><input class="list-header-checkbox list-check-all" type="checkbox" title="Выбрать все"></span>' +
            '<span>Тема письма</span><span class="mq-date" data-sort-by="creation" title="Дата постановки в очередь. Нажмите для сортировки">Дата</span>' +
            '<span title="Отправлено из общего числа получателей">Отправлено</span>' +
            '<span title="Получатели с зарегистрированным открытием">Прочитано</span>' +
            '<span title="Зарегистрированные жалобы на спам">Жалобы<br>на спам</span></div>', '<span class="list-count"></span>');
        lv.get_left_html = function (doc) {
            const box = document.createElement("div");
            box.className = "mq-grid mq-entry";
            box.dataset.mailKey = doc.name;
            box.innerHTML = '<span class="select-like"><input type="checkbox" class="list-row-checkbox"></span>' +
                '<div class="list-subject mq-main"><a class="mq-title" data-doctype="Email Queue"></a><span class="mq-state"></span></div>' +
                '<span class="mq-date"><span></span><small></small></span>' +
                '<span class="mq-sent" data-label="Отправлено"></span><span class="mq-read" data-label="Прочитано"></span>' +
                '<span class="mq-spam" data-label="Жалобы на спам"></span>';
            const input = box.querySelector("input"), link = box.querySelector("a");
            input.dataset.name = link.dataset.name = doc.name;
            link.setAttribute("href", lv.get_form_link(doc));
            paint(box, cache.get(doc.name), doc);
            return box.outerHTML;
        };
        lv.get_right_html = () => "";
    };
    function paint(box, row, doc) {
        const m = row ? model(row) : null;
        const find = selector => box.querySelector(selector);
        const title = m?.subject || (row === null ? "Открыть письмо" : "Загрузка темы…");
        const date = m?.date || stamp(doc?.creation);
        const link = find("a");
        link.title = link.textContent = title;
        find("input").setAttribute("aria-label", "Выбрать письмо «"+title+"»");
        find(".mq-state").textContent = m?.status || LABELS[doc?.status] || "";
        box.dataset.tone = m?.tone || "";
        find(".mq-date span").textContent = date[0];
        find(".mq-date small").textContent = date[1];
        find(".mq-date").title = "Поставлено в очередь " + date.join(" ");
        find(".mq-sent").textContent = m?.sent || "—";
        find(".mq-sent").title = row?.last_sent ? "Последняя отправка " + stamp(row.last_sent).join(" ") : "Отправлено из числа получателей";
        const read = find(".mq-read");
        read.textContent = m?.opened || "—";
        const hasOpen = !!row?.opened_at && m?.opened !== "—" && m?.opened !== "0";
        read.classList.toggle("has-open", hasOpen);
        read.title = "Учитываются только зарегистрированные открытия";
        if (hasOpen) {
            const opened = stamp(row.opened_at);
            const when = document.createElement("small");
            when.textContent = opened[0].slice(0,5) + " " + opened[1];
            read.title = "Первое открытие " + opened.join(" ");
            read.append(when);
        }
        find(".mq-spam").textContent = m?.spam || "—";
        find(".mq-spam").classList.toggle("mq-flag", !!m && m.spam !== "—");
    }
    async function refreshData(lv, polls = 30) {
        if (!lv.mailSummary) return;
        const state = lv.mailSummary, sequence = ++state.sequence;
        clearTimeout(state.timer);
        const docs = new Map(lv.data.map(d => [d.name, d]));
        const ids = [...docs.keys()];
        if (polls === 30) state.cache.clear();
        state.helper.hidden = !ids.length;
        state.helper.firstElementChild.textContent = "Писем в списке — " + ids.length;
        let failed = false;
        for (let n = 0; n < ids.length; n += 200) {
            const part = ids.slice(n,n+200);
            try {
                const response = await frappe.call({
                    method:"lms.lms.mail_open.summary", type:"POST",
                    args:{queue_ids:JSON.stringify(part)}
                });
                if (state.sequence !== sequence) return;
                const found = new Map(response.message.map(r => [r.queue_id, r]));
                for (const id of part) {
                    state.cache.set(id, found.get(id) || null);
                    if (!found.has(id)) failed = true;
                }
            } catch {
                if (state.sequence !== sequence) return;
                failed = true;
                for (const id of part) state.cache.set(id, null);
            }
            const partSet = new Set(part);
            lv.$result[0].querySelectorAll(".mq-entry").forEach(box => {
                const id = box.dataset.mailKey;
                if (docs.has(id) && partSet.has(id)) paint(box, state.cache.get(id), docs.get(id));
            });
        }
        if (failed) state.helper.firstElementChild.textContent = "Часть данных недоступна. Обновите список.";
        // Only poll a small, open list while there are unobserved deliveries.
        if (!failed && polls > 0 && ids.length <= 200 &&
            [...state.cache.values()].some(r => r && r.tracked_count > r.open_count)) {
            state.timer = setTimeout(() => {
                if (sequence !== state.sequence || !lv.$result[0].isConnected || !lv.$result.is(":visible")) return;
                if (document.hidden) {
                    document.addEventListener("visibilitychange", () => {
                        if (sequence === state.sequence && lv.$result.is(":visible")) refreshData(lv, polls-1);
                    }, {once:true});
                } else {
                    refreshData(lv, polls-1);
                }
            }, 20000);
        }
    }
    cfg.refresh = function (lv) {
        priorRefresh?.call(this, lv);
        return refreshData(lv);
    };
})();

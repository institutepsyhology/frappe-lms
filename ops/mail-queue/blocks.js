// Included before compose.js in the same Client Script. Only the output for mail
// may contain URLs. The canvas contains neither live links nor remote images.
function schoolMailBlocks() {
    "use strict";
    const kinds = {
        heading: "Заголовок", text: "Текст", button: "Кнопка", image: "Изображение",
        columns: "Две колонки", divider: "Линия", social: "Соцсети", html: "HTML"
    };
    const urls = new Set(["{unsubscribe_link}", "{webversion_url}", "{url_personal}",
        "{course_url}", "{telegram_url}", "{webinar_url}", "{order_url}", "{payment_url}"]);
    const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
        ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
    const integer = (v, min, max, fallback) => v !== "" && Number.isFinite(Number(v))
        ? Math.min(max, Math.max(min, Math.round(Number(v)))) : fallback;
    const color = (v, fallback) => typeof v === "string" && /^#[a-fA-F0-9]{6}$/.test(v) ? v : fallback;
    function safeLink(value, image = false) {
        const s = String(value || "").trim();
        if (!image && urls.has(s)) return s;
        if (s.length > 4096 || /[\s<>"'\\{}\u0000-\u001f\u007f]/.test(s)) return "";
        if (!image && (/^tel:\+?[\d-]{3,22}$/.test(s) ||
                /^mailto:[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}$/.test(s))) return s;
        if (!/^https?:\/\/[^/]/i.test(s)) return "";
        try {
            const p = new URL(s);
            if (p.username || p.password || !p.hostname.includes(".") || !["","80","443"].includes(p.port)
                || (image && !s.startsWith("https://"))) return "";
            return s;
        } catch { return ""; }
    }
    function part(type, data = {}) {
        type = Object.hasOwn(kinds, type) ? type : "text";
        const btn = type === "button" || type === "social", title = type === "heading";
        const b = { type,
            text: typeof data.text === "string" ? data.text : type === "social" ? "Telegram" : "",
            right: typeof data.right === "string" ? data.right : type === "social" ? "ВКонтакте" : "",
            url: typeof data.url === "string" ? data.url : "", url2: typeof data.url2 === "string" ? data.url2 : "",
            align: ["left","center","right"].includes(data.align) ? data.align : btn || type === "image" ? "center" : "left",
            size: integer(data.size, 12, 48, title ? 26 : 16),
            gap: integer(data.gap, 0, 64, 12),
            width: integer(data.width, 40, 600, 536),
            fg: color(data.fg, type === "divider" ? "#d8dfe3" : btn ? "#106a61" : "#182c35"),
            bg: color(data.bg, "#ffffff")
        };
        return type === "html" ? {type, text:b.text} : b;
    }
    function anchor(url, body, preview, style = "color:#106a61;text-decoration:underline") {
        const to = safeLink(url);
        if (!to) return body;
        return preview ? '<span style="' + style + '">' + body + '</span>'
            : '<a href="' + esc(to) + '" style="' + style + '">' + body + '</a>';
    }
    // Keep formatting intentionally small. Never interpolate input into markup unescaped.
    function inline(text, preview, bad) {
        const re = /\[([^\]\n]{1,512})\]\(([^)\n]{0,4096})\)|\*\*([^*\n]+)\*\*|(?<!\S)_([^_\n]+)_(?![\p{L}\p{N}_}])|\r?\n/gu;
        let from = 0, out = "";
        for (const m of text.matchAll(re)) {
            out += esc(text.slice(from, m.index));
            if (m[1]) {
                if (!safeLink(m[2])) bad?.("Проверьте ссылку в тексте");
                out += anchor(m[2], esc(m[1]), preview);
            } else if (m[3]) out += "<strong>" + esc(m[3]) + "</strong>";
            else if (m[4]) out += "<em>" + esc(m[4]) + "</em>";
            else out += "<br>";
            from = m.index + m[0].length;
        }
        return out + esc(text.slice(from));
    }
    function render(item, preview = false, bad) {
        const b = part(item.type, item);
        if (b.type === "html") {
            return preview ? '<div class="smb-code-note">HTML · ' + b.text.length +
                ' знаков<br>Проверьте разметку в предпросмотре письма</div>' : b.text;
        }
        const body = (s, label) => s.trim() ? inline(s, preview, bad)
            : preview ? '<span class="smb-blank">' + label + '</span>' : "";
        let inner = "";
        const action = (label, url) => {
            if (!label.trim()) bad?.("Укажите текст кнопки");
            if (!safeLink(url)) bad?.("Укажите адрес кнопки или переменную со ссылкой");
            if (!preview && !safeLink(url)) return esc(label);
            const css = "display:inline-block;background-color:" + b.fg +
                ";color:#ffffff;padding:12px 20px;font-weight:bold;text-decoration:none;border-radius:7px";
            const caption = esc(label.trim() || "Кнопка");
            return preview ? '<span style="' + css + '">' + caption + "</span>" : anchor(url, caption, false, css);
        };
        if (b.type === "button") inner = action(b.text, b.url);
        if (b.type === "social") inner = action(b.text,b.url) + " &nbsp; " + action(b.right,b.url2);
        if (b.type === "image") {
            const source = safeLink(b.url, true);
            if (!source) bad?.("Укажите адрес изображения с HTTPS");
            if (b.url2 && !safeLink(b.url2)) bad?.("Проверьте ссылку на изображении");
            if (preview) inner = '<div class="smb-picture" style="max-width:' + b.width +
                'px">' + esc(b.text || "Изображение") + '<br><small>' +
                (source ? "Внешняя картинка · " + b.width + " px" : "Добавьте адрес HTTPS") + '</small></div>';
            else if (source) {
                const img = '<img src="' + esc(source) + '" width="' + b.width + '" alt="' + esc(b.text) +
                    '" style="border:0;max-width:100%;height:auto;vertical-align:middle">';
                inner = b.url2 ? anchor(b.url2, img, false) : img;
            }
        }
        if (b.type === "divider") inner = '<div style="border-top:1px solid '+ b.fg +';font-size:1px;line-height:1px">&nbsp;</div>';
        if (b.type === "text") inner = body(b.text, "Напишите текст письма");
        if (b.type === "heading") {
            const h = body(b.text, "Заголовок");
            if (h) inner = '<strong>' + h + '</strong>';
        }
        if (b.type === "columns" && (preview || b.text.trim() || b.right.trim())) {
            inner = '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="table-layout:fixed"><tr>' +
                [b.text,b.right].map((s,i) => '<td width="50%" style="vertical-align:top;text-align:' + b.align +
                    ';font-size:' + b.size + 'px;color:' + b.fg + ';padding-' + (i ? "left" : "right") +
                    ':8px">' + body(s,i ? "Справа" : "Слева") + '</td>').join("") + '</tr></table>';
        }
        if (!inner) return "";
        const style = "background-color:" + b.bg + ";padding:" + b.gap + "px 5%;font-family:Arial,sans-serif;font-size:" +
            b.size + "px;line-height:1.5;color:" + b.fg + ";text-align:" + b.align + ";overflow-wrap:anywhere";
        return '<div style="' + style + '">' + inner + '</div>';
    }
    function output(parts) {
        if (parts.length === 1 && parts[0].type === "html") return parts[0].text;
        const rows = parts.map(b => render(b)).filter(Boolean);
        if (!rows.length) return "";
        return '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" align="center" ' +
            'style="max-width:600px;width:100%;margin:0 auto;border-collapse:collapse;table-layout:fixed">' +
            rows.map(s => '<tr><td>' + s + '</td></tr>').join("") + '</table>';
    }
    function serialise(parts) {
        return {html:output(parts), blocks:parts.length === 1 && parts[0].type === "html"
            ? "" : JSON.stringify({v:1, parts})};
    }
    function restore(html, blocks) {
        html = String(html ?? "");
        try {
            const data = JSON.parse(blocks);
            if (data?.v === 1 && Array.isArray(data.parts) && data.parts.length && data.parts.every(x =>
                x && typeof x.type === "string" && Object.hasOwn(kinds,x.type))) {
                const parts = data.parts.map(x => part(x.type, x));
                // An external HTML change must never be overwritten by stale editor metadata.
                if (output(parts) === html) return parts;
            }
        } catch { /* Legacy letters contain just HTML. */ }
        return html ? [part("html",{text:html})] : [part("text")];
    }
    function issues(parts) {
        const errors = [];
        parts.forEach((p,i) => render(p, false, note => errors.push("Блок " + (i+1) + ". " + note)));
        return [...new Set(errors)];
    }
    // The shelf is for static branding only. Never store raw HTML, recipient
    // addresses, personalised links or query strings in local storage.
    function shelfSafe(title, item) {
        if (!title.trim() || item.type === "html") return false;
        const content = [title,item.text,item.right,item.url,item.url2].join(" ");
        if (/[@?&#=<>]|\b(?:token|secret|passw\w*|key|bearer|auth)\b|(?:\d[ ().+-]*){9}|[a-z0-9_-]{28,}/i.test(content)) return false;
        if (/https?:\/\//i.test([title,item.text,item.right].join(" "))) return false;
        return [item.url,item.url2].every(s => !s || (safeLink(s) &&
            (urls.has(s) || /^https:\/\/[\w.-]+(?:\/[\w.-]{0,24})*$/i.test(s))));
    }
    return {kinds, urls, esc, part, render, output, restore, serialise, issues, shelfSafe};
}

function mountMailEditor(root, options) {
    "use strict";
    options = options || {};
    const m = schoolMailBlocks(), esc = m.esc;
    const readOnly = !!(options.readOnly || options.readonly);
    const account = typeof frappe === "object" ? frappe.session?.user : null;
    const shelfKey = account && account !== "Guest" ? "school-mail:blocks:v1:" + location.host + ":" + account : "";
    const source = options.variables || {"{name}":"Имя","{unsubscribe_link}":"Отписаться"};
    const vars = (Array.isArray(source) ? source.map(v => Array.isArray(v) ? v : [v.value,v.label])
        : Object.entries(source)).filter(([token]) => typeof token === "string" &&
            /^\{[\w.-]+(?: plus_days=-?[0-9]{1,4})?\}$/.test(token));
    if (vars.some(([token]) => token === "{datetime}")) {
        vars.push(["{datetime plus_days=1}","Завтра"],["{datetime plus_days=7}","Через неделю"]);
    }
    const undo = [], redo = [];
    let parts, mode, index, field, editKey, box, data, drag, shelf = [], shelfOpen = false;
    const style = document.createElement("style");
    style.textContent = `
.smbe { container:smb / inline-size; --smb-ink:var(--text-color,#202f39); --smb-paper:var(--card-bg,#fff);
 --smb-line:var(--border-color,#dee5e7); --smb-soft:var(--control-bg,#f2f5f7); --smb-accent:var(--sm-accent,#106a61);
 font-size:13px; line-height:1.4; color:var(--smb-ink); min-width:0; }
.smbe * {box-sizing:border-box}
.smbe .smb-bar,.smbe .smb-flex { display:flex; align-items:center; flex-wrap:wrap; gap:5px }
.smbe .smb-bar {gap:7px; padding:6px 0 10px}
.smbe .smb-indicator {margin-left:auto;color:var(--text-muted,#66747c);font-size:12px}
.smbe button {font:inherit;font-weight:500;cursor:pointer;background:var(--smb-paper);color:var(--smb-ink);border:1px solid var(--smb-line);
 border-radius:7px;padding:6px 9px;line-height:1.25;min-height:30px;white-space:normal;text-align:center}
.smbe button[aria-pressed=true] {color:#fff;background:#106a61;border-color:transparent}
.smbe button:hover:not(:disabled) {border-color:var(--smb-accent);box-shadow:0 1px 3px #0001}
.smbe button:disabled {opacity:.43;cursor:default}
.smbe :is(input,select,textarea,button):focus-visible {outline:2px solid var(--smb-accent);outline-offset:2px}
.smbe :is(input,select,textarea) {font:inherit;display:block;box-sizing:border-box;min-width:0;width:100%;min-height:32px;
 padding:6px 8px;color:var(--smb-ink);background:var(--smb-paper);border:1px solid var(--smb-line);border-radius:7px}
.smbe input[type=color] {padding:3px;cursor:pointer}
.smbe textarea {line-height:1.5;resize:vertical;min-height:75px}
.smbe textarea.smb-source {font:13px/1.55 ui-monospace,monospace;min-height:300px;tab-size:2}
.smbe .smb-tools {display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:8px 0}
.smbe .smb-tools select {width:auto;max-width:100%;flex:0 1 auto}
.smbe .smb-panel {border:1px solid var(--smb-line);border-radius:10px;padding:10px}
.smbe .smb-layout {display:grid;grid-template-columns:minmax(0,1fr) minmax(222px,30%);align-items:start;
 gap:12px;padding:12px;background:var(--smb-soft);border-radius:10px}
.smbe .smb-sheet {margin:0 auto;max-width:600px;width:100%;min-width:0;overflow-wrap:anywhere;background:white;
 border-radius:6px;box-shadow:0 1px 6px #23344412}
.smbe .smb-aside {background:var(--smb-paper);border-radius:8px;padding:12px;min-width:0;border:1px solid var(--smb-line)}
.smbe .smb-card {cursor:pointer;min-width:0;position:relative;border-radius:3px;outline:1px solid transparent}
.smbe .smb-card:hover {outline-color:#8eaaa7}
.smbe .smb-card[aria-current=true] {outline:2px solid var(--smb-accent);z-index:1}
.smbe .smb-card-tools {display:flex;gap:3px;align-items:center;padding:5px 7px;background:#e9f4f2;color:#164840;flex-wrap:wrap;font-size:12px}
.smbe .smb-card-tools b {margin-right:auto;font-weight:600}
.smbe .smb-card-tools button {background:#fff;font:500 15px/1 sans-serif;color:#16534a;border-color:#c8dfda;min-height:26px;padding:4px 7px}
.smbe .smb-body {overflow:hidden;overflow-wrap:anywhere;color:#182c35;cursor:pointer}
.smbe .smb-body table {width:100%;margin:0;background:transparent}
.smbe .smb-body td {line-height:1.5;font-family:Arial,sans-serif;color:inherit;background:transparent;border:0}
.smbe .smb-picture,.smbe .smb-code-note {border:1px dashed #aebec8;background:#f7f9fb;color:#405464;padding:16px;
 border-radius:6px;font:14px/1.6 Arial,sans-serif;display:inline-block;width:100%;text-align:center}
.smbe .smb-blank {color:#77848f}
.smbe .smb-aside label,.smbe .smb-typing label {display:block;margin:10px 0;font-weight:400;font-size:12px;min-width:0}
.smbe label :is(textarea,input,select) {margin-top:4px;font-size:14px}
.smbe .smb-pair {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.smbe .smb-pair label {margin:3px 0}
.smbe .smb-note,.smbe .smb-error {font-size:12px;color:var(--text-muted,#63747d);margin:6px 0 0;line-height:1.5}
.smbe .smb-error:not(:empty) {color:var(--orange-700,#a85818)}
.smbe .smb-row {display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;align-items:center;margin-top:8px}
.smbe .smb-row .smb-body {font-size:13px;max-height:160px;overflow:auto;background:white}
.smbe .smb-row strong {overflow-wrap:anywhere}
.smbe .smb-library {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:12px}
.smbe .smb-library article {min-width:0}
.smbe .smb-library .smb-body {background:#fff;border:1px solid var(--smb-line);border-radius:7px;max-height:160px;overflow:auto}
.smbe .smb-toolbar-tags {display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.smbe .smb-toolbar-tags button {font-size:12px;min-height:27px;padding:4px 9px}
@container smb (max-width:660px) {
 .smbe .smb-layout {grid-template-columns:minmax(0,1fr);padding:8px;gap:10px}
 .smbe .smb-bar {gap:4px}
 .smbe button {padding:6px 7px}
 .smbe .smb-indicator {display:none}
 .smbe .smb-aside {padding:10px}
 .smbe .smb-tools select {flex:1 1 140px}
}
`;
    const wrap = document.createElement("div");
    wrap.className = "smbe";
    root.replaceChildren(style,wrap);
    const find = selector => wrap.querySelector(selector);
    const button = (doWhat, label, title = label, extra = "") => '<button type="button" data-do="' +
        esc(doWhat) + '" title="' + esc(title) + '" aria-label="' + esc(title) + '" ' + extra + '>' + esc(label) + '</button>';
    const note = msg => '<div class="smb-note">' + esc(msg) + '</div>';
    const pair = (...items) => '<div class="smb-pair">' + items.join("") + '</div>';
    function loadShelf() {
        if (!shelfKey) return [];
        try {
            const list = JSON.parse(localStorage.getItem(shelfKey) || "[]");
            if (!Array.isArray(list)) return [];
            return list.slice(0,32).flatMap(e => {
                if (typeof e?.title !== "string" || !Object.hasOwn(m.kinds,e?.block?.type)) return [];
                const b = m.part(e.block.type,e.block);
                return m.shelfSafe(e.title, b) ? [{title:e.title,block:b}] : [];
            });
        } catch { return []; }
    }
    function saveShelf(next) {
        try {
            if (!shelfKey) throw Error();
            localStorage.setItem(shelfKey, JSON.stringify(next));
            shelf = next;
            shelfOpen = true;
            draw();
        } catch {
            find(".smb-error").textContent = "Не удалось сохранить блок. Проверьте доступ к локальному хранилищу.";
        }
    }
    function controls() {
        const modes = [["blocks","Блоки"],["text","Текст"],["html","HTML"]].map(([k,n]) =>
            button(k,n,n,'aria-pressed="'+ (k===mode) +'"')).join("");
        const history = readOnly ? "" : button("undo","↶","Отменить",undo.length ? "" : "disabled") +
            button("redo","↷","Повторить",redo.length ? "" : "disabled");
        const varsMenu = vars.length ? '<select aria-label="Вставить переменную" data-vars><option value="">Вставить переменную…</option>' +
            vars.map(([k,n]) => '<option value="' + esc(k) + '">' + esc(n || k) + " · " + esc(k) + '</option>').join("") + '</select>' : "";
        return '<div class="smb-bar">' + modes + '<span class="smb-indicator"></span>' + history + '</div>' +
            (!readOnly ? '<div class="smb-tools">' + varsMenu +
            (mode === "html" ? "" : '<div class="smb-toolbar-tags">' + button("bold","Ж","Полужирный") +
            button("italic","К","Курсив") + button("link","Ссылка","Вставить ссылку") + '</div>') +
            (shelfKey && mode === "blocks" ? button("shelf","Мои блоки · " + shelf.length, "Мои блоки",
            'aria-pressed="' + shelfOpen + '"') : "") + '</div>' : "");
    }
    function shelfView() {
        const copy = note("Блоки хранятся только в этом браузере для вашей учётной записи. Сохраняйте здесь только общие материалы школы.");
        return '<div class="smb-panel">' + copy + (shelf.length ? '<div class="smb-library">' +
            shelf.map((e,i) => '<article><div class="smb-row"><strong>' + esc(e.title) + '</strong>' +
            '<div class="smb-flex">' + button("paste:"+i,"Вставить") + button("remove:"+i,"×","Удалить из библиотеки") +
            '</div></div><div class="smb-body">' + m.render(e.block,true) + '</div></article>').join("") + '</div>' : "") + '</div>';
    }
    function input(i, key, label, type = "text", attrs = "") {
        const v = parts[i][key];
        const attr = ' data-key="' + key + '" data-i="' + i + '" ' + attrs + (readOnly ? " disabled" : "");
        let ctrl;
        if (type === "area") ctrl = '<textarea' + attr + '>' + esc(v) + '</textarea>';
        else if (type === "align") ctrl = '<select' + attr + '>' +
            [["left","Слева"],["center","По центру"],["right","Справа"]].map(([k,n]) =>
                '<option value="' + k + '"' + (k === v ? " selected" : "") + '>' + n + '</option>').join("") + '</select>';
        else ctrl = '<input type="' + type + '"' + attr + ' value="' + esc(v) + '" autocomplete="off">';
        return '<label>' + esc(label) + ctrl + '</label>';
    }
    function content(i, typing = false) {
        const {type} = parts[i];
        const f = (...args) => input(i,...args);
        if (type === "html") return f("text","HTML-код","area",'spellcheck="false" rows="9"');
        if (type === "divider") return typing ? note("Разделитель") : "";
        if (type === "columns") return f("text","Слева","area") + f("right","Справа","area");
        if (type === "image") return f("url","Адрес изображения","text",'placeholder="https://"') +
            f("text","Описание картинки") + f("url2","Ссылка при нажатии") + (!typing ?
            f("width","Ширина в пикселях","number",'min="40" max="600"') : "");
        if (type === "button") return f("text","Текст кнопки") +
            f("url","Адрес или переменная","text",'placeholder="https://"');
        if (type === "social") return f("text","Первая кнопка") + f("url","Ссылка") +
            f("right","Вторая кнопка") + f("url2","Ссылка");
        return f("text",m.kinds[type],"area", 'rows="' + (type === "heading" ? 2 : typing ? 8 : 6) + '"');
    }
    function aside() {
        const {type} = parts[index], simple = type === "divider", image = type === "image";
        const f = (...args) => input(index,...args);
        return '<aside class="smb-aside"><strong>' + m.kinds[type] + '</strong>' + content(index) +
            (type === "html" ? note("Вставленный HTML не запускается в конструкторе.") :
            (simple ? "" : f("align","Выравнивание","align")) +
            pair((simple || image) ? "" : f("size","Размер, px","number",'min="12" max="48"'),
                f("gap","Отступ, px","number",'min="0" max="64"')) +
            pair(image ? "" : f("fg",["button","social"].includes(type) ? "Кнопка" : "Цвет","color"),f("bg","Фон","color")) +
            (shelfKey && !readOnly ? '<details><summary>Сохранить блок</summary>' +
            note("Только общие материалы, без адресов и личных данных.") +
            '<div class="smb-row"><input data-title placeholder="Название блока" aria-label="Название блока" maxlength="64">' +
            button("store","Сохранить") + '</div></details>' : "")) + '</aside>';
    }
    function card(p,i) {
        const active = i === index && !readOnly;
        return '<div class="smb-card" data-card="'+i+'" aria-current="'+active+'" tabindex="0" aria-label="Блок ' +
            (i+1) + '. ' + m.kinds[p.type] + '">' +
            (!active ? "" : '<div class="smb-card-tools" draggable="true" title="Перетащите блок"><b>' +
                (i+1) + ' · ' + m.kinds[p.type] + '</b>' + button("up","↑","Переместить вверх",i===0?"disabled":"") +
                button("down","↓","Переместить вниз",i===parts.length-1?"disabled":"") +
                button("copy","⧉","Скопировать блок") + button("delete","×","Удалить блок") + '</div>') +
            '<div class="smb-body">' + m.render(p,true) + '</div></div>';
    }
    function draw() {
        field = null;
        editKey = "";
        let markup = controls();
        if (mode === "html") {
            markup += '<textarea aria-label="Исходный HTML" class="smb-source" data-source spellcheck="false"' +
                (readOnly ? " readonly" : "") + '></textarea>' +
                note("После правки исходного кода всё письмо станет единым HTML-блоком. Предыдущее состояние можно вернуть кнопкой отмены.");
        } else {
            if (mode === "blocks" && shelfOpen && !readOnly) markup += shelfView();
            if (!readOnly) markup += '<div class="smb-tools">' + Object.entries(m.kinds).map(([t,label]) =>
                button("add:"+t,"+ "+label, "Добавить · "+label)).join("") + '</div>';
            if (mode === "text") {
                markup += '<div class="smb-typing">' + parts.map((p,i) => content(i,true)).join("") + '</div>';
            } else {
                markup += '<div class="smb-layout"' + (readOnly ? ' style="grid-template-columns:minmax(0,1fr)"' : "") +
                    '><div class="smb-sheet">' + parts.map(card).join("") + '</div>' +
                    (readOnly ? "" : aside()) + '</div>';
            }
            if (!readOnly) markup += note("В тексте доступны **жирный**, _курсив_ и [текст ссылки](https://…). Внешние изображения не загружаются.");
        }
        wrap.innerHTML = markup + '<div class="smb-error" role="status"></div>';
        box = find("[data-source]");
        if (box) box.value = data.html;
        status();
    }
    function status() {
        find(".smb-indicator").textContent = "Блоков · " + parts.length;
        find(".smb-error").textContent = m.issues(parts).join(". ");
        if (!readOnly) {
            find('[data-do="undo"]').disabled = !undo.length;
            find('[data-do="redo"]').disabled = !redo.length;
        }
    }
    function remember(key = "") {
        if (!key || key !== editKey) {
            undo.push({parts:parts.slice(),index,mode});
            if (undo.length > 32) undo.shift();
        }
        editKey = key;
        redo.length = 0;
    }
    function changed(redraw = true) {
        data = m.serialise(parts);
        if (redraw) draw();
        else {
            const live = find('[data-card="'+index+'"] .smb-body');
            if (live) live.innerHTML = m.render(parts[index],true);
            status();
        }
        options.onChange?.(data.html,data.blocks);
    }
    function focus(i = index) {
        const target = find('[data-i="'+i+'"][data-key=text]') || find(".smb-source");
        target?.focus();
    }
    function insert(b) {
        remember();
        if (parts.length === 1 && !data.html && parts[0].type === "text") parts[0] = b;
        else parts.splice(++index,0,b);
        if (mode === "html") mode = "blocks";
        shelfOpen = false;
        changed();
        focus();
    }
    function shift(to) {
        if (index===to || to<0 || to>=parts.length) return;
        remember();
        const [item] = parts.splice(index,1);
        parts.splice(to,0,item);
        index = to;
        changed();
    }
    function select(i) {
        if (index !== i && parts[i] && !readOnly) {
            index = i;
            draw();
        }
    }
    function inserted(token, format) {
        if (readOnly) return;
        let el = field || box || find('[data-i="'+index+'"][data-key=text]');
        if (!el) return;
        const attr = el.dataset.key, type = parts[index].type;
        if (attr === "url" || attr === "url2") {
            if (type === "image" && attr === "url") {
                find(".smb-error").textContent = "Укажите прямой адрес изображения с HTTPS.";
                return;
            }
            if (format || !m.urls.has(token)) {
                find(".smb-error").textContent = "Выберите переменную со ссылкой.";
                return;
            }
            el.select();
        }
        if (format && !["text","columns","heading"].includes(type)) {
            find(".smb-error").textContent = "Форматирование доступно в текстовом блоке, заголовке и колонках.";
            return;
        }
        const start = el.selectionStart ?? el.value.length, end = el.selectionEnd ?? start;
        const text = el.value.slice(start,end) || "Текст";
        let replace = token, a, b;
        if (!format && m.urls.has(token) && ["text","columns","heading"].includes(type) &&
            !el.value.slice(0,start).endsWith("](")) {
            const caption = el.value.slice(start,end) || vars.find(([k]) => k===token)?.[1] || "Открыть";
            replace = "[" + caption.replace(/[\]\n]/g," ") + "](" + token + ")";
        }
        if (format) {
            const marks = format === "bold" ? ["**","**"] : format === "italic" ? ["_","_"] : ["[","](https://)"];
            replace = marks[0]+text+marks[1];
            a = start + (format === "link" ? text.length + 3 : marks[0].length);
            b = a + (format === "link" ? 8 : text.length);
        }
        el.focus();
        el.setRangeText(replace,start,end,"end");
        if (format) el.setSelectionRange(a,b);
        el.dispatchEvent(new Event("input",{bubbles:true}));
    }
    function readInput(el) {
        if (readOnly) return;
        if (el === box) {
            if (el.value === data.html) return;
            remember("source");
            index = 0;
            parts = [m.part("html",{text:el.value})];
        } else if (el.dataset.key) {
            const i = Number(el.dataset.i), key = el.dataset.key;
            if (!parts[i]) return;
            remember(i + "." + key);
            index = i;
            parts[i] = m.part(parts[i].type, {...parts[i],[key]:el.value});
        } else return;
        changed(false);
    }
    function click(action) {
        const [op,n] = action.split(":");
        if (["text","html","blocks"].includes(op)) { mode = op; draw(); return; }
        if (readOnly) return;
        if (op === "shelf") { shelfOpen = !shelfOpen; draw(); return; }
        if (op === "store") {
            const title = find("[data-title]").value.trim(), b = parts[index];
            if (!m.shelfSafe(title,b) || m.issues([b]).length || !m.output([b])) {
                find(".smb-error").textContent = "Укажите название и заполните блок. В библиотеке разрешены только общие материалы и ссылки без личных данных и параметров.";
            } else if (shelf.length >= 32) {
                find(".smb-error").textContent = "В библиотеке уже 32 блока. Удалите лишний перед сохранением.";
            } else saveShelf([...shelf, {title,block:b}]);
            return;
        }
        if (op === "remove") {
            if (window.confirm("Удалить этот блок из библиотеки в этом браузере?")) saveShelf(shelf.filter((x,i)=>i!==Number(n)));
            return;
        }
        if (op === "paste") { if (shelf[n]) insert({...shelf[n].block}); return; }
        if (op === "undo" || op === "redo") {
            const [from,to] = op === "undo" ? [undo,redo] : [redo,undo];
            if (!from.length) return;
            to.push({parts:parts.slice(),index,mode});
            ({parts,index,mode} = from.pop());
            changed();
            return;
        }
        if (op === "add") return insert(m.part(n));
        if (op === "copy") return insert({...parts[index]});
        if (op === "up" || op === "down") return shift(index + (op === "up" ? -1 : 1));
        if (op === "delete") {
            remember();
            parts.splice(index,1);
            if (!parts.length) parts.push(m.part("text"));
            index = Math.min(index,parts.length-1);
            changed();
            return;
        }
        if (["bold","italic","link"].includes(op)) inserted("",op);
    }
    wrap.addEventListener("click", e => {
        const btn = e.target.closest("[data-do]"), card = e.target.closest("[data-card]");
        if (btn) { e.preventDefault(); click(btn.dataset.do); }
        else if (card) select(Number(card.dataset.card));
    });
    wrap.addEventListener("keydown", e => {
        if (e.key === "Enter" && e.target.matches("input")) e.preventDefault();
        if (["Enter"," "].includes(e.key) && e.target.matches("[data-card]")) {
            e.preventDefault(); select(Number(e.target.dataset.card)); focus();
        }
    });
    wrap.addEventListener("focusin", ({target:el}) => {
        if (el.matches("[data-source],textarea[data-key],input[type=text][data-key]")) field = el;
        else if (el.dataset.key) field = null;
        if (el.dataset.key) index = Number(el.dataset.i);
    });
    wrap.addEventListener("focusout", () => { editKey = ""; });
    wrap.addEventListener("input", e => { if (e.target.tagName !== "SELECT") readInput(e.target); });
    wrap.addEventListener("change", ({target:el}) => {
        if (el.matches("[data-vars]") && el.value) { inserted(el.value); el.value = ""; }
        if (el.matches("select[data-key]")) readInput(el);
        if (el.matches("input[type=number][data-key]")) el.value = parts[el.dataset.i][el.dataset.key];
    });
    wrap.addEventListener("dragstart", e => {
        if (!readOnly && e.target.matches(".smb-card-tools")) {
            drag = index;
            e.dataTransfer.setData("text/plain","Блок");
            e.dataTransfer.effectAllowed = "move";
        }
    });
    wrap.addEventListener("dragover", e => {if (drag != null && e.target.closest("[data-card]")) e.preventDefault();});
    wrap.addEventListener("drop", e => {
        const card = e.target.closest("[data-card]");
        if (!readOnly && card && drag === index) {e.preventDefault(); shift(Number(card.dataset.card));}
        drag = null;
    });
    wrap.addEventListener("dragend", () => {drag = null;});
    function setValue(html,blocks) {
        parts = m.restore(html,blocks);
        index = 0;
        mode = parts.length === 1 && parts[0].type === "html" ? "html" : "blocks";
        undo.length = redo.length = 0;
        data = m.serialise(parts);
        if (data.html === "" && !blocks) data.blocks = "";
        draw();
    }
    shelf = loadShelf();
    setValue(options.html,options.blocks);
    return {
        setValue, value:() => ({...data}), issues:() => m.issues(parts),
        insertVariable:token => inserted(token),
        destroy() {wrap.remove(); style.remove(); field = box = null;}
    };
}

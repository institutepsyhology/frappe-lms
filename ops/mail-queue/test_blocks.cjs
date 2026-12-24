// Run node test_blocks.cjs. With jsdom on NODE_PATH the same command also
// exercises the complete Desk component against an offline DOM.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const src = fs.readFileSync(path.join(__dirname, "blocks.js"), "utf8");
const m = new Function(src + "\nreturn schoolMailBlocks();")();
const text = m.part("text", {text:"Здравствуйте, {name}!\n**Ждём** _завтра_ [Войти]({url_personal})."});
const button = m.part("button", {text:"Открыть", url:"https://school.example/page?x=1&n=2"});
const img = m.part("image", {text:'<logo ">', url:"https://school.example/logo.png", url2:"{course_url}"});
const sample = [text,button,img,m.part("divider"),m.part("columns",{text:"А",right:"Б"})];
const value = m.serialise(sample);
assert.deepEqual(m.restore(value.html,value.blocks),sample);
assert.equal(m.restore("другая версия",value.blocks)[0].type,"html");
assert.equal(m.restore("",null)[0].type,"text");
assert.equal(m.restore("старое","{")[0].text,"старое");
assert.match(value.html, /<strong>Ждём<\/strong> <em>завтра<\/em>/);
assert.match(value.html, /href="\{url_personal\}"/);
assert.match(value.html, /x=1&amp;n=2/);
assert.match(value.html, /alt="&lt;logo &quot;&gt;"/);
assert.match(value.html, /href="\{course_url\}"/);
assert.equal(m.output([m.part("text")]),"");
assert.equal(m.output([m.part("html",{text:"<b>Разметка</b>"})]),"<b>Разметка</b>");
assert.deepEqual(m.issues(sample),[]);
assert.ok(m.issues([m.part("social")]).length);
assert.equal(m.issues([m.part("button",{url:"{email}",text:"Почта"})]).length,1);
for (const url of ["javascript:alert(1)", "//site.example/", "http://a:b@site.example/",
    "https://evil.example/\"onclick=\"", "file://example.com", "data:text/html,hello", "{name}"]) {
    const b = m.part("button", {text:"Нажать",url});
    assert.doesNotMatch(m.render(b), /href=/i);
    assert.ok(m.issues([b]).length);
}
for (const v of m.urls) assert.match(m.render({...button,url:v}), /href="\{/);
for (const url of ["tel:+00000000000","mailto:info@school.example"]) assert.match(m.render({...button,url}),/href="/);
assert.match(m.render({...text,text:"{full_name} [Курс]({course_url}) _курсив_ {url_personal}"}),/href="\{course_url\}"/);
assert.match(m.render({...text,text:"{datetime plus_days=7}"}), /\{datetime plus_days=7\}/);
assert.equal(m.issues([m.part("button",{url:"https://school.example:4000",text:"Сайт"})]).length,1);
const payload = '</textarea><img src="https://t.example/pixel" onerror="bad()"><script>alert(1)</script>';
for (const type of Object.keys(m.kinds)) {
    const b = m.part(type, {url:"https://t.example/pixel", text:payload, right:payload, align:';url(',fg:';url(',bg:";url("});
    assert.doesNotMatch(m.render(b,true), /<(?:a|img|iframe|script|object|style|svg)\b|url\(/i);
}
for (const url of ["https://school.example/a?key=secret","https://school.example/test#recipient",
    "https://user@school.example", "https://school.example/p/123456789", "https://school.example/new/token/test"]) {
    assert.equal(m.shelfSafe("Открыть",{...button,url}),false);
}
assert.equal(m.shelfSafe("Шапка",img),false);
assert.equal(m.shelfSafe("Шапка",{...img,text:"Логотип"}),true);
assert.equal(m.shelfSafe("Курс",{...button,url:"{course_url}"}),true);
assert.equal(m.shelfSafe("Почта",{...text,text:"foo@school.example"}),false);
assert.equal(m.shelfSafe("Код",m.part("html")),false);
console.log("OK · рендеринг, подстановки, валидация, локальное хранение");
let jsdom;
try { jsdom = require.resolve("jsdom"); } catch {
    console.log("Пропущен тест DOM. Добавьте jsdom в NODE_PATH для полной проверки.");
    process.exit(0);
}
const {JSDOM} = require(jsdom);
const dom = new JSDOM('<div id="mount"></div>', {url:"https://school.example/desk/"});
const w = dom.window, doc = w.document, root = doc.querySelector("#mount");
const frappe = {session:{user:"Administrator"}};
const mount = new Function("window","location","localStorage","document","Event","frappe",src+"\nreturn mountMailEditor;")
    (w,w.location,w.localStorage,doc,w.Event,frappe);
let last;
const opts = {onChange:(html,blocks) => last = {html,blocks},variables:{"{name}":"Имя","{course_url}":"Адрес курса"}};
const ui = mount(root,opts);
const q = selector => {
    const el = root.querySelector(selector);
    assert.ok(el,selector);
    return el;
};
const click = op => q('[data-do="'+op+'"]').click();
const input = (key, val, select = false) => {
    const el = q(key.startsWith("[") ? key : '[data-key="'+key+'"]');
    el.focus();
    el.value = val;
    el.dispatchEvent(new w.Event(select ? "change" : "input",{bubbles:true}));
    return el;
};
const add = token => input("[data-vars]",token,true);
const noLoads = () => assert.equal(root.querySelector("a,img,iframe,script,object,link,svg"),null);
assert.deepEqual(ui.value(),{html:"",blocks:""});
input("text","Привет, ");
add("{name}");
assert.match(last.html,/Привет, \{name\}/);
const beforeButton = ui.value();
ui.insertVariable("{course_url}");
assert.match(last.html,/href="\{course_url\}"/);
assert.match(last.html,/Адрес курса<\/a>/);
ui.setValue(beforeButton.html,beforeButton.blocks);
click("add:button");
input("text","На курс");
assert.ok(ui.issues().length);
input("url","");
add("{course_url}");
assert.deepEqual(ui.issues(),[]);
assert.match(last.html,/href="\{course_url\}"/);
click("up");
assert.ok(last.html.indexOf("На курс") < last.html.indexOf("Привет"));
click("undo");
assert.ok(last.html.indexOf("На курс") > last.html.indexOf("Привет"));
click("redo");
click("copy");
assert.equal(JSON.parse(last.blocks).parts.length,3);
click("delete");
assert.equal(JSON.parse(last.blocks).parts.length,2);
input("[data-title]","Курс");
click("store");
assert.equal(w.localStorage.length,1);
click("paste:0");
assert.equal(JSON.parse(last.blocks).parts.length,3);
click("add:image");
input("url","https://image.example/pixel");
input("text",payload);
noLoads();
click("add:html");
input("text",payload);
noLoads();
click("html");
input("[data-source]",payload);
assert.equal(last.html,payload);
noLoads();
click("blocks");
click("text");
noLoads();
click("undo");
assert.match(ui.value().html,/Привет/);
ui.setValue(beforeButton.html,beforeButton.blocks);
assert.deepEqual(ui.value(),beforeButton);
click("text");
const f = input("text","Книга");
f.select();
click("link");
assert.equal(f.value,"[Книга](https://)");
ui.insertVariable("{course_url}");
assert.match(last.html,/href="\{course_url\}"/);
assert.deepEqual(last,ui.value());
assert.deepEqual(ui.issues(),[]);
ui.destroy();
assert.equal(root.childElementCount,0);
frappe.session.user = "Other";
const other = mount(root,opts);
click("shelf");
assert.equal(root.querySelector('[data-do="paste:0"]'),null);
other.destroy();
const view = mount(root,{...opts,html:payload,readOnly:true});
assert.equal(q("[data-source]").readOnly,true);
click("blocks");
noLoads();
assert.equal(root.querySelector('[data-do="delete"]'),null);
view.destroy();
console.log("OK · ввод, выбор переменных, перестановка, история, шаблоны, режимы, изоляция DOM");

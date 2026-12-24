// NODE_PATH must contain jsdom. This suite cannot contact a site or send mail.
"use strict";
const fs=require("node:fs");
const path=require("node:path");
const assert=require("node:assert/strict");
const {JSDOM}=require("jsdom");
const {window:w}=new JSDOM('<!doctype html><html><body><main></main></body></html>',{url:"https://desk.invalid",runScripts:"outside-only"});
const read=file=>fs.readFileSync(path.join(__dirname,file),"utf8");
const pane=w.document.querySelector("main");
let events,dialog,status="Draft",proof=0,unsaved=0,alerts=[];
const calls=[], controls={};
const wait=()=>new Promise(resolve=>setImmediate(resolve));
const frm={
    fields_dict:{studio:{$wrapper:[pane]}},
    doc:{name:"new-school-mailing",subject:"",payload_json:""},
    route_options:{payload_json:JSON.stringify({contacts:["one","two","one"],html:"<p>Здравствуйте, {name}!</p>",track_opens:true})},
    is_new() {return this.doc.name.startsWith("new-");},
    dirty() {unsaved++;},
    is_dirty() {return !!unsaved;},
    async save() {
        events.validate(this);
        this.doc.name="MAIL-001";
        unsaved=0;
        await events.refresh(this);
    },
    async reload_doc() {await events.refresh(this);}
};
const field=k=>pane.querySelector('[data-key="'+k+'"]');
const ui=k=>pane.querySelector('[data-ui="'+k+'"]');
async function click(act) {
    const b=pane.querySelector('[data-act="'+act+'"]');
    assert.ok(b&&!b.disabled,"No action "+act);
    b.click();
    await wait();
}
function input(k,v) {
    const t=field(k);
    t.value=v;
    t.dispatchEvent(new w.Event("input",{bubbles:true}));
}
async function confirm() {assert.ok(dialog);dialog.primary_action();await wait();}
w.$=e=>e;
w.frappe={
    ui:{form:{
        on(name,ev) {assert.equal(name,"School Mailing");events=ev;},
        make_control({df}) {
            return controls[df.fieldname]={
                df,set_value(v){this.values=v;},get_value(){return this.values||"";}
            };
        }
    },Dialog:class {
        constructor(opts) {
            dialog=Object.assign(this,opts);
            this.fields_dict={review:{$wrapper:[w.document.createElement("div")]}};
        }
        show() {}
        hide() {dialog=null;}
    }},
    show_alert(d){alerts.push(d);},
    throw(m) {throw new Error(m);},
    db:{async get_doc() {
        return {subject:"Новая тема",payload_json:JSON.stringify({
            html:"<strong>Шаблон</strong>",is_template:true,groups:["forbidden"],track_clicks:true,
            sender:"sample",send_at:"2027-01-01 06:00:00"
        })};
    }},
    async new_doc(name,doc){calls.push(["new_doc",doc]);},
    async call({method,args,type}) {
        const name=method.split(".").pop();
        calls.push([name,args]);
        assert.equal(type,"POST");
        switch(name) {
            case "info":return {message:{status,senders:[{name:"sample",email:"sender@example.org"}],
                templates:[{name:"t1",subject:"Образец"}], stats:{sent:9,opens:1,total:10},
                links:[{url:"https://example.org/first?token=secret",clicks:1,unique_clicks:1}]}};
            case "inspect_mail":return {message:{total:2,excluded:1,duplicates:0,subject:args.subject,
                warnings:[],links:["https://example.org/?p=private"],proof:String(++proof),
                html:'<p onclick="alert(1)">Анна</p><img src="https://example.org/pixel"><script>alert(1)</script>'+
                    '<meta http-equiv="refresh" content="0;URL=https://example.org/bad"><style>@import "https://example.org";</style>'+
                    '<iframe src="https://example.org/"></iframe><a href="https://example.org/track">go</a>'}};
            case "test_mail":return {message:{status:"Queued"}};
            case "launch":status="Scheduled";return {message:{status}};
            case "cancel":status="Cancelled";return {message:{status}};
            default:throw new Error(name);
        }
    }
};
w.eval("(()=>{\n"+read("blocks.js")+"\n"+read("compose.js")+"\n})();");
const count=method=>calls.filter(x=>x[0]===method).length;
(async()=>{
    try {
        await events.refresh(frm);
        assert.ok(ui("editor"),pane.innerText||pane.textContent.slice(0,120));
        assert.equal(field("track_clicks").checked,false);
        assert.equal(field("track_opens").checked,true);
        assert.equal(field("sender").value,"sample");
        assert.equal(controls.school_mail_contacts.values.join(","),"one,two");
        assert.equal(frm.is_dirty(),false);
        assert.equal(calls.length,1);
        const originalTimer=w.setTimeout;
        let runTimer;
        w.setTimeout=(callback,delay,...args)=>{
            if (delay===3200) {runTimer=callback;return 0;}
            return originalTimer.call(w,callback,delay,...args);
        };
        pane.querySelector(".sm-studio").getClientRects=()=>[{}];
        input("subject","Первая тема");
        runTimer();
        await wait();
        assert.equal(frm.is_new(),false);
        assert.equal(frm.is_dirty(),false);
        assert.equal(frm.doc.subject,"Первая тема");
        assert.equal(count("launch")+count("test_mail"),0);
        w.setTimeout=originalTimer;
        input("subject","Проверка <img src=x>");
        await click("count");
        assert.match(ui("count").textContent,/Получат 2/);
        await click("preview");
        const d=dialog.fields_dict.review.$wrapper[0];
        assert.equal(d.querySelectorAll("img").length,0);
        const frame=d.querySelector("iframe");
        assert.equal(frame.getAttribute("sandbox"),"");
        assert.match(frame.srcdoc,/Анна/);
        assert.doesNotMatch(frame.srcdoc,/example\.org|onclick|script|<meta http-equiv="refresh"/i);
        assert.doesNotMatch(d.textContent,/private/);
        await confirm();
        assert.equal(count("test_mail")+count("launch"),0);
        ui("template").value="t1";
        await click("template");
        await confirm();
        assert.equal(field("subject").value,"Новая тема");
        let current=JSON.parse(frm.doc.payload_json);
        assert.deepEqual(current.contacts,["one","two"]);
        assert.deepEqual(current.groups,[]);
        assert.equal(current.send_at,"");
        assert.equal(current.track_clicks,false);
        field("track_clicks").click();
        const groups=controls.school_mail_groups;
        groups.values=["g1","g1","g2"];
        groups.df.onchange();
        await click("save");
        assert.equal(frm.is_new(),false);
        assert.deepEqual(JSON.parse(frm.doc.payload_json).groups,["g1","g2"]);
        assert.equal(JSON.parse(frm.doc.payload_json).track_clicks,true);
        ui("test_email").value="a@example.org,b@example.org";
        await click("test");
        assert.equal(count("test_mail"),0);
        assert.equal(alerts.length,1);
        const checkIssues=frm.__mailStudio.editor.issues;
        frm.__mailStudio.editor.issues=()=>["Пустая ссылка"];
        await click("launch");
        assert.equal(count("launch"),0);
        assert.equal(alerts.at(-1).message,"Пустая ссылка");
        frm.__mailStudio.editor.issues=checkIssues;
        ui("test_email").value="a@example.org";
        await click("test");
        assert.equal(count("test_mail"),0);
        await confirm();
        assert.equal(count("test_mail"),1);
        await click("launch");
        assert.equal(count("launch"),0);
        input("subject","Изменённая тема");
        await confirm();
        assert.equal(count("launch"),0);
        ui("timing").value="later";
        ui("timing").onchange();
        await click("launch");
        assert.equal(count("launch"),0);
        input("send_at","2028-01-02T11:04");
        await click("launch");
        assert.equal(count("launch"),0);
        assert.match(dialog.fields_dict.review.$wrapper[0].textContent,/02\.01\.2028 11:04 МСК/);
        const clicked=dialog;
        await confirm();
        clicked.primary_action();
        assert.equal(count("launch"),1);
        assert.equal(calls.find(c=>c[0]==="launch")[1].proof,String(proof));
        assert.equal(JSON.parse(frm.doc.payload_json).send_at,"2028-01-02 11:04:00");
        assert.ok(pane.querySelector("[data-act=cancel]"));
        assert.equal(pane.querySelector("[data-act=launch]"),null);
        assert.doesNotMatch(pane.textContent,/token=secret/);
        await click("cancel");
        assert.equal(count("cancel"),0);
        await confirm();
        assert.equal(count("cancel"),1);
        assert.equal(pane.querySelector("[data-act=cancel]"),null);
        status="Completed";
        await frm.reload_doc();
        await click("repeat");
        const copy=JSON.parse(calls.at(-1)[1].payload_json);
        assert.equal(copy.unopened_of,frm.doc.name);
        assert.equal(copy.send_at,"");
        assert.deepEqual(copy.contacts,[]);
        assert.deepEqual(copy.groups,[]);
        assert.equal(count("launch"),1);
        console.log("Compose editor tests passed. No external transport configured.");
    } finally {
        w.close();
    }
})().catch(e=>{console.error(e);process.exitCode=1;});

// No DOM, network, or credentials. Exercise the actual list model with synthetic data.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const source = fs.readFileSync(path.join(__dirname, "mail_queue.js"),"utf8");
const model = new Function(source.slice(source.indexOf("const LABELS"),source.indexOf("const CSS_TEXT"))+"\nreturn model;")();
const row = {
    queue_status: "Sent", created_at:"2026-03-05 16:17:18.00000", recipient_count:3,
    sent_count:3, subject:"Тема", tracked_count:3, open_count:0, has_complaint:false
};
assert.deepEqual(model(row).date, ["05.03.2026","16:17"]);
assert.equal(model(row).sent,"3 из 3");
assert.equal(model(row).opened,"0");
assert.equal(model({...row,open_count:2}).opened,"2");
assert.equal(model({...row,tracked_count:0}).opened,"—");
assert.equal(model({...row,tracked_count:0,has_open:true}).opened,"≥1");
assert.equal(model({...row,tracked_count:2,open_count:1}).opened,"≥1");
assert.equal(model(row).spam,"—");
assert.equal(model({...row,has_complaint:true}).spam,"≥1");
assert.equal(model({...row,recipient_count:1,sent_count:1,has_complaint:true}).spam,"1");
assert.equal(model({...row,expired_reset:true,queue_status:"Error"}).status,"Срок истёк");
assert.equal(model({...row,queue_status:"Error"}).status,"Ошибка");
console.log("12 assertions passed");

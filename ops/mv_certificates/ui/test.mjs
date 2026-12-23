// node test.mjs INPUT_DIR OUTPUT_DIR, after python build.py INPUT_DIR OUTPUT_DIR
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { createHash } from 'node:crypto'
import test from 'node:test'

const [source, out] = process.argv.slice(2)
const read = (dir, file) => readFileSync(join(dir, file), 'utf8').replaceAll('\r\n', '\n')
const html = read(out, '_lms.html')
const gate = /{% if boot.site_name == 'my-lk.mastervision.su' %}(.*?){% else %}(.*?){% endif %}/
const [, mv, fallback] = html.match(gate)
const getMap = script => JSON.parse(script.match(/<script type="importmap">(.*?)<\/script>/)[1]).imports
const key = '/assets/lms/frontend/assets/ProfileCertificates-B-RLIXmX.js'
const editorKey = '/assets/lms/frontend/assets/ProfileEditForm-B9bpFvYc.js'
const url = getMap(mv)[key]
const editorUrl = getMap(mv)[editorKey]
const js = read(out, url.split('/').at(-1))
const editorJs = read(out, editorUrl.split('/').at(-1))

test('other sites retain original HTML, MV adds two hashed components', () => {
  assert.equal(html.replace(gate, fallback), read(source, '_lms.html'))
  assert.deepEqual(getMap(mv), { ...getMap(fallback), [key]: url, [editorKey]: editorUrl })
  for (const [name, module] of [[url, js], [editorUrl, editorJs]]) {
    const hash = createHash('sha256').update(module).digest('hex').slice(0, 16)
    assert.equal(name, '/assets/lms/frontend/assets/mv-cert-' + hash + '.js')
  }
})

// Minimal runtime for the Vite bindings, no real account, PII or network needed.
const data = text => 'data:text/javascript;base64,' + Buffer.from(text).toString('base64')
const bindings = data(`
  export const A = mounted => mounted()
  export const I = options => globalThis.fixture.native(options)
  export const i = key => globalThis.fixture[key]
  export const b = (tag, attrs, children) => ({tag, attrs, children})
  export const p = name => name
  export const j = node => node
  export const E = value => ({ value })
  export const J = (sources, fn, options) => globalThis.fixture.watch(sources, fn, options)
`)
const { default: view } = await import(data(js.replace('./index-CJqLr70B.js', bindings)))
const own = { name: 'sample@example.invalid', avo_route_id: 42 }
const issue = { id: '175', title: 'Техника <b>слова</b>', issued_at: '2020-02-29 23:59:59' }
const ok = (message = [issue]) => ({ ok: true, json: async () => ({ message }) })
const native = { name: 'std', course_title: 'Курс', issue_date: '2021-06-24', template: 'A B' }

function mount(profileData = own, docs = [], answer = ok) {
  const profile = { data: profileData }
  const requests = []
  let cleanup, ready
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options })
    return answer()
  }
  const fixture = globalThis.fixture = {
    $user: { data: { ...own } },
    $dayjs: date => ({ format: () => date }),
    native(options) {
      assert.equal(options.filters.member, profileData.name)
      return { data: docs, reload() {} }
    },
    watch(sources, fn, options) {
      this.update = () => {
        cleanup?.()
        ready = fn(sources.map(s => typeof s === 'function' ? s() : s.value), null, cb => { cleanup = cb })
        return ready
      }
      if (options.immediate) this.update()
    },
  }
  const render = view.setup({ profile })
  const tree = () => render({ __: text => text })
  return { profile, requests, tree, ready, text: () => JSON.stringify(tree()), update: fixture.update }
}

test('native and MV issues coexist, dates stay local, titles stay text', async () => {
  const app = mount(own, [native])
  await app.ready
  assert.equal(app.requests.length, 1)
  assert.equal(app.requests[0].url, '/api/method/lms.lms.mv_certificates.my_issues?profile=42')
  assert.equal(app.requests[0].options.cache, 'no-store')
  assert.match(app.text(), /name=std&format=A%20B/)
  assert.match(app.text(), /29\.02\.2020/)
  assert.ok(app.text().includes(issue.title))
  assert.match(app.text(), /Чтобы исправить ФИО, измените данные в профиле/)
  assert.doesNotMatch(app.text(), /innerHTML|You have not received|@/)
  for (const flag of [0, 1])
    assert.ok(app.text().includes('/api/method/lms.lms.mv_certificates.pdf?issue=175&download=' + flag))
})

test('no private list on other profiles or missing/non-numeric IDs', async () => {
  for (const profile of [{ ...own, name: 'stranger' }, { name: own.name }, { ...own, avo_route_id: own.name }]) {
    const app = mount(profile, [native])
    await app.ready
    assert.equal(app.requests.length, 0)
    assert.match(app.text(), /name=std/)
    assert.doesNotMatch(app.text(), /mv_certificates/)
  }
})

test('clear private records immediately on navigation and ignore late responses', async () => {
  let complete
  const app = mount(own, [], () => new Promise(resolve => { complete = resolve }))
  app.profile.data = { name: 'stranger' }
  await app.update()
  assert.ok(app.requests[0].options.signal.aborted)
  complete(ok())
  await app.ready
  assert.doesNotMatch(app.text(), /mv_certificates/)
  const next = mount()
  await next.ready
  next.profile.loading = true
  assert.doesNotMatch(next.text(), /mv_certificates/)
})

test('distinguish empty results from transient errors and retry safely', async () => {
  const empty = mount(own, [], () => ok([]))
  await empty.ready
  assert.match(empty.text(), /You have not received/)
  let fail = true
  const app = mount(own, [], () => fail ? { ok: false } : ok())
  await app.ready
  assert.match(app.text(), /Попробовать снова/)
  assert.doesNotMatch(app.text(), /You have not received/)
  fail = false
  app.tree().children.at(-1).children.at(-1).attrs.onClick()
  await app.update()
  assert.match(app.text(), /issue=175/)
})

// Exercise the built form, including its original makeParams and Save button.
const editorRuntime = data(`
  export const S = () => ({ close() {}, saveAndReplace() {} })
  export const c = opts => opts
  export const J = (src, cb, opts) => globalThis.editor.watch(src, cb, opts)
  export const b = (tag, attrs, children) => ({tag, attrs, children})
  export { b as a, b as l, b as e }
  export const t = text => text
  export { t as u, t as w, t as ah, t as k, t as s }
  export const i = key => globalThis.editor[key]
  export const K = () => ({})
  export const o = () => {}
  export const f = () => null
  export const _ = 'Component', a0 = 'Image', M = 'Input', Y = 'Link', a2 = 'Editor', a9 = 'Badge'
  export const H = fn => ({ get value() { return fn() } })
  export const U = opts => { globalThis.editor.saved = { url: opts.url, ...opts.makeParams() } }
  export const W = {}
  export const E = value => ({ value })
`)
const { default: editorView } = await import(data(editorJs.replace(/"\.\/[^"]+\.js"/g, '"' + editorRuntime + '"')))

function mountEditor(answer, member = own.name, readOnly = false) {
  const profile = { data: { first_name: 'Тест', last_name: 'Пример', name: member } }
  const requests = []
  globalThis.window = { read_only_mode: readOnly }
  globalThis.__ = label => label
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options })
    return answer()
  }
  const editor = globalThis.editor = {
    $user: { data: own }, requests, profile,
    watch(src, cb, opts) {
      if (typeof src === 'function') {
        this.refresh = () => {
          this.cleanup?.()
          return cb(src(), null, fn => { this.cleanup = fn })
        }
        if (opts?.immediate) this.ready = this.refresh()
      } else if (opts?.immediate) cb(src.value)
    },
  }
  const render = editorView.setup({ profile, username: '42' })
  const slots = () => render({ __: globalThis.__ }, []).children
  editor.fields = () => slots().default()[0].children[0].children.map(field => field.attrs)
  editor.middle = () => editor.fields().find(field => field.label === 'Отчество')
  editor.dirty = () => !!slots()['header-action']()[0]
  editor.save = () => {
    const btn = slots().actions()[0]?.children[0]
    if (!btn) return null
    btn.attrs.onClick()
    assert.equal(editor.saved.url, 'frappe.client.set_value')
    assert.equal(editor.saved.name, own.name)
    assert.equal(editor.saved.fieldname.first_name, 'Тест')
    return editor.saved.fieldname
  }
  return editor
}

test('optional middle name is part of the ordinary save only when edited', async () => {
  const form = mountEditor(() => ok('Ивановна'))
  await form.ready
  assert.equal(form.requests.length, 1)
  assert.equal(form.requests[0].url, '/api/method/lms.lms.mv_certificates.my_middle_name')
  assert.equal(form.requests[0].options.cache, 'no-store')
  assert.deepEqual(form.fields().slice(2, 5).map(f => f.label), ['Last Name', 'Отчество', 'Headline'])
  assert.equal(form.middle().required, false)
  assert.equal(form.middle().modelValue, 'Ивановна')
  assert.equal(form.middle().disabled, false)
  assert.equal(form.dirty(), false)
  assert.ok(!('middle_name' in form.save()))
  form.middle()['onUpdate:modelValue']('Петровна')
  assert.equal(form.dirty(), true)
  assert.equal(form.save().middle_name, 'Петровна')
  form.middle()['onUpdate:modelValue']('')
  assert.equal(form.save().middle_name, '')
  form.middle()['onUpdate:modelValue']('Ивановна')
  assert.ok(!('middle_name' in form.save()))
  assert.equal(form.dirty(), false)
  const empty = mountEditor(() => ok(''))
  await empty.ready
  assert.ok(!('middle_name' in empty.save()))
  empty.middle()['onUpdate:modelValue']('Петрович')
  assert.equal(empty.save().middle_name, 'Петрович')
})

test('failed, malformed, pending and stale responses never overwrite middle name', async () => {
  for (const reply of [{ ok: false }, ok(null)]) {
    const form = mountEditor(() => reply)
    await form.ready
    assert.equal(form.middle().disabled, true)
    form.middle()['onUpdate:modelValue']('Тест')
    assert.ok(!('middle_name' in form.save()))
  }
  let complete
  const form = mountEditor(() => new Promise(resolve => { complete = resolve }))
  assert.equal(form.middle().disabled, true)
  assert.ok(!('middle_name' in form.save()))
  form.profile.data.name = 'stranger'
  await form.refresh()
  assert.ok(form.requests[0].options.signal.aborted)
  complete(ok('Иванович'))
  await form.ready
  assert.equal(form.save(), null)
  form.profile.data.name = own.name
  assert.equal(form.middle().disabled, true)
  assert.ok(!('middle_name' in form.save()))
})

test('foreign and read-only profile editors do not request a private name', () => {
  for (const args of [['stranger'], [own.name, true]]) {
    const form = mountEditor(() => ok(''), ...args)
    assert.equal(form.requests.length, 0)
    assert.equal(form.save(), null)
  }
})

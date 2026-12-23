// Run with node test_registry.mjs. No network, real users or Frappe installation.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const dataUrl = text => 'data:text/javascript;base64,' + Buffer.from(text).toString('base64')
const runtime = dataUrl(`
  export const e = (tag, props, children) => ({ tag, props: props ?? {}, children })
  export const E = value => ({ value })
  export const H = fn => ({ get value() { return fn() } })
  export const J = (...args) => globalThis.fixture.watch(...args)
  export const G = (...args) => globalThis.fixture.request(...args)
  export const i = key => globalThis.fixture[key]
  export const K = () => globalThis.fixture.router
  export const B = get => get()
  export const z = () => ({ brand: {} })
  export const a = 'PageHeader'
`)
const source = readFileSync(new URL('./registry.mjs', import.meta.url), 'utf8')
  .replace('__REGISTRY_CSS__', "''")
  .replace(/from '\.\/[^']+\.js'/g, "from '" + runtime + "'")
const admin = readFileSync(new URL('./admin.mjs', import.meta.url), 'utf8')
const { default: Registry } = await import(dataUrl("const Native='Native';\n" + source + '\n\n' + admin))
const api = '/api/method/lms.lms.mv_certificates.'
const ordinary = { id: '101', title: 'Практика <i>курса</i>', issued_at: '2020-02-29 23:59:59' }
const own = { mode: 'own', issues: [ordinary] }
const staff = {
  mode: 'staff',
  can_manage: true,
  server_time: '2026-12-24 00:10:01',
  templates: [
    { id: '12', title: 'Тестовый макет', fields: ['ФИО', 'Дата', 'Номер'], count: 1, number_pattern: 'МВ-{year}-{0000}' },
    { id: '43', title: 'Второй', fields: ['Дата'], count: 1, number_pattern: '' },
    { id: '58', title: 'Запасной', fields: [], count: 0, number_pattern: '' },
  ],
  issues: [
    { ...ordinary, template: '12', recipient: 'Тестов Ёж', contact_id: '705', available: true, number: 'А-08',
      number_override: 'А-08', modified: '2026-12-22 15:42:11.024567' },
    { id: '102', title: 'Введение', template: '43', recipient: '', contact_id: '706',
      available: false, number: '', number_override: '', issued_at: '2020-01-01 00:00:00', modified: '2026-12-23 12:01:02.000123' },
  ],
}
const response = message => ({ ok: true, json: async () => ({ message }) })
const event = value => ({ target: { value } })

function nodes(value) {
  if (Array.isArray(value)) return value.flatMap(nodes)
  if (value?.tag === 'PageHeader') return [value, ...nodes(value.children.actions())]
  return value?.tag ? [value, ...nodes(value.children)] : []
}

function text(value) {
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map(text).join(' ')
  return value?.tag ? text(value.children) : ''
}

function button(root, label) {
  return nodes(root).find(el => el.tag === 'button' &&
    (el.props['aria-label'] === label || text(el).trim() === label))
}

async function click(el) {
  assert.ok(el, 'Expected a visible button')
  assert.ok(!el.props.disabled, 'Expected an enabled button')
  await el.props.onClick({ preventDefault() {}, stopPropagation() {} })
}

async function submit(app, label) {
  const action = button(app.dialog(), label)
  assert.equal(action?.props.type, 'submit')
  assert.equal(action.props.disabled, false)
  const form = nodes(app.dialog()).find(el => el.tag === 'form')
  let prevented = false
  form.props.onSubmit({ preventDefault() { prevented = true } })
  assert.equal(prevented, true)
  await new Promise(resolve => setImmediate(resolve))
}

function mount(message, query = {}, name = 'tester') {
  const requests = []
  const currentRoute = { value: { query } }
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options })
    return typeof message === 'function' ? message(url, options) : response(message)
  }
  const fixture = globalThis.fixture = {
    requests,
    calls: [],
    async request(...args) {
      this.calls.push(args)
      if (args[0] === 'lms.lms.mv_certificates.search_students') {
        return [{ member: 'student@example.invalid', label: 'Проверочный Ученик', contact_id: '901' }]
      }
      return { id: '101', modified: '2026-12-24 00:10:02.000001' }
    },
    $user: { data: { name } },
    router: { currentRoute, replace(next) { currentRoute.value = next } },
    watch(sources, cb, options) {
      this.update = () => {
        this.dispose?.()
        const values = sources.map(s => typeof s === 'function' ? s() : s.value)
        return cb(values, null, fn => { this.dispose = fn })
      }
      if (options.immediate) this.ready = this.update()
    },
  }
  const render = Registry.setup()
  const all = tag => nodes(render()).filter(el => el.tag === tag)
  const byLabel = label => nodes(render()).find(el => el.props['aria-label'] === label)
  const tab = name => all('button').find(el => text(el).startsWith(name))
  const search = value => all('input')[0].props.onInput(event(value))
  const action = label => button(all('PageHeader')[0]?.children.actions(), label)
  const dialog = () => nodes(render()).find(el => el.tag === 'dialog' || el.props.role === 'dialog')
  return Object.assign(fixture, { all, byLabel, tab, search, action, dialog, text: () => text(render()) })
}

test('staff sees dates, contact fallback, accessible actions and only valid PDF links', async () => {
  const app = mount({ ...staff, can_manage: false })
  assert.match(app.text(), /Загрузка/)
  await app.ready
  assert.equal(app.requests[0].url, api + 'registry')
  assert.equal(app.requests[0].options.cache, 'no-store')
  assert.equal(app.requests[0].options.credentials, 'same-origin')
  assert.equal(app.all('nav')[0].props['aria-label'], 'Разделы сертификатов')
  assert.equal(app.tab('Выданные').props['aria-pressed'], true)
  assert.equal(app.tab('Шаблоны').props['aria-pressed'], false)
  assert.equal(app.all('li').length, 2)
  assert.match(app.text(), /Тестов Ёж/)
  assert.match(app.text(), /Контакт №706/)
  assert.match(app.text(), /Недоступно/)
  assert.match(app.text(), /А-08/)
  assert.ok(app.text().includes(ordinary.title))
  assert.equal(text(app.all('time')[0]), '29.02.2020')
  assert.equal(app.all('time')[0].props.datetime, '2020-02-29')
  const links = app.all('a').map(a => a.props)
  assert.ok(links.some(a => a.href === '/lms/courses?certification=true'))
  const [view, download] = links.filter(a => a.href.startsWith(api))
  assert.equal(view.href, api + 'pdf?issue=101&download=0')
  assert.equal(view.target, '_blank')
  assert.match(view.rel, /noopener/)
  assert.equal(download.href, api + 'pdf?issue=101&download=1')
  assert.equal(download.download, '')
  assert.match(download['aria-label'], /Скачать PDF/)
  assert.ok(!links.some(a => a.href.includes('issue=102')))
})

test('read-only staff and learners have no management controls or mutation requests', async () => {
  for (const message of [
    { ...staff, can_manage: false }, { ...staff, can_manage: undefined },
    { ...staff, can_manage: 'false' }, own, { ...own, can_manage: true },
  ]) {
    const app = mount(message)
    await app.ready
    assert.ok(app.all('li').length)
    assert.ok(!app.action('Выдать сертификат'))
    assert.ok(!app.byLabel('Редактировать выдачу №101'))
    if (message.mode === 'staff') {
      await click(app.tab('Шаблоны'))
      assert.ok(app.all('a').some(link => link.props.href === api + 'preview?template=12'))
      assert.ok(!app.action('Добавить шаблон'))
      assert.ok(!app.byLabel('Редактировать шаблон №12'))
    }
    assert.ok(!app.dialog())
    assert.deepEqual(app.calls, [])
  }
})

test('management actions follow the active tab and belong to the matching rows', async () => {
  const app = mount(staff)
  await app.ready
  assert.ok(app.action('Выдать сертификат'))
  assert.ok(!app.action('Добавить шаблон'))
  assert.ok(button(app.all('li')[0], 'Редактировать выдачу №101'))
  await click(app.tab('Шаблоны'))
  assert.ok(!app.action('Выдать сертификат'))
  assert.ok(app.action('Добавить шаблон'))
  assert.ok(button(app.all('li')[0], 'Редактировать шаблон №12'))
  await click(app.tab('Участники'))
  assert.ok(!app.action('Добавить шаблон'))
  assert.ok(!app.action('Выдать сертификат'))
  assert.equal(app.all('Native').length, 1)
  assert.deepEqual(app.calls, [])
})

test('create and edit dialogs can be cancelled without changing a certificate', async t => {
  let now = 1770000000000
  t.mock.method(Date, 'now', () => now)
  const app = mount(staff)
  await app.ready
  await click(app.action('Выдать сертификат'))
  assert.ok(button(app.dialog(), 'Выдать'))
  assert.ok(!button(app.dialog(), 'Удалить'))
  assert.equal(app.byLabel('Дата и время выдачи по Москве').props.value, '2026-12-24T00:10:01')
  await submit(app, 'Выдать')
  assert.match(text(app.dialog()), /Выберите ученика/)
  await click(button(app.dialog(), 'Отмена'))
  assert.ok(!app.dialog())
  await click(app.byLabel('Редактировать выдачу №101'))
  assert.equal(app.byLabel('Дата и время выдачи по Москве').props.value, '2020-02-29T23:59:59')
  assert.equal(app.byLabel('Номер сертификата').props.value, 'А-08')
  assert.ok(button(app.dialog(), 'Сохранить'))
  assert.ok(button(app.dialog(), 'Удалить'))
  now += 120_000
  await click(button(app.dialog(), 'Отмена'))
  assert.ok(!app.dialog())
  await click(app.action('Выдать сертификат'))
  assert.equal(app.byLabel('Дата и время выдачи по Москве').props.value, '2026-12-24T00:12:01')
  await click(button(app.dialog(), 'Отмена'))
  assert.deepEqual(app.calls, [])
})

test('editing only the serial preserves the original date and does not reassign the recipient', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const app = mount(staff)
  await app.ready
  await click(app.byLabel('Редактировать выдачу №101'))
  app.byLabel('Номер сертификата').props.onInput(event('00129'))
  await submit(app, 'Сохранить')
  assert.equal(app.calls.length, 1)
  const [[method, args]] = app.calls
  assert.equal(method, 'lms.lms.mv_certificates.save_issue')
  assert.deepEqual(JSON.parse(args.payload), {
    id: '101', modified: staff.issues[0].modified, issued_at: ordinary.issued_at, template: '12', number: '00129',
  })
  assert.match(app.text(), /Изменения сохранены/)
  assert.ok(!app.dialog())
})

test('editing an automatic number never freezes its display value as a manual override', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const auto = { ...staff.issues[0], number: 'МВ-2020-12345', number_override: '' }
  const app = mount({ ...staff, issues: [auto] })
  await app.ready
  assert.match(app.text(), /МВ-2020-12345/)
  await click(app.byLabel('Редактировать выдачу №101'))
  const field = app.byLabel('Номер сертификата').props
  assert.equal(field.value, '')
  assert.equal(field.placeholder, auto.number)
  assert.ok(!field.required)
  await submit(app, 'Сохранить')
  const [[method, args]] = app.calls
  assert.equal(method, 'lms.lms.mv_certificates.save_issue')
  assert.deepEqual(JSON.parse(args.payload), {
    id: auto.id, modified: auto.modified, issued_at: ordinary.issued_at, template: '12', number: '',
  })
})

test('clearing a manual override explicitly requests automatic numbering again', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const app = mount(staff)
  await app.ready
  await click(app.byLabel('Редактировать выдачу №101'))
  const field = app.byLabel('Номер сертификата').props
  assert.equal(field.value, 'А-08')
  field.onInput(event(''))
  await submit(app, 'Сохранить')
  const [[method, args]] = app.calls
  assert.equal(method, 'lms.lms.mv_certificates.save_issue')
  assert.equal(JSON.parse(args.payload).number, '')
  assert.equal(JSON.parse(args.payload).issued_at, ordinary.issued_at)
})

test('choosing a template explains automatic numbering only for a visible number', async () => {
  const app = mount(staff)
  await app.ready
  await click(app.action('Выдать сертификат'))
  app.byLabel('Шаблон').props.onChange(event('12'))
  const field = app.byLabel('Номер сертификата').props
  assert.equal(field.value, '')
  assert.equal(field.placeholder, 'Автоматически')
  assert.ok(!field.required)
  assert.match(text(app.dialog()), /автоматически по шаблону «МВ-\{year\}-\{0000\}»/)
  assert.match(text(app.dialog()), /свой номер/)
  app.byLabel('Шаблон').props.onChange(event('43'))
  assert.match(text(app.dialog()), /номер не выводится на бланк/)
  assert.doesNotMatch(text(app.dialog()), /МВ-\{year\}/)
  assert.deepEqual(app.calls, [])
})

test('a new issue accepts an empty number with the selected student, template and server time', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  t.mock.method(Date, 'now', () => 1770000000000)
  const app = mount(staff)
  await app.ready
  await click(app.action('Выдать сертификат'))
  app.byLabel('Ученик').props.onInput(event('901'))
  t.mock.timers.tick(400)
  await new Promise(resolve => setImmediate(resolve))
  assert.deepEqual(app.calls, [['lms.lms.mv_certificates.search_students', { query: '901' }]])
  await click(nodes(app.dialog()).find(el => el.tag === 'button' && text(el).includes('Проверочный Ученик')))
  app.byLabel('Шаблон').props.onChange(event('12'))
  await submit(app, 'Выдать')
  assert.equal(app.calls.length, 2)
  const [method, args] = app.calls[1]
  assert.equal(method, 'lms.lms.mv_certificates.save_issue')
  assert.deepEqual(JSON.parse(args.payload), {
    member: 'student@example.invalid', issued_at: staff.server_time, template: '12', number: '',
  })
  assert.match(app.text(), /Сертификат выдан/)
  assert.ok(!app.dialog())
})

test('template creation requires artwork and the template dialog can be cancelled', async () => {
  const app = mount(staff, { tab: 'templates' })
  await app.ready
  await click(app.action('Добавить шаблон'))
  app.byLabel('Название шаблона').props.onInput(event('Проверочный шаблон'))
  assert.equal(app.byLabel('Порядок имени').props.value, '{last_name} {name} {middle_name}')
  await click(button(app.dialog(), 'Дата'))
  assert.equal(app.byLabel('Формат даты').props.value, '%d.%m.%Y')
  await submit(app, 'Добавить')
  assert.match(text(app.dialog()), /Загрузите фон сертификата/)
  await click(button(app.dialog(), 'Отмена'))
  assert.ok(!app.dialog())
  assert.deepEqual(app.calls, [])
})

test('new templates show a live example and reject unsupported or ambiguous number patterns', async () => {
  const app = mount(staff, { tab: 'templates' })
  await app.ready
  await click(app.action('Добавить шаблон'))
  await click(button(app.dialog(), 'Номер'))
  const pattern = () => app.byLabel('Шаблон номера сертификата')?.props
  assert.ok(!pattern())
  const toggle = nodes(app.dialog()).find(el => el.props.type === 'checkbox')
  toggle.props.onChange({ target: { checked: true } })
  assert.equal(pattern().value, '{0000}')
  assert.equal(pattern().maxlength, 100)
  assert.ok(!app.byLabel('Префикс'))
  const sample = () => nodes(app.dialog()).find(el => el.props.id === 'mva-number-sample')
  assert.match(text(sample()), /03\.02\.2001.*0001/)
  for (const [mask, expected] of [
    ['{0}', '1'], ['{0000}', '0001'], ['{00000000000000000000}', '00000000000000000001'],
    ['  Ёж {00}  ', 'Ёж 01'],
    ['МВ 3–{day}-{month}-{year}—A{000}', 'МВ 3–03-02-2001—A001'],
    ['X'.repeat(97) + '{0}', 'X'.repeat(97) + '1'],
  ]) {
    pattern().onInput(event(mask))
    assert.equal(pattern()['aria-invalid'], false)
    assert.equal(text(nodes(sample()).find(el => el.tag === 'strong')), expected)
  }
  for (const invalid of [
    '', '{number}', '{YEAR}-{000}', '{000}-{0}', 'МВ-{day}', 'А/{000}', '{000000000000000000000}',
    '{00{day}0}', 'X'.repeat(98) + '{0}',
  ]) {
    pattern().onInput(event(invalid))
    assert.equal(pattern()['aria-invalid'], true)
    assert.ok(!nodes(sample()).some(el => el.tag === 'strong'))
  }
  await submit(app, 'Добавить')
  assert.match(text(app.dialog()), /до 100 символов/)
  assert.deepEqual(app.calls, [])
})

test('editing a template keeps its version and background while moving a field on the preview', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const previousImage = globalThis.Image
  t.after(() => {
    if (previousImage === undefined) delete globalThis.Image
    else globalThis.Image = previousImage
  })
  globalThis.Image = class {
    naturalWidth = 1200
    naturalHeight = 800
    async decode() {}
  }
  const detail = {
    id: '12', modified: '2026-10-01 11:22:33.123456', title: 'Первый курс', count: 1,
    design_width: 600, artwork: 'c2FtcGxl', number_block: { visible: true, prefix: '№ ' },
  }
  const app = mount(url => response(url === api + 'registry' ? staff : detail), { tab: 'templates' })
  await app.ready
  await click(app.byLabel('Редактировать шаблон №12'))
  assert.equal(app.requests[1].url, api + 'template_detail?template=12')
  assert.equal(app.requests[1].options.cache, 'no-store')
  assert.equal(app.requests[1].options.credentials, 'same-origin')
  assert.equal(app.byLabel('Название шаблона').props.value, detail.title)
  const preview = nodes(app.dialog()).find(el => el.props.class === 'mva-preview')
  preview.props.onClick({
    currentTarget: { getBoundingClientRect: () => ({ left: 40, top: 20, width: 300, height: 200 }) },
    clientX: 100, clientY: 90,
  })
  const sample = () => nodes(app.dialog()).find(el => el.props.key === 'number_block' && el.tag === 'span')
  assert.equal(text(sample()), '№ 0001')
  await click(button(app.dialog(), 'Номер'))
  assert.ok(!app.byLabel('Префикс'))
  const pattern = app.byLabel('Шаблон номера сертификата')
  pattern.props.onInput(event('МВ-{0000}-{year}'))
  assert.equal(text(sample()), '№ МВ-0001-2001')
  await submit(app, 'Сохранить')
  assert.equal(app.calls.length, 1)
  const [[method, args]] = app.calls
  assert.equal(method, 'lms.lms.mv_certificates.save_template')
  const data = JSON.parse(args.payload)
  assert.equal(data.id, detail.id)
  assert.equal(data.modified, detail.modified)
  assert.equal(data.name_block.x, 120)
  assert.equal(data.name_block.y, 140)
  assert.equal(data.number_block.prefix, '№ ')
  assert.equal(data.number_block.pattern, 'МВ-{0000}-{year}')
  assert.ok(!('artwork' in data || 'count' in data))
  assert.match(app.text(), /Шаблон сохранён/)
})

test('deletion requires confirmation and sends only the selected record and version', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const app = mount(staff)
  await app.ready
  await click(app.byLabel('Редактировать выдачу №101'))
  await click(button(app.dialog(), 'Удалить'))
  assert.match(text(app.dialog()), /Тестов Ёж/)
  assert.match(text(app.dialog()), /29\.02\.2020/)
  await click(button(app.dialog(), 'Отмена'))
  assert.ok(button(app.dialog(), 'Сохранить'))
  await click(button(app.dialog(), 'Удалить'))
  assert.deepEqual(app.calls, [])
  await submit(app, 'Удалить сертификат')
  assert.deepEqual(app.calls, [['lms.lms.mv_certificates.delete_issue', {
    issue: '101', modified: staff.issues[0].modified,
  }]])
  assert.ok(!app.dialog())
  assert.match(app.text(), /Сертификат удалён/)
})

test('account changes discard an open editor and its unsaved private data', async () => {
  let access = staff
  const app = mount(() => response(access))
  await app.ready
  await click(app.byLabel('Редактировать выдачу №101'))
  assert.ok(app.dialog())
  app.$user.data.name = 'student'
  access = own
  await app.update()
  assert.ok(!app.dialog())
  assert.ok(!app.action('Выдать сертификат'))
  assert.doesNotMatch(app.text(), /Тестов Ёж|А-08/)
  app.$user.data.name = 'other-manager'
  access = staff
  await app.update()
  assert.ok(app.action('Выдать сертификат'))
  assert.ok(!app.dialog())
  assert.deepEqual(app.calls, [])
})

test('search by name, title, number, date and contact ID, combine filters and reset', async () => {
  const app = mount(staff)
  await app.ready
  assert.ok(app.all('input')[0].props['aria-label'])
  for (const word of ['  ЕЖ   практика ', 'макет', 'а-08', '29.02.2020', '705']) {
    app.search(word)
    assert.deepEqual(app.all('li').map(el => el.props.key), ['issue-101'])
  }
  app.byLabel('Фильтр по шаблону').props.onChange(event('43'))
  assert.equal(app.all('li').length, 0)
  assert.match(app.text(), /ничего не найдено/)
  app.byLabel('Сбросить фильтры').props.onClick()
  assert.equal(app.all('li').length, 2)
  assert.equal(app.requests.length, 1)
})

test('template preview, zero count, drill down to filtered issues and native directory', async () => {
  const app = mount(staff, { tab: 'templates', keep: 'yes' })
  await app.ready
  assert.equal(app.tab('Шаблоны').props['aria-pressed'], true)
  assert.equal(app.all('li').length, 3)
  assert.ok(app.all('a').some(el => el.props.href === api + 'preview?template=12'))
  assert.ok(!app.byLabel('Показать выдачи по шаблону №58'))
  app.search('12 ФИО')
  assert.equal(app.all('li').length, 1)
  app.byLabel('Показать выдачи по шаблону №12').props.onClick()
  assert.equal(app.byLabel('Фильтр по шаблону').props.value, '12')
  assert.equal(app.all('input')[0].props.value, '')
  assert.equal(app.all('li').length, 1)
  assert.equal(app.all('li')[0].props.key, 'issue-101')
  assert.deepEqual(app.router.currentRoute.value.query, { keep: 'yes' })
  app.tab('Участники').props.onClick()
  assert.equal(app.all('Native').length, 1)
  assert.equal(app.all('li').length, 0)
  const original = mount(staff, { category: 'course' })
  await original.ready
  assert.equal(original.all('Native').length, 1)
  original.tab('Выданные').props.onClick()
  assert.deepEqual(original.router.currentRoute.value.query, {})
})

test('students have only their list and directory, personal mode propagates to PDFs', async () => {
  const app = mount(own, { personalLearning: '1', tab: 'templates' })
  await app.ready
  assert.equal(app.requests[0].url, api + 'registry?personalLearning=1')
  assert.equal(app.tab('Мои сертификаты').props['aria-pressed'], true)
  assert.ok(!app.tab('Шаблоны'))
  assert.equal(app.all('select').length, 0)
  assert.doesNotMatch(app.text(), /Тестов Ёж|Получатель|Образец/)
  for (const flag of [0, 1])
    assert.ok(app.all('a').some(a => a.props.href === api + 'pdf?issue=101&personalLearning=1&download=' + flag))
  app.tab('Участники').props.onClick()
  assert.equal(app.router.currentRoute.value.query.personalLearning, '1')
  assert.equal(app.all('Native').length, 1)
})

test('anonymous and native users retain the directory without private controls', async () => {
  for (const name of ['', 'Guest', 'tester']) {
    const app = mount({ mode: 'native', issues: [] }, {}, name)
    await app.ready
    assert.equal(app.requests.length, name === 'tester' ? 1 : 0)
    assert.equal(app.all('Native').length, 1)
    assert.equal(app.all('button').length, 0)
  }
})

test('pagination reports boundaries and search resets the page', async () => {
  const issues = Array.from({ length: 21 }, (_, i) => ({ ...ordinary, id: String(i + 1), title: 'Курс-' + (i + 1) }))
  const app = mount({ mode: 'own', issues })
  await app.ready
  assert.equal(app.all('li').length, 20)
  assert.equal(app.byLabel('Предыдущая страница').props.disabled, true)
  app.byLabel('Следующая страница').props.onClick()
  assert.equal(app.byLabel('Следующая страница').props.disabled, true)
  assert.equal(app.all('li').length, 1)
  assert.match(app.text(), /21–21 из 21/)
  app.search('Курс-20')
  assert.match(app.text(), /1–1 из 1/)
  assert.equal(app.all('li')[0].props.key, 'issue-20')
})

test('account switch clears staff records and discards a late staff response', async () => {
  let calls = 0
  let resolve
  const app = mount(() => ++calls === 1 ? response(staff)
    : calls === 2 ? new Promise(fn => { resolve = fn }) : response(own))
  await app.ready
  app.search('Тестов')
  app.$user.data.name = 'next'
  const late = app.update()
  assert.doesNotMatch(app.text(), /Тестов|Шаблоны/)
  app.$user.data.name = 'last'
  await app.update()
  assert.equal(app.requests[1].options.signal.aborted, true)
  resolve(response(staff))
  await late
  assert.doesNotMatch(app.text(), /Тестов|Шаблоны/)
  assert.equal(app.all('input')[0].props.value, '')
  assert.ok(app.tab('Мои сертификаты'))
})

test('bad identifiers and staff responses in personal mode fail closed, retry recovers', async () => {
  const invalid = mount({ mode: 'own', issues: [{ ...ordinary, id: '1&arg=2' }] })
  await invalid.ready
  assert.ok(invalid.byLabel('Повторить'))
  assert.ok(!invalid.all('a').some(a => a.props.href.startsWith(api)))
  let message = staff
  const app = mount(() => response(message))
  await app.ready
  app.router.currentRoute.value.query.personalLearning = '1'
  await app.update()
  assert.doesNotMatch(app.text(), /Тестов|Шаблоны/)
  message = own
  app.byLabel('Повторить').props.onClick()
  await app.update()
  assert.ok(app.tab('Мои сертификаты'))
})

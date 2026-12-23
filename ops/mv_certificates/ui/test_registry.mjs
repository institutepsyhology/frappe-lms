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
  export const i = key => globalThis.fixture[key]
  export const K = () => globalThis.fixture.router
  export const B = get => get()
  export const z = () => ({ brand: {} })
  export const a = 'PageHeader'
`)
const source = readFileSync(new URL('./registry.mjs', import.meta.url), 'utf8')
  .replace('__REGISTRY_CSS__', "''")
  .replace(/from '\.\/[^']+\.js'/g, "from '" + runtime + "'")
const { default: Registry } = await import(dataUrl("const Native='Native';\n" + source))
const api = '/api/method/lms.lms.mv_certificates.'
const ordinary = { id: '101', title: 'Практика <i>курса</i>', issued_at: '2020-02-29 23:59:59' }
const own = { mode: 'own', issues: [ordinary] }
const staff = {
  mode: 'staff',
  templates: [
    { id: '12', title: 'Тестовый макет', fields: ['ФИО', 'Дата'], count: 1 },
    { id: '43', title: 'Второй', fields: ['Дата'], count: 1 },
    { id: '58', title: 'Запасной', fields: [], count: 0 },
  ],
  issues: [
    { ...ordinary, template: '12', recipient: 'Тестов Ёж', contact_id: '705', available: true, number: 'А-08' },
    { id: '102', title: 'Введение', template: '43', recipient: '', contact_id: '706',
      available: false, number: '', issued_at: '2020-01-01 00:00:00' },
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

function mount(message, query = {}, name = 'tester') {
  const requests = []
  const currentRoute = { value: { query } }
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options })
    return typeof message === 'function' ? message() : response(message)
  }
  const fixture = globalThis.fixture = {
    requests,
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
  return Object.assign(fixture, { all, byLabel, tab, search, text: () => text(render()) })
}

test('admin sees dates, contact fallback, accessible actions and only valid PDF links', async () => {
  const app = mount(staff)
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

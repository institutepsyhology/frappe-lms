// node ops/cabinet/test_ui.mjs — local Vue and request doubles, no Frappe or network.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const moduleUrl = source => 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
const runtime = moduleUrl(`
  export const fixture = {}
  export const e = (tag, props, children) => ({ tag, props: props ?? {}, children })
  export const E = value => ({ value })
  export const J = (...args) => fixture.watch(...args)
  export const i = key => fixture[key]
  export const K = () => fixture.router
  export const B = get => { fixture.meta = get }
  export const z = () => ({ brand: { favicon: 'icon.svg' } })
  export const a = 'PageHeader'
`)
const { fixture } = await import(runtime)
const source = readFileSync(new URL('./statistics.mjs', import.meta.url), 'utf8')
  .replace(/from '\.\/[^']+\.js'/g, "from '" + runtime + "'")
const { default: Page } = await import(moduleUrl(`
  import { fixture } from '${runtime}'
  const SchoolDashboard = 'SchoolDashboard', cabinetStyles = ''
  const fetch = (...args) => fixture.fetch(...args)
  ${source}
`))

const endpoint = '/api/method/lms.lms.cabinet_statistics.overview'
const school = { mode: 'school' }
const personal = courses => ({ mode: 'personal', courses })
const course = (id, title, progress) => ({
  title, progress, url: '/lms/courses/avo/' + id + '?personalLearning=1',
})
const courses = [
  course(1, 'Азбука', 100),
  course(2, 'Баланс', 0),
  course(3, 'Ёлки и лес', 31.25),
  course(4, 'История', 99.99),
  course(5, 'Краски', 0.01),
  course(6, 'Лес', 100),
]
const response = message => ({ ok: true, json: async () => ({ message }) })
const nodes = tree => Array.isArray(tree) ? tree.flatMap(nodes)
  : tree?.tag ? [tree, ...nodes(tree.children)] : []
const text = tree => typeof tree === 'string' ? tree
  : Array.isArray(tree) ? tree.map(text).join(' ') : tree?.tag ? text(tree.children) : ''

function mount(name = 'learner', query = {}) {
  const requests = []
  const currentRoute = { value: { query } }
  const user = { data: { name } }
  let sync, cleanup
  Object.assign(fixture, {
    $user: user,
    router: { currentRoute },
    fetch(url, options) {
      return new Promise(resolve => requests.push({ url, options, resolve }))
    },
    watch(sources, callback, options) {
      assert.equal(options.flush, 'sync')
      let previous
      sync = () => {
        const next = sources.map(s => typeof s === 'function' ? s() : s.value)
        if (previous && previous.every((v, i) => next[i] === v)) return
        cleanup?.()
        cleanup = undefined
        const old = previous
        previous = next
        const pending = callback(next, old, fn => { cleanup = fn })
        if (requests.length) requests.at(-1).pending ??= pending
      }
      if (options.immediate) sync()
    },
  })
  const render = Page.setup()
  const all = tag => nodes(render()).filter(el => el.tag === tag)
  const click = label => {
    const button = all('button').find(el => text(el).startsWith(label))
    assert.ok(button && !button.props.disabled, 'Expected enabled button ' + label)
    button.props.onClick()
    sync()
  }
  async function reply(result, index = requests.length - 1) {
    const request = requests[index]
    assert.ok(request, 'Expected pending request')
    request.resolve(result)
    await request.pending
  }
  return {
    requests, render, all, click, reply, meta: fixture.meta,
    respond: (message, index) => reply(response(message), index),
    content: () => text(render()),
    links: () => all('a').map(el => el.props.href),
    search: value => all('input')[0].props.onInput({ target: { value } }),
    signIn(next) { user.data = next ? { name: next } : null; sync() },
    route(next) { currentRoute.value = { query: next }; sync() },
  }
}

test('no identity or guest never requests or renders the school dashboard', () => {
  const app = mount('')
  app.signIn('Guest')
  app.signIn(null)
  assert.equal(app.requests.length, 0)
  assert.equal(app.all('SchoolDashboard').length, 0)
})

test('the native dashboard waits for the school response and disappears on logout', async () => {
  const app = mount('Administrator')
  assert.match(app.content(), /Загрузка статистики/)
  assert.equal(app.all('SchoolDashboard').length, 0)
  const [{ url, options }] = app.requests
  assert.equal(url, endpoint)
  assert.equal(options.credentials, 'same-origin')
  assert.equal(options.cache, 'no-store')
  await app.respond(school)
  assert.equal(app.render().tag, 'SchoolDashboard')
  assert.equal(app.requests.length, 1)
  app.signIn('Guest')
  assert.equal(app.all('SchoolDashboard').length, 0)
  assert.equal(app.requests.length, 1)
})

test('switching an administrator to personal mode immediately clears school access', async () => {
  const app = mount('Administrator')
  await app.respond(school)
  app.route({ personalLearning: '1' })
  assert.equal(app.requests[1].url, endpoint + '?personalLearning=1')
  assert.equal(app.all('SchoolDashboard').length, 0)
  await app.respond(school)
  assert.match(app.content(), /Не удалось/)
  app.click('Попробовать ещё раз')
  assert.equal(app.requests[2].url, endpoint + '?personalLearning=1')
  await app.respond(personal(courses))
  assert.equal(app.meta().title, 'Моя статистика')
  assert.equal(app.links().length, courses.length)
  app.route({})
  assert.deepEqual(app.links(), [])
  assert.equal(app.requests[3].url, endpoint)
  await app.respond(school)
  assert.equal(app.render().tag, 'SchoolDashboard')
})

test('late school authorization cannot overwrite a new learner session', async () => {
  const app = mount('Administrator')
  app.signIn('learner')
  assert.ok(app.requests[0].options.signal.aborted)
  await app.respond(personal([courses[1]]), 1)
  await app.respond(school, 0)
  assert.deepEqual(app.links(), [courses[1].url])
  assert.equal(app.meta().title, 'Моя статистика')
})

test('identity changes clear old courses, filter and search, even during a stale error', async () => {
  const app = mount('first')
  await app.respond(personal(courses))
  app.click('В процессе')
  app.search('лес')
  app.signIn('second')
  assert.deepEqual(app.links(), [])
  assert.doesNotMatch(app.content(), /Ёлки/)
  app.signIn('third')
  assert.ok(app.requests[1].options.signal.aborted)
  const other = courses.map((_, i) => course(10 + i, 'Другое занятие ' + i, 0))
  await app.respond(personal(other), 2)
  await app.reply({ ok: false }, 1)
  assert.deepEqual(app.links(), other.map(c => c.url))
  assert.equal(app.all('input')[0].props.value, '')
  assert.equal(app.all('button')[0].props['aria-pressed'], true)
})

test('personal progress shows own grouped totals, exact text, links and accessible progress bars', async () => {
  const app = mount()
  await app.respond(personal(courses))
  assert.equal(app.requests.length, 1)
  assert.equal(app.all('PageHeader')[0].props.breadcrumbs[0].label, 'Моя статистика')
  assert.deepEqual(app.all('button').map(text), ['Все курсы 6', 'В процессе 3', 'Завершены 2', 'Не начаты 1'])
  assert.deepEqual(app.links(), [2, 3, 4, 1, 0, 5].map(i => courses[i].url))
  const bars = app.all('span').filter(el => el.props.role === 'progressbar')
  assert.deepEqual(bars.map(el => el.props['aria-valuenow']), [31.25, 99.99, 0.01, 0, 100, 100])
  assert.equal(bars[0].props['aria-valuetext'], '31,25 %')
  assert.match(bars[0].props['aria-label'], /Ёлки и лес/)
  assert.equal(bars[0].children[0].props.style.width, '31.25%')
})

test('status filters, Russian case and ё search compose and clear locally', async () => {
  const app = mount()
  await app.respond(personal(courses))
  app.click('Завершены')
  assert.deepEqual(app.links(), [courses[0].url, courses[5].url])
  app.search('  Лес ')
  assert.deepEqual(app.links(), [courses[5].url])
  app.click('В процессе')
  assert.deepEqual(app.links(), [courses[2].url])
  app.search(' ЕЛКИ ')
  assert.deepEqual(app.links(), [courses[2].url])
  app.click('Не начаты')
  assert.deepEqual(app.links(), [])
  assert.match(app.content(), /в выбранной группе нет/)
  app.click('Показать все курсы')
  assert.equal(app.all('input')[0].props.value, '')
  assert.equal(app.links().length, courses.length)
  app.click('Не начаты')
  assert.deepEqual(app.links(), [courses[1].url])
  assert.equal(app.requests.length, 1)
})

test('short lists hide search and disable empty groups, empty accounts link to courses', async () => {
  const app = mount()
  await app.respond(personal([courses[1]]))
  assert.equal(app.all('input').length, 0)
  assert.deepEqual(app.all('button').map(el => el.props.disabled), [false, true, true, false])
  app.signIn('newcomer')
  await app.respond(personal([]))
  assert.match(app.content(), /нет доступных курсов/)
  assert.deepEqual(app.links(), ['/lms/courses'])
})

test('bad HTTP and malformed JSON show retry without privileged fallback', async () => {
  const app = mount()
  await app.reply({ ok: false, json: async () => ({ message: school }) })
  assert.match(app.content(), /Не удалось/)
  app.click('Попробовать ещё раз')
  assert.match(app.content(), /Загрузка/)
  await app.reply({ ok: true, json: async () => { throw new SyntaxError() } })
  assert.match(app.content(), /Не удалось/)
  app.click('Попробовать ещё раз')
  await app.respond(personal(courses))
  assert.equal(app.links().length, courses.length)
  assert.equal(app.all('SchoolDashboard').length, 0)
})

test('invalid payloads and unsafe links reject the entire response', async () => {
  const invalid = [null, { mode: 'unknown' }, personal(null), personal([null])]
  for (const change of [
    { url: 'https://example.invalid' }, { url: '/lms/courses/\\other' },
    { title: null }, { progress: '50' }, { progress: -1 }, { progress: 101 }, { progress: NaN },
  ]) invalid.push(personal([courses[0], { ...courses[1], ...change }]))
  for (const value of invalid) {
    const app = mount()
    await app.respond(value)
    assert.match(app.content(), /Не удалось/)
    assert.deepEqual(app.links(), [])
    assert.equal(app.all('SchoolDashboard').length, 0)
  }
})

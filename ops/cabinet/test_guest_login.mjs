import assert from 'node:assert/strict'
import test from 'node:test'
import { createCatalogueLogin } from './guest_login.mjs'

function fixture() {
  const session = { isLoggedIn: false }
  const users = { userResource: { data: null } }
  const route = { name: 'Courses', query: { tab: 'live', 'redirect-to': 'https://example.invalid' } }
  const h = (tag, props, children) => ({ tag, props, children })
  const component = createCatalogueLogin(h, () => session, () => users,
    () => ({ currentRoute: { value: route } }))
  const header = component.setup({ compact: true })
  const banner = component.setup({ compact: false })
  return { session, users, route, header, banner }
}

test('guest actions are accessible links back to the school catalogue', () => {
  const { header, banner } = fixture()
  assert.equal(banner().tag, 'aside')
  for (const [link, label] of [[header(), 'Войти'], [banner().children[1], 'Войти в кабинет']]) {
    assert.equal(link.tag, 'a')
    assert.ok(link.children.includes(label))
    assert.equal(link.children.find(item => item.tag === 'svg').props['aria-hidden'], 'true')
    const url = new URL(link.props.href, 'https://school.invalid')
    assert.equal(url.origin, 'https://school.invalid')
    assert.equal(url.pathname, '/login')
    assert.deepEqual([...url.searchParams], [['redirect-to', '/lms/courses']])
  }
})

test('neither prompt appears for an authenticated session or while resolving identity', () => {
  const { session, users, header, banner } = fixture()
  for (const [loggedIn, user] of [[true, null], [true, { is_student: true }],
      [true, { is_moderator: true }], [false, { name: 'account' }], [undefined, null]]) {
    session.isLoggedIn = loggedIn
    users.userResource.data = user
    assert.equal(header(), null)
    assert.equal(banner(), null)
  }
})

test('both placements respond to a session or nested route change', () => {
  const { session, route, header, banner } = fixture()
  for (const render of [header, banner]) {
    assert.ok(render())
    session.isLoggedIn = true
    assert.equal(render(), null)
    session.isLoggedIn = false
    for (const name of ['NewCourse', 'CourseImport', 'CourseDetail', 'Lesson']) {
      route.name = name
      assert.equal(render(), null)
    }
    route.name = 'Courses'
    assert.ok(render())
  }
})

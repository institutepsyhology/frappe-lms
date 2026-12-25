import assert from 'node:assert/strict'
import test from 'node:test'
import { createFooterRenderer, createSchoolFooter, footerUrl } from './footer_view.mjs'
import { cabinetPage } from './script_loader.mjs'

const h = (tag, props, children) => ({ tag, props, children })
const session = () => ({ branding: { data: { banner_image: { file_url: '/files/school.svg' } } } })
const draw = createFooterRenderer(h, session)
const logo = { type: 'logo', enabled: true, title: 'Школа', url: '/lms/courses', links: [] }
const variant = { enabled: true, padding: 18, columns: 3, blocks: [logo] }

test('only local paths, secure web links and explicit contact links are accepted', () => {
  for (const url of ['//elsewhere', '/\\elsewhere', 'javascript:alert(1)', 'data:image/png,Foo',
    'https://a:b@invalid.test', 'http://insecure.test', 'javascript:\n1', '/bad\npath']) {
    assert.equal(footerUrl(url, true), '')
  }
  for (const url of ['mailto:user@example.invalid', 'tel:+123456']) {
    assert.equal(footerUrl(url), '')
    assert.equal(footerUrl(url, true), url)
  }
  assert.equal(footerUrl('/local/path'), '/local/path')
  assert.equal(footerUrl('https://example.invalid/path'), 'https://example.invalid/path')
})

test('preview, live links, logo and disabled blocks share a single renderer', () => {
  assert.equal(draw({ ...variant, enabled: false }), null)
  assert.equal(draw({ ...variant, blocks: [{ ...logo, enabled: false }] }), null)
  for (const preview of [true, false]) {
    const view = draw(variant, preview)
    const brand = view.children[0].children[0].children[0]
    assert.equal(brand.children[0].props.src, '/files/school.svg')
    assert.equal(brand.props.href, preview ? undefined : '/lms/courses')
    assert.equal(!!view.props.inert, preview)
    assert.equal(view.props.style['--sf-cols'], 1)
  }
})

test('attached blocks follow the previous visible block, including after a reorder', () => {
  const contacts = { type: 'contacts', text: 'Phone', enabled: true, join: true }
  const docs = { type: 'documents', title: 'Docs', enabled: true }
  const snapshot = blocks => draw({ ...variant, blocks }).children[0].children.map(group =>
    group.children.map(row => row.props['data-block']))
  assert.deepEqual(snapshot([logo, { ...docs, enabled: false }, contacts, docs]),
    [['logo', 'contacts'], ['documents']])
  assert.deepEqual(snapshot([docs, contacts, logo]), [['documents', 'contacts'], ['logo']])
})

test('rich content preserves text and ignores scripts, handlers and unsafe links', t => {
  const text = { nodeType: 3, textContent: 'Текст' }
  const element = name => ({
    nodeType: 1, localName: name, childNodes: [text], getAttribute: () => 'javascript:ignored',
  })
  const original = Object.getOwnPropertyDescriptor(globalThis, 'document')
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'document', original)
    else delete globalThis.document
  })
  globalThis.document = { createElement: () => ({ content: {
    childNodes: ['script', 'iframe', 'style', 'a', 'img', 'em'].map(element),
  } }) }
  const view = draw({ ...variant, blocks: [{ type: 'custom', enabled: true, text: 'test' }] })
  const html = view.children[0].children[0].children[0].children.filter(Boolean)
  assert.deepEqual(html.map(el => el.tag), ['span', 'em'])
  assert.deepEqual(html[1].children, ['Текст'])
})

test('the active lesson footer replaces the main one and never appears in the editor', async t => {
  const route = { value: { name: 'Courses', query: {} } }
  let run
  const watch = (source, cb) => { run = () => cb(source(), undefined, () => {}) }
  const page = createSchoolFooter(h, value => ({ value }), watch, () => ({ currentRoute: route }), session, cabinetPage)
  let calls = 0
  t.mock.method(globalThis, 'fetch', async () => {
    calls++
    return { ok: true, json: async () => ({ message: { main: variant, lesson: { ...variant, padding: 32 } } }) }
  })
  const render = page.setup()
  await run()
  assert.equal(render().props.style['--sf-pad'], '18px')
  route.value.name = 'AvoLesson'
  assert.equal(render().props.style['--sf-pad'], '32px')
  route.value.name = 'CabinetAppearance'
  await run()
  assert.equal(render(), null)
  assert.equal(calls, 1)
})

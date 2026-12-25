import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

const template = readFileSync(new URL('./school_cookies.js', import.meta.url), 'utf8')
const documents = [['Политика', 'https://example.invalid/policy'], ['Согласие', 'https://example.invalid/consent']]
const year = 365 * 86400000

// Each visit gets a fresh DOM. Only the supplied storage survives navigation.
function visit(institute, storage = new Map(), now = 1000) {
  const events = []
  const nodes = []
  function createElement(tag) {
    const node = {
      tag, focus() {}, setAttribute(name, value) { this[name] = value },
      append(child) { child.parent = this },
      attachShadow() { return createElement('shadow') },
      get visible() { return !this.hidden && (!this.parent || this.parent.visible) },
    }
    nodes.push(node)
    return node
  }
  const context = {
    document: { createElement, body: createElement('body'), getElementById: id => nodes.find(n => n.id === id) },
    localStorage: storage && { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) },
    Date: { now: () => now },
    CustomEvent: class { constructor(type, { detail }) { this.type = type; this.detail = detail } },
    window: { dispatchEvent(event) {
      assert.equal(event.type, 'school-cookie-choice')
      events.push({ ...event.detail })
    } },
  }
  const code = template.replace('/* school */ null', JSON.stringify({ institute, documents }))
  const run = () => runInNewContext(code, context)
  run()
  const visible = tag => nodes.filter(n => n.tag === tag && n.visible)
  function click(name) {
    const button = visible('button').find(n => n.textContent === name || n['aria-label'] === name)
    assert.ok(button && !button.disabled, name)
    button.onclick()
  }
  return { visible, click, run, events }
}

test('IOMP offers opt-in categories, reloads the saved choice and permits withdrawal', () => {
  const storage = new Map()
  const page = visit(true, storage)
  page.run()
  assert.equal(page.visible('section').length, 1)
  assert.deepEqual(page.visible('a').map(n => [n.textContent, n.href]), documents)
  assert.equal(page.events.length, 0)
  page.click('Настройки cookie')
  const inputs = page.visible('input')
  assert.deepEqual(inputs.map(n => [n.checked, n.disabled]), [[true, true], [false, false], [false, false]])
  inputs[1].checked = true
  page.click('Сохранить выбор')
  assert.deepEqual(page.events, [{ necessary: true, analytics: true, marketing: false, until: year + 1000 }])
  const next = visit(true, storage)
  assert.deepEqual(next.events, page.events)
  assert.equal(next.visible('section').length, 0)
  next.click('Управление файлами cookie')
  assert.deepEqual(next.visible('input').map(n => n.checked), [true, true, false])
  next.click('Отклонить всё')
  assert.deepEqual(visit(true, storage).events, [{ necessary: true, analytics: false, marketing: false, until: year + 1000 }])
})

test('IOMP expires all-category consent after one year', () => {
  const storage = new Map()
  visit(true, storage).click('Разрешить всё')
  assert.deepEqual(visit(true, storage, year + 999).events,
    [{ necessary: true, analytics: true, marketing: true, until: year + 1000 }])
  const expired = visit(true, storage, year + 1000)
  assert.equal(expired.events.length, 0)
  expired.click('Отклонить всё')
})

test('MV remembers agreement without a time limit', () => {
  const storage = new Map()
  assert.equal(visit(false, storage).visible('section').length, 1)
  const page = visit(false, storage)
  page.click('Согласен')
  assert.deepEqual(page.events, [{ necessary: true }])
  assert.equal(storage.get('cookieBannerIsVisible'), 'false')
  assert.equal(page.visible('section').length, 0)
  assert.equal(visit(false, storage, 2 * year).visible('section').length, 0)
})

test('minimizing a notice does not give consent and leaves a way back', () => {
  for (const institute of [true, false]) {
    const storage = new Map()
    const page = visit(institute, storage)
    page.click('Свернуть уведомление о cookie')
    assert.equal(page.visible('section').length, 0)
    assert.equal(storage.size, 0)
    assert.equal(page.events.length, 0)
    page.click('Управление файлами cookie')
    assert.equal(page.visible('section').length, 1)
    assert.equal(page.events.length, 0)
    page.click(institute ? 'Отклонить всё' : 'Согласен')
    assert.equal(storage.size, 1)
  }
})

test('both notices work without localStorage and ask again on the next visit', () => {
  for (const institute of [true, false]) {
    const page = visit(institute, null)
    page.click(institute ? 'Отклонить всё' : 'Согласен')
    assert.equal(page.visible('section').length, 0)
    assert.equal(visit(institute, null).visible('section').length, 1)
  }
})

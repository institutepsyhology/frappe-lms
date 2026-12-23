// node test_iomp_registry.mjs — Python 3 and Node, no live API or student data.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const here = new URL('./', import.meta.url)
const read = file => readFileSync(new URL(file, here), 'utf8').replaceAll('\r\n', '\n')
const original = read('registry.mjs').replace('__REGISTRY_CSS__', "''") + '\n\n' + read('admin.mjs')
const script = execFileSync(process.platform === 'win32' ? 'py' : 'python3', [
  ...(process.platform === 'win32' ? ['-3'] : []), '-B', '-c',
  'import sys; from iomp_registry import adapt; sys.stdout.buffer.write(adapt(sys.stdin.buffer.read().decode()).encode())',
], { cwd: here, input: original.replaceAll('МВ', 'ИОМП'), encoding: 'utf8' })

// Share the existing mock Vue/Frappe runtime and mount helpers without
// modifying the pinned registry tests or duplicating the framework stubs.
const common = read('test_registry.mjs')
const start = common.indexOf('const source = readFileSync')
const end = common.indexOf('const api = ')
const tests = common.indexOf("\ntest('staff sees")
assert.ok(start > 0 && end > start && tests > end)
const fixture = common.slice(0, start) +
  'const source = ' + JSON.stringify(script) + '\n' +
  "  .replace(/from '\\.\\/[^']+\\.js'/g, \"from '\" + runtime + \"'\")\n" +
  "const { default: Registry } = await import(dataUrl(\"const Native='Native';\\n\" + source))\n" +
  common.slice(end, tests) + '\nexport { mount, response, staff, own, api, nodes, text, click, button, submit, event }'
const { mount, response, staff, own, api, nodes, text, click, button, submit, event } =
  await import('data:text/javascript;base64,' + Buffer.from(fixture).toString('base64'))
const pattern = '№ {0000}-{year}'
const twoLines = '{last_name}\\n{name} {middle_name}'
const issued = {
  ...staff.issues[0], number: '№ 0101-2020', number_override: '', has_name_override: true, has_date_override: true,
}
const data = {
  ...staff, templates: [{ ...staff.templates[0], number_pattern: pattern }, staff.templates[1]], issues: [issued],
}
const detail = {
  id: issued.id, modified: issued.modified, name_override: 'Образец ФИО', date_override: 'Весна 2019 г.',
}
const edit = 'Редактировать выдачу №101'
const editor = (item = detail) => mount(url => response(url === api + 'registry' ? data : item))

test('new IOMP templates support the AVO number sign, year and exactly one counter', async () => {
  const app = mount(data, { tab: 'templates' })
  await app.ready
  await click(app.action('Добавить шаблон'))
  assert.equal(app.byLabel('Склонять ФИО').props.checked, false)
  await click(button(app.dialog(), 'Номер'))
  nodes(app.dialog()).find(el => el.props.type === 'checkbox').props.onChange({ target: { checked: true } })
  const field = () => app.byLabel('Шаблон номера сертификата').props
  assert.equal(field().value, pattern)
  assert.match(text(app.dialog()), /Счётчик общий для ИОМП/)
  assert.match(text(app.dialog()), /№ 0001-2001/)
  field().onInput(event('{0000}-{year}'))
  assert.equal(field()['aria-invalid'], false)
  assert.doesNotMatch(text(app.dialog()), /№ 0001/)
  for (const bad of ['№ {year}', '№ {0000}{0}', '<b>{00}</b>', '{month}/{0000}']) {
    field().onInput(event(bad))
    assert.equal(field()['aria-invalid'], true)
  }
  assert.deepEqual(app.calls, [])
})

test('render and save independent dative lines, their position, date and automatic number', async t => {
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
  const design = {
    id: '12', title: 'Программа', modified: issued.modified, artwork: 'c2FtcGxl', design_width: 600, count: 201,
    name_block: { visible: true, decline: true, pattern: twoLines, x: 300, y: 190, max_width: 128 },
    number_block: { visible: true, pattern },
  }
  const app = mount(url => response(url === api + 'registry' ? data : design), { tab: 'templates' })
  await app.ready
  await click(app.byLabel('Редактировать шаблон №12'))
  const line = key => nodes(app.dialog()).find(el => el.tag === 'span' && el.props.key === key)
  assert.equal(app.byLabel('Порядок имени').props.value, twoLines)
  assert.equal(app.byLabel('Склонять ФИО').props.checked, true)
  assert.equal(text(line('name_block')), 'Иванову')
  assert.equal(text(line('name_block-1')), 'Ивану Ивановичу')
  assert.ok(parseFloat(line('name_block').props.style.top) < parseFloat(line('name_block-1').props.style.top))
  assert.ok(parseFloat(line('name_block').props.style.fontSize) > parseFloat(line('name_block-1').props.style.fontSize))
  assert.equal(text(line('number_block')), '№ 0001-2001')
  assert.equal(text(line('date_block')), '03.02.2001')
  app.byLabel('Склонять ФИО').props.onChange({ target: { checked: false } })
  assert.equal(text(line('name_block')), 'Иванов')
  app.byLabel('Порядок имени').props.onChange(event('{name} {last_name}'))
  assert.equal(text(line('name_block')), 'Иван Иванов')
  assert.equal(line('name_block-1'), undefined)
  app.byLabel('Порядок имени').props.onChange(event(twoLines))
  nodes(app.dialog()).find(el => el.props.class === 'mva-preview').props.onClick({
    currentTarget: { getBoundingClientRect: () => ({ left: 0, top: 0, width: 300, height: 200 }) },
    clientX: 120, clientY: 55,
  })
  await submit(app, 'Сохранить')
  const saved = JSON.parse(app.calls[0][1].payload)
  assert.equal(saved.name_block.decline, false)
  assert.equal(saved.name_block.pattern, twoLines)
  assert.deepEqual([saved.name_block.x, saved.name_block.y], [240, 110])
  assert.equal(saved.number_block.pattern, pattern)
  assert.ok(!('artwork' in saved))
})

test('print overrides are private to the editor and clearing them preserves the actual issue date', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const app = editor()
  await app.ready
  assert.equal(app.requests.length, 1)
  assert.match(app.text(), /Вручную — ФИО, дата/)
  assert.doesNotMatch(app.text(), /Образец ФИО|Весна 2019/)
  await click(app.byLabel(edit))
  assert.equal(app.requests[1].url, api + 'issue_detail?issue=101')
  assert.equal(app.requests[1].options.cache, 'no-store')
  assert.equal(app.requests[1].options.credentials, 'same-origin')
  assert.equal(app.byLabel('ФИО на бланке').props.value, detail.name_override)
  assert.equal(app.byLabel('Дата на бланке').props.value, detail.date_override)
  assert.equal(app.byLabel('Номер сертификата').props.placeholder, issued.number)
  app.byLabel('ФИО на бланке').props.onInput(event(''))
  app.byLabel('Дата на бланке').props.onInput(event(''))
  await submit(app, 'Сохранить')
  assert.equal(app.calls[0][0], 'lms.lms.mv_certificates.save_issue')
  assert.deepEqual(JSON.parse(app.calls[0][1].payload), {
    id: issued.id, modified: issued.modified, issued_at: issued.issued_at, template: issued.template,
    number: '', name_override: '', date_override: '',
  })
})

test('a manager may set print values without overwriting issue time or freezing the automatic number', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const app = mount({ ...data, issues: [{ ...issued, has_name_override: false, has_date_override: false }] })
  await app.ready
  await click(app.byLabel(edit))
  assert.equal(app.requests.length, 1)
  app.byLabel('ФИО на бланке').props.onInput(event(detail.name_override))
  app.byLabel('Дата на бланке').props.onInput(event(detail.date_override))
  await submit(app, 'Сохранить')
  assert.deepEqual(JSON.parse(app.calls[0][1].payload), {
    ...detail, issued_at: issued.issued_at, template: issued.template, number: '',
  })
})

test('reassigning a certificate clears the former printed name, preserving date and number', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const app = editor()
  await app.ready
  await click(app.byLabel(edit))
  await click(button(app.dialog(), 'Сменить'))
  app.byLabel('Ученик').props.onInput(event('901'))
  t.mock.timers.tick(400)
  await new Promise(resolve => setImmediate(resolve))
  await click(nodes(app.dialog()).find(el => el.tag === 'button' && text(el).includes('Проверочный Ученик')))
  assert.equal(app.byLabel('ФИО на бланке').props.value, '')
  assert.equal(app.byLabel('ФИО на бланке').props.disabled, true)
  await submit(app, 'Сохранить')
  assert.deepEqual(JSON.parse(app.calls[1][1].payload), {
    ...detail, name_override: '', member: 'student@example.invalid',
    issued_at: issued.issued_at, template: issued.template, number: '',
  })
})

test('stale, incomplete and mismatched issue details cannot overwrite manual fields', async () => {
  for (const wrong of [{ modified: 'old' }, { id: '102' }, { name_override: null }]) {
    const app = editor({ ...detail, ...wrong })
    await app.ready
    await click(app.byLabel(edit))
    assert.match(text(app.dialog()), /Обновите страницу/)
    assert.ok(!button(app.dialog(), 'Сохранить'))
    assert.ok(!button(app.dialog(), 'Удалить'))
    assert.deepEqual(app.calls, [])
  }
})

test('late override responses cannot populate a newly opened issue or delete a loading one', async () => {
  let resolve
  const app = mount(url => url === api + 'registry' ? response(data) : new Promise(ok => { resolve = ok }))
  await app.ready
  const late = click(app.byLabel(edit))
  assert.match(text(app.dialog()), /Загрузка выдачи/)
  assert.ok(!button(app.dialog(), 'Удалить'))
  assert.ok(button(app.dialog(), 'Сохранить').props.disabled)
  await click(button(app.dialog(), 'Отмена'))
  await click(app.action('Выдать сертификат'))
  app.byLabel('Шаблон').props.onChange(event('12'))
  resolve(response(detail))
  await late
  assert.equal(app.byLabel('ФИО на бланке').props.value, '')
  assert.equal(app.byLabel('Дата на бланке').props.value, '')
  assert.deepEqual(app.calls, [])
})

test('new awards send the selected student, template and timestamp with an empty automatic number', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  t.mock.method(Date, 'now', () => 1770000000000)
  const app = mount(data)
  await app.ready
  await click(app.action('Выдать сертификат'))
  app.byLabel('Шаблон').props.onChange(event('12'))
  app.byLabel('Ученик').props.onInput(event('901'))
  t.mock.timers.tick(400)
  await new Promise(resolve => setImmediate(resolve))
  await click(nodes(app.dialog()).find(el => el.tag === 'button' && text(el).includes('Проверочный Ученик')))
  await submit(app, 'Выдать')
  assert.deepEqual(JSON.parse(app.calls[1][1].payload), {
    member: 'student@example.invalid', template: '12', issued_at: data.server_time, number: '',
    name_override: '', date_override: '',
  })
})

test('deletion confirmation keeps the printed number and sends only ID and version', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const app = editor()
  await app.ready
  await click(app.byLabel(edit))
  await click(button(app.dialog(), 'Удалить'))
  assert.match(text(app.dialog()), /Номер № 0101-2020/)
  assert.deepEqual(app.calls, [])
  await submit(app, 'Удалить сертификат')
  assert.deepEqual(app.calls, [['lms.lms.mv_certificates.delete_issue', {
    issue: issued.id, modified: issued.modified,
  }]])
})

test('learners and read-only staff cannot access print overrides', async () => {
  for (const access of [own, { ...data, can_manage: false }]) {
    const app = mount(access)
    await app.ready
    assert.equal(app.requests.length, 1)
    assert.ok(!app.byLabel(edit))
    assert.ok(!app.byLabel('ФИО на бланке'))
    if (access.mode === 'own') assert.doesNotMatch(app.text(), /Вручную/)
  }
})

test('6,594 issues: jump to the final page, search the whole list and reset filters', async () => {
  const issues = Array.from({ length: 6594 }, (_, i) => ({
    ...issued, id: String(i + 1), recipient: i === 6593 ? 'Последняя Фамилия' : 'Ученик',
  }))
  const app = mount({ ...data, issues })
  await app.ready
  assert.equal(app.all('li').length, 20)
  const page = () => app.byLabel('Номер страницы').props
  assert.equal(page().max, 330)
  page().onChange(event('331'))
  assert.equal(page().value, 1)
  page().onChange(event('330'))
  assert.equal(app.all('li').length, 14)
  assert.match(app.text(), /6581–6594 из 6594/)
  assert.equal(app.byLabel('Следующая страница').props.disabled, true)
  app.search('последняя 29.02.2020')
  assert.deepEqual(app.all('li').map(el => el.props.key), ['issue-6594'])
  app.byLabel('Фильтр по шаблону').props.onChange(event('43'))
  assert.equal(app.all('li').length, 0)
  app.byLabel('Сбросить фильтры').props.onClick()
  assert.equal(page().value, 1)
  assert.equal(app.requests.length, 1)
})

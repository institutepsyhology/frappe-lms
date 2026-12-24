// node test_details_ui.mjs OUTPUT with the packaged release. No real student data.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { basename, join } from 'node:path'
import { execFileSync } from 'node:child_process'
import test from 'node:test'

const ui = new URL('./', import.meta.url)
const read = path => readFileSync(path, 'utf8').replaceAll('\r\n', '\n')
// Vue createElementVNode expects an array for nested VNodes. A lone object
// becomes a slot and silently disappears when the parent is a native tag.
const common = read(new URL('test_registry.mjs', ui))
  .replace('props: props ?? {}, children })',
    "props: props ?? {}, children: children?.tag ? undefined : children })")
assert.ok(common.includes('children?.tag ? undefined'))
const release = process.argv[2]

function scriptFor(host) {
  if (release) {
    const html = read(join(release, '_lms.html'))
    const map = html.split("boot.site_name == '" + host + "'")[1].match(/<script type="importmap">(.*?)<\/script>/)
    const asset = JSON.parse(map[1]).imports['/assets/lms/frontend/assets/CertifiedParticipants-nqXpJF0l.js']
    const js = read(join(release, basename(asset)))
    return js.slice(js.indexOf('// build_registry.py'))
  }
  // Also allow fast development runs before immutable deployment artifacts exist.
  const iomp = host === 'my-lk.iomp.ru'
  const source = read(new URL('registry.mjs', ui)).replace('__REGISTRY_CSS__', "''") +
    '\n\n' + read(new URL('admin.mjs', ui))
  const windows = process.platform === 'win32'
  return execFileSync(windows ? 'py' : 'python3', [
    ...(windows ? ['-3'] : []), '-B', '-c',
    'import sys, png_ui, details_ui, iomp_registry; s=sys.stdin.buffer.read().decode(); ' +
      (iomp ? 's=iomp_registry.adapt(s); ' : '') +
      'sys.stdout.buffer.write(details_ui.adapt(png_ui.adapt(s)).encode())',
  ], { cwd: ui, input: iomp ? source.replaceAll('МВ', 'ИОМП') : source, encoding: 'utf8' })
}

async function runtime(host) {
  const code = common.slice(0, common.indexOf('const source = readFileSync')) +
    'const source = ' + JSON.stringify(scriptFor(host)) + '\n' +
    "  .replace(/from '\\.\\/[^']+\\.js'/g, \"from '\" + runtime + \"'\")\n" +
    "const { default: Registry } = await import(dataUrl(\"const Native='Native';\\n\" + source))\n" +
    common.slice(common.indexOf('const api = '), common.indexOf("\ntest('staff sees")) +
    '\nexport { mount, response, staff, own, api, nodes, text, click, button, submit, event }'
  return import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))
}

const course = { kind: 'course', id: 'ab', ref: '123', title: 'Программа', url: '/lms/courses/ab' }
const lesson = { kind: 'lesson', id: 'ab', ref: '321', title: 'Вводное занятие', course_title: 'Программа',
  url: '/lms/courses/ab/learn/1.1' }
const advance = async t => {
  t.mock.timers.tick(400)
  await new Promise(resolve => setImmediate(resolve))
}

for (const host of ['my-lk.mastervision.su', 'my-lk.iomp.ru']) {
  const { mount, response, staff, own, api, nodes, text, click, button, submit, event } = await runtime(host)
  const issued = {
    ...staff.issues[0], created_at: '2026-12-24 11:12:13', issue_source: 'manual', issued_by: 'Мария Тестова',
    contact_url: '/lms/settings/contacts/705', printed_date: '22.02.2019', has_name_override: true, has_date_override: true,
  }
  const older = { ...staff.issues[1], contact_url: api + 'open_contact?issue=102', issue_source: 'import' }
  const data = { ...staff, issues: [issued, older], templates: [
    { ...staff.templates[0], usage: [course, lesson] }, staff.templates[1],
  ] }
  const edit = 'Редактировать выдачу №101'
  const name = 'ФИО на сертификате'
  const date = 'Дата на сертификате'
  const number = 'Номер на сертификате'
  const detail = { id: issued.id, modified: issued.modified, name_override: 'Анна Иванова\\nAnna Ivanova',
    date_override: issued.printed_date }
  const editor = (entry = detail) => mount(url => response(url === api + 'registry' ? data : entry))
  const field = (app, key) => app.byLabel(key).props
  const set = (app, key, value) => field(app, key).onInput(event(value))
  const selectRecipient = async (app, t) => {
    set(app, 'Ученик', '901')
    await advance(t)
    await click(nodes(app.dialog()).find(el => el.tag === 'button' && text(el).includes('Проверочный Ученик')))
  }

  test(host + ' staff rows distinguish creation, printed date, source and safe contact links', async () => {
    const app = mount(data)
    await app.ready
    assert.match(app.text(), /Дата создания/)
    assert.match(text(app.all('li')[0]), /24.12.2026.*11:12 МСК/)
    assert.match(text(app.all('li')[0]), /Дата на сертификате 22.02.2019/)
    assert.match(text(app.all('li')[1]), /Перенесён из АВО/)
    assert.doesNotMatch(app.text(), /Иванова/)
    const links = app.all('a').filter(el => el.props['aria-label']?.startsWith('Открыть карточку'))
    assert.deepEqual(links.map(el => el.props.href), [issued.contact_url, older.contact_url])
    assert.equal(text(links[0]), issued.recipient)
    assert.equal(links[0].props.target, '_blank')
    assert.equal(links[0].props.rel, 'noopener noreferrer')
    for (const query of ['22.02.2019', '24.12.2026', 'Мария Тестова']) {
      app.search(query)
      assert.equal(app.all('li').length, 1)
      assert.ok(app.byLabel(edit))
    }
    const unsafe = mount({ ...data, issues: [
      { ...issued, issue_source: 'auto', contact_url: 'https://bad.invalid' },
      { ...older, contact_url: api + 'open_contact?issue=101' },
    ] })
    await unsafe.ready
    assert.match(unsafe.text(), /Выдан автоматически/)
    assert.ok(!unsafe.all('a').some(el => el.props['aria-label']?.startsWith('Открыть карточку')))
  })

  test(host + ' learner and read-only scopes keep appropriate actions and no private editor', async () => {
    for (const access of [own, { ...data, can_manage: false }]) {
      const app = mount(access)
      await app.ready
      assert.ok(!app.action('Выдать сертификат'))
      assert.ok(!app.byLabel(edit))
      assert.ok(!app.byLabel(name))
      assert.equal(app.requests.length, 1)
      assert.deepEqual(app.all('a').filter(a => /pdf\?issue/.test(a.props.href)).map(a => a.props.href),
        ['0', '1', '1&format=png'].map(tail => api + 'pdf?issue=101&download=' + tail))
      if (access.mode === 'own') {
        assert.doesNotMatch(app.text(), /Мария|создания|Вручную|АВО|Дата на сертификате/)
        assert.equal(text(app.all('time')[0]), '29.02.2020')
      }
    }
  })

  test(host + ' new certificate can be backdated and bilingual without overriding audit metadata', async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const app = mount(data)
    await app.ready
    await click(app.action('Выдать сертификат'))
    assert.ok(!app.all('input').some(e => e.props.type === 'datetime-local'))
    assert.match(text(app.dialog()), /Enter.*\\n/)
    field(app, 'Шаблон').onChange(event('12'))
    await selectRecipient(app, t)
    set(app, name, 'Анна Иванова\nAnna Ivanova')
    set(app, date, '21.12.2025')
    set(app, number, 'Н-72')
    assert.ok(text(app.dialog()).includes('Анна Иванова Anna Ivanova'))
    await submit(app, 'Выдать')
    const [method, args] = app.calls.at(-1)
    assert.equal(method, 'lms.lms.mv_certificates.save_issue')
    assert.deepEqual(JSON.parse(args.payload), {
      template: '12', member: 'student@example.invalid', number: 'Н-72',
      name_override: detail.name_override, date_override: '21.12.2025',
    })
  })

  test(host + ' clearing overrides restores all automatic values without editing creation', async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const app = editor()
    await app.ready
    await click(app.byLabel(edit))
    assert.equal(app.requests[1].url, api + 'issue_detail?issue=101')
    assert.equal(app.requests[1].options.cache, 'no-store')
    assert.equal(field(app, name).value, 'Анна Иванова\nAnna Ivanova')
    assert.equal(field(app, date).value, detail.date_override)
    assert.equal(field(app, number).value, 'А-08')
    for (const key of [name, date, number]) set(app, key, '')
    await submit(app, 'Сохранить')
    assert.deepEqual(JSON.parse(app.calls.at(-1)[1].payload), {
      id: issued.id, modified: issued.modified, template: '12', number: '', name_override: '', date_override: '',
    })
  })

  test(host + ' hidden fields explain visibility, allow new owner and validate lines and time', async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const app = editor()
    await app.ready
    await click(app.byLabel(edit))
    field(app, 'Шаблон').onChange(event('43'))
    assert.match(text(app.dialog()), /Шаблон скрывает.*ФИО.*Номер/)
    await click(button(app.dialog(), 'Сменить'))
    await selectRecipient(app, t)
    assert.equal(field(app, name).value, '')
    set(app, name, 'a\nb\nc\nd\ne')
    await submit(app, 'Сохранить')
    assert.match(text(app.dialog()), /четыре строки/)
    set(app, name, 'Образец\\nSample')
    set(app, date, '24.12.2026 12:00')
    await submit(app, 'Сохранить')
    assert.match(text(app.dialog()), /без времени/)
    assert.equal(app.calls.length, 1)
    set(app, date, '')
    await submit(app, 'Сохранить')
    assert.equal(JSON.parse(app.calls.at(-1)[1].payload).name_override, 'Образец\\nSample')
  })

  test(host + ' stale private issue details block saving and deletion', async () => {
    const app = editor({ ...detail, modified: 'old' })
    await app.ready
    await click(app.byLabel(edit))
    assert.match(text(app.dialog()), /Обновите страницу/)
    assert.ok(!button(app.dialog(), 'Сохранить'))
    assert.ok(!button(app.dialog(), 'Удалить'))
  })

  test(host + ' lists and filters linked courses and lessons without changing the template', async () => {
    const app = mount(data, { tab: 'templates' })
    await app.ready
    assert.match(app.text(), /Курс №123.*Урок №321/)
    assert.ok(app.all('a').some(a => a.props.href === lesson.url))
    app.search('Вводное занятие')
    assert.equal(app.all('li').length, 1)
    assert.ok(app.byLabel('Редактировать шаблон №12'))
    assert.deepEqual(app.calls, [])
  })

  test(host + ' edits usage with search and posts distinct course and lesson identifiers only', async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const img = globalThis.Image
    t.after(() => { if (img) globalThis.Image = img; else delete globalThis.Image })
    globalThis.Image = class { naturalWidth = 1057; naturalHeight = 750; async decode() {} }
    const design = { id: '12', title: 'Программа', modified: issued.modified, artwork: 'c2FtcGxl',
      design_width: 600, count: 12, usage: [course] }
    const app = mount(url => response(url === api + 'registry' ? data : design), { tab: 'templates' })
    await app.ready
    await click(app.byLabel('Редактировать шаблон №12'))
    assert.match(text(app.dialog()), /Курс №123/)
    assert.ok(!app.byLabel('ФИО на сертификате'))
    const savedRequest = app.request.bind(app)
    app.request = async (key, args) => {
      if (key === 'lms.lms.mv_certificates.search_usage') {
        assert.deepEqual(args, {query:'Ввод'})
        return [course, lesson]
      }
      return savedRequest(key, args)
    }
    set(app, 'Найти курс или урок', 'Ввод')
    await advance(t)
    const add = nodes(app.dialog()).find(el => el.tag === 'button' && /Урок №321.*Добавить/.test(text(el)))
    await click(add)
    assert.ok(nodes(app.dialog()).some(el => el.props.disabled && /Урок №321.*Добавлено/.test(text(el))))
    await click(app.byLabel('Убрать привязку — Урок №321 «Вводное занятие» · Программа'))
    await click(nodes(app.dialog()).find(el => el.tag === 'button' && /Урок №321.*Добавить/.test(text(el))))
    await submit(app, 'Сохранить')
    assert.equal(app.calls[0][0], 'lms.lms.mv_certificates.save_template')
    assert.deepEqual(JSON.parse(app.calls[0][1].payload).usage, [
      { kind: 'course', id: 'ab' }, { kind: 'lesson', id: 'ab' },
    ])
  })
}

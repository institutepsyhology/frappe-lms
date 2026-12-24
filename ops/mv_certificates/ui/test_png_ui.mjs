// node test_png_ui.mjs [release-directory]. No real accounts or network requests.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { basename, join } from 'node:path'
import test from 'node:test'

const here = new URL('./', import.meta.url)
const read = file => readFileSync(new URL(file, here), 'utf8').replaceAll('\r\n', '\n')
const moduleFrom = source => import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'))
const release = process.argv[2]
const base = '/assets/lms/frontend/assets/'

function sourceFor(school, profile = false) {
  if (release) {
    const html = readFileSync(join(release, '_lms.html'), 'utf8')
    const script = html.split("boot.site_name == '" + school + "'")[1].match(/<script type="importmap">(.*?)<\/script>/)
    const name = profile ? 'ProfileCertificates-B-RLIXmX.js' : 'CertifiedParticipants-nqXpJF0l.js'
    const asset = JSON.parse(script[1]).imports[base + name]
    const source = readFileSync(join(release, basename(asset)), 'utf8')
    return profile ? source : source.slice(source.indexOf('// build_registry.py'))
  }
  const source = profile ? read('certificates.mjs') :
    read('registry.mjs').replace('__REGISTRY_CSS__', "''") + '\n\n' + read('admin.mjs')
  const iomp = !profile && school === 'my-lk.iomp.ru'
  const windows = process.platform === 'win32'
  return execFileSync(windows ? 'py' : 'python3', [
    ...(windows ? ['-3'] : []), '-B', '-c',
    'import sys, png_ui, iomp_registry; s=sys.stdin.buffer.read().decode(); ' +
      (iomp ? 's=iomp_registry.adapt(s); ' : '') +
      'sys.stdout.buffer.write(png_ui.adapt(s).encode())',
  ], { cwd: here, input: iomp ? source.replaceAll('МВ', 'ИОМП') : source, encoding: 'utf8' })
}

// Exercise the complete Vue setup and render functions with the existing test doubles.
const profile = read('test.mjs')
const common = read('test_registry.mjs')
async function profileRuntime(school) {
  const js = sourceFor(school, true)
  return moduleFrom("import assert from 'node:assert/strict'\nconst js = " + JSON.stringify(js) + '\n' +
    profile.slice(profile.indexOf('const data = text =>'), profile.indexOf("test('native and MV")) +
    'export { mount, own, native }')
}

async function registryRuntime(school) {
  const js = sourceFor(school)
  return moduleFrom(common.slice(0, common.indexOf('const source = readFileSync')) +
    'const source = ' + JSON.stringify(js) + '\n' +
    "  .replace(/from '\\.\\/[^']+\\.js'/g, \"from '\" + runtime + \"'\")\n" +
    "const { default: Registry } = await import(dataUrl(\"const Native='Native';\\n\" + source))\n" +
    common.slice(common.indexOf('const api = '), common.indexOf("test('staff sees")) +
    'export { mount, own, staff, click, nodes }')
}

const api = '/api/method/lms.lms.mv_certificates.pdf?issue='
function checkLinks(links, id) {
  const url = api + id + '&download='
  assert.deepEqual(links.map(a => a.href), [url + '0', url + '1', url + '1&format=png'])
  assert.equal(links[0].target, '_blank')
  assert.match(links[0].rel, /noopener/)
  for (const [index, format] of [[1, 'PDF'], [2, 'PNG']]) {
    const link = links[index]
    assert.equal(link.download, '')
    assert.equal(link.target, undefined)
    assert.ok(link['aria-label'].startsWith('Скачать ' + format + ' — '))
    assert.ok(link['aria-label'].endsWith(', 29.02.2020'))
  }
}

for (const school of ['my-lk.mastervision.su', 'my-lk.iomp.ru']) {
  const { mount, own, staff, click, nodes } = await registryRuntime(school)
  const profiles = await profileRuntime(school)

  test(school + ' profile keeps native certificates separate and drops links when navigating away', async () => {
    const app = profiles.mount(profiles.own, [profiles.native])
    await app.ready
    const links = () => nodes(app.tree()).filter(el => el.tag === 'a').map(a => a.attrs)
    assert.match(links()[0].href, /name=std&format=A%20B$/)
    checkLinks(links().slice(1), '175')
    app.profile.loading = true
    assert.equal(links().filter(a => a.href.startsWith(api)).length, 0)
  })

  test(school + ' registry offers both downloads in learner and personal modes', async () => {
    for (const query of [{}, { personalLearning: '1' }]) {
      const app = mount(own, query)
      await app.ready
      const links = app.all('a').filter(a => a.props.href.startsWith(api))
      checkLinks(links.map(a => a.props), '101' + (query.personalLearning ? '&personalLearning=1' : ''))
      assert.deepEqual(links.map(a => a.children), ['Открыть', 'Скачать PDF', 'Скачать PNG'])
      assert.deepEqual(app.calls, [])
      assert.equal(app.requests.length, 1)
    }
  })

  test(school + ' unavailable records and template previews gain no download links', async () => {
    const app = mount(staff)
    await app.ready
    checkLinks(app.all('a').map(a => a.props).filter(a => a.href.startsWith(api)), '101')
    assert.ok(app.byLabel('Редактировать выдачу №101'))
    await click(app.tab('Шаблоны'))
    assert.ok(app.all('a').some(a => a.props.href.endsWith('preview?template=12')))
    assert.ok(!app.all('a').some(a => a.props.href.startsWith(api)))
  })
}

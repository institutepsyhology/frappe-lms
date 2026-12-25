import assert from 'node:assert/strict'
import test from 'node:test'
import { cabinetPage, cabinetSelection, installCabinetScripts } from './script_loader.mjs'

const row = (code, pages = [], placement = 'body') => ({ code, pages, placement })
const rows = [row('always'), row('lesson', ['lessons']), row('first', [], 'head')]
const route = (name, personal) => ({ name, query: personal ? { personalLearning: '1' } : {} })

function harness(read = async () => rows) {
  const calls = []
  let hook
  installCabinetScripts({ afterEach: callback => { hook = callback } },
    read, value => calls.push(value.code), () => calls.push('reload'))
  return { calls, go: (name, personal, failed) => hook(route(name, personal), null, failed) }
}

test('page selection includes canonical AVO aliases and keeps sensitive pages script-free', () => {
  const pages = {
    catalog: ['Courses'], courses: ['AvoCourseStart', 'CourseDetail', 'AvoCourse', 'Programs'],
    lessons: ['AvoLesson', 'Lesson', 'SCORMChapter'], account: ['Statistics', 'Profile'],
    certificates: ['CertifiedParticipants', 'CourseCertification'], other: ['Home'],
  }
  for (const [group, names] of Object.entries(pages)) {
    for (const name of names) assert.equal(cabinetPage(route(name)), group)
  }
  for (const name of ['Billing', 'CabinetScripts', 'MemberForm', 'ContactDirectory',
      'StaffEmployees', 'DataImport', 'NotFound', 'AvoLessonEdit', undefined]) {
    assert.deepEqual(cabinetSelection(rows, cabinetPage(route(name))), [])
  }
})

test('the same published set runs once per document in placement order', async () => {
  const { calls, go } = harness()
  await go('Lesson')
  await go('AvoLesson')
  await go('Profile', false, true)
  assert.deepEqual(calls, ['first', 'always', 'lesson'])
  await go('Courses')
  assert.equal(calls.at(-1), 'reload')
})

test('leaving a live widget for restricted pages or a different persona resets the document', async () => {
  for (const [page, personal] of [['Billing', false], ['CabinetScripts', false], ['Courses', true]]) {
    const { calls, go } = harness()
    await go('Courses')
    await go(page, personal)
    assert.deepEqual(calls, ['first', 'always', 'reload'])
  }
})

test('no publication, no reload or duplicate requests, including in personal mode', async () => {
  const modes = []
  const { calls, go } = harness(async personal => { modes.push(personal); return [] })
  await go('CabinetScripts')
  assert.equal(modes.length, 0)
  await go('Courses')
  await go('Lesson')
  await go('Lesson', true)
  await go('Billing', true)
  assert.deepEqual(calls, [])
  assert.deepEqual(modes, [false, true])
})

test('a delayed response never installs widgets after entering the editor', async () => {
  let finish
  const { calls, go } = harness(() => new Promise(resolve => { finish = resolve }))
  const pending = go('Courses')
  await go('CabinetScripts')
  finish(rows)
  await pending
  assert.deepEqual(calls, [])
})

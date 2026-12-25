import assert from 'node:assert/strict'
import test from 'node:test'
import { cabinetVisible, cabinetRedirect } from './navigation.mjs'

const user = (batches, statistics, personal_statistics) => ({
  name: 'account', cabinet_sections: { batches, statistics, personal_statistics },
})
const guest = { ...user(true, true, true), name: 'Guest' }
const learner = user(false, true, true)
const admin = user(true, true, true)
const mvCentr = user(false, false, false)
const mvCentrAdmin = user(true, true, false)
const personal = { personalLearning: '1' }
const route = (name, query = {}, parent) => ({
  name, query, matched: [parent, name].filter(Boolean).map(name => ({ name })),
})

test('absent or untrusted session data cannot open a restricted page', () => {
  for (const actor of [null, guest, {}, { name: 'account' }, user(1, '1', true)]) {
    for (const page of ['Statistics', 'Batches', 'BatchDetail']) {
      assert.equal(cabinetRedirect(route(page), actor).name, 'Courses')
    }
  }
})

test('only existing personal statistics are offered in student mode', () => {
  for (const actor of [learner, admin]) {
    assert.equal(cabinetRedirect(route('Statistics', personal), actor), null)
  }
  assert.equal(cabinetRedirect(route('Statistics'), mvCentrAdmin), null)
  assert.equal(cabinetRedirect(route('Statistics'), mvCentr).name, 'Courses')
  assert.deepEqual(cabinetRedirect(route('Statistics', personal), mvCentrAdmin),
    { name: 'Courses', query: personal, replace: true })
})

test('all nested group routes inherit the same restrictions', () => {
  for (const page of [route('Batches'), route('NewBatch', {}, 'Batches'), route('BatchDetail'),
      route('BulkCertificates', {}, 'BatchDetail'), route('NewBatchCourse', {}, 'BatchDetail')]) {
    for (const actor of [guest, learner, mvCentr]) assert.equal(cabinetRedirect(page, actor).name, 'Courses')
    for (const actor of [admin, mvCentrAdmin]) {
      assert.equal(cabinetRedirect(page, actor), null)
      assert.equal(cabinetRedirect({ ...page, query: personal }, actor).name, 'Courses')
    }
  }
})

test('normal course, lesson, payment and certificate routes remain available', () => {
  for (const page of ['Courses', 'AvoCourse', 'AvoLesson', 'Billing', 'CertifiedParticipants']) {
    for (const actor of [guest, learner, admin, mvCentr]) {
      assert.equal(cabinetRedirect(route(page), actor), null)
    }
  }
})

test('switching to a learner immediately drops staff navigation', () => {
  assert.equal(cabinetVisible(admin, 'batches', {}), true)
  assert.equal(cabinetVisible(admin, 'batches', personal), false)
  assert.equal(cabinetVisible(learner, 'batches', {}), false)
  assert.equal(cabinetVisible(learner, 'statistics', {}), true)
  assert.equal(cabinetVisible(mvCentrAdmin, 'statistics', personal), false)
})

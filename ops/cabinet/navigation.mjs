// Injected in the existing Vue entry. The same predicates gate mobile, desktop,
// keyboard search results and navigation before a page component is loaded.
export function cabinetVisible(user, section, query = ck.currentRoute.value.query) {
  const flags = user?.cabinet_sections
  if (!user?.name || user.name === 'Guest' || flags?.[section] !== true) return false
  if (query?.personalLearning !== '1') return true
  return section === 'statistics' && flags.personal_statistics === true
}

export function cabinetRedirect(to, user) {
  const section = to.name === 'Statistics' ? 'statistics'
    : to.matched.some(page => page.name === 'Batches' || page.name === 'BatchDetail') ? 'batches' : ''
  if (!section || cabinetVisible(user, section, to.query)) return null
  const query = to.query.personalLearning === '1' ? { personalLearning: '1' } : {}
  return { name: 'Courses', query, replace: true }
}

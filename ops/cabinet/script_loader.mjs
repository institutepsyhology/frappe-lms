// Loaded in the LMS router. The server selects the audience from the session.
export function cabinetPage(route) {
  switch (route.name) {
    case 'CabinetAppearance': case 'CabinetScripts': case 'Billing': case 'NotFound': case 'InstallApp':
    case 'AvoLessonEdit': case 'MemberForm': case 'AvoContactById':
    case 'ContactDirectory': case 'StaffPositions': case 'StaffEmployees':
    case 'DataImportList': case 'DataImport': case 'NewDataImport':
      return null
    case 'Courses': return 'catalog'
    case 'CourseDetail': case 'AvoCourse': case 'AvoCourseStart':
    case 'Programs': case 'ProgramDetail': return 'courses'
    case 'AvoLesson': case 'Lesson': case 'SCORMChapter': return 'lessons'
    case 'CourseCertification': case 'CertifiedParticipants': case 'BulkCertificates':
      return 'certificates'
    case 'Profile': case 'Statistics': case 'MobileYou': return 'account'
    default: return route.name ? 'other' : null
  }
}

export function cabinetSelection(rows, page) {
  if (!page) return []
  const active = rows.filter(row => !row.pages.length || row.pages.includes(page))
  return ['head', 'body'].flatMap(place => active.filter(row => row.placement === place))
}

// Recreate script nodes so embed codes work with document.currentScript,
// data-* attributes, modules and external dependencies. Never eval pasted text.
async function cabinetAppend(parent, node) {
  if (node.nodeName === 'SCRIPT') {
    const script = document.createElement('script')
    for (const attribute of node.attributes) script.setAttribute(attribute.name, attribute.value)
    script.textContent = node.textContent
    if (script.hasAttribute('src') && !script.hasAttribute('async')) {
      script.async = false
      await new Promise(resolve => {
        const timer = setTimeout(resolve, 15000)
        script.onload = script.onerror = () => { clearTimeout(timer); resolve() }
        parent.appendChild(script)
      })
    } else {
      parent.appendChild(script)
    }
  } else if (node.nodeName !== 'NOSCRIPT') {
    const copy = node.cloneNode(false)
    parent.appendChild(copy)
    for (const child of node.childNodes) await cabinetAppend(copy, child)
  }
}

async function cabinetInject(row) {
  const parent = document[row.placement]
  if (row.kind === 'js') {
    const script = document.createElement('script')
    script.textContent = row.code
    parent.appendChild(script)
    return
  }
  const template = document.createElement('template')
  template.innerHTML = row.code
  for (const node of template.content.childNodes) await cabinetAppend(parent, node)
}

async function cabinetPublished(personal) {
  const response = await fetch('/api/method/lms.lms.cabinet_scripts.active', {
    credentials: 'same-origin', cache: 'no-store',
    headers: personal ? { 'X-LMS-Personal-Learning': '1' } : {},
  })
  if (!response.ok) throw new Error('Could not load site scripts')
  const { message } = await response.json()
  if (!Array.isArray(message)) throw new Error('Unexpected site scripts')
  return message
}

export function installCabinetScripts(router, read = cabinetPublished, inject = cabinetInject,
                                      reload = () => window.location.reload()) {
  let pending, persona, installed = [], navigation = 0
  router.afterEach(async (to, from, failure) => {
    if (failure) return
    const request = ++navigation
    const page = cabinetPage(to)
    const personal = to.query.personalLearning === '1'
    // Scripts can leave listeners, timers or Shadow DOM behind. A fresh document
    // is necessary when leaving an active set. Vue has updated the URL by now.
    if (installed.length && (!page || persona !== personal)) return reload()
    if (!page) return
    if (persona !== personal) {
      persona = personal
      pending = null
    }
    try {
      pending ||= read(personal)
      const rows = await pending
      if (request !== navigation) return
      const next = cabinetSelection(rows, page)
      if (installed.length) {
        if (next.length !== installed.length || next.some((row, i) => installed[i] !== row)) reload()
        return
      }
      installed = next
      for (const row of next) {
        try { await inject(row) }
        catch { console.warn('Не удалось подключить скрипт сайта.') }
      }
    } catch {
      if (request === navigation) pending = null
      console.warn('Не удалось загрузить скрипты сайта.')
    }
  })
}

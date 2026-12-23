// Same Vue runtime and Frappe resources as the stock ProfileCertificates chunk.
import {
  A as onMounted, I as createListResource, i as inject, b as element,
  p as resolveDirective, j as withDirectives, E as ref, J as watch,
} from './index-CJqLr70B.js'

const api = '/api/method/lms.lms.mv_certificates.'
const grid = 'grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4'
const card = 'flex flex-col bg-surface-base border rounded-lg p-3'
const title = 'font-medium leading-5 mb-2 text-ink-gray-9'
const dateLine = 'text-sm-medium text-ink-gray-7 mt-auto'
const action = 'rounded-lg border px-3 py-2 text-sm-medium text-ink-gray-9 hover:bg-surface-sidebar'

function numericId(value) {
  return ['number', 'string'].includes(typeof value) && /^[1-9]\d*$/.test(String(value))
    ? String(value) : ''
}

function issueCard(issue) {
  // Keep the calendar date supplied by the issuing school in every time zone.
  const date = issue.issued_at.slice(0, 10)
  const displayed = date.split('-').reverse().join('.')
  const pdf = api + 'pdf?issue=' + numericId(issue.id) + '&download='
  const label = issue.title || 'Сертификат'
  return element('article', { key: 'mv-' + issue.id, class: card }, [
    element('h3', { class: title, style: { overflowWrap: 'anywhere' } }, label),
    element('div', { class: dateLine }, [
      'Дата выдачи ', element('time', { datetime: date }, displayed),
    ]),
    element('div', { class: 'mt-3 flex flex-wrap gap-2' }, [
      element('a', {
        href: pdf + '0', class: action, target: '_blank', rel: 'noopener noreferrer',
        'aria-label': 'Открыть в новой вкладке — ' + label + ', ' + displayed,
      }, 'Открыть'),
      element('a', {
        href: pdf + '1', class: action, download: '',
        'aria-label': 'Скачать PDF — ' + label + ', ' + displayed,
      }, 'Скачать PDF'),
    ]),
  ])
}

export default {
  __name: 'ProfileCertificates',
  props: { profile: { type: Object, required: true } },
  setup(props) {
    const dayjs = inject('$dayjs')
    const user = inject('$user')
    // Profile.vue keys the router view by member so each profile gets a fresh list.
    const member = props.profile.data?.name
    const native = createListResource({
      doctype: 'LMS Certificate', filters: { member },
      fields: ['name', 'course_title', 'batch_title', 'issue_date', 'template'],
      cache: ['certificates', member],
    })
    onMounted(() => { if (member) native.reload() })

    // Private data lives only in this component, never in the shared resource cache.
    const ownId = () => {
      const data = props.profile.data
      if (!member || props.profile.loading || data?.name !== member || user?.data?.name !== member)
        return ''
      return numericId(data.avo_route_id)
    }
    const retry = ref(0)
    const state = ref(null)
    watch([ownId, retry], async ([id], previous, onCleanup) => {
      state.value = null
      if (!id) return
      const controller = new AbortController()
      onCleanup(() => controller.abort())
      const active = () => !controller.signal.aborted && ownId() === id
      state.value = { id, loading: true }
      try {
        const response = await fetch(api + 'my_issues?profile=' + id, {
          credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
          headers: { Accept: 'application/json' },
        })
        if (!response.ok) throw new Error()
        const { message } = await response.json()
        if (!Array.isArray(message) || message.some(item =>
          !numericId(item?.id) || typeof item.title !== 'string' ||
          typeof item.issued_at !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(item.issued_at)
        )) throw new Error()
        if (active()) state.value = { id, issues: message }
      } catch {
        if (active()) state.value = { id, error: true }
      }
    }, { immediate: true })

    return ctx => {
      const external = resolveDirective('external')
      const content = [element('h2', { class: 'mb-3 text-lg-semibold text-ink-gray-9' }, ctx.__('Certificates'))]
      const cards = []
      if (props.profile.data?.name === member) {
        for (const doc of native.data || []) {
          const href = '/api/method/frappe.utils.print_format.download_pdf?doctype=LMS+Certificate&name='
            + encodeURIComponent(doc.name) + '&format=' + encodeURIComponent(doc.template)
          cards.push(withDirectives(element('a', {
            key: 'native-' + doc.name, href, class: card + ' cursor-pointer hover:bg-surface-sidebar',
          }, [
            element('div', { class: title }, doc.course_title || doc.batch_title),
            element('div', { class: dateLine }, ctx.__('Issued on') + ': ' + dayjs(doc.issue_date).format('DD MMM YYYY')),
          ]), [[external]]))
        }
      }
      const mv = state.value?.id === ownId() ? state.value : null
      if (mv?.issues?.length) {
        content.push(element('p', { class: 'mb-4 text-sm text-ink-gray-7' },
          'Чтобы исправить ФИО, измените данные в профиле и снова откройте сертификат. Дата выдачи сохранится.'))
        for (const issue of mv.issues) cards.push(issueCard(issue))
      }
      if (cards.length) content.push(element('div', { class: grid }, cards))
      if (mv?.loading) {
        content.push(element('p', { role: 'status', class: 'mt-3 text-sm text-ink-gray-7' }, 'Загружаем сертификаты…'))
      } else if (mv?.error) {
        content.push(element('div', { role: 'alert', class: 'mt-3 flex flex-wrap items-center gap-2' }, [
          'Не удалось загрузить сертификаты Мастер Вижн.',
          element('button', { type: 'button', class: action, onClick: () => retry.value++ }, 'Попробовать снова'),
        ]))
      } else if (!cards.length && !native.loading) {
        content.push(element('div', { class: 'text-sm italic text-ink-gray-5' },
          ctx.__('You have not received any certificates yet.')))
      }
      return element('div', { class: 'mt-7 mb-10' }, content)
    }
  },
}

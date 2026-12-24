// The pinned LMS renderer and the original school dashboard share one Vue instance.
import {
  e as node, E as ref, J as watch, i as inject, K as useRouter,
  B as usePageMeta, z as sessionStore,
} from './index-CJqLr70B.js'
import { a as PageHeader } from './PageHeader.vue_vue_type_script_setup_true_lang-DM54_F9a.js'

const filters = ['Все курсы', 'В процессе', 'Завершены', 'Не начаты']
const percent = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 })
const normalize = text => text.trim().toLowerCase().replaceAll('ё', 'е')
const group = progress => progress >= 100 ? 2 : progress > 0 ? 1 : 3

function validCourse(row) {
  return row && typeof row.title === 'string' && typeof row.url === 'string'
    && row.url.startsWith('/lms/courses/') && !row.url.includes('\\')
    && Number.isFinite(row.progress) && row.progress >= 0 && row.progress <= 100
}

function courseRow(course) {
  const title = course.title
  const value = course.progress
  const text = percent.format(value) + ' %'
  const status = group(value)
  return node('li', { key: course.url }, [
    node('a', { href: course.url, class: 'cs-course', 'data-group': status }, [
      node('span', { class: 'cs-name' }, title),
      node('span', {
        class: 'cs-track', role: 'progressbar', 'aria-label': 'Прогресс по курсу «' + title + '»',
        'aria-valuenow': value, 'aria-valuetext': text, 'aria-valuemin': 0, 'aria-valuemax': 100,
      }, [node('span', { style: { width: value + '%' } })]),
      node('span', { class: 'cs-number', 'aria-hidden': 'true' }, text),
      node('span', { class: 'lucide-chevron-right size-4 cs-next', 'aria-hidden': 'true' }),
    ]),
  ])
}

function personalList(courses, filter, search) {
  if (!courses.length) {
    return node('div', { class: 'cs-message' }, [
      node('p', null, 'У вас пока нет доступных курсов.'),
      node('a', { href: '/lms/courses' }, 'Посмотреть курсы'),
    ])
  }
  const query = normalize(search.value)
  const counts = [courses.length, 0, 0, 0]
  const visible = courses.filter(course => {
    const status = group(course.progress)
    counts[status]++
    return (!filter.value || status === filter.value) && normalize(course.title).includes(query)
  })
  // Put courses the learner can continue first without changing alphabetical order within a group.
  const priority = [0, 1, 3, 2]
  visible.sort((a, b) => priority[group(a.progress)] - priority[group(b.progress)])
  return node('section', { class: 'cs-body', 'aria-labelledby': 'cs-heading' }, [
    node('div', { class: 'cs-head' }, [
      node('h1', { id: 'cs-heading' }, 'Прогресс по курсам'),
      courses.length > 5 && node('input', {
        type: 'search', placeholder: 'Найти курс', 'aria-label': 'Поиск курса по названию',
        value: search.value, onInput: event => { search.value = event.target.value },
      }),
    ]),
    node('div', { class: 'cs-filters', role: 'group', 'aria-label': 'Статус курса' },
      filters.map((label, index) => node('button', {
        key: index, type: 'button', 'aria-pressed': filter.value === index,
        disabled: !counts[index], onClick: () => { filter.value = index },
      }, [label, node('span', null, String(counts[index]))]))),
    visible.length ? node('ul', { class: 'cs-list' }, visible.map(courseRow))
      : node('div', { class: 'cs-message', role: 'status' }, [
        node('p', null, 'Курсов с таким названием в выбранной группе нет.'),
        node('button', { type: 'button', onClick: () => { search.value = ''; filter.value = 0 } },
          'Показать все курсы'),
      ]),
  ])
}

export default {
  __name: 'CabinetStatistics',
  setup() {
    const router = useRouter()
    const user = inject('$user')
    const { brand } = sessionStore()
    const identity = () => user?.data?.name || ''
    const personal = () => router.currentRoute.value.query.personalLearning === '1'
    const state = ref(null)
    const filter = ref(0)
    const search = ref('')
    const retry = ref(0)
    const title = () => state.value?.mode === 'personal' ? 'Моя статистика' : 'Статистика'
    usePageMeta(() => ({ title: title(), icon: brand.favicon }))

    // Never mount the native component or issue its chart requests before server authorization.
    watch([identity, personal, retry], async ([id, own], _, onCleanup) => {
      state.value = null
      search.value = ''
      filter.value = 0
      if (!id || id === 'Guest') return
      const controller = new AbortController()
      onCleanup(() => controller.abort())
      const current = () => !controller.signal.aborted && id === identity() && own === personal()
      try {
        const response = await fetch('/api/method/lms.lms.cabinet_statistics.overview'
          + (own ? '?personalLearning=1' : ''), {
          credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
          headers: { Accept: 'application/json' },
        })
        if (!response.ok) throw new Error()
        const { message } = await response.json()
        if (!(message?.mode === 'school' && !own) && !(message?.mode === 'personal'
            && Array.isArray(message.courses) && message.courses.every(validCourse))) throw new Error()
        if (current()) state.value = message
      } catch {
        if (current()) state.value = { mode: 'error' }
      }
    }, { immediate: true, flush: 'sync' })

    return () => {
      const data = state.value
      if (data?.mode === 'school' && !personal()) return node(SchoolDashboard)
      return node('div', { class: 'cabinet-stats text-ink-gray-9' }, [
        node('style', null, cabinetStyles),
        node(PageHeader, { breadcrumbs: [{ label: title() }] }),
        data?.mode === 'personal' ? personalList(data.courses, filter, search)
          : node('div', { class: 'cs-message', role: 'status' }, data ? [
            node('p', null, 'Не удалось загрузить статистику.'),
            node('button', { type: 'button', onClick: () => retry.value++ }, 'Попробовать ещё раз'),
          ] : 'Загрузка статистики…'),
      ])
    }
  },
}

// build_registry.py prepends the pinned directory as Native, sharing this page title.
import {
  e as node, E as ref, H as computed, J as watch, i as inject,
  K as useRouter, B as usePageMeta, z as sessionStore, G as request,
} from './index-CJqLr70B.js'
import { a as PageHeader } from './PageHeader.vue_vue_type_script_setup_true_lang-DM54_F9a.js'

const registryStyles = __REGISTRY_CSS__
const registryApi = '/api/method/lms.lms.mv_certificates.'
const pageSize = 20
const nativeFilters = ['category', 'name', 'open-to-work', 'hiring']
const normalized = text => text.toLowerCase().replaceAll('ё', 'е').trim().replace(/\s+/g, ' ')
const issueDate = row => row.issued_at.slice(0, 10).split('-').reverse().join('.')
const numeric = value => /^[1-9]\d{0,19}$/.test(String(value))

function icon(path) {
  return node('svg', {
    viewBox: '0 0 24 24', width: 16, height: 16, fill: 'none', stroke: 'currentColor',
    'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': true,
  }, [node('path', { d: path })])
}

function control(label, content, click, disabled = false) {
  return node('button', {
    type: 'button', title: label, 'aria-label': label, class: 'mvr-btn', disabled, onClick: click,
  }, content)
}

function pdfLink(url, label, content, download = false) {
  return node('a', {
    class: 'mvr-btn', title: label, 'aria-label': label, href: registryApi + url,
    ...(download ? { download: '' } : { target: '_blank', rel: 'noopener noreferrer' }),
  }, content)
}

function editRecord(label, action) {
  return action && control(label, [
    icon('M14 5l5 5M4 20l5-1L21 7a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15z'),
  ], action)
}

function issueRow(item, staff, personal, admin) {
  const date = issueDate(item)
  const label = item.title + ', ' + date
  const url = 'pdf?issue=' + item.id + (personal ? '&personalLearning=1' : '') + '&download='
  return node('li', { key: 'issue-' + item.id, class: 'mvr-row' }, [
    node('div', { class: 'mvr-description' }, [
      staff && node('strong', null, item.recipient || 'Контакт №' + item.contact_id),
      node(staff ? 'span' : 'strong', null, item.title),
      staff && node('small', null, 'Выдача №' + item.id + (item.number ? ' · Номер ' + item.number : '')),
    ]),
    node('time', { datetime: item.issued_at.slice(0, 10), title: 'Дата выдачи' }, date),
    node('div', { class: 'mvr-actions' }, [
      ...(item.available === false ? ['Недоступно'] : [
        pdfLink(url + '0', 'Открыть PDF — ' + label, 'PDF'),
        pdfLink(url + '1', 'Скачать PDF — ' + label, [
          icon('M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4'),
        ], true),
      ]),
      editRecord('Редактировать выдачу №' + item.id, admin && (() => admin.issue(item))),
    ]),
  ])
}

function designRow(item, select, admin) {
  return node('li', { key: 'template-' + item.id, class: 'mvr-row' }, [
    node('div', { class: 'mvr-description' }, [
      node('strong', null, item.title),
      node('span', null, ['Шаблон №' + item.id, ...item.fields].join(' · ')),
    ]),
    item.count ? control('Показать выдачи по шаблону №' + item.id, String(item.count), select)
      : node('span', { class: 'mvr-zero' }, '0'),
    node('div', { class: 'mvr-actions' }, [
      pdfLink('preview?template=' + item.id, 'Открыть образец PDF — ' + item.title, 'Образец'),
      editRecord('Редактировать шаблон №' + item.id, admin && (() => admin.template(item))),
    ]),
  ])
}

function checkRegistry(data) {
  if (!['native', 'staff', 'own'].includes(data?.mode) || !Array.isArray(data.issues)) return false
  const staff = data.mode === 'staff'
  if (staff && (!Array.isArray(data.templates) || data.templates.some(item =>
    !numeric(item?.id) || typeof item.title !== 'string' || !Array.isArray(item.fields)
  ))) return false
  return data.issues.every(item => numeric(item?.id) && typeof item.title === 'string' &&
    /^\d{4}-\d{2}-\d{2}/.test(item.issued_at) && (staff ? numeric(item.template) :
      Object.keys(item).every(key => ['id', 'issued_at', 'title'].includes(key))))
}

export default {
  __name: 'CertifiedParticipants',
  setup() {
    const router = useRouter()
    const user = inject('$user')
    const { brand } = sessionStore()
    const routeQuery = () => router.currentRoute.value.query
    const personal = () => routeQuery().personalLearning === '1'
    const account = () => user?.data?.name || ''
    const state = ref(null)
    const retry = ref(0)
    const search = ref('')
    const design = ref('')
    const page = ref(0)
    const scroller = ref(null)
    const admin = mvAdmin(state, () => retry.value++)
    const manager = () => state.value?.mode === 'staff' && state.value.can_manage === true && !personal()
    const tab = computed(() => {
      const query = routeQuery()
      if (query.tab === 'participants' || nativeFilters.some(k => query[k])) return 'participants'
      return query.tab === 'templates' && state.value?.mode === 'staff' ? 'templates' : 'issues'
    })
    usePageMeta(() => ({ title: 'Сертификаты', icon: brand.favicon }))

    function firstPage() {
      page.value = 0
      if (scroller.value) scroller.value.scrollTop = 0
    }

    function clear() {
      search.value = ''
      design.value = ''
      firstPage()
    }

    // No shared Frappe resource cache. Dispose of every previous identity's results.
    watch([account, personal, retry], async ([id, own], _, onCleanup) => {
      state.value = null
      admin.reset()
      clear()
      if (!id || id === 'Guest') return
      const controller = new AbortController()
      onCleanup(() => controller.abort())
      const current = () => !controller.signal.aborted && account() === id && personal() === own
      try {
        const response = await fetch(registryApi + 'registry' + (own ? '?personalLearning=1' : ''), {
          credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
          headers: { Accept: 'application/json' },
        })
        if (!response.ok) throw new Error()
        const { message } = await response.json()
        if (!checkRegistry(message) || (own && message.mode === 'staff')) throw new Error()
        if (current()) state.value = message
      } catch {
        if (current()) state.value = { error: true }
      }
    }, { immediate: true, flush: 'sync' })

    function select(next, filter = '') {
      clear()
      design.value = filter
      const query = { ...routeQuery() }
      for (const key of [...nativeFilters, 'tab']) delete query[key]
      if (next !== 'issues') query.tab = next
      router.replace({ query })
    }

    function tabButton(key, label, count) {
      return node('button', {
        type: 'button', 'aria-pressed': tab.value === key, onClick: () => select(key),
      }, [label, count != null && node('span', null, String(count))])
    }

    const matches = computed(() => {
      const data = state.value
      if (!data?.issues) return []
      const templates = tab.value === 'templates'
      const list = templates ? data.templates : data.issues
      const titles = new Map(data.templates?.map(t => [t.id, t.title]))
      const words = normalized(search.value).split(' ').filter(Boolean)
      return list.filter(item => {
        if (!templates && design.value && item.template !== design.value) return false
        if (!words.length) return true
        const parts = templates ? [item.title, item.id, ...item.fields] : [
          item.recipient, item.title, titles.get(item.template), item.number, issueDate(item), item.contact_id,
          data.mode === 'staff' ? '№' + item.id : '',
        ]
        const target = normalized(parts.join(' '))
        return words.every(word => target.includes(word))
      })
    })

    function filters(data, templates, staff) {
      const placeholder = templates ? 'Название или номер шаблона' : staff
        ? 'ФИО, курс, дата или номер' : 'Курс или дата выдачи'
      return node('div', { class: 'mvr-filters' }, [
        node('label', null, [
          icon('M20 20l-4-4M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0'),
          node('input', {
            type: 'search', autocomplete: 'off', placeholder, 'aria-label': placeholder, value: search.value,
            onInput: event => { search.value = event.target.value; firstPage() },
          }),
        ]),
        staff && !templates && node('select', {
          'aria-label': 'Фильтр по шаблону', value: design.value,
          title: data.templates.find(t => t.id === design.value)?.title || 'Все шаблоны',
          onChange: event => { design.value = event.target.value; firstPage() },
        }, [
          node('option', { value: '' }, 'Все шаблоны'),
          ...data.templates.filter(t => t.count).map(t =>
            node('option', { value: t.id }, '№' + t.id + ' · ' + t.title + ' (' + t.count + ')')),
        ]),
        (search.value || design.value) && control('Сбросить фильтры', [icon('M6 6l12 12M18 6 6 18')], clear),
      ])
    }

    function changePage(step) {
      page.value += step
      if (scroller.value) scroller.value.scrollTop = 0
    }

    function list(data, staff) {
      const templates = tab.value === 'templates'
      const start = pageSize * page.value
      const count = matches.value.length
      const rows = matches.value.slice(start, start + pageSize)
      return [
        filters(data, templates, staff),
        node('div', { class: 'mvr-head' }, [
          templates ? 'Шаблон' : staff ? 'Получатель и курс' : 'Курс',
          node('span', null, templates ? 'Выдано' : 'Дата выдачи'),
          node('span', null, templates ? 'Образец PDF' : 'Сертификат'),
        ]),
        node('div', { class: 'mvr-list', ref: scroller }, rows.length
          ? [node('ul', null, rows.map(item => templates
            ? designRow(item, () => select('issues', item.id), manager() && admin)
            : issueRow(item, staff, personal(), manager() && admin)))]
          : [node('div', { class: 'mvr-status', role: 'status' }, [
            'По вашему запросу ничего не найдено', control('Сбросить фильтры', 'Сбросить фильтры', clear),
          ])]),
        count > 0 && node('footer', null, [
          node('span', { 'aria-live': 'polite' }, (start + 1) + '–' + (start + rows.length) + ' из ' + count),
          count > pageSize && control('Предыдущая страница', [icon('M15 6l-6 6 6 6')], () => changePage(-1), !start),
          count > pageSize && control('Следующая страница', [icon('M9 6l6 6-6 6')], () => changePage(1), start + pageSize >= count),
        ]),
      ]
    }

    return () => {
      const data = state.value
      if (!account() || account() === 'Guest' || data?.mode === 'native') return node(Native)
      const staff = data?.mode === 'staff'
      const participants = tab.value === 'participants'
      const header = node(PageHeader, { breadcrumbs: [{ label: 'Сертификаты' }] }, {
        actions: () => manager() && !participants ? admin.create(tab.value)
          : node('a', { class: 'mvr-btn', href: '/lms/courses?certification=true' }, [
          node('span', { class: 'lucide-graduation-cap size-4', 'aria-hidden': true }), 'Пройти сертификацию',
        ]),
      })
      const body = !data || data.error ? [node('div', { class: 'mvr-status', role: 'status' }, data
        ? ['Не удалось загрузить сертификаты', control('Повторить', 'Повторить', () => retry.value++)]
        : ['Загрузка сертификатов…'])] : [
        node('nav', { 'aria-label': 'Разделы сертификатов' }, [
          tabButton('issues', staff ? 'Выданные' : 'Мои сертификаты', data.issues.length),
          staff && tabButton('templates', 'Шаблоны', data.templates.length),
          tabButton('participants', 'Участники'),
        ]),
        ...(participants ? [node('div', { class: 'mvr-native' }, [node(Native)])] : list(data, staff)),
      ]
      return node('div', { class: 'mv-registry text-ink-gray-9' + (manager() ? ' mvr-manage' : '') }, [
        node('style', null, registryStyles), header, ...body, manager() && admin.render(),
      ])
    }
  },
}

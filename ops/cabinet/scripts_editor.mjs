// readScripts and saveScripts are supplied by the cabinet build. User code is
// always a textarea value or text node, including in the list and error states.
import {
  cI as h, E as ref, H as computed, A as onMounted, ao as onUnmounted,
  K as useRouter, B as usePageMeta,
} from './index-CJqLr70B.js'

const audiences = { guest: 'Гости', learner: 'Личный кабинет ученика', staff: 'Сотрудники и администраторы' }
const pages = {
  catalog: 'Каталог', courses: 'Страницы курсов', lessons: 'Уроки',
  certificates: 'Сертификаты', account: 'Профиль и статистика', other: 'Остальные страницы LMS',
}
const button = (text, onClick, props) => h('button', { type: 'button', onClick, ...props }, text)
const field = (label, input) => h('label', { class: 'ss-field' }, [label, input])
const checkbox = (text, checked, change, disabled = false) => h('label', { class: 'ss-check' }, [
  h('input', { type: 'checkbox', checked, disabled, onChange: e => change(e.target.checked) }), text,
])
const select = (value, entries, change) => h('select', {
  value, onChange: e => change(e.target.value),
}, Object.entries(entries).map(([key, text]) => h('option', { value: key }, text)))
const scriptTitle = item => item.title.trim() || 'Новый скрипт'

function choices(item, key, label, options) {
  const selected = item[key]
  const all = key === 'pages' && !selected.length
  return h('fieldset', { class: 'ss-options' }, [
    h('legend', null, label),
    key === 'pages' && checkbox('Все доступные разделы', all, () => { item.pages = [] }, all),
    ...Object.entries(options).map(([id, text]) => checkbox(text, selected.includes(id), checked => {
      item[key] = checked ? [...selected, id] : selected.filter(value => value !== id)
    }, key === 'pages' && selected.length === 1 && selected[0] === id)),
  ])
}

function validate(item) {
  if (!item.title.trim()) return 'Укажите название скрипта.'
  if (!item.audiences.length) return 'Выберите хотя бы одну аудиторию.'
  if (!item.code.trim()) return 'Вставьте код скрипта.'
  if (item.code.length > 100000) return 'Сократите код до 100 000 символов.'
  if (item.kind === 'js' && /^\s*<script[\s>]/i.test(item.code)) return 'Для кода с тегами <script> выберите HTML.'
}

export default {
  name: 'SiteScripts',
  setup() {
    usePageMeta(() => ({ title: 'Скрипты сайта' }))
    const router = useRouter()
    const model = ref(null)
    const index = ref(0)
    const original = ref('')
    const saving = ref(false)
    const error = ref('')
    const titleInput = ref(null)
    const status = ref('')
    const dirty = computed(() => !!model.value && JSON.stringify(model.value) !== original.value)

    function adopt(data) {
      model.value = { revision: data.revision, paused: data.paused, scripts: data.scripts }
      original.value = JSON.stringify(model.value)
    }
    async function load() {
      error.value = ''
      try { adopt(await readScripts()) }
      catch (e) { error.value = e.message || 'Не удалось загрузить скрипты.' }
    }
    async function save() {
      if (saving.value || !dirty.value) return
      error.value = ''
      status.value = ''
      const items = model.value.scripts
      const invalid = items.findIndex(validate)
      if (invalid !== -1) {
        index.value = invalid
        error.value = 'Скрипт №' + (invalid + 1) + '. ' + validate(items[invalid])
        return
      }
      saving.value = true
      try {
        adopt(await saveScripts(JSON.parse(JSON.stringify(model.value))))
        status.value = 'Сохранено'
      } catch (e) {
        error.value = e.message || 'Не удалось сохранить изменения.'
      } finally { saving.value = false }
    }

    const removeGuard = router.beforeEach((to, from) => {
      if (!dirty.value || to.fullPath === from.fullPath) return true
      return !saving.value && window.confirm('Уйти со страницы без сохранения изменений?')
    })
    const beforeUnload = e => {
      if (dirty.value) { e.preventDefault(); e.returnValue = '' }
    }
    onMounted(() => {
      window.addEventListener('beforeunload', beforeUnload)
      load()
    })
    onUnmounted(() => {
      removeGuard()
      window.removeEventListener('beforeunload', beforeUnload)
    })

    function add() {
      const list = model.value.scripts
      list.push({
        title: '', code: '', kind: 'html', placement: 'body',
        enabled: false, audiences: ['guest'], pages: [],
      })
      index.value = list.length - 1
      error.value = ''
      requestAnimationFrame(() => titleInput.value?.focus())
    }
    function move(by) {
      const list = model.value.scripts
      const [item] = list.splice(index.value, 1)
      index.value += by
      list.splice(index.value, 0, item)
    }
    function remove() {
      const list = model.value.scripts
      if (!window.confirm('Удалить «' + scriptTitle(list[index.value]) + '» при сохранении?')) return
      list.splice(index.value, 1)
      index.value = Math.max(0, Math.min(index.value, list.length - 1))
      error.value = ''
    }

    function edit(item, count) {
      const codeField = h('textarea', {
        value: item.code, spellcheck: false, autocorrect: 'off', autocapitalize: 'off',
        rows: 9, wrap: 'off', dir: 'ltr',
        placeholder: item.kind === 'html' ? 'Вставьте фрагмент вместе с тегами <script>…</script>' : 'Вставьте JavaScript без тегов <script>',
        onInput: e => { item.code = e.target.value },
      })
      return h('div', { class: 'ss-editor', key: index.value }, [
        h('div', { class: 'ss-row' }, [
          checkbox('Включён', item.enabled, on => { item.enabled = on }),
          h('div', { class: 'ss-controls' }, [
            button('↑', () => move(-1), { disabled: !index.value, 'aria-label': 'Поднять скрипт', title: 'Поднять' }),
            button('↓', () => move(1), { disabled: index.value === count - 1, 'aria-label': 'Опустить скрипт', title: 'Опустить' }),
            button('Удалить', remove, { class: 'ss-danger' }),
          ]),
        ]),
        field('Название', h('input', {
          type: 'text', ref: titleInput, maxlength: 100, value: item.title,
          placeholder: 'Например, виджет поддержки', onInput: e => { item.title = e.target.value },
        })),
        choices(item, 'audiences', 'Кому показывать', audiences),
        choices(item, 'pages', 'Где запускать', pages),
        h('div', { class: 'ss-pair' }, [
          field('Формат', select(item.kind, { html: 'HTML с тегами', js: 'JavaScript без тегов' }, kind => { item.kind = kind })),
          field('Куда вставить', select(item.placement, { head: 'В <head>', body: 'В конец <body>' }, place => { item.placement = place })),
        ]),
        field('Код', codeField),
        h('p', { class: 'ss-muted' }, 'Используйте код только из доверенных источников. Он получает доступ к данным на странице. Пароли и секретные ключи сюда вставлять нельзя.'),
      ])
    }

    function content({ paused, scripts }) {
      const item = scripts[index.value]
      const addButton = button('+ Добавить скрипт', add, { disabled: scripts.length >= 40 })
      return h('fieldset', { disabled: saving.value, class: 'ss-content' }, [
        h('div', { class: 'ss-row' }, [
          checkbox('Приостановить все скрипты', paused, on => { model.value.paused = on }),
          scripts.length > 0 && addButton,
        ]),
        paused && h('p', { class: 'ss-warning' }, 'Пока включена пауза, скрипты не запускаются ни у одной аудитории.'),
        scripts.length >= 40 && h('p', { class: 'ss-muted' }, 'В школе можно сохранить до 40 скриптов.'),
        item ? h('div', { class: 'ss-layout' }, [
          h('div', { class: 'ss-list' }, [
            h('ol', { 'aria-label': 'Порядок скриптов' }, scripts.map((entry, i) => h('li', { key: i }, [
              button([
                h('strong', null, (i + 1) + '. ' + scriptTitle(entry)),
                h('span', { class: 'ss-muted' }, entry.enabled ? (paused ? 'На паузе' : 'Включён') : 'Выключен'),
              ], () => { index.value = i }, { 'aria-current': i === index.value ? 'true' : null }),
            ]))),
            field('Скрипт', select(index.value, scripts.map((entry, i) =>
              (i + 1) + '. ' + scriptTitle(entry) + (entry.enabled ? '' : ' · выкл.')), value => { index.value = Number(value) })),
          ]),
          edit(item, scripts.length),
        ]) : h('div', { class: 'ss-empty' }, [
          h('h2', null, 'Скриптов пока нет'),
          h('p', { class: 'ss-muted' }, 'Добавьте код виджета поддержки или уведомления о cookie. Выберите, кто и на каких страницах его увидит.'),
          addButton,
        ]),
        h('p', { class: 'ss-muted' }, 'Скрипты применяются после сохранения и перезагрузки страницы. Страницы входа, оплаты и редактор скриптов исключены.'),
      ])
    }
    return () => h('div', { class: 'site-scripts' }, [
      h('header', null, [
        h('div', { class: 'ss-row' }, [
          h('div', null, [h('h1', null, 'Скрипты сайта'), h('p', { class: 'ss-muted' }, location.hostname)]),
          model.value && h('div', { class: 'ss-controls' }, [
            h('span', { role: 'status', class: 'ss-muted' }, dirty.value ? 'Есть изменения' : status.value),
            button(saving.value ? 'Сохранение…' : 'Сохранить', save, { class: 'ss-primary', disabled: saving.value || !dirty.value }),
          ]),
        ]),
        error.value && h('p', { role: 'alert', class: 'ss-danger' }, error.value),
      ]),
      h('nav', { class: 'ss-nav', 'aria-label': 'Оформление сайта' }, [
        h('a', { href: '/lms/settings/appearance' }, 'Подвал сайта'),
        h('span', { 'aria-current': 'page' }, 'Скрипты сайта'),
      ]),
      model.value ? content(model.value) : h('div', { class: 'ss-empty' }, error.value
        ? [button('Повторить загрузку', load)] : 'Загрузка скриптов…'),
    ])
  },
}

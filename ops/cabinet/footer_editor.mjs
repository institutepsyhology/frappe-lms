// readFooter, saveFooter and renderFooter are supplied by the cabinet build.
import {
  cI as h, E as ref, H as computed, A as onMounted, ao as onUnmounted,
  K as useRouter, B as usePageMeta,
} from './index-CJqLr70B.js'

const footerVariants = { guest: 'Гости', learner: 'Ученики', lesson: 'Уроки', staff: 'Сотрудники' }
const footerBlocks = {
  logo: 'Логотип', contacts: 'Контакты', support: 'Поддержка', documents: 'Документы',
  company: 'Реквизиты', social: 'Социальные сети', custom: 'Свой блок HTML',
}

function footerProblem(variant) {
  for (const key of ['background', 'color', 'linkColor']) {
    if (!/^#[\da-f]{6}$/i.test(variant[key])) return ['', 'Укажите цвет в формате #123abc.']
  }
  const valid = (url, link = false) => {
    if (url.length > 2048 || /[\s\\]/.test(url)) return false
    if (/^\/(?!\/)/.test(url) || (link && /^(mailto|tel):.+/i.test(url))) return true
    try { return /^https:\/\/[^/]/i.test(url) && !!new URL(url).hostname } catch { return false }
  }
  for (const { type, image, url, links } of variant.blocks) {
    if ((image && !valid(image)) || (url && !valid(url))) return [type, 'Введите адрес с https:// или путь от корня сайта.']
    for (const [i, link] of links.entries()) {
      if (!link.label.trim() || !valid(link.url, true)) return [type, 'Заполните название и адрес ссылки №' + (i + 1) + '.']
      if (link.icon && !valid(link.icon)) return [type, 'Проверьте адрес иконки ссылки №' + (i + 1) + '.']
    }
  }
}

export default {
  name: 'FooterEditor',
  setup() {
    usePageMeta(() => ({ title: 'Оформление сайта' }))
    const router = useRouter()
    const model = ref(null)
    const original = ref('')
    const dirty = computed(() => model.value && original.value !== JSON.stringify(model.value))
    const saving = ref(false)
    const status = ref('')
    const error = ref('')
    const selected = ref('guest')
    const open = ref('')
    const phone = ref(false)
    const actualSize = ref(false)
    const width = ref(0)
    const active = () => model.value.variants[selected.value]
    const clone = value => JSON.parse(JSON.stringify(value))

    function adopt({ revision, variants }) {
      model.value = { revision, variants }
      original.value = JSON.stringify(model.value)
    }
    async function load() {
      error.value = ''
      try { adopt(await readFooter()) }
      catch (e) { error.value = e.message || 'Не удалось загрузить оформление.' }
    }
    async function save() {
      if (!dirty.value || saving.value) return
      error.value = status.value = ''
      for (const [key, variant] of Object.entries(model.value.variants)) {
        const issue = footerProblem(variant)
        if (!issue) continue
        selected.value = key
        open.value = issue[0]
        const section = [footerVariants[key], footerBlocks[issue[0]]].filter(Boolean).join(' · ')
        error.value = section + '. ' + issue[1]
        requestAnimationFrame(() => document.getElementById('fe-' + (issue[0] || 'design'))?.scrollIntoView({ block: 'start' }))
        return
      }
      saving.value = true
      try {
        adopt(await saveFooter(clone(model.value)))
        status.value = 'Сохранено'
      } catch (e) { error.value = e.message || 'Не удалось сохранить изменения.' }
      finally { saving.value = false }
    }
    function copy(e) {
      const from = e.target.value
      e.target.value = ''
      if (!from || from === selected.value) return
      if (!window.confirm('Заменить подвал «' + footerVariants[selected.value] +
          '» копией варианта «' + footerVariants[from] + '» вместе с настройкой видимости?')) return
      model.value.variants[selected.value] = clone(model.value.variants[from])
      open.value = error.value = ''
    }

    const unguard = router.beforeEach((to, from) => !dirty.value || to.fullPath === from.fullPath ||
      (!saving.value && window.confirm('Уйти со страницы без сохранения оформления?')))
    const beforeUnload = e => {
      if (dirty.value) { e.preventDefault(); e.returnValue = '' }
    }
    const observer = typeof ResizeObserver === 'undefined' ? null :
      new ResizeObserver(entries => { width.value = entries[0].contentRect.width })
    const observe = el => {
      observer?.disconnect()
      if (el) observer?.observe(el)
    }
    onMounted(() => {
      window.addEventListener('beforeunload', beforeUnload)
      load()
    })
    onUnmounted(() => {
      unguard()
      observer?.disconnect()
      window.removeEventListener('beforeunload', beforeUnload)
    })

    const btn = (label, onClick, props) => h('button', { type: 'button', class: 'fe-btn', onClick, ...props }, label)
    const note = text => h('p', { class: 'fe-note' }, text)
    const label = (text, control) => h('label', { class: 'fe-field' }, [text, control])
    const input = (obj, key, placeholder, maxlength = 2048) => h('input', {
      type: 'text', value: obj[key], maxlength, placeholder,
      onInput: e => { obj[key] = e.target.value },
    })
    const toggle = (obj, text, name) => h('label', { class: 'fe-toggle' }, [
      h('input', { type: 'checkbox', checked: obj.enabled, 'aria-label': name || text,
        onChange: e => { obj.enabled = e.target.checked } }), text,
    ])
    function moveButtons(list, index, name) {
      const move = by => list.splice(index + by, 0, ...list.splice(index, 1))
      return [-1, 1].map(by => {
        const title = (by < 0 ? 'Поднять ' : 'Опустить ') + name
        return btn(by < 0 ? '↑' : '↓', () => move(by), {
          title, 'aria-label': title, disabled: index + by < 0 || index + by >= list.length,
        })
      })
    }
    function preview(variant) {
      const px = phone.value ? 390 : 1024
      const zoom = actualSize.value || !width.value ? 1 : Math.min(1, (width.value - 2) / px)
      return h('section', { class: 'fe-preview', 'aria-label': 'Предпросмотр подвала' }, [
        h('div', { class: 'fe-row' }, [
          h('h2', null, 'Предпросмотр'),
          h('div', { class: 'fe-actions' }, [
            ...['Компьютер', 'Телефон'].map((title, i) =>
              btn(title, () => { phone.value = !!i; actualSize.value = false }, { 'aria-pressed': phone.value === !!i })),
            width.value > 0 && width.value < px && btn('1:1', () => { actualSize.value = !actualSize.value }, {
              'aria-pressed': actualSize.value, 'aria-label': 'Показать в натуральную величину',
              title: 'Показать в натуральную величину',
            }),
          ]),
        ]),
        h('div', { class: 'fe-window', ref: observe, tabindex: 0 }, [
          h('div', { inert: true, style: { width: px + 'px', zoom, containerType: 'inline-size' } }, [
            renderFooter({ ...variant, enabled: true }, true),
          ]),
        ]),
        !variant.enabled && note('Этот вариант выключен. На сайте подвал скрыт.'),
        !variant.blocks.some(item => item.enabled) && note('Выберите хотя бы один блок для показа.'),
      ])
    }
    function design(variant) {
      return h('section', { id: 'fe-design' }, [
        h('h2', null, 'Внешний вид'),
        h('div', { class: 'fe-line' }, [
          label('Колонки', h('select', { value: variant.columns, onChange: e => { variant.columns = +e.target.value } },
            [1, 2, 3, 4].map(n => h('option', { value: n }, String(n))))),
          label('Отступ, пикс.', h('div', { class: 'fe-spacing' }, [
            h('input', { type: 'range', min: 8, max: 64, value: variant.padding,
              onInput: e => { variant.padding = +e.target.value } }),
            h('output', null, String(variant.padding)),
          ])),
        ]),
        h('div', { class: 'fe-colors' }, Object.entries({ background: 'Фон', color: 'Текст', linkColor: 'Ссылки' })
          .map(([key, text]) => h('div', { key }, [
            label(text, h('input', { type: 'color', value: /^#[\da-f]{6}$/i.test(variant[key]) ? variant[key] : '#000000',
              onInput: e => { variant[key] = e.target.value } })),
            h('input', { type: 'text', 'aria-label': text + ' в HEX', value: variant[key], maxlength: 7,
              onInput: e => { variant[key] = e.target.value } }),
          ]))),
      ])
    }
    function linksEditor({ type, links }) {
      return h('div', { class: 'fe-links' }, [
        h('h3', null, 'Ссылки'),
        ...links.map((link, i) => h('div', { class: 'fe-link', key: i }, [
          h('div', { class: 'fe-row' }, [
            h('span', null, 'Ссылка №' + (i + 1)),
            h('div', { class: 'fe-actions' }, [
              ...moveButtons(links, i, 'ссылку №' + (i + 1)),
              btn('Удалить', () => links.splice(i, 1), { class: 'fe-btn fe-danger' }),
            ]),
          ]),
          label('Название ссылки', input(link, 'label', 'Текст ссылки', 120)),
          label('Адрес ссылки', input(link, 'url', 'https://, /путь, mailto: или tel:')),
          type === 'social' && label('Адрес иконки', input(link, 'icon', 'https:// или /путь к картинке')),
        ])),
        links.length < 20 ? btn('+ Добавить ссылку', () => { links.push({ label: '', url: '', icon: '' }) })
          : note('В блоке может быть до 20 ссылок.'),
      ])
    }
    function blockEditor(item, i) {
      const key = item.type
      const title = footerBlocks[key]
      const expanded = open.value === key
      const custom = key === 'custom'
      return h('section', { class: 'fe-block', key, id: 'fe-' + key }, [
        h('div', { class: 'fe-blockhead' }, [
          toggle(item, '', 'Показывать блок «' + title + '»'),
          btn(title, () => { open.value = expanded ? '' : key }, {
            'aria-expanded': expanded, class: 'fe-expand',
          }),
          ...moveButtons(active().blocks, i, 'блок «' + title + '»'),
        ]),
        expanded && h('div', { class: 'fe-fields' }, [
          i > 0 && h('label', { class: 'fe-toggle' }, [
            h('input', { type: 'checkbox', checked: !!item.join,
              onChange: e => { item.join = e.target.checked } }),
            'В одной колонке с предыдущим блоком',
          ]),
          label('Заголовок', input(item, 'title', 'Можно оставить пустым', 120)),
          label(custom ? 'HTML' : 'Текст', h('textarea', { value: item.text, maxlength: 15000, rows: custom ? 7 : 3,
            onInput: e => { item.text = e.target.value } })),
          custom && note('Используйте базовые теги HTML без скриптов. Для виджетов откройте «Скрипты сайта».'),
          (custom || key === 'logo') && [
            label('Адрес изображения', input(item, 'image', 'https:// или /путь к картинке')),
            key === 'logo' && note('Оставьте поле пустым, чтобы использовать логотип школы.'),
            label('Ссылка с изображения', input(item, 'url', 'https:// или /путь на сайте')),
          ],
          linksEditor(item),
        ]),
      ])
    }
    function content(variant) {
      return h('fieldset', { class: 'fe-content', disabled: saving.value }, [
        h('div', { class: 'fe-tabs', role: 'group', 'aria-label': 'Варианты подвала' },
          Object.entries(footerVariants).map(([key, text]) => btn(text, () => {
            selected.value = key
            open.value = ''
          }, { 'aria-pressed': selected.value === key }))),
        h('div', { class: 'fe-row' }, [
          toggle(variant, 'Показывать подвал'),
          h('select', { 'aria-label': 'Скопировать из варианта', value: '', onChange: copy }, [
            h('option', { value: '', disabled: true }, 'Скопировать из…'),
            ...Object.entries(footerVariants).filter(([key]) => key !== selected.value)
              .map(([key, text]) => h('option', { value: key }, text)),
          ]),
        ]),
        h('div', { class: 'fe-layout' }, [
          preview(variant),
          h('div', { class: 'fe-settings', key: selected.value }, [
            design(variant),
            h('h2', null, 'Блоки подвала'),
            note('Нажмите на название, чтобы изменить содержимое. Стрелки меняют порядок блоков.'),
            ...variant.blocks.map(blockEditor),
          ]),
        ]),
      ])
    }
    return () => h('div', { class: 'footer-editor' }, [
      h('header', { class: 'fe-header' }, [
        h('div', { class: 'fe-row' }, [
          h('div', null, [h('h1', null, 'Оформление сайта'), note(location.hostname)]),
          model.value && h('div', { class: 'fe-actions' }, [
            h('span', { class: 'fe-note', role: 'status' }, dirty.value ? 'Есть изменения' : status.value),
            btn(saving.value ? 'Сохранение…' : 'Сохранить', save,
              { class: 'fe-btn fe-primary', disabled: saving.value || !dirty.value }),
          ]),
        ]),
        error.value && h('p', { class: 'fe-danger', role: 'alert' }, error.value),
      ]),
      h('nav', { class: 'fe-nav', 'aria-label': 'Оформление сайта' }, [
        h('span', { 'aria-current': 'page' }, 'Подвал сайта'),
        h('a', { href: '/lms/settings/scripts' }, 'Скрипты сайта'),
      ]),
      model.value ? content(active()) : h('div', { class: 'fe-content' }, error.value
        ? [btn('Повторить загрузку', load)] : 'Загрузка оформления…'),
    ])
  },
}

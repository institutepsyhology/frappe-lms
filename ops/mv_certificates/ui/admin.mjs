// Administrative forms share the registry's Vue runtime and authenticated Frappe transport.
function mvAdmin(state, reload) {
  const modal = ref(null)
  const notice = ref('')
  const fields = { name_block: 'ФИО', date_block: 'Дата', number_block: 'Номер' }
  const defaultPattern = '{0000}'
  const post = (method, args) => request('lms.lms.mv_certificates.' + method, args)
  let timer, noticeTimer, loadedAt = Date.now()

  function reset() {
    clearTimeout(timer)
    modal.value = null
    if (!state.value) loadedAt = Date.now()
  }

  function close() {
    if (!modal.value?.saving) reset()
  }

  function create(tab) {
    const templates = tab === 'templates'
    const text = templates ? 'Добавить шаблон' : 'Выдать сертификат'
    return node('button', { type: 'button', class: 'mvr-btn mva-primary', 'aria-label': text,
      onClick: () => templates ? template() : issue() }, [icon('M12 5v14M5 12h14'), text])
  }

  function issue(row) {
    const now = Date.parse(state.value.server_time.replace(' ', 'T') + 'Z') + Date.now() - loadedAt
    modal.value = {
      kind: 'issue', row, query: '', hits: [], choose: !row, student: null,
      data: {
        template: row?.template || '', number: row?.number_override || '',
        issued_at: row ? row.issued_at : new Date(now).toISOString().slice(0, 19).replace('T', ' '),
        ...(row ? { id: row.id, modified: row.modified } : {}),
      },
    }
  }

  function findStudent(m, query) {
    clearTimeout(timer)
    m.query = query
    m.error = ''
    m.hits = []
    m.searched = false
    const q = query.trim()
    m.searching = q.length >= 2 || /^\d+$/.test(q)
    if (!m.searching) return
    timer = setTimeout(async () => {
      if (m !== modal.value || query !== m.query || !m.choose) return
      try {
        const hits = await post('search_students', { query: q })
        if (m !== modal.value || query !== m.query) return
        if (!Array.isArray(hits)) throw new Error()
        m.hits = hits
        m.searched = true
      } catch {
        if (m === modal.value && query === m.query) m.error = 'Не удалось выполнить поиск. Уточните запрос.'
      } finally {
        if (query === m.query) m.searching = false
      }
    }, 350)
  }

  function smallButton(text, action, extra = '', disabled = false) {
    return node('button', { type: 'button', class: 'mvr-btn ' + extra, onClick: action, disabled }, text)
  }

  function field(label, input) {
    return node('label', { class: 'mva-field' }, [node('span', null, label), input])
  }

  function input(label, value, change, attrs = {}) {
    return field(label, node('input', {
      type: 'text', value, autocomplete: 'off', 'aria-label': label,
      onInput: e => change(e.target.value), ...attrs,
    }))
  }

  function selectOne(label, model, key, options) {
    return field(label, node('select', {
      value: model[key], 'aria-label': label, required: true, onChange: e => { model[key] = e.target.value },
    }, options.map(([value, text]) => node('option', { value, key: value }, text))))
  }

  function studentName(record) {
    return [record.label || record.recipient, record.contact_id ? 'ID ' + record.contact_id : '']
      .filter(Boolean).join(' · ') || 'Ученик'
  }

  function chooseStudent(m) {
    if (!m.choose) {
      return field('Ученик', node('div', { class: 'mva-picked' }, [
        node('span', null, studentName(m.student || m.row)),
        smallButton('Сменить', () => { m.choose = true; findStudent(m, '') }),
      ]))
    }
    return node('div', { class: 'mva-search' }, [
      input('Ученик', m.query, q => findStudent(m, q), {
        placeholder: 'ФИО, полный адрес почты или ID контакта', autofocus: true, maxlength: 140,
      }),
      m.searching && node('small', { role: 'status' }, 'Поиск…'),
      m.searched && !m.hits.length && node('small', { role: 'status' }, 'Совпадений нет. Уточните запрос.'),
      m.hits.length > 0 && node('div', { class: 'mva-results' }, m.hits.map(hit =>
        node('button', { type: 'button', key: hit.member, onClick: () => {
          m.student = hit
          m.data.member = hit.member
          m.choose = false
          m.error = ''
          m.hits = []
        } }, [node('strong', null, studentName(hit)), node('small', null, hit.member)]))),
      (m.student || m.row) && smallButton('Оставить выбранного ученика', () => { m.choose = false }),
    ])
  }

  function issueFields(m) {
    const list = state.value.templates
    const chosen = list.find(t => t.id === m.data.template)
    const numbered = chosen?.fields.includes('Номер')
    const current = m.row?.template === chosen?.id && !m.row?.number_override ? m.row?.number : ''
    const pattern = chosen?.number_pattern || defaultPattern
    return [
      chooseStudent(m),
      selectOne('Шаблон', m.data, 'template', [['', 'Выберите шаблон'],
        ...list.map(t => [t.id, '№' + t.id + ' · ' + t.title])]),
      input('Дата и время выдачи по Москве', m.data.issued_at.replace(' ', 'T'), value => {
        m.data.issued_at = value.replace('T', ' ') + (value.length === 16 ? ':00' : '')
      }, { type: 'datetime-local', step: 1, required: true }),
      input('Номер сертификата', m.data.number, value => { m.data.number = value },
        { maxlength: 140, placeholder: current || 'Автоматически' }),
      chosen && node('small', { style: { overflowWrap: 'anywhere' } }, numbered
        ? 'Оставьте поле пустым, и номер подставится автоматически по шаблону «' + pattern + '». Можно указать свой номер.'
        : 'В этом шаблоне номер не выводится на бланк. Выдача учитывается в общей нумерации МВ.'),
      node('div', { class: 'mva-note' }, m.row && m.student
        ? 'После сохранения сертификат будет доступен выбранному ученику. У прежнего получателя он исчезнет.'
        : 'При открытии PDF система подставит ФИО из профиля ученика и указанную здесь дату выдачи.'),
    ]
  }

  function fillBlocks(m) {
    const w = m.data.design_width
    const base = { visible: true, color: '000000', font: 'arial', size: 14, align: 'left' }
    const defaults = {
      name_block: { ...base, size: 20, align: 'center', pattern: '{last_name} {name} {middle_name}',
        x: w / 2, y: m.height * .45, max_width: w * .75 },
      date_block: { ...base, format: '%d.%m.%Y', x: w * .7, y: m.height * .8, max_width: w * .22 },
      number_block: { ...base, pattern: defaultPattern, visible: false, x: w * .12, y: m.height * .8, max_width: w * .28 },
    }
    for (const key of Object.keys(fields)) m.data[key] = { ...defaults[key], ...m.data[key] }
    // Keep any existing literal prefix separate from the editable numbering pattern.
    if (!m.data.number_block.pattern) m.data.number_block.pattern = defaultPattern
  }

  async function template(row) {
    modal.value = { kind: 'template', row, loading: !!row, height: 458, active: 'name_block',
      data: { title: '', design_width: 648 }, image: '' }
    const m = modal.value
    if (!row) {
      fillBlocks(m)
      return
    }
    try {
      const response = await fetch(registryApi + 'template_detail?template=' + row.id, {
        cache: 'no-store', credentials: 'same-origin', headers: { Accept: 'application/json' },
      })
      if (!response.ok) throw new Error()
      const { message } = await response.json()
      if (modal.value !== m) return
      const { artwork, count, ...data } = message
      if (!artwork || data.id !== row.id) throw new Error()
      m.data = data
      m.count = count
      fillBlocks(m)
      await imageSource(m, 'data:image/jpeg;base64,' + artwork, false)
    } catch {
      m.error = 'Не удалось открыть шаблон. Закройте редактор и повторите попытку.'
      m.failed = true
    } finally {
      m.loading = false
    }
  }

  async function imageSource(m, src, replace) {
    const img = new Image()
    img.src = src
    await img.decode()
    const w = img.naturalWidth
    const h = img.naturalHeight
    if (!w || !h || w * h > 16000000 || Math.max(w, h) > 10000) throw new Error()
    const height = m.data.design_width * h / w
    for (const key of Object.keys(fields)) {
      const block = m.data[key]
      if (replace || !block.visible && !m.image && !m.data.id)
        block.y = Math.round(block.y / m.height * height * 100) / 100
      else if (!block.visible && block.y > height) block.y = height * .75
    }
    m.height = height
    m.image = src
    if (replace) m.data.artwork = src.split(',')[1]
  }

  async function upload(m, file) {
    if (!file || m.reading) return
    m.error = ''
    m.reading = true
    try {
      if (file.size > 6 * 1024 * 1024 || !['image/jpeg', 'image/png'].includes(file.type)) throw new Error()
      const src = await new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(reader.result)
        reader.onerror = reject
        reader.readAsDataURL(file)
      })
      await imageSource(m, src, true)
    } catch {
      m.error = 'Выберите JPEG или PNG до 6 МБ и 16 мегапикселей.'
    } finally {
      m.reading = false
    }
  }

  function patternError(pattern) {
    if (!pattern || pattern.length > 100) return 'Введите шаблон номера длиной до 100 символов.'
    if (!/^(?:[A-Za-zА-Яа-яЁё0-9 –—-]|\{(?:day|month|year|0{1,20})\})+$/u.test(pattern))
      return 'Допустимы латиница, кириллица, цифры, пробелы, дефис, тире и теги даты и номера.'
    if (pattern.match(/\{0{1,20}\}/g)?.length !== 1)
      return 'Добавьте один тег номера из 1–20 нулей в фигурных скобках, например {0000}.'
    return ''
  }

  function numberSample(block) {
    if (patternError(block.pattern)) return ''
    const date = { day: '03', month: '02', year: '2001' }
    return (block.prefix || '') + block.pattern.trim().replace(/\{(day|month|year|0{1,20})\}/g,
      (_, tag) => date[tag] ?? '1'.padStart(tag.length, '0'))
  }

  function numberFields(m, block) {
    const error = patternError(block.pattern)
    return node('div', { class: 'mva-field' }, [
      input('Шаблон номера сертификата', block.pattern, value => {
        block.pattern = value
        m.error = ''
      }, { maxlength: 100, required: true, 'aria-invalid': !!error, 'aria-describedby': 'mva-number-sample' }),
      node('small', null, 'Счётчик общий для МВ. Вставьте один тег номера из 1–20 нулей, например {0000}. Для даты выдачи используйте {day}, {month}, {year}.'),
      node('small', { id: 'mva-number-sample', role: 'status', style: { overflowWrap: 'anywhere' } },
        error || ['Пример для 03.02.2001 и номера 1 — ', node('strong', null, numberSample(block))]),
    ])
  }

  function sample(key, b) {
    if (key === 'date_block') return b.format.replace('%d', '03').replace('%m', '02').replace('%Y', '2001')
    if (key === 'number_block') return numberSample(b)
    return b.pattern.replace('{name}', 'Иван').replace('{last_name}', 'Иванов').replace('{middle_name}', 'Иванович')
  }

  function preview(m) {
    const width = m.data.design_width
    if (!m.image) return node('div', { class: 'mva-placeholder' }, [
      icon('M3 4h18v16H3zM3 16l6-6 5 5 3-3 4 4M15 8h1'),
      'Загрузите чистый бланк без данных ученика',
    ])
    return node('div', {
      class: 'mva-preview', title: 'Нажмите на бланк, чтобы переместить выбранное поле',
      onClick: e => {
        const b = m.data[m.active]
        const rect = e.currentTarget.getBoundingClientRect()
        b.visible = true
        b.x = Math.round((e.clientX - rect.left) * width / rect.width * 100) / 100
        b.y = Math.round((e.clientY - rect.top) * m.height / rect.height * 100) / 100
      },
    }, [
      node('img', { src: m.image, alt: 'Фон сертификата', draggable: false }),
      ...Object.keys(fields).filter(k => m.data[k].visible).map(key => {
        const b = m.data[key]
        const anchor = { left: 0, center: -50, right: -100 }[b.align]
        const bold = b.font === 'timesbd'
        const text = sample(key, b)
        const size = Math.min(b.size * (bold ? .9 : .94), b.max_width / Math.max(1, text.length * .59))
        return node('span', { key, class: key === m.active ? 'selected' : '', style: {
          left: b.x / width * 100 + '%', top: b.y / m.height * 100 + '%',
          transform: 'translate(' + anchor + '%, -50%)', color: '#' + b.color,
          fontFamily: bold ? 'Georgia, serif' : 'Arial, sans-serif', fontWeight: bold ? 'bold' : 'normal',
          fontSize: size / width * 100 + 'cqw',
        } }, text)
      }),
    ])
  }

  function blockFields(m) {
    const b = m.data[m.active]
    function measure(key, label, max, min = 0) {
      return input(label, b[key], v => { b[key] = v === '' ? '' : Number(v) },
        { type: 'number', min, max, step: 'any', required: true })
    }
    const formats = {
      name_block: () => selectOne('Порядок имени', b, 'pattern', [
        ['{last_name} {name} {middle_name}', 'Фамилия Имя Отчество'],
        ['{name} {middle_name} {last_name}', 'Имя Отчество Фамилия'],
        ['{name} {last_name}', 'Имя Фамилия'], ['{last_name} {name}', 'Фамилия Имя'],
        ['{name} {middle_name}', 'Имя Отчество'], ['{name}', 'Имя'],
      ]),
      date_block: () => selectOne('Формат даты', b, 'format', [
        ['%d.%m.%Y', '03.02.2001'], ['%d/%m/%Y', '03/02/2001'],
        ['%d-%m-%Y', '03-02-2001'], ['%Y-%m-%d', '2001-02-03'],
      ]),
      number_block: () => numberFields(m, b),
    }
    return node('div', { class: 'mva-block', key: m.active }, [
      node('div', { class: 'mva-tabs' }, Object.entries(fields).map(([key, name]) =>
        node('button', { type: 'button', 'aria-pressed': key === m.active, onClick: () => { m.active = key } }, name))),
      node('label', { class: 'mva-toggle' }, [
        node('input', { type: 'checkbox', checked: b.visible, onChange: e => { b.visible = e.target.checked } }),
        'Показывать на бланке',
      ]),
      ...(b.visible ? [
        formats[m.active](),
        node('div', { class: 'mva-grid' }, [
          measure('x', 'По горизонтали', m.data.design_width), measure('y', 'По вертикали', m.height),
          measure('max_width', 'Ширина поля', m.data.design_width, 1), measure('size', 'Размер шрифта', 240, 1),
          selectOne('Шрифт', b, 'font', [['arial', 'Sans'], ['timesbd', 'Serif Bold']]),
          input('Цвет текста', '#' + b.color, v => { b.color = v.slice(1) }, { type: 'color' }),
        ]),
        selectOne('Выравнивание', b, 'align', [['left', 'Слева'], ['center', 'По центру'], ['right', 'Справа']]),
      ] : []),
    ])
  }

  function templateFields(m) {
    return [
      input('Название шаблона', m.data.title, value => { m.data.title = value },
        { required: true, maxlength: 140, placeholder: 'Название курса или программы' }),
      node('div', { class: 'mva-workspace' }, [
        node('div', { class: 'mva-art' }, [
          field('Фон бланка · JPEG или PNG до 6 МБ', node('input', {
            type: 'file', accept: 'image/jpeg,image/png', disabled: m.reading,
            onChange: e => { const file = e.target.files[0]; e.target.value = ''; upload(m, file) },
          })),
          preview(m),
          m.image && node('small', null, 'Выберите поле и нажмите на бланк, чтобы переместить его. Расположение в предпросмотре приблизительное.'),
        ]),
        blockFields(m),
      ]),
    ]
  }

  function deletion(m) {
    return [
      node('strong', null, studentName(m.row)), node('p', null, m.row.title),
      node('p', null, 'Дата выдачи ' + issueDate(m.row) + (m.row.number ? ' · № ' + m.row.number : '')),
      node('div', { class: 'mva-note' }, 'Сертификат исчезнет из кабинета ученика. Ссылка на PDF перестанет работать. Шаблон и другие выдачи сохранятся.'),
    ]
  }

  async function save(m) {
    if (m.saving || m.reading || m.loading || m.failed) return
    const template = m.kind === 'template'
    if (!m.remove && !template && m.choose) { m.error = 'Выберите ученика из списка.'; return }
    const error = template && patternError(m.data.number_block.pattern)
    if (error) {
      m.active = 'number_block'
      m.error = error
      return
    }
    if (template && !m.image) { m.error = 'Загрузите фон сертификата.'; return }
    m.error = ''
    m.saving = true
    try {
      const result = m.remove
        ? await post('delete_issue', { issue: m.row.id, modified: m.row.modified })
        : await post(template ? 'save_template' : 'save_issue', { payload: JSON.stringify(m.data) })
      if (modal.value !== m) return
      if (!numeric(result?.id)) throw new Error()
      notice.value = m.remove ? 'Сертификат удалён' : template ? 'Шаблон сохранён'
        : m.row ? 'Изменения сохранены' : 'Сертификат выдан'
      clearTimeout(noticeTimer)
      noticeTimer = setTimeout(() => { notice.value = '' }, 4000)
      modal.value = null
      reload()
    } catch (error) {
      const text = error?.messages?.[0] || error?.message || ''
      m.error = typeof text === 'string' && /^[А-ЯЁ][^<>]{0,200}$/u.test(text)
        ? text : 'Не удалось сохранить изменения. Проверьте поля и актуальность записи.'
    } finally {
      m.saving = false
    }
  }

  function render() {
    const m = modal.value
    if (!m) return notice.value && node('div', { class: 'mva-notice', role: 'status' }, notice.value)
    const isTemplate = m.kind === 'template'
    const title = m.remove ? 'Удалить сертификат?' : isTemplate
      ? m.row ? 'Редактировать шаблон' : 'Добавить шаблон'
      : m.row ? 'Редактировать сертификат' : 'Выдать сертификат'
    const submit = m.remove ? 'Удалить сертификат' : m.row ? 'Сохранить' : isTemplate ? 'Добавить' : 'Выдать'
    return node('dialog', {
      class: 'mva-dialog' + (isTemplate ? ' mva-wide' : ''), 'aria-label': title,
      onVnodeMounted: vnode => vnode.el.showModal(),
      onCancel: e => { e.preventDefault(); close() },
    }, [node('form', { onSubmit: e => { e.preventDefault(); save(m) } }, [
      node('div', { class: 'mva-title' }, [
        node('h2', null, title), control('Закрыть', [icon('M6 6l12 12M18 6 6 18')], close, m.saving),
      ]),
      node('div', { class: 'mva-body', inert: m.saving ? '' : null, key: m.remove ? 'confirm' : 'edit' },
        m.loading ? ['Загрузка шаблона…'] : m.failed ? [] : m.remove ? deletion(m)
          : isTemplate ? templateFields(m) : issueFields(m)),
      m.error && node('p', { role: 'alert', class: 'mva-error' }, m.error),
      node('div', { class: 'mva-footer' }, [
        isTemplate && m.count > 0 && node('small', { class: 'mva-impact' },
          'Новые настройки применятся ко всем выдачам по шаблону (' + m.count + ').'),
        m.row && !isTemplate && !m.remove && smallButton('Удалить', () => {
          m.error = ''
          m.remove = true
        }, 'mva-delete', m.saving),
        smallButton('Отмена', () => {
          if (m.remove) { m.remove = false; m.error = '' } else close()
        }, '', m.saving),
        !m.failed && node('button', {
          type: 'submit', class: 'mvr-btn ' + (m.remove ? 'mva-danger' : 'mva-primary'),
          disabled: !!(m.loading || m.saving || m.reading),
        }, m.saving ? 'Сохранение…' : submit),
      ]),
    ])])
  }
  return { issue, template, render, reset, create }
}

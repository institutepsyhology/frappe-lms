// Included inside the existing mvAdmin closure. Print overrides are loaded
// only for the selected issue. Never send creation or staff identity fields.
function issue(row) {
  modal.value = {
    kind: 'issue', row, query: '', hits: [], choose: !row, student: null,
    data: {
      template: row?.template || '', number: row?.number_override || '',
      name_override: '', date_override: '',
      ...(row ? { id: row.id, modified: row.modified } : {}),
    },
  }
  if (row && (row.has_name_override !== false || row.has_date_override !== false))
    return loadOverrides(modal.value)
}

function nameLines(value) {
  return value.split(/\\n|\r\n?|\n/).map(line => line.trim()).filter(Boolean)
}

function issuePayload(m) {
  return { ...m.data, name_override: nameLines(m.data.name_override).join('\\n') }
}

function printError(m) {
  const name = issuePayload(m).name_override
  if (name.length > 140 || nameLines(name).length > 4)
    return 'Для ФИО доступны четыре строки и 140 символов, включая переносы.'
  if (m.data.name_override.trim() && !name)
    return 'Введите ФИО или очистите поле, чтобы использовать данные из профиля.'
  if (/\d{1,2}:\d{2}/.test(m.data.date_override))
    return 'Укажите дату на сертификате без времени.'
  return ''
}

function issueFields(m) {
  const list = state.value.templates
  const chosen = list.find(t => t.id === m.data.template)
  const current = m.row?.template === chosen?.id && !m.row?.number_override ? m.row?.number : ''
  const hidden = chosen && Object.values(fields).filter(key => !chosen.fields.includes(key))
  const lines = nameLines(m.data.name_override)
  return [
    m.row && node('div', { class: 'mvd-stamp' }, [
      node('span', null, ['Дата создания ', creationStamp(m.row)]),
      node('span', null, originLabel(m.row)),
    ]),
    chooseStudent(m),
    selectOne('Шаблон', m.data, 'template', [['', 'Выберите шаблон'],
      ...list.map(t => [t.id, '№' + t.id + ' · ' + t.title])]),
    m.row && m.student && node('div', { class: 'mva-note' },
      'После сохранения сертификат будет доступен только выбранному ученику. Проверьте ФИО на сертификате.'),
    node('div', { class: 'mvd-print' }, [
      node('strong', null, 'Данные на сертификате'),
      node('small', null, 'Заполняйте только те поля, которые нужно изменить. Очистите поле для автоматической подстановки.'),
      hidden?.length > 0 && node('small', { class: 'mva-note', role: 'status' }, [
        'Шаблон скрывает ', hidden.map(key => '«' + key + '»').join(', '),
        '. Значения сохранятся, но на бланке их не будет.',
      ]),
      field('ФИО на сертификате', node('textarea', {
        value: m.data.name_override, rows: 2, maxlength: 140, autocomplete: 'off',
        placeholder: 'ФИО из профиля ученика', 'aria-label': 'ФИО на сертификате',
        'aria-describedby': 'mvd-name-hint', onInput: e => { m.data.name_override = e.target.value },
      })),
      node('small', { id: 'mvd-name-hint' }, [
        'Для новой строки нажмите Enter или введите ', node('code', null, '\\n'),
        '. Например, ', node('code', null, 'Анна Иванова\\nAnna Ivanova'),
        '. Введённое ФИО печатается без склонения. До четырёх строк.',
      ]),
      lines.length > 0 && chosen?.fields.includes('ФИО') && node('div', {
        class: 'mvd-name-preview', 'aria-label': 'Строки ФИО',
      }, lines.slice(0, 4).map(line => node('div', null, line))),
      node('div', { class: 'mva-grid' }, [
        node('div', null, [
          input('Дата на сертификате', m.data.date_override, value => { m.data.date_override = value },
            { maxlength: 140, placeholder: m.row ? issueDate(m.row) : 'ДД.ММ.ГГГГ', 'aria-describedby': 'mvd-date-hint' }),
          node('small', { id: 'mvd-date-hint' }, 'Без времени. Если пусто, используется дата выдачи.'),
        ]),
        node('div', null, [
          input('Номер на сертификате', m.data.number, value => { m.data.number = value },
            { maxlength: 140, placeholder: current || 'Автоматически', 'aria-describedby': 'mvd-number-hint' }),
          node('small', { id: 'mvd-number-hint' }, chosen?.number_pattern
            ? 'Если пусто, номер по шаблону «' + chosen.number_pattern + '».'
            : 'Если пусто, номер назначается автоматически.'),
        ]),
      ]),
    ]),
    !m.row && node('small', null,
      'При выдаче сохранятся текущая дата создания и сотрудник, который выдал сертификат.'),
  ]
}

function sameUsage(a, b) {
  return a.kind === b.kind && a.id === b.id
}

function templatePayload(m) {
  return { ...m.data, usage: m.usage.map(({ kind, id }) => ({ kind, id })) }
}

function findUsage(m, query) {
  clearTimeout(timer)
  m.usageQuery = query
  m.usageMatches = []
  m.usageError = ''
  const q = query.trim()
  m.looking = q.length >= 2 || numeric(q)
  const version = m.usageVersion = (m.usageVersion || 0) + 1
  const current = () => m === modal.value && m.usageVersion === version
  if (!m.looking) return
  timer = setTimeout(async () => {
    if (!current()) return
    try {
      const hits = await post('search_usage', { query: q })
      if (!current()) return
      if (!Array.isArray(hits)) throw new Error()
      m.usageMatches = hits
    } catch {
      if (current()) m.usageError = 'Поиск не удался. Уточните запрос или повторите попытку.'
    } finally {
      if (current()) m.looking = false
    }
  }, 300)
}

function usageEditor(m) {
  const query = m.usageQuery || ''
  const results = m.usageMatches || []
  const full = m.usage.length >= 200
  return node('section', { class: 'mvd-mapping', 'aria-label': 'Использование шаблона' }, [
    node('strong', null, 'Курсы и уроки' + (m.usage.length ? ' (' + m.usage.length + ')' : '')),
    node('small', null, 'Выберите, где используется этот шаблон. Привязка не запускает автоматическую выдачу.'),
    m.usage.length > 0 && node('div', { class: 'mvd-selected' }, m.usage.map(entry =>
      node('div', { key: entry.kind + '-' + entry.id }, [
        node('span', null, [usageLink(entry)]),
        control('Убрать привязку — ' + usageLabel(entry), 'Убрать', () => {
          m.usage = m.usage.filter(item => !sameUsage(item, entry))
        }),
      ]))),
    full ? node('small', { role: 'status' }, 'Выбрано 200 привязок. Уберите одну, чтобы добавить другую.')
      : input('Найти курс или урок', query, value => findUsage(m, value), {
        type: 'search', maxlength: 140, placeholder: 'Название от двух символов или номер',
        onKeydown: event => { if (event.key === 'Enter') event.preventDefault() },
      }),
    !full && (query.trim().length >= 2 || numeric(query.trim())) && (m.looking || m.usageError || !results.length
      ? node('small', { role: 'status' }, m.looking ? 'Поиск…' : m.usageError || 'Ничего не найдено. Уточните запрос.')
      : node('div', { class: 'mva-results' }, results.map(hit => {
        const selected = m.usage.some(entry => sameUsage(entry, hit))
        return node('button', {
          type: 'button', key: hit.kind + '-' + hit.id, disabled: selected,
          onClick: () => {
            if (m.usage.length < 200 && !m.usage.some(entry => sameUsage(entry, hit))) m.usage.push(hit)
          },
        }, [node('span', null, usageLabel(hit)), node('small', null, selected ? 'Добавлено' : 'Добавить')])
      }))),
  ])
}

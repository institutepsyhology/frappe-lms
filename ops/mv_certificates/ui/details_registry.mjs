// Administrative metadata comes only from the staff branch of registry().
function detailsLink(url, label, hint) {
  return node('a', {
    class: 'mvd-link', href: url, target: '_blank', rel: 'noopener noreferrer', title: hint,
    'aria-label': hint + ' — ' + label,
  }, label)
}

function recipientLink(item) {
  const label = item.recipient || (item.contact_id ? 'Контакт №' + item.contact_id : 'Ученик')
  const route = item.contact_url
  if (!((numeric(item.contact_id) && route === '/lms/settings/contacts/' + item.contact_id) ||
        (numeric(item.id) && route === registryApi + 'open_contact?issue=' + item.id))) return label
  return detailsLink(item.contact_url, label, 'Открыть карточку контакта')
}

function originLabel(item) {
  if (item.issue_source === 'auto') return 'Выдан автоматически'
  if (item.issue_source === 'import') return 'Перенесён из АВО'
  return item.issued_by ? 'Сотрудник — ' + item.issued_by : 'Сотрудник не указан'
}

function creationStamp(item) {
  const stamp = item.created_at || item.issued_at
  const date = stamp.slice(0, 10)
  const text = date.split('-').reverse().join('.')
  const time = stamp.slice(11, 16)
  return node('time', {
    class: 'mvd-created', datetime: stamp.slice(0, 16).replace(' ', 'T'),
    title: 'Дата создания ' + text + (time ? ' ' + time + ' МСК' : ''),
  }, [node('span', null, text), time && node('small', null, time + ' МСК')])
}

function printedSummary(item) {
  const manual = [
    item.has_name_override && 'ФИО', item.has_date_override && 'дата', item.number_override && 'номер',
  ].filter(Boolean)
  return [
    node('small', null, [
      'Выдача №' + item.id, item.number && 'Номер ' + item.number,
      item.printed_date && 'Дата на сертификате ' + item.printed_date,
    ].filter(Boolean).join(' · ')),
    node('small', null, originLabel(item)),
    manual.length > 0 && node('small', { class: 'mvd-manual' }, 'Заполнено вручную — ' + manual.join(', ')),
  ]
}

function usageLabel(entry) {
  return (entry.kind === 'course' ? 'Курс' : 'Урок') +
    (entry.ref ? ' №' + entry.ref : '') + ' «' + entry.title + '»' +
    (entry.kind === 'lesson' && entry.course_title ? ' · ' + entry.course_title : '')
}

function usageLink(entry) {
  if (typeof entry.url !== 'string' || !entry.url.startsWith('/lms/') || /[\\\s]/.test(entry.url))
    return usageLabel(entry)
  return detailsLink(entry.url, usageLabel(entry), entry.kind === 'course' ? 'Открыть курс' : 'Открыть урок')
}

function usageSummary(item) {
  const list = item.usage || []
  if (!list.length) return node('small', null, 'Курсы и уроки не указаны')
  const line = entry => node('div', { key: entry.kind + '-' + entry.id }, [usageLink(entry)])
  return node('div', { class: 'mvd-usage' }, [
    ...list.slice(0, 2).map(line),
    list.length > 2 && node('details', null, [
      node('summary', null, 'Все привязки (' + list.length + ')'), ...list.slice(2).map(line),
    ]),
  ])
}

// Keep the index in this component. Vue discards it with the previous
// identity and recalculates only when the selected tab or records change.
function detailsMatches(state, tab, design, search) {
  const index = computed(() => {
    const data = state.value
    const templates = tab.value === 'templates'
    const titles = new Map(data.templates?.map(t => [t.id, t.title]))
    return (templates ? data.templates : data.issues).map(item => {
      const parts = templates
        ? [item.title, item.id, ...item.fields, item.number_pattern, ...(item.usage || []).map(usageLabel)]
        : [item.title, issueDate(item)]
      if (!templates && data.mode === 'staff') parts.push(
        item.recipient, titles.get(item.template), item.number, item.printed_date,
        item.contact_id, '№' + item.id, originLabel(item),
        (item.created_at || item.issued_at).slice(0, 10).split('-').reverse().join('.'),
      )
      return normalized(parts.join(' '))
    })
  })
  return computed(() => {
    const data = state.value
    if (!data?.issues) return []
    const templates = tab.value === 'templates'
    const list = templates ? data.templates : data.issues
    const words = normalized(search.value).split(' ').filter(Boolean)
    const filter = !templates && design.value
    if (!words.length && !filter) return list
    const records = words.length ? index.value : null
    return list.filter((item, i) => (!filter || item.template === filter) &&
      (!records || words.every(word => records[i].includes(word))))
  })
}

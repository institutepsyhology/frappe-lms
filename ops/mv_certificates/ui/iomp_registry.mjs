// Included inside mvAdmin by the IOMP build. Do not cache private print fields.
async function loadOverrides(m) {
  m.loading = true
  try {
    const response = await fetch(registryApi + 'issue_detail?issue=' + m.row.id, {
      cache: 'no-store', credentials: 'same-origin', headers: { Accept: 'application/json' },
    })
    if (!response.ok) throw new Error()
    const { message } = await response.json()
    if (m !== modal.value) return
    if (message?.id !== m.row.id || message.modified !== m.row.modified ||
        typeof message.name_override !== 'string' || typeof message.date_override !== 'string')
      throw new Error()
    m.data.name_override = message.name_override
    m.data.date_override = message.date_override
  } catch {
    m.error = 'Не удалось получить актуальные данные выдачи. Обновите страницу и повторите попытку.'
    m.failed = true
  } finally {
    m.loading = false
  }
}

function overrideFields(m, chosen) {
  const changed = !!(m.row && m.student)
  const name = chosen?.fields.includes('ФИО')
  const date = chosen?.fields.includes('Дата')
  return [
    (name || m.row?.has_name_override) && input('ФИО на бланке', m.data.name_override,
      value => { m.data.name_override = value },
      { maxlength: 140, disabled: changed, placeholder: 'Из профиля ученика' }),
    changed && name && node('small', null, 'После смены ученика можно задать другое ФИО, повторно открыв выдачу.'),
    name && m.data.name_override && node('small', null, 'Это ФИО выводится дословно, без склонения и обновлений из профиля. Для переноса строки используйте \\n.'),
    (date || m.row?.has_date_override) && input('Дата на бланке', m.data.date_override,
      value => { m.data.date_override = value },
      { maxlength: 140, placeholder: 'Дата выдачи в формате шаблона' }),
    date && m.data.date_override && node('small', null, 'Этот текст не меняет дату выдачи или год в номере.'),
    ((!name && m.data.name_override) || (!date && m.data.date_override)) &&
      node('small', null, 'В шаблоне скрыты поля с ручными значениями. Эти значения сохранятся.'),
  ]
}

// Use the same sample and independent per-line fitting as the PDF renderer.
// Browsers without the server fonts use local fallbacks for the editor only.
let measureContext
function previewLines(m, key) {
  const b = m.data[key]
  const bold = b.font === 'timesbd'
  const family = bold ? '"DejaVu Serif", Georgia, serif' : '"DejaVu Sans", Arial, sans-serif'
  const anchor = { left: 0, center: -50, right: -100 }[b.align]
  const base = b.size * (bold ? .9 : .94)
  const stretch = bold ? (key === 'name_block' ? .84 : .81) : 1
  const gap = base * (b.pattern?.includes('\\n') ? .55 : .28)
  if (!measureContext && typeof document !== 'undefined')
    measureContext = document.createElement('canvas').getContext('2d')
  if (measureContext) measureContext.font = (bold ? 'bold ' : '') + '100px ' + family
  const lines = sample(key, b).split('\n').filter(Boolean).map(text => {
    const metrics = measureContext?.measureText(text)
    const width = metrics?.width / 100 || text.length * .59
    const height = (metrics?.actualBoundingBoxAscent + metrics?.actualBoundingBoxDescent) / 100 || .78
    const size = Math.min(base, b.max_width / (width * stretch), base / height)
    return { text, size, height: size * height }
  })
  const total = lines.reduce((sum, line) => sum + line.height, 0) + (lines.length - 1) * gap
  let top = b.y - total / 2
  return lines.map(({ text, size, height }, index) => {
    const center = top + height / 2
    top += height + gap
    return node('span', { key: index ? key + '-' + index : key, class: key === m.active ? 'selected' : '', style: {
      left: b.x / m.data.design_width * 100 + '%', top: center / m.height * 100 + '%',
      transform: 'translate(' + anchor + '%, -50%) scaleX(' + stretch + ')',
      transformOrigin: -anchor + '% 50%', color: '#' + b.color,
      fontFamily: family, fontWeight: bold ? 'bold' : 'normal', fontSize: size / m.data.design_width * 100 + 'cqw',
    } }, text)
  })
}

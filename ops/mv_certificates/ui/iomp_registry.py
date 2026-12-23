"""Apply IOMP-only changes to the branded MV registry source before hashing.

build_iomp verifies the exact MV release first. Keep all the changes here and in
the IOMP form helpers so updating the MV registry does not depend on this code.
"""

from pathlib import Path
from textwrap import indent


def adapt(script: str) -> str:
    def replace(before, after):
        nonlocal script
        if script.count(before) != 1:
            raise ValueError("Unexpected registry source near " + before[:60])
        script = script.replace(before, after)

    def section(start, end, updated):
        if script.count(start) != 1 or script.count(end) != 1:
            raise ValueError("Unexpected registry source near " + start)
        replace(script[script.index(start):script.index(end, script.index(start))], updated)

    # Keep private override values out of the list response. Load them only
    # inside an authenticated editor and only for rows that need them.
    replace("      staff && node('small', null, 'Выдача №'", """\
      staff && (item.has_name_override || item.has_date_override || item.number_override)
        && node('small', { style: { color: 'var(--mvr-accent)' } }, 'Вручную — ' + [
          item.has_name_override && 'ФИО', item.has_date_override && 'дата', item.number_override && 'номер',
        ].filter(Boolean).join(', ')),
      staff && node('small', null, 'Выдача №'""")
    replace("        template: row?.template", """\
        name_override: '', date_override: '',
        template: row?.template""")
    replace("    }\n  }\n\n  function findStudent", """\
    }
    if (row && (row.has_name_override !== false || row.has_date_override !== false))
      return loadOverrides(modal.value)
  }

  function findStudent""")
    replace("          m.student = hit", """\
          if (m.row || (m.student && m.student.member !== hit.member)) m.data.name_override = ''
          m.student = hit""")
    replace("      input('Номер сертификата'", """\
      ...overrideFields(m, chosen),
      input('Номер сертификата'""")
    replace("При открытии PDF система подставит ФИО из профиля ученика и указанную здесь дату выдачи.",
            "Если поля «ФИО на бланке» и «Дата на бланке» пусты, при открытии PDF подставятся актуальные ФИО из профиля и дата выдачи.")
    replace("m.loading ? ['Загрузка шаблона…']", "m.loading ? [isTemplate ? 'Загрузка шаблона…' : 'Загрузка выдачи…']")
    replace("m.row && !isTemplate && !m.remove && smallButton",
            "m.row && !isTemplate && !m.remove && !m.loading && !m.failed && smallButton")
    replace("' · № ' + m.row.number", "' · Номер ' + m.row.number")

    # A missing pattern on an existing design retains its historical fallback.
    # Only new designs get the school's most common number format.
    replace("number_block: { ...base, pattern: defaultPattern,",
            "number_block: { ...base, pattern: m.data.id ? defaultPattern : '№ {0000}-{year}',")
    replace("А-Яа-яЁё0-9 –—-", "А-Яа-яЁё0-9 №–—-")
    replace("цифры, пробелы, дефис", "цифры, знак №, пробелы, дефис")
    replace("name_block: { ...base, size: 20", "name_block: { ...base, decline: false, size: 20")
    replace("    // Keep any existing literal prefix", r"""    m.data.name_block.pattern = m.data.name_block.pattern.replace('\n', '\\n')
    // Keep any existing literal prefix""")
    replace("        ['{name} {middle_name} {last_name}'", r"""        ['{last_name}\\n{name} {middle_name}', 'Фамилия на первой строке, имя и отчество на второй'],
        ['{name} {middle_name} {last_name}'""")
    replace("        formats[m.active](),", """\
        formats[m.active](),
        m.active === 'name_block' && node('label', { class: 'mva-toggle' }, [
          node('input', { type: 'checkbox', checked: b.decline, 'aria-label': 'Склонять ФИО',
            onChange: e => { b.decline = e.target.checked } }),
          'Склонять ФИО в дательном падеже (кому?)',
        ]),""")
    section("    return b.pattern.replace('{name}'", "  function preview(m)", r"""    const parts = b.decline
      ? { name: 'Ивану', last_name: 'Иванову', middle_name: 'Ивановичу' }
      : { name: 'Иван', last_name: 'Иванов', middle_name: 'Иванович' }
    return b.pattern.replace('\\n', '\n').replace(/\{(\w+)\}/g, (_, key) => parts[key])
  }

""")
    section("      ...Object.keys(fields).filter(k => m.data[k].visible)", "  function blockFields(m)", """\
      ...Object.keys(fields).filter(k => m.data[k].visible).flatMap(key => previewLines(m, key)),
    ])
  }

""")
    helpers = Path(__file__).with_suffix(".mjs").read_text(encoding="utf-8")
    replace("  function issueFields(m) {", indent(helpers, "  ") + "\n  function issueFields(m) {")

    # 6,594 awards at launch. Index once per tab / response on the first
    # search. Never retain records in module globals across account changes.
    section("    const matches = computed(() => {", "    function filters(data, templates, staff)", """\
    const searchIndex = computed(() => {
      const data = state.value
      const templates = tab.value === 'templates'
      const titles = new Map(data.templates?.map(t => [t.id, t.title]))
      return (templates ? data.templates : data.issues).map(item => normalized((templates
        ? [item.title, item.id, ...item.fields, item.number_pattern]
        : [item.recipient, item.title, titles.get(item.template), item.number, issueDate(item),
           item.contact_id, data.mode === 'staff' ? '№' + item.id : '']).join(' ')))
    })

    const matches = computed(() => {
      const data = state.value
      if (!data?.issues) return []
      const templates = tab.value === 'templates'
      const list = templates ? data.templates : data.issues
      const words = normalized(search.value).split(' ').filter(Boolean)
      const filter = !templates && design.value
      if (!words.length && !filter) return list
      const index = words.length ? searchIndex.value : null
      return list.filter((item, i) => (!filter || item.template === filter) &&
        (!index || words.every(word => index[i].includes(word))))
    })

""")
    replace("count > 0 && node('footer', null,", "count > 0 && node('footer', { style: { flexWrap: 'wrap' } },")
    replace("          count > pageSize && control('Следующая страница'", """\
          count > pageSize * 3 && node('label', { style: { margin: 0 } }, [
            node('input', {
              type: 'number', min: 1, max: Math.ceil(count / pageSize), value: page.value + 1,
              'aria-label': 'Номер страницы', class: 'mvr-btn', style: { width: '5em' },
              onChange: e => {
                const next = Number(e.target.value)
                if (Number.isInteger(next) && next >= 1 && next <= Math.ceil(count / pageSize))
                  changePage(next - 1 - page.value)
                e.target.value = page.value + 1
              },
              onKeydown: e => { if (e.key === 'Enter') e.target.blur() },
            }),
            ' / ' + Math.ceil(count / pageSize),
          ]),
          count > pageSize && control('Следующая страница'""")
    return script

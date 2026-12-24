"""Adapt the two pinned PNG registries. Leave the native page and profile intact."""

import json
from pathlib import Path
from textwrap import indent


UI = Path(__file__).parent


def read(name):
    return (UI / name).read_text(encoding="utf-8")


def adapt(source: str) -> str:
    def replace(before, after):
        nonlocal source
        if source.count(before) != 1:
            raise ValueError("Unexpected registry near " + before[:64])
        source = source.replace(before, after)

    def section(start, end, after):
        if source.count(start) != 1 or source.count(end) != 1:
            raise ValueError("Unexpected registry section near " + start)
        replace(source[source.index(start):source.index(end, source.index(start))], after)

    if "1&format=png" not in source or "function detailsMatches(" in source:
        raise ValueError("Expected the original PDF and PNG registry")
    iomp = "function loadOverrides(m)" in source
    marker = "function issueRow(item, staff, personal, admin) {"
    replace(marker, read("details_registry.mjs") + "\n" + marker)
    section("      staff && node('strong', null, item.recipient", "    node('div', { class: 'mvr-actions' }, [\n      ...",
            """      staff && node('strong', null, [recipientLink(item)]),
      node(staff ? 'span' : 'strong', null, item.title),
      ...(staff ? printedSummary(item) : []),
    ]),
    staff ? creationStamp(item)
      : node('time', { datetime: item.issued_at.slice(0, 10), title: 'Дата выдачи' }, date),
""")
    replace("  const date = issueDate(item)", "  const date = staff && item.printed_date || issueDate(item)")
    replace("      node('span', null, ['Шаблон №' + item.id, ...item.fields].join(' · ')),",
            """      node('span', null, ['Шаблон №' + item.id, ...item.fields].join(' · ')),
      usageSummary(item),""")
    replace("templates ? 'Выдано' : 'Дата выдачи'", "templates ? 'Выдано' : staff ? 'Дата создания' : 'Дата выдачи'")
    replace("Название или номер шаблона", "Шаблон, курс или урок")
    replace("ФИО, курс, дата или номер", "ФИО, курс, дата, номер или сотрудник")
    section("    const searchIndex = computed(" if iomp else "    const matches = computed(",
            "    function filters(data, templates, staff)", "    const matches = detailsMatches(state, tab, design, search)\n\n")
    replace("node('style', null, registryStyles + ",
            "node('style', null, registryStyles + " + json.dumps("\n" + read("details_ui.css")) + " + ")

    # Keep one shared issue editor. The original IOMP detail loader refuses a
    # stale version or a changed recipient and never writes to the list cache.
    helpers = read("iomp_registry.mjs")
    loader = helpers[helpers.index("async function loadOverrides"):helpers.index("function overrideFields")]
    loader = loader.replace("= message.name_override\n", r"= message.name_override.replaceAll('\\n', '\n')" + "\n")
    section("  function issue(row) {", "  function findStudent(m, query)",
            indent(loader + read("details_form.mjs"), "  ") + "\n")
    if iomp:
        section("  // Included inside mvAdmin", "  // Use the same sample", "")
    else:
        replace("          m.student = hit",
                "          if (m.row || (m.student && m.student.member !== hit.member)) m.data.name_override = ''\n"
                "          m.student = hit")
        replace("m.loading ? ['Загрузка шаблона…']", "m.loading ? [isTemplate ? 'Загрузка шаблона…' : 'Загрузка выдачи…']")
        replace("m.row && !isTemplate && !m.remove && smallButton",
                "m.row && !isTemplate && !m.remove && !m.loading && !m.failed && smallButton")
    section("  function issueFields(m) {\n    const list = state.value.templates\n    const chosen = list.find(t => t.id === m.data.template)\n    const numbered", "  function fillBlocks(m)", "")
    replace("  let timer, noticeTimer, loadedAt = Date.now()", "  let timer, noticeTimer")
    replace("    if (!state.value) loadedAt = Date.now()\n", "")
    replace("kind: 'template', row, loading: !!row", "kind: 'template', row, usage: [], loading: !!row")
    replace("      const { artwork, count, ...data } = message", """      const { artwork, count, usage, ...data } = message
      if (!Array.isArray(usage)) throw new Error()
      m.usage = usage""")
    replace("        blockFields(m),\n      ]),", "        blockFields(m),\n      ]),\n      usageEditor(m),")
    replace("    const error = template && patternError(m.data.number_block.pattern)",
            "    const error = template ? patternError(m.data.number_block.pattern) : !m.remove && printError(m)")
    replace("payload: JSON.stringify(m.data)", "payload: JSON.stringify(template ? templatePayload(m) : issuePayload(m))")
    section("      node('p', null, 'Дата выдачи ' + issueDate(m.row)", "      node('div', { class: 'mva-note' }, 'Сертификат исчезнет",
            """      node('p', null, ['Дата создания ', creationStamp(m.row)]),
      ...printedSummary(m.row),
""")
    return source

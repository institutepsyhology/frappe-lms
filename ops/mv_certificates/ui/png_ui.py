"""Add PNG downloads to the pinned learner profile and both certificate registries."""

import json
from pathlib import Path


def adapt(source: str) -> str:
    """Adapt one verified production chunk. Leave native LMS certificates alone."""
    def replace(before, after):
        nonlocal source
        if source.count(before) != 1:
            raise ValueError("Unexpected certificate UI near " + before[:60])
        source = source.replace(before, after)

    profile = "function issueCard(issue) {" in source
    registry = "function issueRow(item, staff, personal, admin) {" in source
    if profile == registry or "format=png" in source:
        raise ValueError("Expected an unmodified profile or registry")

    if profile:
        replace("""      }, 'Скачать PDF'),""", """      }, 'Скачать PDF'),
      element('a', {
        href: pdf + '1&format=png', class: action, download: '',
        'aria-label': 'Скачать PNG — ' + label + ', ' + displayed,
      }, 'Скачать PNG'),""")
        return source

    replace("""        pdfLink(url + '0', 'Открыть PDF — ' + label, 'PDF'),
        pdfLink(url + '1', 'Скачать PDF — ' + label, [
          icon('M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4'),
        ], true),""", """        pdfLink(url + '0', 'Открыть PDF — ' + label, 'Открыть'),
        pdfLink(url + '1', 'Скачать PDF — ' + label, 'Скачать PDF', true),
        pdfLink(url + '1&format=png', 'Скачать PNG — ' + label, 'Скачать PNG', true),""")
    replace("'mv-registry text-ink-gray-9' + (manager()",
            "'mv-registry text-ink-gray-9' + (tab.value === 'issues' ? ' mvr-issues' : '') + (manager()")
    css = Path(__file__).with_suffix(".css").read_text(encoding="utf-8")
    replace("node('style', null, registryStyles)",
            "node('style', null, registryStyles + " + json.dumps("\n" + css) + ")")
    replace("Ссылка на PDF перестанет работать.", "Ссылки на PDF и PNG перестанут работать.")
    intro = "При" if "При открытии PDF " in source else "при"
    replace(intro + " открытии PDF ", intro + " формировании PDF или PNG ")
    return source

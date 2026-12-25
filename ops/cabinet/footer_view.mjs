// The live page and the two previews share one renderer. Rebuild supported
// formatting as Vue nodes rather than putting user HTML in the document.
const formatting = new Set([
  'p', 'div', 'span', 'br', 'strong', 'b', 'em', 'i', 'u', 's', 'small',
  'ul', 'ol', 'li', 'h2', 'h3', 'h4', 'a', 'img',
])

export function footerUrl(value, link = false) {
  if (typeof value !== 'string' || /[\u0000-\u001f\u007f\\]/.test(value)) return ''
  const url = value.trim()
  if (/^\/(?!\/)/.test(url)) return url
  if (link && /^(mailto|tel):[^\s]+$/i.test(url)) return url
  if (!/^https:\/\/[^/]/i.test(url)) return ''
  try {
    const parsed = new URL(url)
    return parsed.username || parsed.password ? '' : parsed.href
  } catch { return '' }
}

export function createFooterRenderer(h, session) {
  function schoolLogo() {
    const store = session()
    return store.branding?.data?.banner_image?.file_url || store.brand?.logo?.file_url ||
      store.brand?.favicon || document.querySelector('link[rel="icon"]')?.getAttribute('href')
  }
  function picture(source, alt, css, width = null) {
    const src = footerUrl(source)
    const size = /^[1-9]\d{0,2}$/.test(width) ? { width: Number(width) } : {}
    return src ? h('img', { src, alt, class: css, loading: 'lazy', referrerpolicy: 'no-referrer', ...size }) : null
  }
  function link(url, children, preview, css = '') {
    const href = footerUrl(url, true)
    if (!href) return h('span', { class: css }, children)
    const props = { class: css, href: preview ? undefined : href }
    if (href.startsWith('https:')) Object.assign(props, { target: '_blank', rel: 'noopener noreferrer' })
    return h('a', props, children)
  }
  function richText(input, preview) {
    const template = document.createElement('template')
    template.innerHTML = input
    function rebuild(node, depth) {
      if (depth > 24) return null
      if (node.nodeType === 3) return node.textContent
      if (node.nodeType !== 1 || !formatting.has(node.localName)) return null
      if (node.localName === 'img') return picture(node.getAttribute('src'), node.getAttribute('alt') || '',
        'sf-photo', node.getAttribute('width'))
      const children = Array.from(node.childNodes, child => rebuild(child, depth + 1))
      if (node.localName === 'a') return link(node.getAttribute('href'), children, preview)
      return h(node.localName, null, children)
    }
    return Array.from(template.content.childNodes, child => rebuild(child, 0))
  }
  function renderBlock(block, preview) {
    const title = block.title?.trim()
    const text = block.text?.trim()
    const logo = block.type === 'logo'
    const contents = []
    const source = logo ? block.image || schoolLogo() : block.type === 'custom' && block.image
    const image = picture(source, title ? '' : logo ? 'Логотип школы' : 'Изображение',
      logo ? block.image && !title ? 'sf-wordmark' : 'sf-logo' : 'sf-photo')
    const heading = title && h('strong', null, title)
    if (logo && (image || heading)) {
      contents.push(link(block.url, [image, heading], preview, 'sf-brand'))
    } else {
      if (heading) contents.push(heading)
      if (image) contents.push(link(block.url, [image], preview))
    }
    if (text) {
      contents.push(block.type === 'custom'
        ? h('div', { class: 'sf-html' }, richText(text, preview))
        : h('p', { class: 'sf-copy' }, text))
    }
    const links = (block.links || []).filter(item => item.label?.trim())
    if (links.length) {
      contents.push(h('ul', { class: 'sf-links' }, links.map(item => h('li', null, [
        link(item.url, [block.type === 'social' ? picture(item.icon, '', 'sf-icon') : null,
          item.label.trim()], preview),
      ]))))
    }
    if (!contents.length) return null
    return h('div', { class: 'sf-block', 'data-block': block.type, key: block.type }, contents)
  }
  return function renderFooter(variant, preview = false) {
    if (!variant?.enabled) return null
    const groups = []
    for (const block of variant.blocks) {
      if (!block.enabled) continue
      const view = renderBlock(block, preview)
      if (!view) continue
      if (!block.join || !groups.length) groups.push([])
      groups[groups.length - 1].push(view)
    }
    const stacked = groups.some(group => group.length > 1)
    const blocks = stacked ? groups.map(group => h('div', { class: 'sf-column' }, group))
      : groups.map(group => group[0])
    if (!blocks.length) return null
    const columns = Math.min(blocks.length, Math.max(1, Math.min(4, Number(variant.columns) || 1)))
    const padding = Math.max(8, Math.min(64, Number(variant.padding) || 8))
    const color = (value, fallback) => /^#[\da-f]{6}$/i.test(value) ? value : fallback
    return h('footer', {
      class: 'school-footer', 'aria-label': 'Информация о школе', inert: preview || undefined,
      style: {
        '--sf-bg': color(variant.background, '#f7f8fa'), '--sf-color': color(variant.color, '#253248'),
        '--sf-link': color(variant.linkColor, '#234986'), '--sf-pad': padding + 'px',
        '--sf-cols': columns, '--sf-small': Math.min(columns, 2),
      },
    }, [h('div', { class: 'sf-grid', 'data-pair': !stacked && columns === 2 && blocks.length === 2 ? 'yes' : null,
      'data-columns': stacked ? columns : null }, blocks)])
  }
}

export function createSchoolFooter(h, ref, watch, useRouter, session, pageGroup) {
  const render = createFooterRenderer(h, session)
  return {
    name: 'SchoolFooter',
    setup() {
      const route = useRouter().currentRoute
      const state = ref(null)
      const mode = () => !pageGroup(route.value) ? null : route.value.query.personalLearning === '1'
      watch(mode, async (personal, _, cleanup) => {
        state.value = null
        if (personal === null) return
        const controller = new AbortController()
        cleanup(() => controller.abort())
        try {
          const response = await fetch('/api/method/lms.lms.cabinet_footer.active', {
            credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
            headers: personal ? { 'X-LMS-Personal-Learning': '1' } : {},
          })
          if (!response.ok) return
          const { message } = await response.json()
          if (!controller.signal.aborted) state.value = message
        } catch {
          // Footer availability should never block navigation or coursework.
        }
      }, { immediate: true })
      return () => {
        const group = pageGroup(route.value)
        if (!group) return null
        return render(group === 'lessons' ? state.value?.lesson : state.value?.main)
      }
    },
  }
}

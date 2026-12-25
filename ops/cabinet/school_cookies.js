// Self-contained LMS adaptation. The importer substitutes the school's public
// document links. No analytics tags, identifiers or visitor data are copied.
(() => {
  const config = /* school */ null
  if (!config || document.getElementById('school-cookie-choice')) return
  const institute = config.institute
  const storageKey = institute ? 'iomp.lms.cookie-choice.v1' : 'cookieBannerIsVisible'
  const year = 365 * 24 * 60 * 60 * 1000
  function read() {
    try {
      const raw = localStorage.getItem(storageKey)
      if (!institute) return raw === 'false' ? { necessary: true } : null
      const saved = JSON.parse(raw)
      if (saved?.until > Date.now() && typeof saved.analytics === 'boolean'
          && typeof saved.marketing === 'boolean') return saved
    } catch { /* Storage may be disabled in the browser. */ }
    return null
  }
  let choice = read()
  if (!institute && choice) return
  const host = document.createElement('div')
  host.id = 'school-cookie-choice'
  const root = host.attachShadow({ mode: 'open' })
  const style = document.createElement('style')
  style.textContent = `
    :host { --accent: ${institute ? '#86583c' : '#3835d3'}; font: 14px/1.45 system-ui, sans-serif; color:#20262d }
    * { box-sizing:border-box }
    [hidden] { display:none!important }
    section, .reopen { position:fixed; bottom:16px; left:16px; z-index:2147482900; color:#20262d;
      border:1px solid #d9dee4; background:white; box-shadow:0 6px 26px #0e223328; border-radius:14px }
    section { width:min(440px, calc(100vw - 120px)); max-height:calc(100dvh - 40px);
      overflow:auto; overscroll-behavior:contain; padding:20px }
    section.mv { width:min(980px, calc(100vw - 48px)); inset-inline:0; margin-inline:auto; bottom:25px;
      display:grid; grid-template-columns:1fr auto; align-items:center; gap:24px }
    h2 { margin:0 0 6px; padding-right:25px; font-size:16px; color:#142e45; font-weight:650 }
    p { margin:0 0 10px }
    .links, .controls { display:flex; flex-wrap:wrap; gap:8px 14px }
    a { color:var(--accent); text-decoration:underline; text-underline-offset:2px; font-size:13px }
    .controls { margin-top:16px; gap:8px }
    button { font:inherit; font-weight:550; min-height:40px; cursor:pointer; color:#263849;
      background:#f1f4f6; padding:8px 12px; border:0; border-radius:8px }
    .controls button { flex:1 1 auto }
    button:hover { filter:brightness(.94) }
    :focus-visible { outline:3px solid #347cd2; outline-offset:2px }
    .primary { background:var(--accent); color:white }
    .mv .primary { padding:12px 30px }
    .mv .controls { margin:0 }
    label { display:flex; align-items:center; gap:9px; min-height:38px }
    input { width:18px; height:18px; margin:0; accent-color:var(--accent) }
    .reopen { font-size:13px; border-radius:30px; min-height:36px; padding:6px 14px; color:#173952 }
    .minimize { position:absolute; top:4px; right:5px; min-width:36px; min-height:36px;
      background:transparent; font-size:22px; font-weight:400; padding:0; line-height:1; color:#596978 }
    .minimize:hover { background:#eef2f4 }
    @media (max-width:900px) {
      section.mv { display:block }
      .mv .controls { margin-top:14px }
    }
    @media (max-width:639px) {
      section.mv,.reopen { bottom:calc(76px + env(safe-area-inset-bottom)); left:10px }
      section,section.mv { width:calc(100vw - 20px); padding:15px; max-height:calc(100dvh - 96px - env(safe-area-inset-bottom)) }
      section.iomp { left:10px; bottom:154px; max-height:calc(100dvh - 166px - env(safe-area-inset-top)) }
      .links { gap:6px 10px }
      .mv .primary { padding:8px 14px }
    }
    @media (max-height:425px) { section,section.mv { padding:12px } }
  `
  root.append(style)
  function element(parent, tag, text, properties = {}) {
    const node = document.createElement(tag)
    node.textContent = text
    Object.assign(node, properties)
    parent.append(node)
    return node
  }
  const reopen = element(root, 'button', 'Cookie', { className: 'reopen', hidden: true })
  reopen.setAttribute('aria-label', 'Управление файлами cookie')
  const panel = element(root, 'section', '', { className: institute ? 'iomp' : 'mv', hidden: true })
  panel.setAttribute('aria-label', 'Настройки файлов cookie')
  function minimize() {
    panel.hidden = true
    reopen.hidden = false
    reopen.focus({ preventScroll: true })
  }
  element(panel, 'button', '×', { className: 'minimize', onclick: minimize })
    .setAttribute('aria-label', 'Свернуть уведомление о cookie')
  panel.onkeydown = event => { if (event.key === 'Escape') minimize() }
  const info = element(panel, 'div', '')
  element(info, 'h2', 'Мы используем файлы cookie')
  element(info, 'p', institute
    ? 'Необходимые cookie поддерживают работу кабинета. Вы можете выбрать, какие дополнительные файлы разрешить.'
    : 'Они помогают сайту работать и сохранять ваши настройки. Отключить cookie можно в настройках браузера.')
  const links = element(info, 'div', '', { className: 'links' })
  for (const [label, href] of config.documents) {
    element(links, 'a', label, { href, target: '_blank', rel: 'noopener noreferrer' })
  }
  const fields = element(info, 'div', '', { hidden: true })
  function option(title, required = false) {
    const label = element(fields, 'label', '')
    const input = element(label, 'input', '', { type: 'checkbox', checked: required, disabled: required })
    element(label, 'span', title)
    return input
  }
  const controls = element(panel, 'div', '', { className: 'controls' })
  function action(title, onclick, primary = false) {
    return element(controls, 'button', title, { onclick, className: primary ? 'primary' : '' })
  }
  function notify() {
    window.dispatchEvent(new CustomEvent('school-cookie-choice', { detail: { ...choice } }))
  }
  function save(analytics = false, marketing = false) {
    choice = institute ? { necessary: true, analytics, marketing, until: Date.now() + year } : { necessary: true }
    try { localStorage.setItem(storageKey, institute ? JSON.stringify(choice) : 'false') } catch {}
    panel.hidden = true
    reopen.hidden = !institute
    if (institute) reopen.focus({ preventScroll: true })
    notify()
  }
  if (institute) {
    option('Строго необходимые', true)
    const analytics = option('Аналитика')
    const marketing = option('Маркетинг')
    const accept = action('Разрешить всё', () => save(true, true), true)
    const deny = action('Отклонить всё', () => save())
    const settings = action('Настройки cookie', configure)
    const confirm = action('Сохранить выбор', () => save(analytics.checked, marketing.checked), true)
    confirm.hidden = true
    function configure() {
      analytics.checked = !!choice?.analytics
      marketing.checked = !!choice?.marketing
      panel.hidden = fields.hidden = confirm.hidden = false
      reopen.hidden = settings.hidden = accept.hidden = true
      deny.hidden = false
      analytics.focus({ preventScroll: true })
    }
    reopen.onclick = configure
    if (choice) {
      reopen.hidden = false
      notify()
    } else panel.hidden = false
  } else {
    const accept = action('Согласен', () => save(), true)
    reopen.onclick = () => {
      panel.hidden = false
      reopen.hidden = true
      accept.focus({ preventScroll: true })
    }
    panel.hidden = false
  }
  document.body.append(host)
})()

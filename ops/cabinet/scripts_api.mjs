// Shared by the two lazy-loaded settings pages, never included in the public entry.
async function scriptSettingsRequest(section, method, payload) {
  const options = { credentials: 'same-origin', cache: 'no-store' }
  if (payload) {
    options.method = 'POST'
    options.headers = { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': window.csrf_token }
    options.body = JSON.stringify({ payload: JSON.stringify(payload) })
  }
  const response = await fetch('/api/method/lms.lms.cabinet_' + section + '.' + method, options)
  const data = await response.json().catch(() => ({}))
  if (response.ok && (section === 'scripts' ? Array.isArray(data.message?.scripts)
    : data.message?.variants?.guest)) return data.message
  if (data.exc_type === 'TimestampMismatchError') {
    throw new Error('Настройки уже изменены в другой вкладке. Скопируйте свои правки и обновите страницу.')
  }
  if (response.status === 401 || response.status === 403 || data.exc_type === 'CSRFTokenError') {
    throw new Error('Откройте страницу под учётной записью Administrator и обновите сеанс.')
  }
  throw new Error('Не удалось ' + (payload ? 'сохранить' : 'загрузить') + ' настройки. Попробуйте ещё раз.')
}

function readScripts() { return scriptSettingsRequest('scripts', 'settings') }
function saveScripts(payload) { return scriptSettingsRequest('scripts', 'save', payload) }
function readFooter() { return scriptSettingsRequest('footer', 'settings') }
function saveFooter(payload) { return scriptSettingsRequest('footer', 'save', payload) }

// This module is appended only to the lazy-loaded editor.
async function scriptSettingsRequest(method, payload) {
  const options = { credentials: 'same-origin', cache: 'no-store' }
  if (payload) {
    options.method = 'POST'
    options.headers = { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': window.csrf_token }
    options.body = JSON.stringify({ payload: JSON.stringify(payload) })
  }
  const response = await fetch('/api/method/lms.lms.cabinet_scripts.' + method, options)
  const data = await response.json().catch(() => ({}))
  if (response.ok && Array.isArray(data.message?.scripts)) return data.message
  if (data.exc_type === 'TimestampMismatchError') {
    throw new Error('Настройки уже изменены в другой вкладке. Скопируйте свои правки и обновите страницу.')
  }
  if (response.status === 401 || response.status === 403 || data.exc_type === 'CSRFTokenError') {
    throw new Error('Откройте страницу под учётной записью Administrator и обновите сеанс.')
  }
  throw new Error('Не удалось ' + (payload ? 'сохранить' : 'загрузить') + ' скрипты. Попробуйте ещё раз.')
}

function readScripts() { return scriptSettingsRequest('settings') }
function saveScripts(payload) { return scriptSettingsRequest('save', payload) }

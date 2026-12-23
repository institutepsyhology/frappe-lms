// Appended to ProfileEditForm by build.py. Keep private data out of the public
// get_profile_details response and out of the form's unconditional object spread.
function mvMiddleName({ ref, watch, account }) {
  const state = ref(null)
  watch(account, async (owner, previous, onCleanup) => {
    state.value = null
    if (!owner) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    const active = () => !controller.signal.aborted && account() === owner
    try {
      const response = await fetch('/api/method/lms.lms.mv_certificates.my_middle_name', {
        credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
        headers: { Accept: 'application/json' },
      })
      if (!response.ok) throw new Error()
      const { message } = await response.json()
      if (typeof message !== 'string') throw new Error()
      if (active()) state.value = { owner, original: message, value: message }
    } catch {
      if (active()) state.value = { owner, error: true }
    }
  }, { immediate: true })

  function current() {
    const item = state.value
    return item && item.owner === account() ? item : null
  }
  function edit(value) {
    const item = current()
    if (item && !item.error && typeof value === 'string') item.value = value
  }
  function changed() {
    const item = current()
    return !!item && !item.error && item.value.trim() !== item.original.trim()
  }
  function fields() {
    return changed() ? { middle_name: current().value.trim() } : {}
  }
  function control() {
    const item = current()
    return {
      label: 'Отчество',
      required: false,
      disabled: !item || !!item.error,
      modelValue: item?.value ?? '',
      'onUpdate:modelValue': edit,
      placeholder: !item ? 'Загрузка…' : item.error ? 'Не удалось загрузить отчество' : 'Необязательно',
    }
  }
  return { control, fields, changed }
}

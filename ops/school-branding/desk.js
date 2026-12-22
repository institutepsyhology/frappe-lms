// Loaded only in Desk. Keep route names, app identifiers and record content intact.
(() => {
	'use strict'
	const initial = document.title.trim()
	const brand = /^(?:Frappe(?: Framework| Learning| LMS)?|Фраппе(?: Обучение)?)$/i
	const label = () => [initial, window.frappe?.boot?.sysdefaults?.app_name]
		.find(s => s && !brand.test(s)) || 'Личный кабинет'
	const navigation = 'header.navbar, .navbar .navbar-nav, .navbar .navbar-brand, .body-sidebar .header-logo, .body-sidebar .header-title, .desk-sidebar .sidebar-header, .sidebar-container .sidebar-header, .app-switcher, .apps-menu, #toolbar-help'
	const shell = navigation + ', .desktop-icon, .app-switcher-dropdown, .modal-header, .modal-footer, .frappe-banner, .frappe-cloud-banner, .powered-by-frappe'
	const excluded = 'form, .frappe-control, .form-layout, .ql-editor, [contenteditable], .license, .copyright, .legal-notice'
	const targets = 'a, button, [role="menuitem"], img, .modal-title, .app-name, .desktop-icon-label, .icon-label, .navbar-brand, .sidebar-title, .header-title, .frappe-banner, .frappe-cloud-banner, .powered-by-frappe'

	// Change display fields before the desktop builds its sidebar and switcher.
	const boot = window.frappe?.boot
	if (boot?.app_logo_url && Array.isArray(boot.app_data)) {
		for (const app of boot.app_data) {
			if (!['frappe', 'lms', 'frappe_lms'].includes(app.app_name)) continue
			app.app_logo_url = boot.app_logo_url
			if (brand.test(app.app_title)) app.app_title = label()
		}
	}

	function update(el) {
		if (!el.closest(shell) || el.closest(excluded)) return
		const name = el.textContent.trim()
		const inNav = el.closest(navigation)
		const about = /^(?:О программе|О Frappe|About(?: Frappe)?|Frappe Support|Поддержка Frappe)$/i
		const vendor = el.matches('a[href]') && /^(?:https?:)$/.test(el.protocol)
			&& /^(?:(?:www|docs|support|discuss|cloud)\.)?frappe\.io$|^(?:www\.)?frappe(?:framework|cloud)\.com$/i.test(el.hostname)
			&& !/license|legal|privacy|terms|copyright/i.test(el.pathname)
		if ((inNav && el.matches('a, button, [role="menuitem"]') && about.test(name))
			|| (vendor && (inNav || brand.test(name) || el.closest('.powered-by-frappe')))
			|| el.matches('.frappe-cloud-banner, .powered-by-frappe')
			|| (el.matches('.frappe-banner') && /Frappe Cloud/i.test(name))) {
			el.style.setProperty('display', 'none', 'important')
			return
		}
		const title = label()
		for (const attr of ['title', 'aria-label', 'alt']) {
			if (brand.test(el.getAttribute(attr) || '')) el.setAttribute(attr, title)
		}
		if (brand.test(name)) {
			for (const node of el.childNodes) {
				if (node.nodeType === 3 && brand.test(node.data.trim())) node.data = title
			}
		}
		const logo = window.frappe?.boot?.app_logo_url
		if (logo && el.matches('img') && (el.matches('.app-logo, .navbar-brand img')
			|| /^\/assets\/(?:frappe\/images\/(?:frappe[-_]logo|frappe-framework-logo)|lms\/(?:frontend\/learning|images\/lms-logo))\.(?:svg|png)$/i.test(el.getAttribute('src') || ''))) {
			if (el.getAttribute('src') !== logo) el.setAttribute('src', logo)
			el.alt = title
		}
	}

	function scan(root) {
		if (root.nodeType !== 1 || root.closest(excluded)) return
		if (root.closest(shell)) {
			if (root.matches(targets)) update(root)
			root.querySelectorAll(targets).forEach(update)
		} else {
			root.querySelectorAll(shell).forEach(section => {
				if (section.matches(targets)) update(section)
				section.querySelectorAll(targets).forEach(update)
			})
		}
	}

	function start() {
		scan(document.body)
		new MutationObserver(records => {
			for (const {target, addedNodes} of records) {
				if (target.matches?.(targets)) update(target)
				addedNodes.forEach(scan)
			}
		}).observe(document.body, {childList: true, subtree: true})
	}
	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once: true})
	else start()
})()

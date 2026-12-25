// Inject the same Vue runtime, session and router as the Courses page.
export function createCatalogueLogin(h, useSession, useUsers, useRouter) {
  const icon = path => h('svg', {
    width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none',
    stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round',
    'stroke-linejoin': 'round', 'aria-hidden': 'true', focusable: 'false',
  }, [h('path', { d: path })])

  return {
    name: 'CatalogueLogin',
    props: { compact: Boolean },
    setup(props) {
      const session = useSession()
      const users = useUsers()
      const router = useRouter()
      return () => {
        if (router.currentRoute.value.name !== 'Courses' ||
            session.isLoggedIn !== false || users.userResource.data) return null

        // Start in the signed-in user's default tab, even if the guest was
        // filtering public courses. No external URL or query is forwarded.
        const href = '/login?redirect-to=%2Flms%2Fcourses'
        if (props.compact) {
          return h('a', { class: 'catalogue-login-link', href }, [
            icon('M14 3h5a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-5M3 12h12M10 7l5 5-5 5'),
            'Войти',
          ])
        }
        return h('aside', { class: 'catalogue-login', 'aria-label': 'Личный кабинет' }, [
          h('div', null, [
            h('strong', null, 'Уже учитесь у нас?'),
            h('p', null, 'Войдите, чтобы увидеть свои курсы и прогресс.'),
          ]),
          h('a', { class: 'catalogue-login-button', href }, [
            'Войти в кабинет', icon('M4 12h16M14 6l6 6-6 6'),
          ]),
        ])
      }
    },
  }
}

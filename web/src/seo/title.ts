import type { createBrowserRouter } from 'react-router'

import { publicPage, SITE_NAME } from './site'

type Router = ReturnType<typeof createBrowserRouter>

/** Keeps the tab's title in step as the app moves between pages without reloading: a public
 * page's own title, otherwise the app's name. Crawlers read the pre-rendered title instead. */
export function syncTitle(router: Router): void {
  const update = (path: string) => {
    document.title = publicPage(path === '/home' ? '/' : path)?.title ?? SITE_NAME
  }
  update(router.state.location.pathname)
  router.subscribe((state) => update(state.location.pathname))
}

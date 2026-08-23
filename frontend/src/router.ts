import { createRouter, createWebHistory } from 'vue-router'
import { isAuthenticated, user } from './stores/session'
import { onSessionExpired } from './api/client'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('./views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      name: 'console',
      component: () => import('./views/InstructionConsole.vue'),
    },
    {
      path: '/configs',
      name: 'configs',
      component: () => import('./views/ConfigCenter.vue'),
      meta: { pmOnly: true },
    },
    {
      path: '/demo/rebuild-scenario',
      name: 'demo-rebuild',
      component: () => import('./views/DemoRebuildScenario.vue'),
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (!to.meta.public && !isAuthenticated()) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && isAuthenticated()) {
    return { name: 'console' }
  }
  if (to.meta.pmOnly && user.value?.role !== 'PM') {
    return { name: 'console' }
  }
  return true
})

onSessionExpired(() => {
  if (router.currentRoute.value.name !== 'login') {
    void router.push({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
  }
})

export default router

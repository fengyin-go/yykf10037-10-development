import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import InboundView from '@/views/InboundView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/inbound', name: 'inbound', component: InboundView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router

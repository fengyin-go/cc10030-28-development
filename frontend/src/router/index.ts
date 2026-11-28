import { createRouter, createWebHistory } from 'vue-router'

import DispatchWorkbench from '@/views/DispatchWorkbench.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 调度指令使用带交接回执的专用工作台，必须放在通配模块路由之前
    { path: '/dispatch_note', name: 'dispatch-handover', component: DispatchWorkbench },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router

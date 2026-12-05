import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import RoughnessFlatnessView from '@/views/RoughnessFlatnessView.vue'
import GradeRatingView from '@/views/GradeRatingView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 分段平整度导入与路况评级轮次有专属协作界面
    { path: '/roughness', name: 'roughness-flatness', component: RoughnessFlatnessView },
    { path: '/grade', name: 'grade-rating', component: GradeRatingView },
    // 其余 18 个模块仍走通用工作台；两个专属模块也保留通用台账入口
    { path: '/workbench/:moduleKey', name: 'workbench-ledger', component: WorkbenchView, props: true },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router

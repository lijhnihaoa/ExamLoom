import { createRouter, createWebHistory } from 'vue-router'
import Home from '../views/Home.vue'
import ArchiveView from '../views/ArchiveView.vue'
import HelpView from '../views/HelpView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: Home },
    { path: '/archive', component: ArchiveView },
    { path: '/help', component: HelpView },
  ],
})

import { createRouter, createWebHistory } from 'vue-router'

const CommunityApp = () => import('./CommunityApp.vue')
const LocalApp = () => import('./App.vue')
const StudioView = () => import('./StudioView.vue')

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: CommunityApp },
    { path: '/story/:storyId', component: CommunityApp },
    { path: '/story/:storyId/read/:nodeId?', component: CommunityApp },
    { path: '/verify-email', component: CommunityApp },
    { path: '/reset-password', component: CommunityApp },
    { path: '/studio', component: StudioView },
    { path: '/lab', component: LocalApp },
    { path: '/:pathMatch(.*)*', component: CommunityApp },
  ],
})

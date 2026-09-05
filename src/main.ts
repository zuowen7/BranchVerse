import { createApp } from 'vue'
import App from './App.vue'
import CommunityApp from './CommunityApp.vue'
import './style.css'
import './studio.css'
import './platform.css'
import './community.css'

const mode = new URLSearchParams(window.location.search).get('mode')
createApp(mode === 'community' ? CommunityApp : App).mount('#app')

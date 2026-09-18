import { createApp } from 'vue'
import App from './App.vue'
import './style.css'
import './studio.css'
import './platform.css'

/**
 * The local product is the default mode, so it stays statically imported and paints without
 * waiting for a chunk. The community mode is imported on demand, which keeps community.css
 * out of the default path entirely - the split is structural rather than a scoping
 * convention that a future selector can quietly break.
 *
 * CommunityApp imports its own stylesheet; nothing else does.
 */
const mode = new URLSearchParams(window.location.search).get('mode')

if (mode === 'community') {
  void import('./CommunityApp.vue').then(({ default: CommunityApp }) => {
    createApp(CommunityApp).mount('#app')
  })
} else {
  createApp(App).mount('#app')
}

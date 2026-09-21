import { createApp, h } from 'vue'
import { router } from './router'
import { RouterView } from 'vue-router'
import './style.css'
import './studio.css'
import './platform.css'

// The server-backed Library is the public entry point. The local-first lab remains available at
// /lab for regression work and experiments, while old ?mode=community links continue to resolve
// through the root route.
createApp({ render: () => h(RouterView) }).use(router).mount('#app')

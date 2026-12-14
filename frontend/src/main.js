import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { installElement } from './plugins/element'
import { installIcons } from './plugins/icons'
import './styles/global.css'

const app = createApp(App)

// Element Plus 与图标均按需注册（清单见 src/plugins），不再全量 app.use(ElementPlus)
installElement(app)
installIcons(app)

app.use(createPinia())
app.use(router)
app.mount('#app')

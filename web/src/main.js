import { createApp } from 'vue'
// 消息提示和确认框是在 js 里调用的，自动按需引入管不到，样式要手动引
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import App from './App.vue'
import './styles.css'

createApp(App).mount('#app')

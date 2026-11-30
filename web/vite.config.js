import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 开发：npm run dev，打开 http://localhost:5173 ，接口请求转给本机正在跑的转发程序（默认 18080 端口）
// 打包：npm run build，输出到 app/static/dist，转发程序在 / 提供页面、在 /ui/ 提供静态文件
const BACKEND = process.env.FORWARDER_URL || 'http://127.0.0.1:18080'

export default defineConfig(({ command }) => ({
  plugins: [vue()],
  base: command === 'build' ? '/ui/' : '/',
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    proxy: {
      '/api': BACKEND,
      '/push': BACKEND,
    },
  },
  build: {
    outDir: fileURLToPath(new URL('../app/static/dist', import.meta.url)),
    emptyOutDir: true,
  },
}))

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src')
    }
  },
  server: {
    host: '0.0.0.0',  // 监听所有网络接口，允许内网访问
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://192.168.1.59:9000',  // 后端服务地址
        changeOrigin: true
      }
    }
  }
})

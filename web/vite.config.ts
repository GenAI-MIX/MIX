import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 정적 배포용: 상대 경로(base './') + HashRouter. 데이터는 public/에서 그대로 읽습니다.
export default defineConfig({
  plugins: [react()],
  base: './',
})

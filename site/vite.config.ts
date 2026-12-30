import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  base: './', // works in any folder: GitHub Pages serves it under /triple/
  plugins: [react()],
})

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/do-hyeon'
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css'
import './triple/triple.css'
import './styles.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './index.css'

async function start() {
  // The mock backend (MSW, PLAN §7) runs only when asked for: VITE_USE_MOCKS=true. Without it the
  // app talks to the real API, so a production build can never run on fake data.
  if (import.meta.env.VITE_USE_MOCKS === 'true') {
    const { worker } = await import('./mocks/browser')
    await worker.start({
      onUnhandledRequest: (req, print) => {
        if (new URL(req.url).pathname.startsWith('/api')) print.warning()
      },
      quiet: true,
    })
  }
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}

start()

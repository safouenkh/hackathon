import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { FournisseurToasts } from './ui/composants'
import './admin.css'
import { appliquerTheme, themeEnregistre } from './ui/theme'

appliquerTheme(themeEnregistre())

createRoot(document.getElementById('racine')!).render(
  <StrictMode>
    <FournisseurToasts>
      <App />
    </FournisseurToasts>
  </StrictMode>,
)

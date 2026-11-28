import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// En développement, /api est relayé vers le backend FastAPI (pas de CORS à ouvrir).
// En production, le backend sert lui-même le dossier dist/ (même origine) :
// index.html pour les pages formulaire, admin.html pour l'espace administrateur (/admin).
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      input: { formulaire: 'index.html', admin: 'admin.html' },   // chemins relatifs à la racine du projet
    },
  },
  server: {
    host: '127.0.0.1',
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})

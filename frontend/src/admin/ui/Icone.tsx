/** Icônes au trait (24 × 24, trait 1,75, extrémités arrondies), dessinées pour cette page. */
const TRACES: Record<string, string> = {
  pouce: 'M7 10.5v9H4.5v-9zM7 10.5l4-7c1.4 0 2.3 1.2 2 2.5l-.8 3.5h5.3a2 2 0 0 1 2 2.3l-1.2 6.5a2 2 0 0 1-2 1.7H7',
  pouce_bas: 'M7 13.5v-9H4.5v9zM7 13.5l4 7c1.4 0 2.3-1.2 2-2.5l-.8-3.5h5.3a2 2 0 0 0 2-2.3l-1.2-6.5a2 2 0 0 0-2-1.7H7',
  commentaire: 'M4.5 5.5h15v10h-9l-4 3.5v-3.5h-2z',
  apprentissage: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z',
  tableau: 'M4 13.5h6.5V20H4zM13.5 4H20v6.5h-6.5zM4 4h6.5v6.5H4zM13.5 13.5H20V20h-6.5z',
  documents: 'M7 3.5h7l4.5 4.5v12a.5.5 0 0 1-.5.5H7a.5.5 0 0 1-.5-.5V4a.5.5 0 0 1 .5-.5zM14 3.5V8h4.5M9.5 12.5h5M9.5 16h5',
  categories: 'M4 6.5 12 3l8 3.5-8 3.5zM4 11.5l8 3.5 8-3.5M4 16.5 12 20l8-3.5',
  formulaires: 'M6.5 3.5h11a.5.5 0 0 1 .5.5v16a.5.5 0 0 1-.5.5h-11A.5.5 0 0 1 6 20V4a.5.5 0 0 1 .5-.5zM9 8h6M9 11.5h6M9 15h3.5',
  moteur: 'M8 4h8a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4V8a4 4 0 0 1 4-4zM9.5 9.5h5v5h-5zM9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2',
  journal: 'M12 7.5V12l3 2M20.5 12a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0z',
  recherche: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM20 20l-4.8-4.8',
  chevron: 'M6.5 9.5 12 15l5.5-5.5',
  droite: 'M9.5 6.5 15 12l-5.5 5.5',
  gauche: 'M14.5 6.5 9 12l5.5 5.5',
  coche: 'M5 12.5l4.5 4.5L19 7.5',
  fermer: 'M6.5 6.5l11 11M17.5 6.5l-11 11',
  plus: 'M12 5v14M5 12h14',
  sortie: 'M14.5 4.5h4a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-4M10 16.5 14.5 12 10 7.5M14.5 12H4',
  alerte: 'M12 9v4.5M12 17h.01M10.3 4.3 3.2 17a2 2 0 0 0 1.7 3h14.2a2 2 0 0 0 1.7-3L13.7 4.3a2 2 0 0 0-3.4 0z',
  info: 'M12 11v5.5M12 7.8h.01M20.5 12a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0z',
  question: 'M9.3 9.2a2.8 2.8 0 0 1 5.4 1c0 1.9-2.7 2.3-2.7 4M12 17.3h.01M20.5 12a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0z',
  verifier: 'M9 12.2 11 14.2l4-4.4M12 3.5l7 3v5.2c0 4.3-2.9 7.5-7 8.8-4.1-1.3-7-4.5-7-8.8V6.5z',
  envoi: 'M20 4 9.5 14.5M20 4l-6.5 16-4-5.5L4 10.5z',
  conversations: 'M4 5.5h16v10.5H9.5L4 20z',
  promoteurs: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20.5a7.5 7.5 0 0 1 15 0',
  visiteurs: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20a6.5 6.5 0 0 1 13 0M16 4.3a3.5 3.5 0 0 1 0 6.4M21.5 20a6.5 6.5 0 0 0-4-6',
  externe: 'M14 4.5h5.5V10M19.5 4.5 11 13M18 14v4.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1H10',
  menu: 'M4 7h16M4 12h16M4 17h16',
  local: 'M5 5.5h14a1 1 0 0 1 1 1V15a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6.5a1 1 0 0 1 1-1zM9 20h6M12 16v4',
  nuage: 'M7 18.5h10.5a3.5 3.5 0 0 0 .4-7A6 6 0 0 0 6.3 10 4.3 4.3 0 0 0 7 18.5z',
  lieu: 'M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 1 1 13 0c0 5.4-6.5 11-6.5 11zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  demarches: 'M9 3.5h6a1 1 0 0 1 1 1v1a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1v-1a1 1 0 0 1 1-1zM8 5H6.5A1.5 1.5 0 0 0 5 6.5v12A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-12A1.5 1.5 0 0 0 17.5 5H16M9 12.5l2 2 4-4.5',
  lots: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z',
  calendrier: 'M5 5.5h14a1 1 0 0 1 1 1V19a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6.5a1 1 0 0 1 1-1zM4 10h16M8 3.5v4M16 3.5v4',
  soleil: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2.5v2M12 19.5v2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M2.5 12h2M19.5 12h2M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4',
  lune: 'M19.5 14.6A8 8 0 0 1 9.4 4.5a8 8 0 1 0 10.1 10.1z',
  haut: 'M6.5 14.5 12 9l5.5 5.5',
  bas: 'M6.5 9.5 12 15l5.5-5.5',
  corbeille: 'M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 12.5a1 1 0 0 0 1 .9h7a1 1 0 0 0 1-.9l1-12.5M10 11v5.5M14 11v5.5',
  modifier:'M4.5 19.5h4l10-10a2.8 2.8 0 0 0-4-4l-10 10zM13.5 6.5l4 4',
}

export function Icone({ nom, taille = 20, className }: { nom: keyof typeof TRACES | string; taille?: number; className?: string }) {
  return (
    <svg width={taille} height={taille} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" className={className}>
      <path d={TRACES[nom] ?? TRACES.info} />
    </svg>
  )
}

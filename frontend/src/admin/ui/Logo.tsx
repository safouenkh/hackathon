import { useState } from 'react'

/** Logo officiel (copié du PDF de l'AFI par scripts.extraire_logo), affiché sans retouche : seule sa zone utile est
 *  montrée, à l'échelle. Fichier absent (dépôt cloné sans les documents de l'AFI) : le sigle en texte. */
export function Logo({ largeur }: { largeur?: number }) {
  const [absent, setAbsent] = useState(false)
  if (absent) return <span className="logo-texte" aria-label="AFI, Agence Foncière Industrielle">AFI</span>
  return (
    <span className="logo" style={largeur ? { width: largeur } : undefined}>
      <img src="/afi/logo-afi.jpg" alt="AFI, Agence Foncière Industrielle" onError={() => setAbsent(true)} decoding="async" />
    </span>
  )
}

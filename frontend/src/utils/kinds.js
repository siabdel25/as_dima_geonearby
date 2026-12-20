/**
 * Types de lieux personnels (champ ``kind`` de l'API des favoris).
 *
 * Chaque type a une couleur et un pictogramme propres : c'est ce qui permet de
 * reconnaître d'un coup d'œil un parking, le domicile ou le travail sur la carte.
 * ``ink`` est la couleur du pictogramme quand le fond est clair (parking jaune).
 */

export const KINDS = {
  place: { value: 'place', label: 'Lieu', icon: 'geo-alt-fill', color: '#0f2540', ink: '#ffffff' },
  parking: {
    value: 'parking',
    label: 'Parking',
    icon: 'p-circle-fill',
    color: '#ffc933',
    ink: '#0f2540',
    glyph: 'P',
  },
  home: { value: 'home', label: 'Domicile', icon: 'house-fill', color: '#0a7c86', ink: '#ffffff' },
  work: { value: 'work', label: 'Travail', icon: 'briefcase-fill', color: '#5b4bc4', ink: '#ffffff' },
  other: { value: 'other', label: 'Autre', icon: 'bookmark-fill', color: '#c2410c', ink: '#ffffff' },
}

/** Ordre d'affichage dans les sélecteurs. */
export const KIND_ORDER = ['place', 'parking', 'home', 'work', 'other']

/** Métadonnées d'un type, avec repli sur « lieu » pour une valeur inconnue. */
export function kindMeta(kind) {
  return KINDS[kind] || KINDS.place
}

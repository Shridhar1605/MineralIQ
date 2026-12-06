// Add team details here when they are ready for publication.
/** @typedef {{name: string, role?: string, portrait?: string, url?: string}} Person */
/** @type {{teamName: string, campus: string, members: Person[], mentor: Person|null}} */
export const team = { teamName: '', campus: '', members: [], mentor: null };

// Website owner and contact shown in the footer and on the Feedback page
// (GIGW requires both). Leave blank until the adopting department confirms them.
/** @type {{owner: string, contactEmail: string}} */
export const site = { owner: '', contactEmail: '' };

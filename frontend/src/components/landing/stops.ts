/** The landing road's stops, shared by the page and the 3D scene (kept apart so the page doesn't load three.js). */
export const STOPS = ["Start", "Vacancy", "Screening", "Scoring", "Interview", "Feedback", "Offer", "Overview"];
/** Where each stop's copy sits on wide screens; its station is framed on the other side. */
export const PLACE = ["left", "right", "left", "right", "left", "right", "left", "left"] as const;

export const ANNOUNCEMENTS = "announcements";

/** Tells people who cannot see it that something has changed. Screen readers read it out once. */
export function announce(text: string) {
  const place = document.getElementById(ANNOUNCEMENTS);
  if (!place) return;
  // The same words again would otherwise be no change, and stay silent.
  place.textContent = "";
  setTimeout(() => (place.textContent = text), 50);
}

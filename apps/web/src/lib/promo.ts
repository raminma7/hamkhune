"use client";

/** Counts a click on a featured or sponsored item (no personal data). Never delays or breaks the navigation. */
export function promoClick(campaignId: string | null | undefined): void {
  if (!campaignId) return;
  try {
    void fetch(`/api/promo/${campaignId}/click`, { method: "POST", keepalive: true, credentials: "same-origin" }).catch(() => undefined);
  } catch {
    /* statistics only */
  }
}

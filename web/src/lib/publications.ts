import type { Publication } from "./api";

export const PLATFORM_LABEL: Record<string, string> = {
  youtube: "YouTube",
  tiktok: "TikTok",
};

export function isPublicationActive(item: Publication): boolean {
  return (
    item.status === "queued" ||
    item.status === "uploading" ||
    item.status === "processing"
  );
}

export function isPublicationUpcoming(item: Publication): boolean {
  return isPublicationActive(item) || item.status === "scheduled";
}

export function canCancelPublication(item: Publication): boolean {
  return (
    item.status === "queued" ||
    item.status === "failed" ||
    (item.platform === "tiktok" && item.status === "scheduled")
  );
}

import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { Media } from "../../api/types";
import { usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

import type { Target } from "./uploader";

/** Media of one inspection or load; refreshed while anything is still uploading or processing. */
export function useMediaList(orgId: string, target: Target) {
  const owner =
    "inspectionId" in target ? { inspection_id: target.inspectionId } : { load_id: target.loadId };
  return usePaged(
    orgKey(orgId, "media", "list", owner),
    (cursor) =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/media", {
          params: {
            path: { org_id: orgId },
            query: { ...owner, ...(cursor ? { cursor } : {}), limit: 50 },
          },
        }),
      ),
    {
      refetchInterval: (q) =>
        needsPolling(q.state.data?.pages.flatMap((p) => p.items) ?? []) ? 3000 : false,
    },
  );
}

export type Shown = "pending" | "processing" | "ready" | "failed" | "expired" | "cancelled";

/** What a person sees, derived only from the API's status fields. */
export function shownState(m: Pick<Media, "status" | "processing_status">): Shown {
  switch (m.status) {
    case "pending":
      return "pending";
    case "uploaded":
      if (m.processing_status === "queued") return "processing";
      return m.processing_status === "failed" ? "failed" : "ready";
    case "expired":
      return "expired";
    case "cancelled":
    case "deleted":
      return "cancelled";
    default:
      return "failed"; // rejected
  }
}

export const needsPolling = (items: Media[]) =>
  items.some((m) => m.status === "uploaded" && m.processing_status === "queued");

export function useMediaItem(orgId: string, mediaId: string | undefined) {
  return useQuery({
    queryKey: orgKey(orgId, "media", "detail", mediaId ?? ""),
    enabled: mediaId !== undefined,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/media/{media_id}", {
          params: { path: { org_id: orgId, media_id: mediaId ?? "" } },
        }),
      ),
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { invalidateResources, usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

type Schemas = components["schemas"];
export type Item = Schemas["ItemOut"];
export type Evidence = Schemas["EvidenceOut"];
export type ItemCreate = Schemas["ItemCreate"];
export type EvidenceCreate = Schemas["EvidenceCreate"];
export type ItemStatus = Item["status"];
export type Prediction = Schemas["PredictionOut"];
export type Review = Schemas["ReviewOut"];

// ------------------------------------------------------------------ items

export function useSurveyInventory(orgId: string, surveyId: string, status?: ItemStatus) {
  return usePaged(orgKey(orgId, "inventory", "list", surveyId, status ?? "all"), (cursor) =>
    unwrap(
      api.GET("/api/v1/orgs/{org_id}/surveys/{survey_id}/inventory-items", {
        params: {
          path: { org_id: orgId, survey_id: surveyId },
          query: { ...(status ? { status } : {}), ...(cursor ? { cursor } : {}), limit: 50 },
        },
      }),
    ),
  );
}

export function useInventoryItem(orgId: string, itemId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "inventory", "detail", itemId),
    enabled: itemId !== "",
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/inventory-items/{item_id}", {
          params: { path: { org_id: orgId, item_id: itemId } },
        }),
      ),
  });
}

export function useCreateItem(orgId: string, surveyId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: ItemCreate) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/surveys/{survey_id}/inventory-items", {
          params: { path: { org_id: orgId, survey_id: surveyId } },
          body,
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "inventory"),
  });
}

/** Confirm, withdraw or add evidence: every one answers with the updated item. */
function useItemMutation<B>(orgId: string, call: (body: B) => Promise<Item>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: call,
    onSuccess: (item) => {
      client.setQueryData(orgKey(orgId, "inventory", "detail", item.id), item);
      return invalidateResources(client, orgId, "inventory");
    },
  });
}

export function useAddEvidence(orgId: string, itemId: string) {
  return useItemMutation(orgId, (body: EvidenceCreate) =>
    unwrap(
      api.POST("/api/v1/orgs/{org_id}/inventory-items/{item_id}/evidence", {
        params: { path: { org_id: orgId, item_id: itemId } },
        body,
      }),
    ),
  );
}

export function useConfirmItem(orgId: string, itemId: string) {
  return useItemMutation(orgId, () =>
    unwrap(
      api.POST("/api/v1/orgs/{org_id}/inventory-items/{item_id}/confirm", {
        params: { path: { org_id: orgId, item_id: itemId } },
      }),
    ),
  );
}

export function useWithdrawItem(orgId: string, itemId: string) {
  return useItemMutation(orgId, (reason: string) =>
    unwrap(
      api.POST("/api/v1/orgs/{org_id}/inventory-items/{item_id}/withdraw", {
        params: { path: { org_id: orgId, item_id: itemId } },
        body: { reason },
      }),
    ),
  );
}

// ------------------------------------------- finding reviewed detections (on demand)

/** Model runs of one inspection; asked for only once a person picks the inspection. */
export function useInspectionRuns(orgId: string, inspectionId: string) {
  return usePaged(
    orgKey(orgId, "model-runs", "list", { inspection_id: inspectionId }),
    (cursor) =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/model-runs", {
          params: {
            path: { org_id: orgId },
            query: { inspection_id: inspectionId, ...(cursor ? { cursor } : {}), limit: 50 },
          },
        }),
      ),
    { enabled: inspectionId !== "" },
  );
}

/** Instance predictions (components) of one run; regions are materials, never inventory. */
export function useRunInstances(orgId: string, runId: string) {
  return usePaged(
    orgKey(orgId, "predictions", "list", runId, "instance"),
    (cursor) =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/model-runs/{run_id}/predictions", {
          params: {
            path: { org_id: orgId, run_id: runId },
            query: { type: "instance", ...(cursor ? { cursor } : {}), limit: 100 },
          },
        }),
      ),
    { enabled: runId !== "" },
  );
}

/** Photographs of one inspection (for evidence and for added detections). */
export function useInspectionPhotos(orgId: string, inspectionId: string) {
  return usePaged(
    orgKey(orgId, "media", "list", { inspection_id: inspectionId }),
    (cursor) =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/media", {
          params: {
            path: { org_id: orgId },
            query: { inspection_id: inspectionId, ...(cursor ? { cursor } : {}), limit: 50 },
          },
        }),
      ),
    { enabled: inspectionId !== "" },
  );
}

/** Reviews recorded on one photograph, including detections a person added. */
export function useMediaReviews(orgId: string, mediaId: string) {
  return usePaged(
    orgKey(orgId, "reviews", "media", mediaId),
    (cursor) =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/media/{media_id}/reviews", {
          params: {
            path: { org_id: orgId, media_id: mediaId },
            query: { ...(cursor ? { cursor } : {}), limit: 100 },
          },
        }),
      ),
    { enabled: mediaId !== "" },
  );
}

export function usePrediction(orgId: string, predictionId: string | null) {
  return useQuery({
    queryKey: orgKey(orgId, "predictions", "detail", predictionId ?? ""),
    enabled: predictionId !== null,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/predictions/{prediction_id}", {
          params: { path: { org_id: orgId, prediction_id: predictionId ?? "" } },
        }),
      ),
  });
}

// ------------------------------------------------------------- eligibility

/** The backend's rule (D-028): an instance whose current review is accepted or corrected. */
export const isEligiblePrediction = (p: Prediction): boolean =>
  p.type === "instance" && (p.review_status === "accepted" || p.review_status === "corrected");

/** The category an AI-derived item would get: the corrected label, else the prediction's. */
export const detectionLabel = (p: Prediction): string =>
  (p.review_status === "corrected" ? p.current_review?.corrected_label : null) ?? p.label ?? "—";

/** An *added* review (a missed component a person drew) may stand alone as evidence. */
export const isEligibleAddedReview = (r: Review): boolean =>
  r.decision === "added" && r.type === "instance";

export const isUsablePhoto = (m: Schemas["MediaOut"]): boolean =>
  m.kind === "image" && m.status === "uploaded";

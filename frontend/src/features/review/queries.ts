import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import type { ModelRun } from "../../api/types";
import { invalidateResources, usePaged } from "../common/paging";
import { orgKey } from "../organizations/queries";

type Schemas = components["schemas"];
export type Prediction = Schemas["PredictionOut"];
export type Review = Schemas["ReviewOut"];
export type RunInput = Schemas["ModelRunInputOut"];
export type PredictionReviewBody = Schemas["PredictionReviewCreate"];
export type AddedDetectionBody = Schemas["AddedDetectionCreate"];

/** How often a queued or running model run is refreshed. There is no push (D-027). */
export const RUN_POLL_MS = 3000;
/** The API's largest page; predictions of one photograph are read in full. */
const MAX_PAGE = 200;

export const isActiveRun = (run: Pick<ModelRun, "status">) =>
  run.status === "queued" || run.status === "running";

/** The runs of one inspection, newest first; refreshed while any of them is still working. */
export function useInspectionRuns(orgId: string, inspectionId: string, pollMs = RUN_POLL_MS) {
  return usePaged(
    orgKey(orgId, "model-runs", "by-inspection", inspectionId),
    (cursor) =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/model-runs", {
          params: {
            path: { org_id: orgId },
            query: { inspection_id: inspectionId, ...(cursor ? { cursor } : {}), limit: 20 },
          },
        }),
      ),
    {
      refetchInterval: (q) =>
        pollMs > 0 && (q.state.data?.pages.flatMap((p) => p.items) ?? []).some(isActiveRun)
          ? pollMs
          : false,
    },
  );
}

/** Start a run over every ready photograph of an open inspection. */
export function useStartRun(orgId: string, inspectionId: string) {
  const client = useQueryClient();
  return useMutation({
    // The key is made per click by the caller (``newIdempotencyKey``), never per attempt.
    mutationFn: (idempotencyKey: string) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/model-runs", {
          params: { path: { org_id: orgId }, header: { "Idempotency-Key": idempotencyKey } },
          body: { inspection_id: inspectionId },
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "model-runs"),
  });
}

/** Cancel, reconcile or retry one run. Retry starts a new run and resolves to it. */
export function useRunAction(orgId: string, runId: string) {
  const client = useQueryClient();
  const path = { org_id: orgId, run_id: runId };
  const refresh = () => invalidateResources(client, orgId, "model-runs", "predictions");
  return {
    cancel: useMutation({
      mutationFn: () =>
        unwrap(api.POST("/api/v1/orgs/{org_id}/model-runs/{run_id}/cancel", { params: { path } })),
      onSuccess: refresh,
    }),
    reconcile: useMutation({
      mutationFn: () =>
        unwrap(
          api.POST("/api/v1/orgs/{org_id}/model-runs/{run_id}/reconcile", { params: { path } }),
        ),
      onSuccess: refresh,
    }),
    retry: useMutation({
      mutationFn: (idempotencyKey: string) =>
        unwrap(
          api.POST("/api/v1/orgs/{org_id}/model-runs/{run_id}/retry", {
            params: { path, header: { "Idempotency-Key": idempotencyKey } },
          }),
        ),
      onSuccess: refresh,
    }),
  };
}

/** What happened to each photograph of a run (only read when someone opens the list). */
export function useRunInputs(orgId: string, runId: string, enabled: boolean) {
  return usePaged(
    orgKey(orgId, "model-runs", "inputs", runId),
    (cursor) =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/model-runs/{run_id}/inputs", {
          params: {
            path: { org_id: orgId, run_id: runId },
            query: { ...(cursor ? { cursor } : {}), limit: 50 },
          },
        }),
      ),
    { enabled },
  );
}

/** Every prediction a run made for one photograph (all pages, so no box is dropped). */
export function usePhotoPredictions(
  orgId: string,
  run: Pick<ModelRun, "id" | "status"> | null,
  mediaId: string,
  pollMs = RUN_POLL_MS,
) {
  const runId = run?.id ?? "";
  const client = useQueryClient();
  const active = run ? isActiveRun(run) : false;
  const wasActive = useRef(active);
  // Polling stops when the run finishes; read once more so the last results are not missed.
  useEffect(() => {
    if (wasActive.current && !active) {
      void client.invalidateQueries({ queryKey: orgKey(orgId, "predictions", "by-photo", runId) });
      void client.invalidateQueries({ queryKey: orgKey(orgId, "model-runs", "inputs", runId) });
    }
    wasActive.current = active;
  }, [active, client, orgId, runId]);
  return useQuery({
    queryKey: orgKey(orgId, "predictions", "by-photo", runId, mediaId),
    enabled: runId !== "" && mediaId !== "",
    refetchInterval: active && pollMs > 0 ? pollMs : false,
    queryFn: async () => {
      const all: Prediction[] = [];
      let cursor: string | undefined;
      do {
        const page = await unwrap(
          api.GET("/api/v1/orgs/{org_id}/model-runs/{run_id}/predictions", {
            params: {
              path: { org_id: orgId, run_id: runId },
              query: { media_asset_id: mediaId, limit: MAX_PAGE, ...(cursor ? { cursor } : {}) },
            },
          }),
        );
        all.push(...page.items);
        cursor = page.next_cursor ?? undefined;
      } while (cursor);
      return all;
    },
  });
}

/** A prediction's append-only review history (newest decides the current state). */
export function usePredictionReviews(orgId: string, predictionId: string, enabled: boolean) {
  return useQuery({
    queryKey: orgKey(orgId, "reviews", "prediction", predictionId),
    enabled,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/orgs/{org_id}/predictions/{prediction_id}/reviews", {
          params: {
            path: { org_id: orgId, prediction_id: predictionId },
            query: { limit: MAX_PAGE },
          },
        }),
      ).then((page) => page.items),
  });
}

export function useReviewPrediction(orgId: string, predictionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: PredictionReviewBody) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/predictions/{prediction_id}/reviews", {
          params: { path: { org_id: orgId, prediction_id: predictionId } },
          body,
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "predictions", "reviews"),
  });
}

/** Every review of one photograph; the ``added`` ones are detections a person drew. */
export function useMediaReviews(orgId: string, mediaId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "reviews", "media", mediaId),
    enabled: mediaId !== "",
    queryFn: async () => {
      const all: Review[] = [];
      let cursor: string | undefined;
      do {
        const page = await unwrap(
          api.GET("/api/v1/orgs/{org_id}/media/{media_id}/reviews", {
            params: {
              path: { org_id: orgId, media_id: mediaId },
              query: { limit: MAX_PAGE, ...(cursor ? { cursor } : {}) },
            },
          }),
        );
        all.push(...page.items);
        cursor = page.next_cursor ?? undefined;
      } while (cursor);
      return all;
    },
  });
}

export function useAddDetection(orgId: string, mediaId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: AddedDetectionBody) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/media/{media_id}/reviews", {
          params: { path: { org_id: orgId, media_id: mediaId } },
          body,
        }),
      ),
    onSuccess: () => invalidateResources(client, orgId, "reviews"),
  });
}

import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";

import type { Inspection, Media } from "../../api/types";
import { LoadingState } from "../../components/States";
import { can } from "../../lib/permissions";
import { ActionError } from "../common/ui";
import { useMediaList } from "../media/queries";
import { useOrg } from "../organizations/OrgContext";

import { ModelRunsSection, TechnicalRunHistory } from "./ModelRunsSection";
import { useInspectionRuns, useRunInputs } from "./queries";

const LazyPhotoViewer = lazy(async () => ({
  default: (await import("./PhotoViewer")).PhotoViewer,
}));

function sortVideoFrames(frames: Media[]): Media[] {
  return [...frames].sort((a, b) => (a.frame_index ?? 0) - (b.frame_index ?? 0));
}

function orderAnalysableImages(images: Media[]): Media[] {
  const byGroup = new Map<string, Media[]>();
  for (const img of images) {
    const key = img.parent_media_id ?? img.id;
    const group = byGroup.get(key) ?? [];
    group.push(img);
    byGroup.set(key, group);
  }
  const ordered: Media[] = [];
  for (const group of byGroup.values()) {
    ordered.push(
      ...(group.length > 1 && group[0]?.parent_media_id ? sortVideoFrames(group) : group),
    );
  }
  return ordered;
}

/**
 * Coordinates AI model runs and the focal AI Inspection Results Workbench across
 * both uploaded photographs and FFmpeg-extracted video frames: auto-opens results
 * once a user-initiated run succeeds, exposes "View AI results" for historical runs,
 * and keeps technical tables tucked away.
 */
export function ReviewWorkspace({
  inspection,
  openMediaId,
  onOpenMedia,
}: {
  inspection: Inspection;
  openMediaId: string | null;
  onOpenMedia: (mediaId: string | null) => void;
}) {
  const { orgId, membership } = useOrg();
  const [chosenRunId, setChosenRunId] = useState<string | null>(null);
  const [initiatedRunId, setInitiatedRunId] = useState<string | null>(null);
  const autoOpenedRuns = useRef<Set<string>>(new Set());
  const workbenchRef = useRef<HTMLDivElement>(null);

  const media = useMediaList(orgId, { inspectionId: inspection.id });
  const runs = useInspectionRuns(orgId, inspection.id);

  const allMedia = useMemo(() => media.data?.pages.flatMap((p) => p.items) ?? [], [media.data]);
  // Every ready image in the inspection (standalone photos + sorted child video frames).
  const analysableImages = useMemo(
    () =>
      orderAnalysableImages(
        allMedia.filter((m) => m.kind === "image" && m.processing_status === "succeeded"),
      ),
    [allMedia],
  );
  const standalonePhotos = useMemo(
    () => analysableImages.filter((m) => !m.parent_media_id),
    [analysableImages],
  );
  const videos = useMemo(() => allMedia.filter((m) => m.kind === "video"), [allMedia]);
  const processingVideosCount = useMemo(
    () => videos.filter((v) => v.status === "uploaded" && v.processing_status === "queued").length,
    [videos],
  );

  const allRuns = useMemo(() => runs.data?.pages.flatMap((p) => p.items) ?? [], [runs.data]);
  const selectedRun = allRuns.find((r) => r.id === chosenRunId) ?? allRuns[0] ?? null;
  const trackedRun = initiatedRunId ? (allRuns.find((r) => r.id === initiatedRunId) ?? null) : null;

  const needInputsRunId =
    trackedRun && (trackedRun.status === "succeeded" || trackedRun.status === "partially_succeeded")
      ? trackedRun.id
      : selectedRun && selectedRun.status === "partially_succeeded"
        ? selectedRun.id
        : "";
  const inputsQuery = useRunInputs(orgId, needInputsRunId, needInputsRunId !== "");
  const runInputs = useMemo(
    () => inputsQuery.data?.pages.flatMap((p) => p.items) ?? [],
    [inputsQuery.data],
  );

  const failedInputIds = useMemo(
    () => new Set(runInputs.filter((i) => i.status === "failed").map((i) => i.media_asset_id)),
    [runInputs],
  );

  // Resolve whether openMediaId points to a video, an extracted frame, or a standalone photo.
  const viewerState = useMemo(() => {
    if (!openMediaId) {
      return { activeVideo: null as Media | null, items: standalonePhotos, index: -1 };
    }
    const openedVideo = videos.find((v) => v.id === openMediaId);
    if (openedVideo) {
      const frames = sortVideoFrames(
        analysableImages.filter((m) => m.parent_media_id === openedVideo.id),
      );
      return { activeVideo: openedVideo, items: frames, index: frames.length > 0 ? 0 : -1 };
    }
    const openedImage = analysableImages.find((m) => m.id === openMediaId);
    if (openedImage?.parent_media_id) {
      const parent = videos.find((v) => v.id === openedImage.parent_media_id) ?? null;
      const frames = sortVideoFrames(
        analysableImages.filter((m) => m.parent_media_id === openedImage.parent_media_id),
      );
      return {
        activeVideo: parent,
        items: frames,
        index: frames.findIndex((f) => f.id === openedImage.id),
      };
    }
    return {
      activeVideo: null as Media | null,
      items: standalonePhotos,
      index: standalonePhotos.findIndex((p) => p.id === openMediaId),
    };
  }, [openMediaId, videos, analysableImages, standalonePhotos]);

  const isViewerOpen = viewerState.index >= 0;

  // Automatically open the workbench once a run started by this user reaches a terminal viewable state.
  useEffect(() => {
    if (!initiatedRunId || autoOpenedRuns.current.has(initiatedRunId)) return;
    if (!trackedRun) return;
    if (trackedRun.status !== "succeeded" && trackedRun.status !== "partially_succeeded") return;
    if (analysableImages.length === 0) return;

    const succeededSet = new Set(
      runInputs.filter((inp) => inp.status === "succeeded").map((inp) => inp.media_asset_id),
    );
    if (inputsQuery.isLoading && succeededSet.size === 0) return;

    const target = analysableImages.find((p) => succeededSet.has(p.id)) ?? analysableImages[0];
    if (!target) return;

    autoOpenedRuns.current.add(initiatedRunId);
    onOpenMedia(target.id);
    workbenchRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [initiatedRunId, trackedRun, analysableImages, runInputs, inputsQuery.isLoading, onOpenMedia]);

  const handleOpenResults = (runId: string) => {
    setChosenRunId(runId);
    const firstValid =
      analysableImages.find((p) => !failedInputIds.has(p.id)) ?? analysableImages[0];
    if (firstValid) {
      onOpenMedia(
        openMediaId && analysableImages.some((p) => p.id === openMediaId)
          ? openMediaId
          : firstValid.id,
      );
    }
    workbenchRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  };

  return (
    <>
      <ActionError error={runs.error} />
      <ModelRunsSection
        orgId={orgId}
        inspectionId={inspection.id}
        inspectionContext={inspection.context}
        inspectionStatus={inspection.status}
        runs={allRuns}
        photos={analysableImages}
        processingVideosCount={processingVideosCount}
        selectedRunId={selectedRun?.id ?? null}
        hasOpenPhoto={isViewerOpen}
        showHistoryDrawer={false}
        onOpenResults={handleOpenResults}
        onStarted={(id) => {
          setChosenRunId(id);
          setInitiatedRunId(id);
        }}
      />

      <div ref={workbenchRef}>
        {isViewerOpen ? (
          <Suspense fallback={<LoadingState />}>
            <LazyPhotoViewer
              orgId={orgId}
              photos={viewerState.items}
              index={viewerState.index}
              activeVideo={viewerState.activeVideo}
              run={selectedRun}
              allRuns={allRuns}
              failedInputIds={failedInputIds}
              canReview={
                inspection.context !== "pre_demolition" && can(membership.role, "review.submit")
              }
              onSelectPhoto={onOpenMedia}
              onSelectRun={setChosenRunId}
              onClose={() => onOpenMedia(null)}
            />
          </Suspense>
        ) : null}
      </div>

      <TechnicalRunHistory
        orgId={orgId}
        inspectionStatus={inspection.status}
        runs={allRuns}
        photos={analysableImages}
        selectedRunId={selectedRun?.id ?? null}
        onOpenResults={handleOpenResults}
        onStarted={(id) => {
          setChosenRunId(id);
          setInitiatedRunId(id);
        }}
      />
    </>
  );
}

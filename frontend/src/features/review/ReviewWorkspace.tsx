import { useState } from "react";

import type { Inspection } from "../../api/types";
import { can } from "../../lib/permissions";
import { canOpen } from "../media/MediaGallery";
import { useMediaList } from "../media/queries";
import { useOrg } from "../organizations/OrgContext";

import { ModelRunsSection } from "./ModelRunsSection";
import { PhotoViewer } from "./PhotoViewer";
import { useInspectionRuns } from "./queries";

/**
 * The review half of an inspection: the open photograph with the selected run's
 * predictions, then the model runs. Shares the media list query with the gallery.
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
  const runs = useInspectionRuns(orgId, inspection.id);
  const media = useMediaList(orgId, { inspectionId: inspection.id });
  const [chosenRunId, setChosenRunId] = useState<string | null>(null);

  const allRuns = runs.data?.pages.flatMap((p) => p.items) ?? [];
  // Default: the newest run (the list is newest first).
  const selectedRun = allRuns.find((r) => r.id === chosenRunId) ?? allRuns[0] ?? null;
  const items = media.data?.pages.flatMap((p) => p.items) ?? [];
  const photos = items.filter(canOpen);
  const open = photos.find((m) => m.id === openMediaId);

  return (
    <>
      {open ? (
        <PhotoViewer
          key={open.id}
          inspection={inspection}
          media={open}
          photos={photos}
          run={selectedRun}
          canReview={can(membership.role, "review.submit")}
          onNavigate={onOpenMedia}
          onClose={() => onOpenMedia(null)}
        />
      ) : null}
      <ModelRunsSection
        inspection={inspection}
        runs={runs}
        selectedRun={selectedRun}
        onSelect={setChosenRunId}
        canWrite={can(membership.role, "inspection.write")}
        photos={items}
      />
    </>
  );
}

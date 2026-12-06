import { useId, useState } from "react";

import { describeError } from "../../api/problem";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { FormCard, FormError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./inventory.module.css";
import { DetectionPicker, PhotoPicker, type DetectionRef } from "./pickers";
import { useAddEvidence, type EvidenceCreate, type Item } from "./queries";

type Kind = "photo" | "detection";

/**
 * Another photograph or reviewed detection of the same component (D-028). An item has at
 * most one primary evidence, so "primary" is offered only while it has none.
 */
export function AddEvidenceForm({ item, onDone }: { item: Item; onDone: () => void }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const toast = useToast();
  const add = useAddEvidence(orgId, item.id);
  const [kind, setKind] = useState<Kind>("photo");
  const [photo, setPhoto] = useState<string | null>(null);
  const [detection, setDetection] = useState<DetectionRef | null>(null);
  const evidence = item.evidence ?? [];
  const hasPrimary = evidence.some((e) => e.role === "primary");
  const [role, setRole] = useState<EvidenceCreate["role"]>(hasPrimary ? "supporting" : "primary");
  const [error, setError] = useState<string | null>(null);
  const kindGroup = useId();
  const roleGroup = useId();
  const plainPhotos = new Set(
    evidence.filter((e) => !e.prediction_id && !e.human_review_id).map((e) => e.media_asset_id),
  );

  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    const ref = kind === "photo" ? (photo ? { media_asset_id: photo } : null) : detection;
    if (!ref) {
      setError(
        kind === "photo"
          ? t("inventory.choosePhotoFirstErr")
          : t("inventory.chooseDetectionFirstErr"),
      );
      return;
    }
    add.mutate(
      { ...ref, role },
      {
        onSuccess: () => {
          toast.push("info", t("inventory.evidenceAddedToast"));
          onDone();
        },
        onError: (err) => setError(describeError(err)),
      },
    );
  };

  return (
    <FormCard
      title={t("inventory.addEvidenceTitle")}
      onSubmit={submit}
      submit={t("inventory.addEvidenceSubmit")}
      busy={add.isPending}
      onCancel={onDone}
    >
      <fieldset className={styles.tabs}>
        <legend>{t("inventory.evidenceLegend")}</legend>
        <label>
          <input
            type="radio"
            name={kindGroup}
            checked={kind === "photo"}
            onChange={() => setKind("photo")}
          />
          {t("inventory.aPhotographOpt")}
        </label>
        <label>
          <input
            type="radio"
            name={kindGroup}
            checked={kind === "detection"}
            onChange={() => setKind("detection")}
          />
          {t("inventory.aReviewedDetectionOpt")}
        </label>
      </fieldset>
      {kind === "photo" ? (
        <PhotoPicker
          surveyId={item.survey_id}
          value={photo}
          onChange={setPhoto}
          exclude={plainPhotos}
        />
      ) : (
        <>
          <p className={styles.notice}>{t("inventory.sameCategoryNotice")}</p>
          <DetectionPicker
            surveyId={item.survey_id}
            category={item.category}
            value={detection}
            onChange={setDetection}
          />
        </>
      )}
      <fieldset className={styles.tabs}>
        <legend>{t("inventory.roleLegend")}</legend>
        <label>
          <input
            type="radio"
            name={roleGroup}
            checked={role === "supporting"}
            onChange={() => setRole("supporting")}
          />
          {t("inventory.supportingRoleOpt")}
        </label>
        <label>
          <input
            type="radio"
            name={roleGroup}
            checked={role === "primary"}
            disabled={hasPrimary}
            onChange={() => setRole("primary")}
          />
          {t("inventory.primaryRoleOpt")}
          {hasPrimary ? t("inventory.alreadySetSuffix") : ""}
        </label>
      </fieldset>
      <FormError message={error} />
    </FormCard>
  );
}

// EXPECTED FIXTURE for the UI acceptance test: what annotator A intends to draw (image coordinates of the displayed,
// EXIF-oriented 1280x960 frame). The drawing script reads this; the comparison (compare.py) reads expected.json
// written from it. Order = drawing order = intended stacking order (each later shape is sent to the foreground).
export const EXPECTED = {
  "fimg-15c788687c339986.png": {
    shapes: [
      { label: "soil_fines", pts: [[20, 60], [1200, 60], [1230, 880], [20, 930]], front: false,
        attrs: { surface_obscured: "dust", label_confidence: "uncertain" } },
      { label: "masonry_brick", pts: [[200, 200], [600, 200], [600, 500], [200, 500]], front: true,
        attrs: { brick_subtype: "clay_fired", object_type: "object", occlusion: "partial" } },
      { label: "concrete", pts: [[700, 150], [1100, 150], [1100, 450], [700, 450]], front: true,
        attrs: { cementitious_subtype: "fibre_cement", hz_asbestos_suspect: "true", label_confidence: "uncertain" } },
      { label: "unknown", pts: [[960, 610], [1140, 610], [1140, 790], [960, 790]], front: true,
        attrs: { reason: "coated_or_dusty", best_guess: "glass", boundary_uncertain: "true" } },
      { label: "masonry_block_other", pts: [[450, 400], [800, 400], [800, 700], [450, 700]], front: true,
        attrs: { block_subtype: "aac", object_type: "object", truncated: "false" } },
    ],
    tag: { segmentation_status: "complete" },
  },
  "fimg-47001a24859b2bea.png": {
    shapes: [
      { label: "mixed", pts: [[20, 60], [1200, 60], [1200, 900], [20, 900]], front: false,
        attrs: { mixed_components: "soil_fines, masonry_brick", dominant_component: "soil_fines" } },
      { label: "plastic_rigid", pts: [[200, 200], [380, 200], [380, 500], [200, 500]], front: true, group: 1,
        attrs: { object_type: "object", occlusion: "heavy" } },
      { label: "plastic_rigid", pts: [[420, 200], [600, 200], [600, 500], [420, 500]], front: true, group: 1,
        attrs: { object_type: "object", occlusion: "heavy" } },
    ],
    tag: { segmentation_status: "partial", extra_materials_present: "glass" },
  },
};

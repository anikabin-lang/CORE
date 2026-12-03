// The backend's state tables, restated for the fake (the frontend has its own copy in lib/lifecycle).
export const PROJECT: Record<string, string[]> = {
  planned: ["active", "archived"],
  active: ["completed", "archived"],
  completed: ["archived"],
  archived: [],
};
export const SURVEY: Record<string, string[]> = {
  draft: ["in_progress"],
  in_progress: ["completed"],
  completed: [],
};
export const LOAD: Record<string, string[]> = {
  received: ["inspecting", "accepted", "rejected"],
  inspecting: ["reviewed", "accepted", "rejected"],
  reviewed: ["inspecting", "accepted", "rejected"],
  accepted: [],
  rejected: [],
};
export const INSPECTION_ACCEPTS = {
  surveys: ["draft", "in_progress"],
  loads: ["received", "inspecting", "reviewed"],
};

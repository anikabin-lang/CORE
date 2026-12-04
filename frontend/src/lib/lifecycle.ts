/**
 * The backend's state machines (``modules/lifecycle.py``), used to offer only the
 * moves it accepts. A 409 from the server is still shown if the state changed meanwhile.
 */
type Machine = Record<string, readonly string[]>;

export const PROJECT: Machine = {
  planned: ["active", "archived"],
  active: ["completed", "archived"],
  completed: ["archived"],
  archived: [],
};
export const SURVEY: Machine = {
  draft: ["in_progress"],
  in_progress: ["completed"],
  completed: [],
};
export const LOAD: Machine = {
  received: ["inspecting", "accepted", "rejected"],
  inspecting: ["reviewed", "accepted", "rejected"],
  reviewed: ["inspecting", "accepted", "rejected"],
  accepted: [],
  rejected: [],
};

export const nextStates = (machine: Machine, current: string): readonly string[] =>
  machine[current] ?? [];

/** Parent states that still accept new children. */
export const PROJECT_ACCEPTS_CHILDREN = ["planned", "active"];
export const SURVEY_ACCEPTS_INSPECTIONS = ["draft", "in_progress"];
export const LOAD_ACCEPTS_INSPECTIONS = ["received", "inspecting", "reviewed"];

export const label = (value: string): string => value.replaceAll("_", " ");

/** The same words with a capital first letter, for the start of a line. */
export const sentence = (value: string): string => {
  const s = label(value);
  return s.charAt(0).toUpperCase() + s.slice(1);
};

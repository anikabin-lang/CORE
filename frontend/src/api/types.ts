import type { components } from "./schema";

type Schemas = components["schemas"];

export type Me = Schemas["MeResponse"];
export type Membership = Schemas["MembershipOut"];
export type Organization = Schemas["OrganizationOut"];
export type ModelRun = Schemas["ModelRunOut"];
export type Role = Membership["role"];

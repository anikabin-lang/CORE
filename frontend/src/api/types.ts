import type { components } from "./schema";

type Schemas = components["schemas"];

export type Me = Schemas["MeResponse"];
export type Membership = Schemas["MembershipOut"];
export type Organization = Schemas["OrganizationOut"];
export type ModelRun = Schemas["ModelRunOut"];
export type Role = Membership["role"];

export type Site = Schemas["SiteOut"];
export type SiteCreate = Schemas["SiteCreate"];
export type Project = Schemas["ProjectOut"];
export type Building = Schemas["BuildingOut"];
export type Survey = Schemas["SurveyOut"];
export type Load = Schemas["LoadOut"];
export type LoadDetail = Schemas["LoadDetail"];
export type Weighbridge = Schemas["WeighbridgeOut"];
export type Inspection = Schemas["InspectionOut"];
export type Media = Schemas["MediaOut"];
export type DashboardSummary = Schemas["DashboardSummary"];
export type UploadInstructions = Schemas["UploadInstructions"];

import type { Role } from "../../api/types";
import { tStandalone } from "../../i18n/I18nProvider";

export const roleLabel = (role: Role): string => tStandalone(`roles.${role}`);

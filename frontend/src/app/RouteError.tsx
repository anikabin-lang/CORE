import { Link, isRouteErrorResponse, useRouteError } from "react-router";

import { describeError, isApiError } from "../api/problem";
import { useI18n } from "../i18n/I18nProvider";

import { StatusScreen } from "./StatusScreen";

/** Route-level error boundary: a thrown error or a missing page, with a way home. */
export function RouteError() {
  const { t } = useI18n();
  const error = useRouteError();
  if (isRouteErrorResponse(error) && error.status === 404) return <NotFound />;
  return (
    <StatusScreen
      code={t("common.errorCode")}
      title={t("common.somethingWentWrong")}
      actions={
        <>
          <Link to="/">{t("common.backToWorkspace")}</Link>
          <a href={window.location.href}>{t("common.reloadPage")}</a>
        </>
      }
    >
      <p>{isApiError(error) ? describeError(error) : t("common.unexpectedError")}</p>
    </StatusScreen>
  );
}

/** The ``*`` route: no such page (a normal outcome, not a thrown error). */
export function NotFound() {
  const { t } = useI18n();
  return (
    <StatusScreen
      code={t("common.notFoundCode")}
      title={t("common.pageNotFound")}
      actions={
        <>
          <Link to="/">{t("common.backToWorkspace")}</Link>
          <Link to="/overview">{t("common.coreStory")}</Link>
        </>
      }
    >
      <p>{t("common.notFoundText")}</p>
    </StatusScreen>
  );
}

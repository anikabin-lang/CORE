import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

import { setUnauthorizedHandler } from "../api/client";
import { describeError, isApiError } from "../api/problem";
import { ToastProvider, useToast } from "../components/Toasts";
import { expiredKey, meKey } from "../features/auth/queries";
import { I18nProvider, tStandalone } from "../i18n/I18nProvider";

type Notify = (message: string) => void;

/** Retry only what can succeed later: network failures and 5xx, never a 4xx. */
function shouldRetry(count: number, error: unknown): boolean {
  if (isApiError(error) && error.status < 500) return false;
  return count < 2;
}

export function createQueryClient(notify: Notify, retryDelay?: number): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: shouldRetry,
        refetchOnWindowFocus: false,
        ...(retryDelay === undefined ? {} : { retryDelay }),
      },
    },
    // An unexpected mutation failure is shown as a toast; forms show their own
    // validation problems inline, so 4xx other than 403 are left to them.
    mutationCache: new MutationCache({
      onError: (error, _v, _c, mutation) => {
        if (mutation.meta?.handled) return;
        if (isApiError(error) && error.status < 500 && error.status !== 403) return;
        notify(describeError(error));
      },
    }),
    queryCache: new QueryCache(),
  });
}

function SessionWatcher({ client }: { client: QueryClient }) {
  const toast = useToast();
  useEffect(() => {
    setUnauthorizedHandler(() => {
      // A request that needed a session got 401: the session ended. Protected
      // routes see the signed-out state and the login page says why.
      client.setQueryData(expiredKey, true);
      client.setQueryData(meKey, null);
      toast.push("info", tStandalone("nav.sessionEndedToast"));
    });
    return () => setUnauthorizedHandler(null);
  }, [client, toast]);
  return null;
}

function Inner({ children, retryDelay }: { children: ReactNode; retryDelay?: number }) {
  const toast = useToast(); // stable for the life of the provider
  const [client] = useState(() =>
    createQueryClient((message) => toast.push("error", message), retryDelay),
  );
  return (
    <QueryClientProvider client={client}>
      <SessionWatcher client={client} />
      {children}
    </QueryClientProvider>
  );
}

export function Providers({ children, retryDelay }: { children: ReactNode; retryDelay?: number }) {
  return (
    <I18nProvider>
      <ToastProvider>
        <Inner {...(retryDelay === undefined ? {} : { retryDelay })}>{children}</Inner>
      </ToastProvider>
    </I18nProvider>
  );
}

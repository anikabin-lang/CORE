import { useInfiniteQuery, type InfiniteData, type QueryClient } from "@tanstack/react-query";

import { orgKey } from "../organizations/queries";

interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

/** Cursor pages as one list; ``fetchNextPage`` is the "Load more" button. */
export function usePaged<T>(
  key: readonly unknown[],
  fetchPage: (cursor: string | undefined) => Promise<Page<T>>,
  options: {
    enabled?: boolean;
    refetchInterval?:
      | number
      | false
      | ((q: { state: { data: InfiniteData<Page<T>> | undefined } }) => number | false);
  } = {},
) {
  return useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam }) => fetchPage(pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    ...options,
  });
}

/** Refetch every cached list and detail of the named resources in one organisation. */
export function invalidateResources(client: QueryClient, orgId: string, ...names: string[]) {
  return Promise.all(
    names.map((name) => client.invalidateQueries({ queryKey: orgKey(orgId, name) })),
  );
}

import { EmptyState } from "../../components/States";

/** A navigation target whose screens are built in a later task. */
export function PlaceholderPage({ title }: { title: string }) {
  return (
    <>
      <h1>{title}</h1>
      <EmptyState title="Not built yet">This area is part of a later task.</EmptyState>
    </>
  );
}

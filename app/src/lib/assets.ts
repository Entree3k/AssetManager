import type { MediaItem } from "./types";

/** Every season of a show has a poster on disk (mirrors store.seasons_complete).
 * The server's season count is the target; without one, any season poster counts. */
export function seasonsComplete(item: Pick<MediaItem, "assets" | "child_count">): boolean {
  const onDisk = item.assets?.seasons ?? 0;
  return item.child_count ? onDisk >= item.child_count : onDisk > 0;
}

/** "2 of 5 season posters" for tooltips. */
export function seasonsLabel(item: Pick<MediaItem, "assets" | "child_count">): string {
  const onDisk = item.assets?.seasons ?? 0;
  return item.child_count ? `${onDisk} of ${item.child_count} season posters` : `${onDisk} season posters`;
}

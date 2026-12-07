/** Select distinct manifest payloads for review, not independent sensor exposures. */
export function nearestGroundAddressOriginals(
  frames: readonly { sha256?: string }[],
  center: number,
  excluded: string
): [number, number, number] | undefined {
  const valid = (value: string | undefined) => !!value && /^[a-f0-9]{64}$/.test(value) && value !== excluded;
  const middle = frames[center]?.sha256;
  if (!Number.isInteger(center) || center < 0 || !valid(middle)) return;
  // Preserve the main image and the existing manual range (eight frames per side).
  // Choose the smallest enclosing half-window, then the smallest total distance.
  for (let radius = 1; radius <= 8; radius++) {
    for (let distance = radius + 1; distance <= radius * 2; distance++) {
      for (let before = distance - radius; before <= radius; before++) {
        const after = distance - before;
        const earlier = frames[center - before]?.sha256;
        const later = frames[center + after]?.sha256;
        if (valid(earlier) && valid(later) && new Set([earlier, middle, later]).size === 3)
          return [center - before, center, center + after];
      }
    }
  }
}

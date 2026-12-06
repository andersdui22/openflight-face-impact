import { expect, it } from 'vitest';
import { studioSoleMatchesClubAxes } from './groundSoleClubBinding';

it('matches only explicitly declared right club axes and preserves compatible generic legacy cases', () => {
  expect(studioSoleMatchesClubAxes('right', 'right')).toBe(true);
  expect(studioSoleMatchesClubAxes('right', undefined)).toBe(false);
  expect(studioSoleMatchesClubAxes('right', 'left')).toBe(false);
  expect(studioSoleMatchesClubAxes(undefined, 'right')).toBe(false);
  expect(studioSoleMatchesClubAxes('left', null)).toBe(true);
  expect(studioSoleMatchesClubAxes(undefined, undefined)).toBe(true);
});

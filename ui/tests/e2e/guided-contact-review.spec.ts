import { expect, test } from '@playwright/test';
import { gotoApp } from './helpers';

for (const useSaved of [false, true]) {
  test(
    'binds original pixels without writing history using ' +
      (useSaved ? 'saved club optics after reload' : 'separate session optics'),
    async ({ page }) => {
      await page.setViewportSize({ width: 800, height: 480 });
      const duplicateKeys: string[] = [];
      page.on('console', (message) => {
        if (message.text().includes('Encountered two children with the same key')) duplicateKeys.push(message.text());
      });
      const [calibration, shot] = ['a'.repeat(32), 'b'.repeat(32)];
      const mode = { width: 320, height: 180, pixel_format: 'GREY8' };
      const hashes = ['1'.repeat(64), '2'.repeat(64)];
      const optics = {
        schema: 'openflight-real-shot-calibration-candidate-v1',
        recording_id: calibration,
        camera_identity: 'synthetic-mode-test',
        mode,
        optics: { fit_rms_px: 0.15, held_out_rms_px: [0.3, 0.35] },
        geometry: null,
        candidate_sha256: 'c'.repeat(64),
      };
      const markers = [
        [41, 59],
        [113, 52],
        [45, 110],
        [109, 124],
      ];
      const rim = Array.from({ length: 8 }, (_, index) => {
        const angle = (index * Math.PI) / 4;
        return [Math.round(182 + 34 * Math.cos(angle)), Math.round(83 + 34 * Math.sin(angle))];
      });
      const outline = [
        [-40, -20],
        [40, -20],
        [40, 20],
        [-40, 20],
      ];
      await gotoApp(page);
      const image = await page.evaluate(
        ({ markers, rim }) => {
          const canvas = document.createElement('canvas');
          canvas.width = 320;
          canvas.height = 180;
          const ctx = canvas.getContext('2d')!;
          ctx.fillStyle = '#232323';
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          ctx.fillStyle = '#626262';
          ctx.fillRect(32, 42, 105, 93);
          ctx.fillStyle = '#eeeeee';
          for (const [x, y] of markers) {
            ctx.beginPath();
            ctx.arc(x, y, 3, 0, 2 * Math.PI);
            ctx.fill();
          }
          ctx.fillStyle = '#c2c2c2';
          ctx.beginPath();
          ctx.arc(182, 83, 34, 0, 2 * Math.PI);
          ctx.fill();
          ctx.strokeStyle = '#d5d5d5';
          ctx.beginPath();
          for (const [x, y] of rim) ctx.lineTo(x, y);
          ctx.closePath();
          return canvas.toDataURL().split(',')[1];
        },
        { markers, rim }
      );
      await page.route('**/api/face-impact/camera-setup/continuous-list', (route) =>
        route.fulfill({ json: { recordings: [calibration, shot] } })
      );
      await page.route('**/api/face-impact/camera-setup/continuous-open', (route) =>
        route.fulfill({
          json: {
            id: route.request().postDataJSON().id,
            mode,
            identity: { opened: optics.camera_identity },
            state: 'complete',
            frames: hashes.map((sha256, index) => ({ index, sha256, driver_sample: null })),
          },
        })
      );
      await page.route('**/api/face-impact/camera-setup/continuous-frame', (route) =>
        route.fulfill({ contentType: 'image/png', body: Buffer.from(image, 'base64') })
      );
      await page.route('**/api/face-impact/camera-setup/continuous-calibrate', (route) =>
        route.fulfill({ json: optics })
      );
      let n = 0;
      await page.route('**/api/face-impact/camera-setup/continuous-impact-draft-review', (route) => {
        n++;
        const payload = route.request().postDataJSON();
        expect(payload).toMatchObject({
          id: shot,
          departure_confirmed: true,
          check_marker_holdout: true,
          marker_ids_in_face_order: ['A', 'B', 'C', 'D'],
          face_reference: { model_id: 'measured iron', face_outline_xy_mm: outline },
          annotations: hashes.map((frame_sha256, index) => ({
            index,
            frame_sha256,
            source: 'operator_manual_visual_annotation',
          })),
          phase_hypotheses: [0.5, 0.4, 0.6],
        });
        expect(payload.optics_candidate_json).toBe(JSON.stringify(optics));
        expect(payload).not.toHaveProperty('history_profile');
        if (useSaved) expect(payload).not.toHaveProperty('check_coupled_sensitivity');
        else expect(payload.check_coupled_sensitivity).toBe(true);
        for (const frame of payload.annotations) {
          expect(frame.rim_xy_px).toHaveLength(8);
          expect(Object.keys(frame.marker_xy_px_by_id)).toEqual(['A', 'B', 'C', 'D']);
          Object.values(frame.marker_xy_px_by_id).forEach((point, index) => {
            const [x, y] = point as number[];
            expect(Math.abs(x - markers[index][0])).toBeLessThan(1.1);
            expect(Math.abs(y - markers[index][1])).toBeLessThan(1.1);
          });
        }
        return route.fulfill({
          json: {
            recording_id: shot,
            archived: false,
            physically_validated: false,
            sensor_contact_time_known: false,
            status: 'calibrated_input_estimate',
            calibration_id: 'optics-1',
            club_model_id: 'measured iron',
            departure_bracket_indexes: [0, 1],
            outline_xy_mm: outline,
            marker_holdout: {
              method: 'one_observed_marker_held_out_per_trial',
              physically_validated: false,
              frames: [0, 1].map((frame_index) => ({ frame_index, attempted: 0, supported: 0, max_shift_mm: null })),
            },
            coupled_pixel_sensitivity: {
              method: 'two_endpoint_coupled_pixel_stress',
              step_px: 1,
              physically_validated: false,
              groups: {
                same_whole_frame_translation: { attempted: 4, supported: 4, max_shift_mm: 0.01 },
                same_relative_translation: { attempted: 4, supported: 3, max_shift_mm: 0.5 },
                opposite_endpoint_relative_translation: { attempted: 4, supported: 0, max_shift_mm: null },
                same_ball_rim_size: { attempted: 2, supported: 1, max_shift_mm: 0.8 },
              },
            },
            impact: { x_mm: 9, y_mm: 6, radial_mm: 10.82, x_bounds_mm: [8.6, 9.4], y_bounds_mm: [5.9, 6.1] },
          },
        });
      });
      const openDashboard = async () => {
        const close = page.getByRole('button', { name: 'Close Select club' });
        if (await close.isVisible()) await close.click();
        await page.getByRole('button', { name: 'Open Face Impact dashboard' }).click();
        await page.getByText('Continuous Recording and Frame Replay', { exact: true }).click();
        await page.getByRole('button', { name: 'Refresh recordings' }).click();
      };
      await openDashboard();
      const open = async (id: string) => {
        await page.getByLabel('Saved recording').selectOption(id);
        await page.getByRole('button', { name: 'Open recording', exact: true }).click();
      };
      await open(calibration);
      await page.getByText('Prepare camera and clubface calibration').click();
      const calibrationForm = page.getByLabel('Real-shot calibration candidate');
      await calibrationForm.getByLabel('Inner corner columns').fill('7');
      await calibrationForm.getByLabel('Inner corner rows').fill('5');
      await calibrationForm.getByLabel('Measured square (mm)').fill('20');
      await calibrationForm.getByRole('button', { name: 'Find suitable frames and fit optics' }).click();
      await expect(calibrationForm.getByRole('status')).toContainText('Fit RMS 0.15 px');
      if (useSaved) {
        const profile = page.getByLabel('Club marker profiles');
        await profile.getByText('Club marker profiles · four or five dots', { exact: true }).click();
        await profile.getByLabel('Club name').fill('Saved seven iron');
        await profile.getByLabel('Reference pixels').fill('41 59\n113 52\n45 110\n109 124');
        await profile.getByRole('button', { name: 'Use session optics in this club draft' }).click();
        await profile.getByRole('button', { name: 'Save and select club profile' }).click();
        await expect(profile.getByLabel('Profile for this recording')).toContainText('Saved seven iron');
        await page.reload();
        await openDashboard();
        await open(calibration);
        await profile.getByText('Club marker profiles · four or five dots', { exact: true }).click();
        await profile.getByLabel('Profile for this recording').selectOption({ label: 'Saved seven iron · 4 dots' });
        await page.getByText('Build a contact review from original frames').click();
        await expect(page.getByLabel('Guided contact review')).not.toContainText('Saved optics from');
      }
      await open(shot);
      if (useSaved) {
        const profile = page.getByLabel('Club marker profiles');
        await profile.getByText('Club marker profiles · four or five dots', { exact: true }).click();
        await profile.getByLabel('Profile for this recording').selectOption({ label: 'Saved seven iron · 4 dots' });
      }
      await page.getByText('Build a contact review from original frames').click();
      const review = page.getByLabel('Guided contact review');
      await expect(review).toContainText(
        useSaved ? 'Saved optics from Saved seven iron' : 'Optics fitted in this session'
      );
      await review.getByLabel('Last stationary ball frame').fill('0');
      await review.getByRole('button', { name: 'Load original contact frames' }).click();
      const submit = review.getByRole('button', { name: 'Review annotated contact without saving' });
      await expect(submit).toBeDisabled();
      for (const index of [0, 1]) {
        const preview = review.getByRole('img', { name: `Annotate original frame ${index}` });
        await preview.scrollIntoViewIfNeeded();
        const { width, height } = (await preview.boundingBox())!;
        for (const [x, y] of [...markers, ...rim]) {
          await preview.click({ position: { x: (x * width) / mode.width, y: (y * height) / mode.height } });
        }
      }
      const fields = {
        'Calibration ID': 'optics-1',
        'Face model ID': 'measured iron',
        'Independent face measurement source': 'synthetic test',
        'Measured marker centers': '-24,-15; 25,-14; -20,16; 24,15',
        'Measured face outline': outline.map((point) => point.join(',')).join('; '),
        'Marker identity evidence': 'unique marked synthetic points',
        'Ball radius in mm': '21.35',
        'Independent ball radius source': 'synthetic model',
        'Contact fractions (nominal first, then alternatives from 0 to 1)': '0.5, 0.4, 0.6',
        'Independent basis': 'synthetic motion model',
        'Tangency tolerance in mm': '1',
        'Maximum spread in mm': '2',
      };
      for (const [label, value] of Object.entries(fields)) await review.getByLabel(label).fill(value);
      await review.getByLabel('I verified the transition', { exact: false }).check();
      await review.getByLabel('Check sensitivity to leaving out one observed marker').check();
      if (!useSaved) await review.getByLabel('Check sensitivity to linked optical changes in both frames').check();

      await submit.click();
      await expect(review.getByRole('status')).toContainText('not saved or physically validated');
      await expect(review.getByRole('status')).toContainText('X 9.00 mm; Y 6.00 mm');
      await expect(review.getByRole('status')).toContainText('8.60 to 9.40 mm');
      const paired = review.getByRole('region', { name: 'Both-frame optical sensitivity' });
      if (useSaved) await expect(paired).toHaveCount(0);
      else {
        await expect(paired).toContainText('0 of 4 scenarios supported; no supported shift.');
        await expect(paired).toContainText('does not change the estimate or bound physical accuracy');
        if (process.env.OPENFLIGHT_COUPLED_SCREENSHOT)
          await paired.screenshot({ path: process.env.OPENFLIGHT_COUPLED_SCREENSHOT, type: 'jpeg' });
      }
      const holdout = review.getByRole('region', { name: 'Observed marker holdout' });
      await expect(holdout.getByText('five observed markers are needed', { exact: false })).toHaveCount(2);
      if (!useSaved && process.env.OPENFLIGHT_HOLDOUT_SCREENSHOT)
        await holdout.screenshot({ path: process.env.OPENFLIGHT_HOLDOUT_SCREENSHOT, type: 'jpeg' });
      await expect(review.getByRole('img', { name: 'Estimated clubface impact and uncertainty bounds' })).toBeVisible();
      if (useSaved) {
        if (process.env.OPENFLIGHT_GUIDED_SCREENSHOT) {
          await review.getByText('Saved optics from Saved seven iron').scrollIntoViewIfNeeded();
          await page.screenshot({ path: process.env.OPENFLIGHT_GUIDED_SCREENSHOT });
        }
        await page.getByLabel('Profile for this recording').selectOption('');
        await page.getByText('Build a contact review from original frames').click();
        await expect(review).not.toContainText('Saved optics from');
        await expect(review.getByLabel('Last stationary ball frame')).toHaveCount(0);
      } else {
        await review.getByLabel('Last stationary ball frame').fill('1');
        await expect(submit).toBeDisabled();
      }
      await expect(review.getByRole('status')).toHaveCount(0);
      await expect(review.getByRole('img')).toHaveCount(0);
      expect(duplicateKeys).toEqual([]);
      expect(n).toBe(1);
    }
  );
}

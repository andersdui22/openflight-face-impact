import { useState } from 'react';
import type { CameraPreviewView } from '../utils/cameraPreviewView';

type QualityReview = {
  source: 'one_raw_preview_frame';
  luma: { median: number; near_black_fraction: number; near_ceiling_fraction: number };
  marker_candidates: number;
  round_contour_candidates: number;
  host_delivery_fps: number | null;
  advertised_mode_fps: number | null;
  payload_window: { frames: number; unique: number; repeated: number } | null;
  suggestions: string[];
  preview_suggestions: { marker_level?: number };
  limitations: string;
};

function percent(ratio: number) {
  return `${(ratio * 100).toFixed(1)}%`;
}

export function CameraPreviewQualityReview({
  origin,
  value,
  onChange,
}: {
  origin: string;
  value: CameraPreviewView;
  onChange: (value: CameraPreviewView) => void;
}) {
  const [review, setReview] = useState<QualityReview>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  async function check() {
    setPending(true);
    setError('');
    setReview(undefined);
    try {
      const params = new URLSearchParams({
        quality: '1',
        marker_level: String(value.markerLevel),
        ball_edge: String(value.ballEdge),
        face_edge: String(value.faceEdge),
      });
      const response = await fetch(`${origin}/api/camera/preview.jpg?${params}`, { cache: 'no-store' });
      if (!response.ok) throw new Error();
      const data = (await response.json()) as QualityReview;
      if (data.source !== 'one_raw_preview_frame') throw new Error();
      setReview(data);
    } catch {
      setError('Insufficient evidence: wait for a live preview frame, then review again.');
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-label="Image quality recommendations">
      <button type="button" disabled={pending} onClick={() => void check()}>
        {pending ? 'Reviewing current frame…' : 'Review current image quality'}
      </button>
      {error && <p role="status">{error}</p>}
      {review && (
        <>
          <p>
            This frame: median luma {review.luma.median}; {percent(review.luma.near_black_fraction)} near black;{' '}
            {percent(review.luma.near_ceiling_fraction)} near the luma ceiling. {review.marker_candidates} marker and{' '}
            {review.round_contour_candidates} round contour candidates.
          </p>
          {review.host_delivery_fps !== null && (
            <p>
              Host delivery {review.host_delivery_fps.toFixed(1)} FPS
              {review.advertised_mode_fps !== null
                ? `; advertised mode ${review.advertised_mode_fps.toFixed(1)} FPS`
                : ''}
              .
            </p>
          )}
          {review.payload_window && (
            <p>
              In {review.payload_window.frames} recent hashed frames: {review.payload_window.unique} unique,{' '}
              {review.payload_window.repeated} repeated payloads.
            </p>
          )}
          {review.suggestions.length > 0 && (
            <ul>
              {review.suggestions.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
          {review.preview_suggestions.marker_level !== undefined && (
            <button
              type="button"
              onClick={() => {
                const markerLevel = review.preview_suggestions.marker_level;
                if (markerLevel !== undefined) onChange({ ...value, view: 'marker', markerLevel });
              }}
            >
              Try marker level {review.preview_suggestions.marker_level} in preview only
            </button>
          )}
          <small>{review.limitations}</small>
        </>
      )}
    </section>
  );
}

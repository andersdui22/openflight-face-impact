export function ReplayImagePoseOverlay({
  center,
  angle,
  width,
  height,
}: {
  center: [number, number];
  angle: number;
  width: number;
  height: number;
}) {
  const [x, y] = center;
  if (!(x >= 0 && x < width && y >= 0 && y < height)) return null;
  const length = Math.min(width, height) * 0.075;
  return (
    <g data-image-plane-pose="true" transform={`translate(${x} ${y}) rotate(${angle})`} stroke="#e9b9ff" fill="none">
      <circle r={5} strokeWidth="1.8" />
      <line x1={0} x2={length} y1={0} y2={0} strokeWidth="2" strokeDasharray="4 2" />
      <path d={`M${length - 6} -4 L${length} 0 L${length - 6} 4`} strokeWidth="2" />
      <line y1={0} y2={length * 0.55} strokeWidth="1.6" strokeDasharray="3 2" />
    </g>
  );
}

# OpenFlight decorative club artwork

Five original, unbranded concept renders: driver, fairway wood, hybrid, iron
and wedge. The head outlines, stylized metal, lighting, and face scorelines
were authored procedurally for OpenFlight with no borrowed product shape,
images, textures, or manufacturer marks. The art and generator are provided
under the repository's license.

These objects are **illustrative only**. They have no millimeter coordinates
or calibration connection. Keep a measurement overlay on its own calibrated
face outline rather than treating these rasters as a physical model. A visual
left-handed mirror does not alter toe, heel, crown, or any result coordinate.

To build the 864×576 transparent WebP assets from this directory:

```sh
blender -b -t 6 -P render_clubs.py -- /tmp/of-club-renders
for image in /tmp/of-club-renders/*.png; do
  name=$(basename "$image" .png)
  convert "$image" -strip -define webp:method=6 -quality 83 "$name.webp"
done
```

Blender and ImageMagick are authoring tools, not runtime dependencies. The
five WebP files total approximately 125 KiB. Show one current club at a time
and let the Chromium image element decode it asynchronously. No WebGL,
3D scene, texture loop, or rendering worker runs during live training.

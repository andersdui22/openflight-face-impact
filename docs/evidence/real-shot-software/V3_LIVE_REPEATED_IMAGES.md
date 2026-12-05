# Explain repeated images while Live Training waits

Live Training reports a short warning if a continuous run of at least
16 identical processed grayscale images occurs while it is waiting
for a ball or waiting to rearm. The displayed action is to inspect the
original preview and lighting in Camera setup. It makes no claim about
hardware failure or the timing of independent sensor exposures.

The counter compares the same image fingerprints already computed by
the live observer. There is no additional image decode, scan, hash,
callback work or request. A new image or an acquisition continuity
break starts a new run. An already locked stationary ball does not by
itself display the warning. No track, threshold, camera control or
outcome changes.

The generated camera fixture deliberately delivers a sequence of the
same grayscale image with still-incrementing delivery sequence. Live
shows the warning, clears it when a visible synthetic stationary
address is restored, and completes both shots without restarting
camera acquisition. Unit tests cover gap/changed-image resets and no
false departures. The screenshot and tests are software evidence only.

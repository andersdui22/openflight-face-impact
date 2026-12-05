# Local Ground Impact and Low Point replay review

The non-saving local endpoint, `continuous-ground-replay-review`, reopens
the separately identified original board, address and strike recordings in
the application's recording store. It checks access to all three before
opening any original payload, rebuilds the plane and address sphere from
their original frame hashes, reviews the two independent sole measurement
sets, and fits the tracked club from separately identified strike points.
A caller cannot provide a pre-approved numeric plane, sphere or pose.
The reviewed scan path remains available through the typed replay engine;
this local endpoint starts with the independently sampled sole, without
requiring a scanner.

The local Replay client sends the selected strike recording ID, the
inclusive frame window and per-frame original delivery and hash
provenance with labelled marker observations. The `board` section names
the original frame, its verified hash, orientation and confirmed surface
offset; `address` holds the original stationary frame IDs and hashes, a
pixel search hint and the reviewed disagreement and penetration limits.
The saved club optics, measured setup and expected calibration revision
bind those inputs to the same fixed setup. The body supplies no path or
storage destination. The response is non-cached and never saved in the shot
archive. Weak evidence returns a separately withheld Ground Impact and
Low Point rather than interpolating a guessed result.

A developer test generates three NV12 recordings and uses the actual
Flask route to recover the known, separate model outcomes. It also checks
secondary-source access, refusal of injected pre-approved geometry, invalid
provenance, weak strike markers, and original files/archives remaining
unchanged. No real contact, millimetre accuracy, or sensor exposure
timing is validated by these results.

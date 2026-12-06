# Stationary address observations cannot span a gap

The ball tracker could combine two old address sightings with a later
sighting separated by a blank or omitted frame. This could arm the tracker
without three recent observations of a stationary ball.

Before acquiring a lock, an unavailable ball observation or a gap in
original frame indexes clears the incomplete address observations.
An explicitly repeated delivery contributes no observation of its own.
An established lock keeps its existing short-occlusion policy and
departure still requires the existing sequence of compatible movement.

This change does not change exposure settings, detection thresholds
or the requirements for a physically qualified result.

# SBSE 0.1.0-preview.8 verification

Date: 2026-12-21

Implementation: 3d829492c80be1d95649dd7d86313d93674ecb5d

The user supplied two consecutive native Windows test runs after fast-forwarding from preview.7 to preview.8. Both ran 268 tests with three skips and no failures or errors (11.116 seconds and 6.533 seconds). The earlier preview.7 failures were intermittent false positives while comparing file metadata. Both subsequent session handoffs succeeded with the same plan SHA-256:

`1bc70be2beda69544a8f9e5d9cddca877de1c2d323180c11a51a06484badaae3`

The two reports recognize Steam build 27477013 and all five audited fingerprints, with Example Core then Example Hello in dependency order. They report `prepared_not_authorized`, `runtime_allowed: false`, and the two remaining blockers: no verified game-side adapter and unverified offline session isolation. This verifies repeatable preparation on the user's current Windows installation, not gameplay execution or a supported integration mechanism. The user's local logs and paths are not included.

GitHub Actions 50904777120 completed successfully on Windows and Ubuntu, including cross-platform archive comparison. The verification note is not part of the source archive; the preview version and build contents remain unchanged.

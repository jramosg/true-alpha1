# Repository Instructions (`true-alpha1-watch`)

## Cutting Releases

Follow SemVer (`vMAJOR.MINOR.PATCH`) on `main` for every Connect IQ Store release:

- **Patch (`vX.Y.Z+1`)**: bug fixes, layout tweaks, or device-compatibility fixes.
- **Minor (`vX.Y+1.0`)**: new metrics, layouts, FIT fields (staying within the Connect IQ `RECORD` byte budget checked by `tests/verify_project.py`), or settings.
- **Major (`vX+1.0.0`)**: breaking FIT field changes or major engine/UX overhauls.
- **Skip a release** for docs-only updates, sample FIT uploads, or internal CI/test chores that do not ship a new `.iq` package.

### Release Checklist
1. Ensure `main` passes `tests/verify_project.py` and the Monkey C / Python reference tests.
2. Update version metadata and store notes/changelog (`docs/`, `store/`) before tagging.
3. Build and validate the `.iq` export for Connect IQ Store submission.
4. Cut the GitHub release targeting `main`:
   ```bash
   gh release create vX.Y.Z \
     --repo jramosg/true-alpha1-watch \
     --target main \
     --title "TrueAlpha1 X.Y.Z — <short summary>" \
     --notes "<concise bulleted changelog>"
   ```

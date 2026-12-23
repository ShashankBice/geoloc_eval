# ASP management (maintainer notes)

How geolocation_assessment pins and ships Ames Stereo Pipeline (ASP). End users
don't need any of this: see "Ames Stereo Pipeline (ASP) setup" in the README.

## How the pin works

* We run every result on **one pinned ASP build**, currently the ASP 3.9.0-alpha
  daily build of 2026-12-23, until a newer ASP changes something relevant to
  our workflow.
* ASP deletes old daily builds from its GitHub releases. So we keep unmodified
  copies of the tarballs as a **prerelease of this repo**:
  [`asp-3.9.0-alpha-2026-12-23`](https://github.com/ShashankBice/geoloc_eval/releases/tag/asp-3.9.0-alpha-2026-12-23).
  It is marked as a prerelease so it doesn't look like a release of
  geolocation_assessment. ASP is Apache-2.0, so redistributing the unmodified
  tarballs is fine (license and notices are inside them).
* [`asp-pin.txt`](../asp-pin.txt) lists, per platform, the tarball's sha256 and
  its URL in that release. Only `x86_64-Linux` and `arm64-OSX` are pinned,
  matching pixi's `platforms` in `pyproject.toml`.
* [`scripts/install_asp.sh`](../scripts/install_asp.sh) installs the line for
  this machine's platform into `.asp/<build name>/`, refuses it if the sha256
  doesn't match, and points `.asp/current` at it. Builds already unpacked in
  `.asp/` are reused, so switching back and forth doesn't download again.
* [`scripts/activate_asp.sh`](../scripts/activate_asp.sh) runs on every
  `pixi shell` / `pixi run`. It checks (no network) that `.asp/current` is the
  pinned build, installs or switches to it if not, and takes any other ASP off
  `PATH` for the session. So every checkout runs the build its own
  `asp-pin.txt` names.
* `GEOLOC_ASP_DIR` is the only way around the pin, and is meant for trying out
  another build, not for results.

## Updating the pinned build

Do this only when a newer ASP changes something relevant to the workflow.

1. **Download** the new build's `x86_64-Linux` and `arm64-OSX` tarballs from the
   [ASP releases](https://github.com/NeoGeographyToolkit/StereoPipeline/releases),
   soon after it appears (daily builds disappear after a few days). Check them
   against the sha256 digests GitHub publishes:

   ```bash
   TAG=2026-12-23-daily-build   # the ASP release
   curl -fsSL https://api.github.com/repos/NeoGeographyToolkit/StereoPipeline/releases/tags/$TAG \
     | grep -E '"(name|digest)"' | grep -A1 -E 'x86_64-Linux|arm64-OSX'
   sha256sum StereoPipeline-*.tar.bz2
   sha256sum StereoPipeline-*.tar.bz2 > SHA256SUMS
   ```

2. **Test** the Linux build on the cluster before publishing it: point
   `asp-pin.txt` at the local tarball path for a moment (install_asp.sh accepts
   a path as well as a URL), run `pixi run install-asp`, and run the workflow.

3. **Upload** them unmodified to a new prerelease of this repo, named
   `asp-<version>-<date>`. `gh` is installed with `pixi global install gh`.

   ```bash
   gh release create asp-<version>-<date> -R ShashankBice/geoloc_eval \
     --prerelease --title "ASP <version> daily build <date> (vendored)" \
     --notes-file notes.md StereoPipeline-*.tar.bz2 SHA256SUMS
   ```

   Base the notes on the existing release: where the build came from (link to
   the ASP release), that it's unmodified, Apache-2.0, and the checksums.

4. **Pin** it: put the new sha256 and release URL for each platform in
   `asp-pin.txt`, update the version in the README's ASP setup section and at
   the top of this file, and commit. Download once from the new release URLs to
   check the links.

5. Keep the old release. Older commits still point at it, which is what
   makes earlier results reproducible.

## Without a pin

If `asp-pin.txt` is removed, `install_asp.sh` follows the ASP GitHub releases
instead: `ASP_RELEASE=latest` (default, the daily build), `stable` (newest
numbered release, falling back to the daily build if it doesn't run, e.g.
3.7.0 needs GLIBC 2.29 and RHEL 8 has 2.28) or a tag such as `3.6.0`. In
that mode an ASP already on `PATH` is used if `.asp/` is empty.

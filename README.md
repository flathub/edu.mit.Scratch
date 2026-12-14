# Scratch Flatpak

## Re-generating the sources

- Run `update-package-info.py` to read the scratch-desktop Git tag from the manifest and generate
  the latest asset sources & download the needed package\*.json files. The asset CDN only
  identifies assets by their MD5, which Flathub no longer accepts, so the script downloads each
  new asset, checks it against its MD5 and records its SHA-256; assets already listed in
  `asset-sources.json` are not downloaded again.
- Run:

    flatpak-node-generator.py npm scratch-desktop/package-lock.json -PR scratch-\*/package-lock.json --electron-ffmpeg=lib

  afterwards to regenerate the npm package sources.
- Then run `update-package-info.py --fix-sources` to rewrite the `git+ssh://` GitHub URLs that
  the generator copies from the lockfiles to `https://`, as Flathub's builders cannot use SSH,
  and the `git+file:` URLs in the generated patch scripts to `git+file://`, which npm needs.
- Finally, run:

    flatpak run --command=flatpak-builder-lint org.flatpak.Builder --exceptions manifest edu.mit.Scratch.yaml

  to confirm that the resulting manifest file is correct.

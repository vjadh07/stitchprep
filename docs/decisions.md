# Decisions

One line per decision, and why.

## M0

- **The engine is a plain Python library and the CLI sits on top.** The API and web app can wrap it later without changing engine code.
- **Config is a frozen dataclass.** Standard library, can't be changed by accident halfway through the pipeline, and it checks itself when created.
- **Bad settings raise `ConfigError` (a `ValueError`).** The CLI and later the API can turn it into a clear message instead of a crash.
- **Only the numbers from the plan go in Config for now.** Stitch settings (row spacing, stitch length) wait for M3 so they match Ink/Stitch's real defaults instead of guesses.
- **Width vs hoop is checked in Config, height in M1.** Height depends on the artwork's aspect ratio, which isn't known until the image is loaded.
- **argparse instead of typer.** It's in the standard library, and the CLI is only for testing, so no extra dependency.
- **scikit-image instead of opencv.** numpy-native API and plain pip wheels, and it brings scipy, whose `kmeans2` covers k-means without adding scikit-learn.
- **Test images are drawn by a checked-in script.** They can be rebuilt any time and there are no license questions. The photo is scikit-image's CC0 "coffee" sample.
- **Test images have smooth (anti-aliased) edges and the logo has a transparent background.** That's what real exported artwork looks like, so the engine has to handle it from day one.

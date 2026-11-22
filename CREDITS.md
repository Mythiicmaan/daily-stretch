# Credits and licenses

## Exercise illustrations (`static/exercises/`)

Every exercise picture in `static/exercises/*.svg` is an **original illustration made for this
project**, generated from pose definitions by [`scripts/draw_exercises.py`](scripts/draw_exercises.py)
with the small figure engine in [`scripts/figure.py`](scripts/figure.py). No photo or third-party
artwork is used.

- **License:** [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (public
  domain dedication). You can reuse them for anything, with no attribution required.
- **What they show:** a simple figure in 1–2 frames (start and end position). Orange marks the
  target muscles, and teal arrows show the direction of movement. A dashed arrow means "move
  slowly".
- **Checking:** each frame was rendered to PNG and checked by eye against its exercise's steps.
  Frames that misled were redrawn. Some moves can't be drawn clearly from any angle, such as
  "thread the needle" and the "open book" rotation, so they were left out of the library rather
  than shipped with a confusing picture.

To regenerate them (and PNG contact sheets for review in `.render-check/`, which is not committed):

```powershell
.\.venv\Scripts\python scripts\draw_exercises.py --sheet --clean
```

### Image sources that were considered and rejected

The project plan asked to try open-licensed exercise photo sets first. Each was checked, and none
could be used:

| Source | License claimed | Why it was rejected |
|---|---|---|
| free-exercise-db (GitHub, yuhonas) | Unlicense (public domain) for the data | The maintainer stated in the project's issue tracker (issues #2 and #12) that they don't know where the images came from or whether they are royalty-free, so the images' license can't be verified. |
| wger exercise images (wger.de API) | Per image | When checked (November 2026), 389 of 395 images were CC-BY-SA 3.0/4.0. ShareAlike isn't on this project's allowed list (public domain, CC0, or CC-BY only). The 6 images marked CC0 were re-uploads from free-exercise-db (see above) and showed dumbbell exercises. |
| Everkinetic exercise data (GitHub) | CC-BY-SA 4.0 | ShareAlike, not on the allowed list. |

If licensed photos are ever added, they go in `static/exercises/` with their SHA-256 in
[`scripts/image_allowlist.txt`](scripts/image_allowlist.txt), and each one gets a row here with its
source, author, license, and link. The pre-commit privacy check blocks any image not on that list.

## Software

- **htmx 2.0.4** (`static/vendor/htmx.min.js`), Zero-Clause BSD license, <https://htmx.org>.
- App icons are drawn at runtime by [`stretch/icons.py`](stretch/icons.py) (original, CC0).
- Python dependencies are listed in [`pyproject.toml`](pyproject.toml) and keep their own licenses.

## Research sources

The guide's references are listed with DOIs in [docs/GUIDE.md](docs/GUIDE.md#sources).

# Third-party notices

## Cinetic Studio

The motion renderer under `src/pehi/motion/cinetic/` (`lettering.py`,
`kinetic.py`, `fx.py`, `stage.py`, `motion.py`, `rhythm.py`, `sound.py`,
`review.py`, `study.py`, `listen.py`, `tempo.py`, `fx_preview.py`), its HTML
templates (`assets/*.html`), references (`references/*.md`, `catalog.json`)
and the easing helpers in `src/pehi/motion/ease.py` are adapted from
**Cinetic Studio** by Leonxlnx: <https://github.com/Leonxlnx/cinetic>.

```text
MIT License

Copyright (c) 2026 Leonxlnx

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The audio/SFX `catalog.json` is an index of third-party recordings and
sources (CC BY, CC0, public domain); no recordings are bundled. Their own
terms and credits must be checked before use.

## Web resource providers (runtime only, nothing bundled)

The Motion Studio can search and download icons and images at runtime from
third-party services: **Iconify** (`api.iconify.design`, icons from open
collections with their own licenses such as Apache-2.0, MIT, CC-BY),
**Openverse** (`api.openverse.org`, open-licensed images), **Wikimedia
Commons** (`commons.wikimedia.org`, freely licensed images) and optionally
**Flaticon** (`api.flaticon.com`, requires the user's own API key and is
subject to the Flaticon license and terms). No assets from these services are
shipped with Pehi-Clip. Each imported asset's source URL, author, license and
attribution are stored with the asset; users are responsible for complying with
the license of anything they import and for including the generated credits.

## Inter font

`src/pehi/motion/assets/Inter.ttf` is the Inter variable font by The Inter
Project Authors (<https://github.com/rsms/inter>), licensed under the SIL Open
Font License 1.1. The full license text is shipped alongside it in
`src/pehi/motion/assets/Inter-OFL.txt`.

## Geist and JetBrains Mono fonts

`src/pehi/motion/assets/Geist.ttf` is the Geist variable font by The Geist
Project Authors (<https://github.com/vercel/geist-font>), and
`src/pehi/motion/assets/JetBrainsMono.ttf` is the JetBrains Mono variable font
by The JetBrains Mono Project Authors (<https://github.com/JetBrains/JetBrainsMono>).
Both are licensed under the SIL Open Font License 1.1; the full license texts
are shipped alongside them as `Geist-OFL.txt` and `JetBrainsMono-OFL.txt`.

# Subtitle fonts

Subtitles drawn into the picture need a font that has every letter of the story. This folder ships **Hind Siliguri
Regular** (SIL Open Font License; the licence text is `OFL-HindSiliguri.txt`, and `assets/LICENSES.md` lists it), which
covers Bengali, including conjuncts and vowel signs, and Latin.

This folder is searched first, then the fonts installed on the machine. A font is used only if it covers every character
of the subtitles; otherwise the subtitles are added as a separate track the viewer can switch on, and the render log says so.

To use another font, put its `.ttf` or `.otf` file here **together with its licence**, and add a line for it to
`assets/LICENSES.md`. The test suite fails if a font file is here without a line there.

The chosen font is copied into each render package (`fonts/`), so a machine without Bengali fonts, such as a GitHub Actions
runner, still draws the subtitles correctly.

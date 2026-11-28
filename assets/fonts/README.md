# Subtitle fonts

Subtitles drawn into the picture need a font that has every letter of the story. For Bengali, put a Bengali-capable font here,
for example Hind Siliguri or Noto Sans Bengali (both SIL Open Font License; check the licence of whatever you choose).

This folder is searched first, then the fonts installed on the machine. A font is used only if it covers every character of the
subtitles; otherwise the subtitles are added as a separate track the viewer can switch on, and the render log says so.

The chosen font is copied into each render package (`fonts/`), so a machine without Bengali fonts, such as a GitHub Actions
runner, still draws the subtitles correctly.

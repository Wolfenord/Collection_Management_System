# Tesseract (text recognition in the browser)

| File | Source | Licence |
|---|---|---|
| `tesseract.min.js`, `worker.min.js` | npm `tesseract.js` 7.0.0, `dist/` | Apache-2.0 |
| `tesseract-core-simd-lstm.wasm.js` | npm `tesseract.js-core` 7.0.0 | Apache-2.0 |
| `lang/deu.traineddata` | github.com/tesseract-ocr/tessdata_fast | Apache-2.0 |
| `lang/frak2021.traineddata` | zenodo.org/records/10125246 (Stefan Weil, UB Mannheim) | CC0 |

`frak2021` reads historic prints in Fraktur and Antiqua, `deu` modern type.
When updating, remove the `sourceMappingURL` comments: `collectstatic` with
`STATIC_MANIFEST=True` fails on maps that are not there.

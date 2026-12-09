# Printing notes

- **Format:** 2 pages, A3 portrait (297 × 420 mm), printed as **two separate sheets**.
- **Scale:** print at **100% / actual size**. Do not use "fit to page" if it scales below 100%; the PDF is already A3.
- **Colour:** RGB PDF; suitable for office inkjet/laser and most large-format shops. If the shop requires CMYK, ask them to convert (colours are flat, so conversion is safe).
- **Paper:** 200–300 gsm matte or satin; both pages same stock.
- **Fonts:** Segoe UI / Segoe UI Black / Consolas / Microsoft YaHei are embedded in the PDF.
- **Page size in PDF:** 297 × 420.2 mm (Chromium rounds 420 mm up by 0.2 mm). This is within normal print tolerance; a shop trimming to exact A3 is fine.
- **Bleed:** none. All text and figures sit at least 9 mm inside the trim, so a 3 mm trim will not cut content. If the shop demands a 3 mm bleed file, regenerate with a 303 × 426 mm page.
- **Source:** `poster.html`. To change text, edit and re-print with Edge/Chrome:
  `msedge --headless --no-pdf-header-footer --print-to-pdf=poster.pdf file:///.../poster.html`

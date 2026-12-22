import subprocess
from pathlib import Path
import markdown

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
REPORTS.mkdir(exist_ok=True)
DOCS = ROOT / "docs"

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]
browser = next((p for p in EDGE_PATHS if Path(p).exists()), None)
assert browser, "No Edge/Chrome binary found for headless PDF printing!"

CSS_MEMO = """
@page { size: A4; margin: 9mm 11mm 8mm 11mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 7.75pt; line-height: 1.30; color: #0F172A; margin: 0; }
h1 { font-size: 13pt; color: #0F172A; margin: 0 0 3pt 0; letter-spacing: 0.4pt; border-bottom: 2.5px solid #4F46E5; padding-bottom: 2.5pt; }
h3 { font-size: 9.0pt; color: #312E81; margin: 6pt 0 2pt 0; border-bottom: 0.8px solid #CBD5E1; padding-bottom: 1pt; }
p { margin: 2pt 0; }
ol, ul { margin: 2pt 0 2pt 13pt; padding: 0; }
li { margin-bottom: 2pt; }
hr { border: none; border-top: 1px solid #CBD5E1; margin: 4pt 0; }
table { width: 100%; border-collapse: collapse; margin: 3pt 0 4pt 0; font-size: 7.3pt; }
th { background: #0F172A; color: white; text-align: left; padding: 2.6pt 4.5pt; font-weight: 600; }
td { border-bottom: 0.5px solid #CBD5E1; padding: 2.3pt 4.5pt; vertical-align: top; }
tr:nth-child(even) td { background: #F8FAFC; }
code { background: #F1F5F9; padding: 0.3pt 2pt; border-radius: 2pt; font-size: 7.1pt; font-family: Consolas, monospace; }
strong { color: #0F172A; }
.kpi-strip { display: flex; gap: 7px; margin: 5pt 0; }
.kpi { flex: 1; background: #F8FAFC; border: 1px solid #CBD5E1; border-top: 2.8px solid #4F46E5; border-radius: 4px; padding: 4pt 5pt; text-align: center; }
.kpi.red { border-top-color: #DC2626; }
.kpi.green { border-top-color: #059669; }
.kpi .val { font-size: 10.8pt; font-weight: 700; color: #0F172A; }
.kpi .lbl { font-size: 6.4pt; color: #64748B; text-transform: uppercase; letter-spacing: 0.3pt; }
"""

CSS_REPORT = """
@page { size: A4; margin: 14mm 14mm 14mm 14mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 9.2pt; line-height: 1.44; color: #0F172A; }
h1 { font-size: 18pt; color: #0F172A; border-bottom: 3px solid #4F46E5; padding-bottom: 5pt; margin-top: 0; }
h2 { font-size: 13pt; color: #1E293B; border-bottom: 1.5px solid #CBD5E1; padding-bottom: 2.5pt; margin-top: 16pt; page-break-after: avoid; }
h3 { font-size: 10.5pt; color: #312E81; margin-top: 11pt; page-break-after: avoid; }
blockquote { background: #EFF6FF; border-left: 4px solid #4F46E5; margin: 8pt 0; padding: 7pt 11pt; color: #1E293B; border-radius: 4px; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 10pt 0; font-size: 7.8pt; page-break-inside: avoid; }
th { background: #0F172A; color: white; padding: 4pt 5pt; text-align: left; }
td { border-bottom: 0.5px solid #CBD5E1; padding: 3.5pt 5pt; vertical-align: top; }
tr:nth-child(even) td { background: #F8FAFC; }
img { max-width: 100%; height: auto; margin: 7pt 0 10pt 0; border: 1px solid #E2E8F0; border-radius: 4px; page-break-inside: avoid; }
code { background: #F1F5F9; padding: 1pt 3pt; border-radius: 2pt; font-size: 8pt; font-family: Consolas, monospace; }
pre { background: #0F172A; color: #E2E8F0; padding: 7pt 9pt; border-radius: 4px; font-size: 7.1pt; overflow-x: hidden; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: transparent; color: inherit; padding: 0; }
.page-break { page-break-before: always; }
"""

def md_to_pdf(html_body, css, html_out, pdf_out, title):
    full_html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>{title}</title><style>{css}</style></head>
<body>{html_body}</body>
</html>"""
    html_out.write_text(full_html, encoding="utf-8")
    cmd = [
        browser,
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_out}",
        html_out.as_uri(),
    ]
    subprocess.run(cmd, check=True)
    print(f"Rendered {pdf_out.name} ({pdf_out.stat().st_size / 1024:.1f} KB)")

# 1. Strict 1-page CFO Memo PDF
memo_md = (DOCS / "CFO_MEMO.md").read_text(encoding="utf-8")
memo_html = markdown.markdown(memo_md, extensions=["tables", "fenced_code"])
kpi_strip = """
<div class="kpi-strip">
  <div class="kpi red"><div class="val">-₹21.52</div><div class="lbl">Current CM / Night Order</div></div>
  <div class="kpi red"><div class="val">-₹6.32L</div><div class="lbl">8-Wk Night Loss (-₹41.0L/yr)</div></div>
  <div class="kpi"><div class="val">-0.03%</div><div class="lbl">Week 8 Free-Deliv Lift (p=0.99)</div></div>
  <div class="kpi green"><div class="val">+₹9.6L/yr</div><div class="lbl">Projected Profit (12 Stores)</div></div>
</div>
"""
memo_html = memo_html.replace("<hr />", "<hr />" + kpi_strip, 1)
md_to_pdf(memo_html, CSS_MEMO, REPORTS / "_memo.html", REPORTS / "Zippto_Night_Owl_CFO_Memo.pdf", "Zippto Night Owl — CFO Memo")

# 2. Full Report PDF (Report + Answer Table + AI Judgment)
rep_md = (DOCS / "REPORT.md").read_text(encoding="utf-8")
# Replace LaTeX display math with clean HTML formula box for headless Chrome rendering
rep_md = rep_md.replace(
    r"$$\text{Net Revenue} = 0.22 \times (\text{GMV} - \text{Discount}) + \text{Delivery Fee}$$",
    "<blockquote><strong>Net Revenue</strong> = 22% × (GMV − Discount) + Delivery Fee</blockquote>",
).replace(
    r"$$\text{CM} = \text{Net Revenue} - \text{Rider Cost} - \text{Packaging (₹7)} - \text{Allocated Night Store Cost (₹2,300 / store-night)}$$",
    "<blockquote><strong>Contribution Margin (CM)</strong> = Net Revenue − Rider Cost − Packaging (₹7) − Allocated Night Store Cost (₹2,300 / store-night)</blockquote>",
)
# Fix relative image paths to absolute file:// URLs
fig_uri = (REPORTS / "figures").as_uri()
rep_md = rep_md.replace("../reports/figures", fig_uri)

ans_md = (DOCS / "ANSWER_TABLE.md").read_text(encoding="utf-8")
ai_md = (DOCS / "AI_JUDGMENT.md").read_text(encoding="utf-8")

combined_html = (
    markdown.markdown(rep_md, extensions=["tables", "fenced_code"])
    + '<div class="page-break"></div>'
    + markdown.markdown(ans_md, extensions=["tables", "fenced_code"])
    + '<div class="page-break"></div>'
    + markdown.markdown(ai_md, extensions=["tables", "fenced_code"])
)
md_to_pdf(combined_html, CSS_REPORT, REPORTS / "_report.html", REPORTS / "Zippto_Night_Owl_Full_Report.pdf", "Zippto Night Owl — Full Report")

# Clean temp HTMLs
(REPORTS / "_memo.html").unlink(missing_ok=True)
(REPORTS / "_report.html").unlink(missing_ok=True)

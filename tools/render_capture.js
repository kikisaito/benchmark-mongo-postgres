// Uso: node render_capture.js <titulo> <archivo_texto> <salida.png>
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const [title, txtFile, out] = process.argv.slice(2);
  const esc = s => s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  let txt = fs.readFileSync(txtFile, 'utf8');
  const lines = txt.split('\n'); if (lines.length > 70) txt = lines.slice(0,35).join('\n') + '\n   [...] (' + (lines.length-70) + ' líneas omitidas; ver log completo)\n' + lines.slice(-35).join('\n');
  const html = `<html><body style="margin:0;background:#1e1e1e;font-family:'DejaVu Sans Mono',monospace">
  <div style="background:#333;color:#ddd;padding:6px 12px;font:13px sans-serif">
   <span style="color:#ff5f56">●</span> <span style="color:#ffbd2e">●</span> <span style="color:#27c93f">●</span>
   &nbsp; ${esc(title)} &nbsp;—&nbsp; ${new Date().toISOString()}</div>
  <pre style="color:#d4d4d4;font-size:12.5px;line-height:1.35;padding:12px 16px;margin:0;white-space:pre-wrap;width:1150px">${esc(txt)}</pre></body></html>`;
  const b = await chromium.launch(); const p = await b.newPage({viewport:{width:1200,height:200}, deviceScaleFactor:2});
  await p.setContent(html); await p.screenshot({path: out, fullPage: true}); await b.close();
})();

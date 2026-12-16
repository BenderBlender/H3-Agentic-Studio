/**
 * Build human-readable Russian PDFs for knowledge_base/ using headless Chrome (CPU only, --disable-gpu).
 * Keeps Chrome userDataDir and temp strictly on V:\Tela_Cache\tmp.
 *
 * Usage:
 *   node knowledge_base/_build_pdfs.mjs
 *   node knowledge_base/_build_pdfs.mjs catalog 01_previz_blocking_animation
 */
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';

const kbRoot = path.dirname(fileURLToPath(import.meta.url));
const pdfSrcDir = path.join(kbRoot, '_pdf_src');
const tempRoot = 'V:/Tela_Cache/tmp';
process.env.TEMP = process.env.TMP = process.env.TMPDIR = tempRoot;
fs.mkdirSync(tempRoot, { recursive: true });

const require = createRequire(import.meta.url);
const puppeteer = require('V:/Tela_Output/Monociclo_Compare/Blocking_H3_5s/work/node_modules/puppeteer-core');
const chromePath = 'C:/Program Files/Google/Chrome/Application/chrome.exe';

const TARGET_MAP = {
  catalog: {
    html: path.join(pdfSrcDir, 'catalog.html'),
    pdf: path.join(kbRoot, '00_Knowledge_Base_Guide_RU.pdf'),
    label: 'Tela 2.0 · База знаний (knowledge_base)',
  },
};

// Auto-discover any other <skill_folder>.html inside _pdf_src/
if (fs.existsSync(pdfSrcDir)) {
  for (const name of fs.readdirSync(pdfSrcDir)) {
    if (!name.endsWith('.html') || name === 'catalog.html') continue;
    const slug = name.replace(/\.html$/i, '');
    const skillDir = path.join(kbRoot, slug);
    if (fs.existsSync(skillDir)) {
      TARGET_MAP[slug] = {
        html: path.join(pdfSrcDir, name),
        pdf: path.join(skillDir, 'README_RU.pdf'),
        label: `Tela 2.0 · Скилл ${slug}`,
      };
    }
  }
}

const cliArgs = process.argv.slice(2).filter(Boolean);
const selectedKeys = cliArgs.length ? cliArgs : Object.keys(TARGET_MAP);

const browser = await puppeteer.launch({
  headless: true,
  executablePath: chromePath,
  userDataDir: 'V:/Tela_Cache/tmp/chrome_kb_pdf',
  args: [
    '--no-sandbox',
    '--no-proxy-server',
    '--disable-extensions',
    '--disable-background-networking',
    '--disable-sync',
    '--no-first-run',
    '--disable-gpu',
    '--disable-gpu-compositing',
  ],
  env: { ...process.env },
});

try {
  for (const key of selectedKeys) {
    const job = TARGET_MAP[key];
    if (!job || !fs.existsSync(job.html)) {
      console.error(`Skip missing target: ${key}`);
      continue;
    }
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.goto(pathToFileURL(job.html).href, { waitUntil: 'networkidle0', timeout: 60000 });
    await page.evaluate(async () => {
      if (document.fonts && document.fonts.ready) await document.fonts.ready;
      const imgs = Array.from(document.querySelectorAll('img'));
      for (const img of imgs) {
        if (!img.complete) {
          await new Promise((res) => { img.onload = res; img.onerror = res; });
        }
        if (img.naturalWidth === 0) {
          throw new Error(`Broken image in PDF HTML: ${img.getAttribute('src')}`);
        }
      }
    });
    if (errors.length) {
      throw new Error(`Page errors in ${job.html}: ${errors.join('; ')}`);
    }
    await page.pdf({
      path: job.pdf,
      format: 'A4',
      printBackground: true,
      preferCSSPageSize: false,
      margin: { top: '14mm', bottom: '15mm', left: '13mm', right: '13mm' },
      displayHeaderFooter: true,
      headerTemplate: `<div style="width:100%;font-family:'Segoe UI',Arial,sans-serif;font-size:8px;color:#64748b;padding:0 13mm;display:flex;justify-content:space-between;"><span>${job.label}</span><span>M:\\Neyrosety\\Tela_MiniMax-H3\\knowledge_base</span></div>`,
      footerTemplate: `<div style="width:100%;font-family:'Segoe UI',Arial,sans-serif;font-size:8px;color:#64748b;padding:0 13mm;display:flex;justify-content:space-between;"><span>Для людей и агентов Tela / Studio / Astra 6.3</span><span>Стр. <span class="pageNumber"></span> из <span class="totalPages"></span></span></div>`,
    });
    await page.close();
    const stat = fs.statSync(job.pdf);
    console.log(`BUILT_PDF: ${job.pdf} (${stat.size} bytes)`);
  }
} finally {
  await browser.close();
}

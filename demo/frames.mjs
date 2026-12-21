// Run through demo/make.sh. Puts the page (demo/page/, a frozen copy of coach/web as of 2026-12-20 01:00) together with harness.js (made-up data) and saves it
// frame by frame in a background ego lite task space; the page paints each frame itself.
const fs = await import('node:fs/promises');
const ROOT = '.';
const BUILD = ROOT + '/demo/build';
const FPS = 12.5;
const NAME = 'live demo gif';
const read = (p) => fs.readFile(ROOT + '/' + p, 'utf8');

const [html, css, app, harness] = await Promise.all(
  ['demo/page/index.html', 'demo/page/style.css', 'demo/page/app.js', 'demo/harness.js'].map(read));
const page_html = html
  .replace('<link rel="stylesheet" href="/style.css">', () => '<style id="realcss">' + css + '</style>')
  .replace('<script src="/app.js"></script>', () => '<script>' + harness + '</script><script>' + app + '</script>');
await fs.writeFile(BUILD + '/page.html', page_html);

const found = (await listTaskSpaces()).find((s) => s.name === NAME);
const task = found ? await useTaskSpace(NAME) : await createTaskSpace(NAME);
const page = task.page('p1');
await page.cdp('Emulation.setDeviceMetricsOverride', {width: 1778, height: 1000, deviceScaleFactor: 2, mobile: false});
await page.goto('file://' + BUILD + '/page.html');
const n = Math.round((await page.evaluate(() => window.DUR)) * FPS);
for (let i = 0; i < n; i++) {
  const png = await page.evaluate((t) => window.grab(t), i / FPS);
  await fs.writeFile(BUILD + '/f' + String(i).padStart(4, '0') + '.png', Buffer.from(png, 'base64'));
}
console.log('frames', n, await page.evaluate(() => window.problems));
await task.finish({keep: []});

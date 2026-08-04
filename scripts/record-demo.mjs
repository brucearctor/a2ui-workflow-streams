/**
 * record-demo.mjs — Playwright script to record the AI Concierge demo.
 *
 * Prerequisites:
 *   1. Demo running: ./scripts/run-demo.sh
 *   2. Nix dev shell: nix develop (provides Playwright + ffmpeg)
 *
 * Usage:
 *   nix develop -c node scripts/record-demo.mjs
 *   # Or to watch the browser:
 *   HEADED=1 nix develop -c node scripts/record-demo.mjs
 *
 * Output:
 *   docs/demo.webm  — raw recording
 *   docs/demo.gif   — optimized GIF (via nix ffmpeg)
 */

import { chromium } from 'playwright';
import { existsSync, mkdirSync } from 'fs';
import { execSync } from 'child_process';
import { resolve, dirname } from 'path';
import { fileURLToPath } from 'url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const DOCS_DIR = resolve(__dirname, '..', 'docs');
const BASE_URL = process.env.DEMO_URL || 'http://localhost:5173';
const SLOWMO = parseInt(process.env.SLOWMO || '50', 10);

// Ensure docs/ exists
if (!existsSync(DOCS_DIR)) mkdirSync(DOCS_DIR, { recursive: true });

/** Pause helper — visible delays make the recording feel natural */
const wait = (ms) => new Promise(r => setTimeout(r, ms));

/** Type text with human-like speed */
async function humanType(page, selector, text) {
  await page.click(selector);
  for (const char of text) {
    await page.keyboard.type(char, { delay: 40 + Math.random() * 30 });
  }
}

/**
 * Wait for a new assistant message to appear.
 * Counts bubbles before, then waits for count to increase.
 * Much more robust than hardcoding bubble counts.
 */
async function waitForResponse(page, timeoutMs = 45000) {
  const before = await page.evaluate(() =>
    document.querySelectorAll('.chat-bubble').length
  );
  await page.waitForFunction(
    (prev) => document.querySelectorAll('.chat-bubble').length > prev,
    before,
    { timeout: timeoutMs },
  ).catch(() => console.log('  ⚠ No new bubble within timeout'));
}

/**
 * Wait for streaming to finish — text stops changing for 2s.
 * This ensures the full LLM response is visible in the recording.
 */
async function waitForStreamingDone(page, stableMs = 2000, timeoutMs = 30000) {
  const start = Date.now();
  let lastText = '';
  let stableSince = Date.now();
  while (Date.now() - start < timeoutMs) {
    const currentText = await page.evaluate(() => {
      const bubbles = document.querySelectorAll('.chat-bubble');
      return bubbles.length ? bubbles[bubbles.length - 1].textContent : '';
    });
    if (currentText !== lastText) {
      lastText = currentText;
      stableSince = Date.now();
    } else if (Date.now() - stableSince >= stableMs) {
      return; // Text stable — streaming done
    }
    await wait(300);
  }
}

async function main() {
  console.log('🎬 Starting demo recording...');
  console.log(`   URL: ${BASE_URL}`);
  console.log(`   Output: ${DOCS_DIR}/demo.webm`);

  const browser = await chromium.launch({
    headless: process.env.HEADED !== '1',  // Set HEADED=1 to watch the browser
    slowMo: SLOWMO,
  });

  const context = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    recordVideo: {
      dir: DOCS_DIR,
      size: { width: 1280, height: 720 },
    },
    // Dark color scheme to match the app
    colorScheme: 'dark',
  });

  const page = await context.newPage();

  try {
    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    // Act 1: Start the AI Concierge
    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    console.log('  ▸ Act 1: Navigate to AI Concierge');
    await page.goto(BASE_URL, { waitUntil: 'networkidle' });
    await wait(1000);

    // Click on AI Concierge tab (use first match to avoid ambiguity)
    const conciergeTab = page.locator('.scenario-tab-label:text("AI Concierge")');
    if (await conciergeTab.isVisible().catch(() => false)) {
      await conciergeTab.click();
      await wait(500);
    }

    // If we landed on the landing page, click the AI Concierge card
    const conciergeCard = page.locator('.landing-card-label:text("AI Concierge")');
    if (await conciergeCard.isVisible({ timeout: 1000 }).catch(() => false)) {
      await conciergeCard.click();
      await wait(500);
    }

    // Enter name and start chat
    console.log('  ▸ Starting chat session');
    await page.fill('#concierge-name', '');
    await humanType(page, '#concierge-name', 'Demo User');
    await wait(300);

    await page.click('.place-order-btn');
    console.log('  ▸ Waiting for greeting...');
    await page.waitForSelector('.chat-bubble', { timeout: 15000 });
    await waitForStreamingDone(page);  // Let greeting fully stream in
    await wait(3000);  // Hold so viewer can read the greeting

    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    // Act 2: Chat — simple, predictable prompts
    //
    // Use short prompts that reliably trigger the right agent
    // without complex parsing or multi-tool chains.
    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    console.log('  ▸ Act 2: Asking for the menu');
    await humanType(page, '.chat-input', "What's on the menu?");
    await wait(200);
    await page.click('.chat-send-btn');
    console.log('  ▸ Waiting for menu response...');
    await waitForResponse(page);
    await waitForStreamingDone(page);  // Wait for full response to render
    await wait(4000);  // Hold so viewer can read the menu

    // Add a specific item — simple, deterministic
    console.log('  ▸ Adding to cart');
    await humanType(page, '.chat-input', 'Add 2 margherita pizzas to my cart');
    await wait(200);
    await page.click('.chat-send-btn');
    await waitForResponse(page);
    await waitForStreamingDone(page);
    await wait(4000);  // Hold so viewer can read confirmation

    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    // Act 3: Toggle Dev Mode (press D) — show traces
    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    console.log('  ▸ Act 3: Dev Mode');
    await page.keyboard.press('d');
    await wait(2000);  // Show the DevTools panel with traces

    // Close dev mode
    await page.keyboard.press('d');
    await wait(500);

    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    // Act 4: Kill the Worker — the money shot 💀
    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    console.log('  ▸ Act 4: KILL THE WORKER 💀');
    const killBtn = page.locator('button:has-text("Kill Worker")');
    if (await killBtn.isVisible().catch(() => false)) {
      await killBtn.click();
    }
    await wait(3000);  // Hold on the WorkerDeadOverlay — let it sink in

    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    // Act 5: Recovery — Temporal brings it all back
    // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    console.log('  ▸ Act 5: RECOVERY — restarting worker');
    const restartBtn = page.locator('button:has-text("Restart")');
    if (await restartBtn.isVisible().catch(() => false)) {
      await restartBtn.click();
    }

    // Wait for recovery — worker comes back, overlay disappears
    await page.waitForFunction(
      () => !document.querySelector('.worker-dead-overlay'),
      { timeout: 30000 },
    ).catch(() => console.log('  ⚠ Overlay did not disappear (timeout)'));
    await wait(3000);  // Show recovered state — cart still there!

    // Prove the cart survived — simple question
    console.log('  ▸ Post-recovery: verifying cart');
    await humanType(page, '.chat-input', "What's in my cart?");
    await wait(200);
    await page.click('.chat-send-btn');
    await waitForResponse(page, 60000);  // LLM needs time after worker restart
    await waitForStreamingDone(page);
    await wait(5000);  // Hold so viewer can see the cart proof

    console.log('  ✅ Recording complete!');

  } catch (err) {
    console.error('  ❌ Error during recording:', err.message);
  } finally {
    await page.close();
    await context.close();
    await browser.close();
  }

  // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  // Post-processing: find the video and rename it
  // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  const { readdirSync, renameSync } = await import('fs');
  const videos = readdirSync(DOCS_DIR).filter(f => f.endsWith('.webm'));
  if (videos.length > 0) {
    const latestVideo = videos.sort().pop();
    const srcPath = resolve(DOCS_DIR, latestVideo);
    const dstPath = resolve(DOCS_DIR, 'demo.webm');
    renameSync(srcPath, dstPath);
    console.log(`\n📹 Video saved: docs/demo.webm`);

    // Convert to GIF if ffmpeg is available
    try {
      console.log('🔄 Converting to GIF...');
      execSync([
        'ffmpeg -y',
        `-i "${dstPath}"`,
        '-vf "fps=12,scale=960:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer"',
        '-loop 0',
        `"${resolve(DOCS_DIR, 'demo.gif')}"`,
      ].join(' '), { stdio: 'inherit' });
      console.log('✨ GIF saved: docs/demo.gif');
    } catch {
      console.log('⚠  ffmpeg not found — skipping GIF conversion');
      console.log('   Install ffmpeg, then run:');
      console.log(`   ffmpeg -i docs/demo.webm -vf "fps=12,scale=960:-1:flags=lanczos" docs/demo.gif`);
    }
  }
}

main().catch(console.error);

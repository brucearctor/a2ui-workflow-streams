/**
 * Kill-and-Resume E2E Test — the DevRel "wow" moment.
 *
 * Tests the full durability story:
 * 1. Start AI Concierge → get greeting
 * 2. Send a message → get AI response
 * 3. Kill the worker → overlay appears
 * 4. Restart the worker → conversation resumes
 * 5. Send another message → AI still responds
 *
 * This test proves that Temporal + ADK agent state survives worker crashes.
 *
 * Prerequisites: Demo must be running (./scripts/run-demo.sh)
 */
import { test, expect } from '@playwright/test';

test.describe('Kill-and-Resume Durability Demo', () => {

  test('concierge survives worker kill and restart', async ({ page }) => {
    // ── 1. Navigate and start a session ──────────────────────────────
    await page.goto('/ai-concierge');
    await expect(page.locator('.chat-start-title')).toBeVisible();

    // Fill name and start
    await page.fill('#concierge-name', 'Playwright Tester');
    await page.click('.place-order-btn');

    // Wait for the greeting to appear (first chat bubble)
    const chatArea = page.locator('.chat-messages');
    await expect(chatArea.locator('.chat-bubble.assistant').first()).toBeVisible({
      timeout: 15_000,
    });
    const greeting = await chatArea.locator('.chat-bubble.assistant').first().textContent();
    expect(greeting).toContain('Playwright Tester');

    await page.screenshot({ path: 'test-results/01-greeting.png' });

    // ── 2. Send a message via fast-forward ────────────────────────────
    // Fast-forward sends the next DEMO_MESSAGE without needing LLM creativity
    await page.click('button:has-text("Fast Forward")');

    // Wait for the user message bubble to appear
    await expect(chatArea.locator('.chat-bubble.user').first()).toBeVisible({
      timeout: 10_000,
    });

    // Wait for AI response — typing indicator then response bubble
    // The AI response is the 2nd assistant bubble (after greeting)
    await expect(chatArea.locator('.chat-bubble.assistant').nth(1)).toBeVisible({
      timeout: 30_000,
    });

    const preKillMessageCount = await chatArea.locator('.chat-bubble').count();
    expect(preKillMessageCount).toBeGreaterThanOrEqual(3); // greeting + user + response

    await page.screenshot({ path: 'test-results/02-pre-kill-conversation.png' });

    // ── 3. Kill the worker ────────────────────────────────────────────
    await page.click('button:has-text("Kill Worker")');

    // Wait for the dead overlay to appear
    await expect(page.locator('.worker-dead-overlay')).toBeVisible({
      timeout: 10_000,
    });

    // Verify the durability messaging
    await expect(page.locator('.worker-dead-content h2')).toHaveText('Worker Process Killed');
    await expect(page.locator('.worker-alive-item').first()).toContainText('Workflow state');
    await expect(page.locator('.worker-dead-item')).toContainText('Worker process');

    await page.screenshot({ path: 'test-results/03-worker-dead.png' });

    // ── 4. Restart the worker ─────────────────────────────────────────
    await page.click('button:has-text("Restart Worker")');

    // Wait for overlay to disappear (worker comes back)
    await expect(page.locator('.worker-dead-overlay')).toBeHidden({
      timeout: 20_000,
    });

    // Wait for the chat to reappear and reconnect
    await expect(chatArea.locator('.chat-bubble.assistant').first()).toBeVisible({
      timeout: 15_000,
    });

    await page.screenshot({ path: 'test-results/04-recovered.png' });

    // ── 5. Send another message post-recovery ─────────────────────────
    // Use fast-forward again to send the next scripted message
    await page.click('button:has-text("Fast Forward")');

    // Wait for new response — should be more bubbles than before
    await expect(async () => {
      const count = await chatArea.locator('.chat-bubble').count();
      expect(count).toBeGreaterThan(preKillMessageCount);
    }).toPass({ timeout: 30_000 });

    await page.screenshot({ path: 'test-results/05-post-recovery-conversation.png' });
  });

  test('order tracking survives worker kill and restart', async ({ page }) => {
    // ── 1. Start an order ────────────────────────────────────────────
    await page.goto('/order');

    // Fill form and place order
    await page.fill('#customer-name', 'Durability Test');
    await page.click('.place-order-btn');

    // Wait for the A2UI surface to render
    await expect(page.locator('[data-a2ui-surface]').first()).toBeVisible({
      timeout: 15_000,
    });

    // Wait for at least the first stage update
    await expect(page.locator('.stage-progress-bar')).toBeVisible({
      timeout: 10_000,
    });

    await page.screenshot({ path: 'test-results/order-01-started.png' });

    // ── 2. Fast forward to mid-flow ──────────────────────────────────
    const ffButton = page.locator('button:has-text("Fast Forward"), button:has-text("⏩")').first();
    if (await ffButton.isVisible()) {
      await ffButton.click();
      await page.waitForTimeout(2000);
    }

    // ── 3. Kill worker ───────────────────────────────────────────────
    const killBtn = page.locator('button:has-text("Kill Worker")');
    if (await killBtn.isVisible()) {
      await killBtn.click();
      await expect(page.locator('.worker-dead-overlay')).toBeVisible({
        timeout: 10_000,
      });

      await page.screenshot({ path: 'test-results/order-02-worker-dead.png' });

      // ── 4. Restart ─────────────────────────────────────────────────
      await page.click('button:has-text("Restart Worker")');
      await expect(page.locator('.worker-dead-overlay')).toBeHidden({
        timeout: 20_000,
      });

      // Verify the surface is back
      await expect(page.locator('[data-a2ui-surface]').first()).toBeVisible({
        timeout: 15_000,
      });

      await page.screenshot({ path: 'test-results/order-03-recovered.png' });
    }
  });
});

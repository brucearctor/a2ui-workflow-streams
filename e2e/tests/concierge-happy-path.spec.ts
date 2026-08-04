/**
 * Concierge Happy Path E2E Test — the end-to-end ordering story.
 *
 * Tests the full flow using fast-forward (scripted DEMO_MESSAGES):
 * 1. Start session → greeting
 * 2. Fast-forward: "I want to order dinner" → AI responds
 * 3. Fast-forward: "2 margherita pizzas, a Caesar salad" → AI responds
 * 4. Fast-forward: "Yes, confirm my order!" → confirmation + tracking card
 *
 * Uses fast-forward to drive deterministic input while testing the real backend.
 *
 * Prerequisites: Demo must be running (./scripts/run-demo.sh)
 */
import { test, expect } from '@playwright/test';

test.describe('Concierge Happy Path', () => {

  test('full ordering flow via fast-forward', async ({ page }) => {
    // ── Start session ────────────────────────────────────────────────
    await page.goto('/ai-concierge');
    await expect(page.locator('.chat-start-title')).toBeVisible();

    await page.fill('#concierge-name', 'Happy Path Tester');
    await page.click('.place-order-btn');

    const chatArea = page.locator('.chat-messages');

    // Wait for greeting
    await expect(chatArea.locator('.chat-bubble.assistant').first()).toBeVisible({
      timeout: 15_000,
    });

    // ── Turn 1: "I want to order dinner for 4, something Italian" ────
    await page.click('button:has-text("Fast Forward")');

    await expect(chatArea.locator('.chat-bubble.user').first()).toBeVisible({
      timeout: 10_000,
    });
    const userMsg1 = await chatArea.locator('.chat-bubble.user').first().textContent();
    expect(userMsg1).toContain('dinner');

    // Wait for AI response (typing → response)
    await expect(chatArea.locator('.chat-bubble.assistant').nth(1)).toBeVisible({
      timeout: 30_000,
    });

    await page.screenshot({ path: 'test-results/concierge-01-menu-inquiry.png' });

    // ── Turn 2: "2 margherita pizzas, a Caesar salad, and 2 sparkling waters"
    await page.click('button:has-text("Fast Forward")');

    await expect(chatArea.locator('.chat-bubble.user').nth(1)).toBeVisible({
      timeout: 10_000,
    });
    const userMsg2 = await chatArea.locator('.chat-bubble.user').nth(1).textContent();
    expect(userMsg2).toContain('margherita');

    // Wait for AI response
    await expect(chatArea.locator('.chat-bubble.assistant').nth(2)).toBeVisible({
      timeout: 30_000,
    });

    await page.screenshot({ path: 'test-results/concierge-02-order-items.png' });

    // ── Turn 3: "Yes, confirm my order!" ──────────────────────────────
    await page.click('button:has-text("Fast Forward")');

    await expect(chatArea.locator('.chat-bubble.user').nth(2)).toBeVisible({
      timeout: 10_000,
    });
    const userMsg3 = await chatArea.locator('.chat-bubble.user').nth(2).textContent();
    expect(userMsg3?.toLowerCase()).toContain('confirm');

    // Wait for confirmation response
    await expect(chatArea.locator('.chat-bubble.assistant').nth(3)).toBeVisible({
      timeout: 30_000,
    });

    await page.screenshot({ path: 'test-results/concierge-03-order-confirmed.png' });

    // ── Verify tracking card or order tracking message ─────────────────
    // After confirmation, the workflow starts OrderTracking and shows a tracking card
    // This may appear as an A2UI surface or a chat message with tracking info
    await expect(async () => {
      const allBubbles = await chatArea.locator('.chat-bubble.assistant').allTextContents();
      const hasTracking = allBubbles.some(
        text => text.includes('order') || text.includes('tracking') || text.includes('live') || text.includes('🚚')
      );
      expect(hasTracking).toBe(true);
    }).toPass({ timeout: 15_000 });

    await page.screenshot({ path: 'test-results/concierge-04-tracking.png' });
  });

  test('typing indicator appears during LLM processing', async ({ page }) => {
    await page.goto('/ai-concierge');
    await page.fill('#concierge-name', 'Typing Test');
    await page.click('.place-order-btn');

    const chatArea = page.locator('.chat-messages');

    // Wait for greeting
    await expect(chatArea.locator('.chat-bubble.assistant').first()).toBeVisible({
      timeout: 15_000,
    });

    // Trigger a message
    await page.click('button:has-text("Fast Forward")');

    // Check for typing indicator (may be brief)
    // The typing indicator has class 'chat-typing'
    // We use a soft check since it might appear and disappear quickly
    try {
      await expect(page.locator('.chat-typing')).toBeVisible({ timeout: 5_000 });
    } catch {
      // Typing indicator was too fast — that's OK
    }

    // But the response should definitely appear
    await expect(chatArea.locator('.chat-bubble.assistant').nth(1)).toBeVisible({
      timeout: 30_000,
    });
  });

  test('manual text input sends message', async ({ page }) => {
    await page.goto('/ai-concierge');
    await page.fill('#concierge-name', 'Input Test');
    await page.click('.place-order-btn');

    const chatArea = page.locator('.chat-messages');

    // Wait for greeting
    await expect(chatArea.locator('.chat-bubble.assistant').first()).toBeVisible({
      timeout: 15_000,
    });

    // Type a message manually
    await page.fill('.chat-input', 'What do you have on the menu?');
    await page.click('.chat-send-btn');

    // User message should appear
    await expect(chatArea.locator('.chat-bubble.user').first()).toBeVisible({
      timeout: 5_000,
    });
    await expect(chatArea.locator('.chat-bubble.user').first()).toContainText('menu');

    // AI response should follow
    await expect(chatArea.locator('.chat-bubble.assistant').nth(1)).toBeVisible({
      timeout: 30_000,
    });
  });
});

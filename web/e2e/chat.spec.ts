import { expect, test, type Page, type Route } from "@playwright/test";

interface MockCitation {
  title: string;
  url: string;
  source: "faq" | "docs";
  section_path: string;
  score: number;
}

interface MockTelemetry {
  request_id: string;
  pipeline_path: "cache_hit" | "fast_path" | "fallback_rewrite" | "guardrail_refusal";
  model: string;
  retrieval_ms: number;
  rerank_ms: number;
  llm_ms: number;
  ttft_ms: number;
  total_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  cache_hit: boolean;
  cache_similarity: number | null;
}

interface MockChatPayload {
  tokens: string[];
  answer: string;
  language: "en" | "de";
  citations: MockCitation[];
  telemetry: MockTelemetry;
}

function buildSseBody(payload: MockChatPayload): string {
  const frames: string[] = [];
  for (const token of payload.tokens) {
    frames.push(`event: token\ndata: ${JSON.stringify({ token })}\n\n`);
  }
  frames.push(
    `event: citations\ndata: ${JSON.stringify({ citations: payload.citations })}\n\n`
  );
  frames.push(
    `event: done\ndata: ${JSON.stringify({
      answer: payload.answer,
      language: payload.language,
      citations: payload.citations,
      telemetry: payload.telemetry,
      created_at: "2026-12-10T14:20:00Z",
    })}\n\n`
  );
  return frames.join("");
}

function attachStrictRuntimeMonitors(
  page: Page,
  options: { allowHttpErrorStatuses?: number[] } = {}
): { assertClean: () => void } {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const failedRequests: string[] = [];
  const badResponses: string[] = [];
  const allowedStatuses = new Set(options.allowHttpErrorStatuses ?? []);

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const text = msg.text();
      const isExpectedHttpLog =
        allowedStatuses.size > 0 &&
        text.includes("Failed to load resource: the server responded with a status of");
      if (!isExpectedHttpLog) {
        consoleErrors.push(text);
      }
    }
  });

  page.on("pageerror", (error) => {
    pageErrors.push(error.message);
  });

  page.on("requestfailed", (request) => {
    failedRequests.push(
      `${request.method()} ${request.url()}: ${request.failure()?.errorText ?? "failed"}`
    );
  });

  page.on("response", (response) => {
    const status = response.status();
    if (status >= 400 && !allowedStatuses.has(status)) {
      badResponses.push(`${status} ${response.url()}`);
    }
  });

  return {
    assertClean: () => {
      expect(consoleErrors, "Unexpected console.error messages").toEqual([]);
      expect(pageErrors, "Unexpected uncaught page errors").toEqual([]);
      expect(failedRequests, "Unexpected failed network requests").toEqual([]);
      expect(badResponses, "Unexpected HTTP >= 400 responses").toEqual([]);
    },
  };
}

async function mockHealthAndUnlockedAuth(page: Page): Promise<void> {
  await page.route("**/api/v1/health", async (route: Route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "ok",
        fts_chunk_count: 1420,
        vector_chunk_count: 1420,
        model: "anthropic/claude-haiku-5.5",
        version: "0.1.0",
      }),
    });
  });

  await page.route("**/api/v1/auth/status", async (route: Route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        auth_required: false,
        authenticated: true,
      }),
    });
  });
}

test.describe("Lime Connect Product Assistant E2E", () => {
  test("1. Landing UI renders cleanly with zero console/network errors", async ({
    page,
  }) => {
    const monitor = attachStrictRuntimeMonitors(page);
    await mockHealthAndUnlockedAuth(page);

    await page.goto("/");

    await expect(
      page.getByRole("heading", { name: "Lime Connect Product Assistant" })
    ).toBeVisible();
    await expect(page.getByText("1,420 chunks indexed")).toBeVisible();
    await expect(
      page.getByText("Bilingual Hybrid RAG · faq & docs.lime-connect.com")
    ).toHaveCount(0);
    await expect(page.getByText("Try an example question")).toBeVisible();

    const expectedChipLabels = [
      "Live conversation timeout",
      "Change offline mode texts",
      "Widget test URL",
      "WhatsApp template PDF/video limits",
      "Password rules",
      "Delete WhatsApp message",
    ];
    for (const label of expectedChipLabels) {
      await expect(page.getByRole("button", { name: new RegExp(label) })).toBeVisible();
    }

    await expect(page.getByRole("dialog")).toHaveCount(0);
    monitor.assertClean();
  });

  test("2. Clicking English example chip streams SSE, renders Markdown + citations, and populates Engineering Inspector", async ({
    page,
  }) => {
    const monitor = attachStrictRuntimeMonitors(page);
    await mockHealthAndUnlockedAuth(page);

    const englishPayload: MockChatPayload = {
      tokens: [
        "**Live conversation timeout** lets you auto-close inactive chats after 10 minutes.\n\n",
        "Configure it under **Channels > Website Widgets > Your Widget > Chat > Behaviour**.",
      ],
      answer:
        "**Live conversation timeout** lets you auto-close inactive chats after 10 minutes.\n\nConfigure it under **Channels > Website Widgets > Your Widget > Chat > Behaviour**.",
      language: "en",
      citations: [
        {
          title: "Website Widget Chat Behaviour",
          url: "https://docs.lime-connect.com/en/docs/channels/website-widget/chat-behaviour",
          source: "docs",
          section_path: "Widget Settings > Live conversation timeout",
          score: 0.9312,
        },
        {
          title: "Conversation Timeout FAQ",
          url: "https://faq.lime-connect.com/en/articles/conversation-timeout",
          source: "faq",
          section_path: "Chat Routing",
          score: 0.8745,
        },
      ],
      telemetry: {
        request_id: "req-e2e-en-001",
        pipeline_path: "fast_path",
        model: "anthropic/claude-haiku-5.5",
        retrieval_ms: 38.4,
        rerank_ms: 14.2,
        llm_ms: 742.0,
        ttft_ms: 195.0,
        total_ms: 812.6,
        prompt_tokens: 1080,
        completion_tokens: 74,
        estimated_cost_usd: 0.0004,
        cache_hit: false,
        cache_similarity: null,
      },
    };

    await page.route("**/api/v1/chat/stream", async (route: Route) => {
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream; charset=utf-8",
        headers: {
          "Cache-Control": "no-cache",
        },
        body: buildSseBody(englishPayload),
      });
    });

    await page.goto("/");
    await expect(page.getByText("1,420 chunks indexed")).toBeVisible();

    await page
      .getByRole("button", { name: /Live conversation timeout/i })
      .click();

    const conversationLog = page.getByRole("log", {
      name: "Conversation history",
    });
    await expect(
      conversationLog.locator("strong", { hasText: "Live conversation timeout" })
    ).toBeVisible();
    await expect(
      conversationLog.locator("strong", {
        hasText: "Channels > Website Widgets > Your Widget > Chat > Behaviour",
      })
    ).toBeVisible();

    const docsLink = conversationLog.getByRole("link", {
      name: /Website Widget Chat Behaviour/i,
    });
    await expect(docsLink).toHaveAttribute(
      "href",
      "https://docs.lime-connect.com/en/docs/channels/website-widget/chat-behaviour"
    );

    const faqLink = conversationLog.getByRole("link", {
      name: /Conversation Timeout FAQ/i,
    });
    await expect(faqLink).toHaveAttribute(
      "href",
      "https://faq.lime-connect.com/en/articles/conversation-timeout"
    );

    // Source pills show the title only (no domain badge), which is also the link name.
    await expect(docsLink).toHaveText("Website Widget Chat Behaviour");
    await expect(docsLink).toHaveAccessibleName("Website Widget Chat Behaviour");
    await expect(faqLink).toHaveText("Conversation Timeout FAQ");
    await expect(faqLink).toHaveAccessibleName("Conversation Timeout FAQ");

    await page.getByRole("button", { name: /Inspector/i }).click();

    const inspector = page.getByRole("complementary", {
      name: "Engineering Inspector",
    });
    await expect(inspector).toBeVisible();
    await expect(inspector.getByText("fast_path")).toBeVisible();
    await expect(inspector.getByText("813 ms")).toBeVisible();
    await expect(inspector.getByText("$0.0004")).toBeVisible();
    await expect(
      inspector.getByText("Retrieved Citation Scores (2)")
    ).toBeVisible();

    monitor.assertClean();
  });

  test("3. Submitting a German question returns a German answer with German citations", async ({
    page,
  }) => {
    const monitor = attachStrictRuntimeMonitors(page);
    await mockHealthAndUnlockedAuth(page);

    let capturedQuestion = "";
    const germanPayload: MockChatPayload = {
      tokens: [
        "Sie können die Texte für den **Offline-Modus** im Widget-Editor anpassen:\n\n",
        "1. Öffnen Sie **Kanäle > Website-Widgets**.\n2. Wählen Sie **Chat > Offline** und passen Sie Begrüßung und Hinweistexte an.",
      ],
      answer:
        "Sie können die Texte für den **Offline-Modus** im Widget-Editor anpassen:\n\n1. Öffnen Sie **Kanäle > Website-Widgets**.\n2. Wählen Sie **Chat > Offline** und passen Sie Begrüßung und Hinweistexte an.",
      language: "de",
      citations: [
        {
          title: "Website-Widget Offline-Texte konfigurieren",
          url: "https://docs.lime-connect.com/de/docs/channels/website-widget/offline",
          source: "docs",
          section_path: "Widget-Editor > Offline-Modus",
          score: 0.9421,
        },
        {
          title: "Offline-Nachrichten im Chat anpassen",
          url: "https://faq.lime-connect.com/de/articles/offline-nachrichten",
          source: "faq",
          section_path: "Widget-Einstellungen",
          score: 0.889,
        },
      ],
      telemetry: {
        request_id: "req-e2e-de-002",
        pipeline_path: "fast_path",
        model: "anthropic/claude-haiku-5.5",
        retrieval_ms: 41.2,
        rerank_ms: 0.0,
        llm_ms: 690.5,
        ttft_ms: 185.0,
        total_ms: 744.1,
        prompt_tokens: 995,
        completion_tokens: 82,
        estimated_cost_usd: 0.00038,
        cache_hit: false,
        cache_similarity: null,
      },
    };

    await page.route("**/api/v1/chat/stream", async (route: Route) => {
      const bodyJson = route.request().postDataJSON() as {
        question?: string;
      } | null;
      capturedQuestion = bodyJson?.question ?? "";
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream; charset=utf-8",
        body: buildSseBody(germanPayload),
      });
    });

    await page.goto("/");

    const input = page.getByLabel(
      "Ask a question about Lime Connect in English or German"
    );
    await input.fill(
      "Wie kann ich die Texte im Offline-Modus meines Widgets ändern?"
    );
    await page.getByRole("button", { name: "Ask — Send question" }).click();

    expect(capturedQuestion).toContain("Offline-Modus");

    const conversationLog = page.getByRole("log", {
      name: "Conversation history",
    });
    await expect(
      conversationLog.getByText("Sie können die Texte für den", { exact: false })
    ).toBeVisible();
    await expect(
      conversationLog.locator("strong", { hasText: "Kanäle > Website-Widgets" })
    ).toBeVisible();
    await expect(
      conversationLog.getByText("de", { exact: true }).first()
    ).toBeVisible();

    const deDocsLink = conversationLog.getByRole("link", {
      name: /Website-Widget Offline-Texte konfigurieren/i,
    });
    await expect(deDocsLink).toHaveAttribute(
      "href",
      "https://docs.lime-connect.com/de/docs/channels/website-widget/offline"
    );

    const deFaqLink = conversationLog.getByRole("link", {
      name: /Offline-Nachrichten im Chat anpassen/i,
    });
    await expect(deFaqLink).toHaveAttribute(
      "href",
      "https://faq.lime-connect.com/de/articles/offline-nachrichten"
    );

    monitor.assertClean();
  });

  test("4. Passphrase Unlock Gate blocks, rejects wrong password, and unlocks on valid password", async ({
    page,
  }) => {
    const monitor = attachStrictRuntimeMonitors(page, {
      allowHttpErrorStatuses: [401],
    });
    let isUnlocked = false;

    await page.route("**/api/v1/health", async (route: Route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "ok",
          fts_chunk_count: 1420,
          vector_chunk_count: 1420,
          model: "anthropic/claude-haiku-5.5",
          version: "0.1.0",
        }),
      });
    });

    await page.route("**/api/v1/auth/status", async (route: Route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          auth_required: true,
          authenticated: isUnlocked,
        }),
      });
    });

    await page.route("**/api/v1/auth/verify", async (route: Route) => {
      const payload = route.request().postDataJSON() as {
        password?: string;
      } | null;

      if (payload?.password === "correct-lime-pass") {
        isUnlocked = true;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            auth_required: true,
            authenticated: true,
          }),
        });
        return;
      }

      await route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Invalid passphrase." }),
      });
    });

    await page.goto("/");

    const dialog = page.getByRole("dialog", { name: "Reviewer Access Gate" });
    await expect(dialog).toBeVisible();

    const passphraseInput = dialog.getByLabel("Demo passphrase");
    const submitButton = dialog.getByRole("button", {
      name: "Unlock Assistant",
    });

    await passphraseInput.fill("wrong-password");
    await submitButton.click();

    await expect(dialog.getByRole("alert")).toContainText("Invalid passphrase.");
    await expect(dialog).toBeVisible();

    await passphraseInput.fill("correct-lime-pass");
    await submitButton.click();

    await expect(dialog).toBeHidden();
    await expect(
      page.getByLabel("Ask a question about Lime Connect in English or German")
    ).toBeEnabled();

    monitor.assertClean();
  });

  test("5. Graceful API error state (502) renders friendly alert and working retry button", async ({
    page,
  }) => {
    const monitor = attachStrictRuntimeMonitors(page, {
      allowHttpErrorStatuses: [502],
    });
    await mockHealthAndUnlockedAuth(page);

    let attemptCount = 0;
    await page.route("**/api/v1/chat/stream", async (route: Route) => {
      attemptCount += 1;
      if (attemptCount === 1) {
        await route.fulfill({
          status: 502,
          contentType: "application/json",
          body: JSON.stringify({
            detail: "Upstream model temporarily unavailable.",
          }),
        });
        return;
      }

      await route.fulfill({
        status: 200,
        contentType: "text/event-stream; charset=utf-8",
        body: buildSseBody({
          tokens: ["Recovered answer: password rules require at least 8 characters."],
          answer: "Recovered answer: password rules require at least 8 characters.",
          language: "en",
          citations: [
            {
              title: "Team Password Policy",
              url: "https://docs.lime-connect.com/en/docs/account/security/password-rules",
              source: "docs",
              section_path: "Security > Password rules",
              score: 0.901,
            },
          ],
          telemetry: {
            request_id: "req-e2e-retry-003",
            pipeline_path: "fast_path",
            model: "anthropic/claude-haiku-5.5",
            retrieval_ms: 29.0,
            rerank_ms: 0.0,
            llm_ms: 510.0,
            ttft_ms: 140.0,
            total_ms: 552.0,
            prompt_tokens: 850,
            completion_tokens: 45,
            estimated_cost_usd: 0.00031,
            cache_hit: false,
            cache_similarity: null,
          },
        }),
      });
    });

    await page.goto("/");

    await page.getByRole("button", { name: /Password rules/i }).click();

    const alertBox = page
      .getByRole("log", { name: "Conversation history" })
      .getByRole("alert");
    await expect(alertBox).toContainText("Unable to complete this response");
    await expect(alertBox).toContainText(
      "Upstream model temporarily unavailable."
    );

    const retryButton = page.getByRole("button", { name: /Retry question/i });
    await expect(retryButton).toBeVisible();
    await retryButton.click();

    await expect(
      page.getByText("Recovered answer: password rules require at least 8 characters.")
    ).toBeVisible();
    expect(attemptCount).toBe(2);

    monitor.assertClean();
  });

  test("6. Clicking DE translates UI chrome into German cleanly and persists on reload", async ({
    page,
  }) => {
    const monitor = attachStrictRuntimeMonitors(page);
    await mockHealthAndUnlockedAuth(page);

    await page.goto("/");

    await expect(
      page.getByRole("heading", { name: "Lime Connect Product Assistant" })
    ).toBeVisible();
    await expect(page.getByText("1,420 chunks indexed")).toBeVisible();

    const localeGroup = page.getByRole("group", { name: "UI language" });
    const enButton = localeGroup.getByRole("button", { name: /^EN/ });
    const deButton = localeGroup.getByRole("button", { name: /^DE/ });

    await expect(enButton).toHaveAttribute("aria-pressed", "true");
    await expect(deButton).toHaveAttribute("aria-pressed", "false");

    await deButton.click();

    const deLocaleGroup = page.getByRole("group", {
      name: "Sprache der Oberfläche",
    });
    const deActiveButton = deLocaleGroup.getByRole("button", { name: /^DE/ });
    const enInactiveButton = deLocaleGroup.getByRole("button", { name: /^EN/ });

    await expect(deActiveButton).toHaveAttribute("aria-pressed", "true");
    await expect(enInactiveButton).toHaveAttribute("aria-pressed", "false");
    await expect(page.locator("html")).toHaveAttribute("lang", "de");

    await expect(
      page.getByText("Lime Connect Assistent", { exact: true })
    ).toBeVisible();
    await expect(page.getByText("1.420 Chunks indexiert")).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Lime Connect Produkt-Assistent" })
    ).toBeVisible();
    await expect(page.getByText("Beispielfrage testen")).toBeVisible();
    const expectedGermanChipLabels = [
      "Timeout für Live-Gespräche",
      "Offline-Modus Texte ändern",
      "Widget-Test-URL",
      "WhatsApp-Vorlage PDF/Video-Limits",
      "Passwortregeln",
      "WhatsApp-Nachricht löschen",
    ];
    for (const label of expectedGermanChipLabels) {
      await expect(
        page.getByRole("button", { name: new RegExp(label) })
      ).toBeVisible();
    }
    await expect(
      page.getByPlaceholder("Fragen zu Lime Connect")
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Senden — Frage senden" })
    ).toBeVisible();

    await page.getByRole("button", { name: "Inspektor" }).click();
    const inspector = page.getByRole("complementary", {
      name: "Engineering-Inspektor",
    });
    await expect(inspector).toBeVisible();
    await expect(inspector.getByText("Noch keine Abfrage-Telemetrie")).toBeVisible();

    const storedLocale = await page.evaluate(() =>
      window.localStorage.getItem("lime_ui_locale")
    );
    expect(storedLocale).toBe("de");

    await page.reload();

    const reloadedGroup = page.getByRole("group", {
      name: "Sprache der Oberfläche",
    });
    await expect(
      reloadedGroup.getByRole("button", { name: /^DE/ })
    ).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("html")).toHaveAttribute("lang", "de");
    await expect(page.getByText("1.420 Chunks indexiert")).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Lime Connect Produkt-Assistent" })
    ).toBeVisible();
    await expect(page.getByText("Beispielfrage testen")).toBeVisible();

    monitor.assertClean();
  });

  test("8. Small-mobile (320px) chat has zero horizontal overflow and Inspector leaves a tappable backdrop", async ({
    page,
  }) => {
    const monitor = attachStrictRuntimeMonitors(page);
    await page.setViewportSize({ width: 320, height: 640 });
    await mockHealthAndUnlockedAuth(page);

    const mobilePayload: MockChatPayload = {
      tokens: [
        "No. Operators cannot delete messages sent through the WhatsApp channel. ",
        "Message deletion is supported only for WebChat, Telegram, and Custom Channels.",
      ],
      answer:
        "No. Operators cannot delete messages sent through the WhatsApp channel. Message deletion is supported only for WebChat, Telegram, and Custom Channels.",
      language: "en",
      citations: [
        {
          title: "Deleting Messages Across Supported Channels",
          url: "https://docs.lime-connect.com/en/docs/channels/delete-messages",
          source: "docs",
          section_path: "Channels > WhatsApp",
          score: 0.912,
        },
      ],
      telemetry: {
        request_id: "req-e2e-mobile-320",
        pipeline_path: "fast_path",
        model: "openai/gpt-6-luna",
        retrieval_ms: 44.0,
        rerank_ms: 0.0,
        llm_ms: 610.0,
        ttft_ms: 180.0,
        total_ms: 680.0,
        prompt_tokens: 920,
        completion_tokens: 42,
        estimated_cost_usd: 0.0004,
        cache_hit: false,
        cache_similarity: null,
      },
    };

    await page.route("**/api/v1/chat/stream", async (route: Route) => {
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream; charset=utf-8",
        headers: { "Cache-Control": "no-cache" },
        body: buildSseBody(mobilePayload),
      });
    });

    await page.goto("/");
    await expect(page.getByText("1,420 chunks indexed")).toBeVisible();

    const landingOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth
    );
    expect(landingOverflow).toBeLessThanOrEqual(0);

    await page
      .getByRole("button", { name: /Delete WhatsApp message/i })
      .click();

    const conversationLog = page.getByRole("log", {
      name: "Conversation history",
    });
    await expect(
      conversationLog.getByText(/Operators cannot delete messages/i)
    ).toBeVisible();

    const chatOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth
    );
    expect(chatOverflow).toBeLessThanOrEqual(0);

    const bubblesFit = await conversationLog
      .locator("article")
      .evaluateAll((articles) =>
        articles.every((el) => {
          const rect = el.getBoundingClientRect();
          return rect.left >= 0 && rect.right <= window.innerWidth + 1;
        })
      );
    expect(bubblesFit).toBe(true);

    await page.getByRole("button", { name: /Inspector/i }).click();
    const inspector = page.getByRole("complementary", {
      name: "Engineering Inspector",
    });
    await expect(inspector).toBeVisible();

    const inspectorBox = await inspector.boundingBox();
    expect(inspectorBox).not.toBeNull();
    expect(inspectorBox!.x).toBeGreaterThan(20);

    // Tap the visible backdrop strip on the left edge to dismiss the drawer
    await page.mouse.click(10, 300);
    await expect(inspector).toHaveCount(0);

    monitor.assertClean();
  });
});

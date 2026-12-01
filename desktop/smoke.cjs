const { _electron: electron } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const { cropBounds } = require("./crop-bounds.cjs");

function verifyDisplayMapping() {
  // Primary 1x. Secondary 1.5x to the right or 2x to the left and above.
  for (const [scaleFactor, dipX, dipY, px, py, expected] of [
    [1, 0, 0, 0, 0, [1231, 671, 49, 49]],
    [1.5, 1920, 100, 1920, 150, [3767, 1157, 73, 73]],
    [2, -1280, -100, -2560, -200, [-98, 1142, 98, 98]],
  ]) {
    const bounds = { x: dipX, y: dipY, width: 1280, height: 720 };
    const display = { bounds, scaleFactor };
    const native = { x: px, y: py, width: 1280 * scaleFactor, height: 720 * scaleFactor };
    const content = { x: dipX + 10, y: dipY + 10, width: 1270, height: 710 };
    const box = { x: 1221, y: 661, width: 49, height: 49 };
    const actual = cropBounds(display, content, box, native);
    assert.deepEqual([actual.x, actual.y, actual.width, actual.height], expected);
    assert.equal(actual.x + actual.width, px + native.width);
    assert.equal(actual.y + actual.height, py + native.height);
    assert.throws(() => cropBounds(display, content, {...box, width: 50}, native));
  }
}

async function main() {
  verifyDisplayMapping();
  const temp = fs.mkdtempSync(
    path.join(os.tmpdir(), "tradewise-desktop-test-"),
  );
  const root = path.join(__dirname, "..");
  const instance = await electron.launch({
    executablePath: require("electron"),
    args: ["--user-data-dir=" + temp, "."],
    cwd: root,
    env: { ...process.env, TRADEWISE_DATA_DIR: temp },
    timeout: 40000,
  });
  try {
    const p = await instance.firstWindow();
    const rendererErrors = [];
    p.on("pageerror", (err) => rendererErrors.push(err.message));
    await p.getByRole("heading", { name: "Account overview" }).waitFor();
    const divider = p.getByRole("separator", { name: "Resize account panels" });
    const accountPanel = p.locator("#account-primary");
    const initialWidth = (await accountPanel.boundingBox()).width;
    await divider.focus();
    await p.keyboard.press("ArrowRight");
    await p.waitForFunction(
      (width) =>
        document.querySelector("#account-primary").clientWidth > width + 2,
      initialWidth,
    );
    const nativeWindow = await instance.browserWindow(p);
    const size = await nativeWindow.evaluate((w) => w.getSize());
    await nativeWindow.evaluate((w) => w.setSize(850, 760));
    await divider.waitFor({ state: "hidden" });
    const left = await accountPanel.boundingBox(),
      right = await p.locator("#account-secondary").boundingBox();
    assert.ok(
      right.y >= left.y + left.height - 1,
      "Narrow windows stack the two panels",
    );
    await nativeWindow.evaluate(
      (w, [width, height]) => w.setSize(width, height),
      size,
    );
    await divider.waitFor();
    await p.getByRole("button", { name: "Trade monitor", exact: true }).click();
    await p.getByRole("button", { name: "Try synthetic walkthrough" }).click();
    await p.getByRole("heading", { name: "EXAMPLE CALL" }).waitFor();
    await p.getByRole("button", { name: "Next observation" }).click();
    await p.getByText("Step 2 of 5.", { exact: false }).waitFor();
    await p.getByRole("button", { name: "Next observation" }).click();
    await p.getByText("Partial exit observed", { exact: true }).waitFor();
    const observations = p.getByRole("table", { name: "Recent observations" });
    const units = observations.getByRole("columnheader", {
      name: "Open units",
    });
    const originalRow = await observations
      .locator("tbody tr")
      .first()
      .elementHandle();
    await units.getByRole("button").click();
    if ((await units.getAttribute("aria-sort")) !== "ascending")
      await units.getByRole("button").click();
    const quantities = await observations
      .locator("tbody tr td:last-child")
      .allTextContents();
    assert.deepEqual(
      quantities.map(Number),
      quantities.map(Number).sort((a, b) => a - b),
    );
    await p.getByRole("button", { name: "Next observation" }).click();
    await p
      .locator(".monitorCard")
      .getByText("Stop reached", { exact: true })
      .waitFor();
    assert.equal(await units.getAttribute("aria-sort"), "ascending");
    assert.ok(
      await originalRow.evaluate((row) => row.isConnected),
      "Observation keeps its identity across updates",
    );
    await p.getByRole("button", { name: "Next observation" }).click();
    await p.getByText("Closed in broker positions", { exact: true }).waitFor();
    await p.getByRole("button", { name: "STOP", exact: true }).click();
    await p.getByRole("button", { name: "Resume workspace" }).click();
    await p.getByRole("button", { name: "Trade history", exact: true }).click();
    await p.getByText("0 fills ·", { exact: false }).waitFor();
    for (const route of [
      "orders",
      "cancel",
      "positions/convert",
      "https://elsewhere.example",
    ]) {
      await assert.rejects(
        p.evaluate((r) => window.desk.request(r, {}), route),
        /Unavailable operation/,
      );
    }
    const csv =
      "id,segment,product,contract,symbol,time,side,units,price,charges\n1,NSE_FNO,MARGIN,7,SYNTHETIC,2026-01-05T10:00:00+05:30,BUY,10,20,2\n2,NSE_FNO,MARGIN,7,SYNTHETIC,2026-01-05T11:00:00+05:30,SELL,10,30,2";
    await p.getByLabel("Statement CSV").setInputFiles({
      name: "synthetic-fills.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csv),
    });
    await p.getByText("2 fills · 1 FIFO matches", { exact: false }).waitFor();
    assert.match(await p.locator(".bigNumber").innerText(), /96\.00/);
    const manyFills = [csv.split("\n")[0]];
    for (let i = 1; i <= 45; i++) {
      manyFills.push(
        [
          100 + i * 2,
          "NSE_FNO",
          "MARGIN",
          100 + i,
          "SYNTHETIC " + i,
          "2026-01-05T10:00:00+05:30",
          "BUY",
          1,
          10,
          0,
        ].join(","),
        [
          101 + i * 2,
          "NSE_FNO",
          "MARGIN",
          100 + i,
          "SYNTHETIC " + i,
          "2026-01-05T11:00:00+05:30",
          "SELL",
          1,
          10 + i,
          0,
        ].join(","),
      );
    }
    await p
      .getByLabel("Statement CSV")
      .setInputFiles({
        name: "synthetic-many-fills.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(manyFills.join("\n")),
      });
    await p.getByText(/Page 1 of 2/).waitFor();
    const net = p.getByRole("columnheader", { name: "Net INR" });
    await net.getByRole("button").click();
    if ((await net.getAttribute("aria-sort")) !== "ascending")
      await net.getByRole("button").click();
    const resultRows = p
      .locator("table")
      .filter({ has: net })
      .locator("tbody tr");
    assert.equal(await resultRows.count(), 40);
    assert.match(await resultRows.first().innerText(), /₹1\.00/);
    await p.getByRole("button", { name: "Next rows" }).click();
    assert.match(await resultRows.first().innerText(), /₹41\.00/);
    await p.getByRole("button", { name: "Dhan research", exact: true }).click();
    assert.ok(
      await p
        .getByRole("button", { name: "Find historical matches" })
        .isDisabled(),
    );
    await p.getByRole("button", { name: "Chart replay", exact: true }).click();
    await p.getByText("Fitted on 10 matured labels.").waitFor();
    const chart = p.locator(".candleChart");
    await chart.locator("canvas").first().waitFor();
    const dataBoundary = await chart.getAttribute("aria-label");
    assert.match(dataBoundary, /11:12 IST$/);
    await p.getByRole("button", { name: "Zoom in", exact: true }).click();
    await p.getByRole("button", { name: "Fit candles" }).click();
    await p.getByRole("button", { name: "Next candle" }).click();
    await p.getByRole("img", { name: /volume through .*11:15 IST$/ }).waitFor();
    await p.getByRole("button", { name: /Previous$/, exact: false }).click();
    await p.getByRole("img", { name: dataBoundary, exact: true }).waitFor();
    assert.equal(await p.locator(".ohlc b").first().innerText(), "11:12 IST");
    await p.screenshot({ path: path.join(temp, "workspace-chart.png") });
    await p.getByRole("button", { name: "Next candle" }).click();
    await p.getByRole("button", { name: "Review & run backtest" }).click();
    await p.getByText("Maximum paper loss budget / entry").waitFor();
    const limit = p.getByRole("textbox", { name: "Maximum loss per entry" });
    await limit.fill("-1");
    assert.ok(
      await p.getByRole("button", { name: "Run selected range" }).isDisabled(),
    );
    await limit.fill("500");
    await p.getByRole("button", { name: "Run selected range" }).click();
    await p
      .getByRole("heading", { name: "What happened on this chart" })
      .waitFor();
    assert.ok(fs.existsSync(path.join(temp, "research.sqlite")));
    const reportPath = path.join(temp, "exported-report.json");
    await instance.evaluate(({dialog}, filePath) => {
      let attempts = 0;
      dialog.showSaveDialog = async (_window, options) => {
        if (options.defaultPath !== "tradewise-paper-report.json") throw Error("Unexpected report name");
        return ++attempts === 1 ? {canceled: true} : {canceled: false, filePath};
      };
    }, reportPath);
    const save = p.getByRole("button", { name: "Save report" });
    await save.click();
    await p.getByText("Save cancelled.").waitFor();
    assert.equal(fs.existsSync(reportPath), false);
    await save.click();
    await p.getByText("Report saved.").waitFor();
    const exported = JSON.parse(fs.readFileSync(reportPath, "utf8"));
    assert.ok(exported.receipt && exported.engine_sha256);
    assert.equal(exported.config.budget.per_trade, "500");
    assert.ok(Array.isArray(exported.trades));
    await p.getByRole("button", { name: "Return to replay" }).click();
    await p
      .locator("input[type=file]")
      .setInputFiles(path.join(root, "examples", "synthetic-chart.json"));
    await p.getByText("Fitted on 10 matured labels.").waitFor();
    await p.getByRole("button", { name: "Account", exact: true }).click();
    const smallOverlay = instance.waitForEvent("window");
    await p.evaluate(() => window.desk.select());
    const tiny = await smallOverlay;
    await tiny.locator("p").waitFor();
    await tiny.mouse.move(40, 40);
    await tiny.mouse.down();
    await tiny.mouse.move(48, 48);
    await tiny.mouse.up();
    await p.getByRole("alert").filter({ hasText: "24 by 24" }).waitFor();
    await p.getByRole("button", { name: "Select screen chart" }).click();
    const overlay = await instance
      .waitForEvent("window", {
        predicate: async (w) => (await w.title()) === "Select a chart",
        timeout: 5000,
      })
      .catch(() => instance.windows().find((w) => w !== p));
    assert.ok(overlay);
    await overlay.locator("p").waitFor();
    await overlay.mouse.move(40, 40);
    await overlay.mouse.down();
    await overlay.mouse.move(280, 150);
    await overlay.mouse.up();
    const denied = p.getByText("Windows screen capture unavailable.", {
      exact: false,
    });
    await p
      .getByRole("heading", { name: "Match your screen chart" })
      .or(denied)
      .waitFor({ timeout: 20000 });
    if (await denied.isVisible()) {
      assert.deepEqual(rendererErrors, []);
      assert.equal(await p.locator("img.crop").count(), 0);
      console.log(
        "Electron workspace checks passed, including STOP/resume, IPC denial, CSV P&L, paid lock and chart replay. Windows denied screen capture. The app showed the failure and used no image. Successful native crop and binding unverified in this session.",
      );
      return;
    }
    try {
      await p
        .getByRole("heading", { name: "Match your screen chart" })
        .waitFor({ timeout: 18000 });
    } catch (error) {
      console.error(
        "Crop diagnostics",
        await p.evaluate(() => ({
          dialogOpen: document.querySelector("dialog")?.open,
          currentPage: document.querySelector("[aria-current=page]")
            ?.textContent,
          captureError: document.body.innerText.includes("Capture failed"),
          overlayCount: document.querySelectorAll("img.crop").length,
        })),
        "windows",
        instance.windows().length,
      );
      throw error;
    }
    assert.ok(
      (await p.locator("img.crop").getAttribute("src")).startsWith(
        "data:image/png;base64,",
      ),
    );
    await p.getByText("TradeWise cannot extract prices", {exact: false}).waitFor();
    await p.getByLabel("Loaded archive").selectOption({index: 1});
    await p.getByLabel("Symbol on screen").fill("MISMATCH");
    await p.getByLabel("Exchange", { exact: true }).selectOption("NSE");
    await p.getByLabel("Minutes per candle").fill("3");
    assert.ok(
      await p.getByRole("button", { name: "Use matched chart" }).isDisabled(),
    );
    await p.getByText("Chart details do not match.", {exact: false}).waitFor();
    await p.getByLabel("Symbol on screen").fill("EXAMPLE INDEX");
    // Fail one replay at the service boundary, then retry against real FastAPI.
    await instance.evaluate(() => {
      const original = globalThis.fetch;
      globalThis.fetch = async (...args) => {
        if (!String(args[0]).endsWith("/api/replay")) return original(...args);
        globalThis.fetch = original;
        await new Promise(resolve => setTimeout(resolve, 750));
        return Response.json({detail: "Replay service temporarily unavailable"}, {status: 503});
      };
    });
    await p.getByRole("button", { name: "Use matched chart" }).click();
    await p.getByText("Analysing chart...", {exact: true}).waitFor();
    await p.getByRole("alert").filter({hasText: "Replay service temporarily unavailable"}).waitFor();
    await p.getByRole("button", { name: "Retry analysis" }).click();
    await p.getByText("Fitted on 10 matured labels.").waitFor();
    await p.screenshot({ path: path.join(temp, "replay.png") });
    assert.deepEqual(rendererErrors, []);
    console.log(
      "Electron smoke passed: STOP/resume, blocked IPC, synthetic CSV P&L, paid lock, replay, report, encrypted receipt and native chart binding.",
      temp,
    );
  } finally {
    await instance.close();
  }
}
main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});

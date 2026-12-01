// Exercise the real Electron window, IPC, local HTTP service and vault against
// a synthetic broker transport. The staged app contains no account settings.
const { _electron: electron } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

function istInput(offsetMs = 0) {
  return new Date(Date.now() + offsetMs + 330 * 60000)
    .toISOString()
    .slice(0, 19);
}

async function main() {
  const root = path.resolve(__dirname, "..");
  const stage = fs.mkdtempSync(path.join(os.tmpdir(), "tradewise-monitor-ui-"));
  // Copy the original desktop launcher so it resolves its backend in the stage.
  fs.mkdirSync(path.join(stage, "desktop"));
  for (const name of ["main.cjs", "preload.cjs", "crop-bounds.cjs"]) {
    fs.copyFileSync(
      path.join(__dirname, name),
      path.join(stage, "desktop", name),
    );
  }
  fs.copyFileSync(
    path.join(root, "package.json"),
    path.join(stage, "package.json"),
  );
  const envLink = path.join(stage, ".venv");
  fs.symlinkSync(path.join(root, ".venv"), envLink, "junction");
  let instance;
  try {
    fs.writeFileSync(
      path.join(stage, "service.py"),
      [
        "import json",
        "from tradewise import dhan",
        "from tradewise.server import serve",
        "dhan.credentials = lambda: ('fixture-client', 'fixture-token')",
        "def exchange(host, method, url, headers, body, limit):",
        "    assert (host, method, url) == ('api.dhan.co', 'GET', '/v2/positions')",
        "    return json.dumps([dict(exchangeSegment='NSE_FNO', securityId='123', productType='MARGIN',",
        "        tradingSymbol='SYNTHETIC UI CALL', drvOptionType='CALL', drvExpiryDate='2099-01-01',",
        "        costPrice=100, netQty=10, dayBuyQty=10, daySellQty=0)]).encode()",
        "dhan.exchange = exchange",
        "serve()",
      ].join("\n"),
    );
    instance = await electron.launch({
      executablePath: require("electron"),
      cwd: stage,
      args: ["--user-data-dir=" + path.join(stage, "profile"), "."],
      env: {
        ...process.env,
        PYTHONPATH: path.join(root, "src"),
        TRADEWISE_DATA_DIR: stage,
      },
      timeout: 60000,
    });
    const page = await instance.firstWindow();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page
      .getByRole("button", { name: "Trade monitor", exact: true })
      .click();
    await page.getByRole("button", { name: "Start live monitor" }).click();
    const card = page.locator(".monitorCard");
    await card.getByRole("heading", { name: "SYNTHETIC UI CALL" }).waitFor();
    await card.getByLabel("Stop premium").fill("95");
    await card.getByLabel("Target premium").fill("110");
    await card.getByLabel("Latest exit time").fill(istInput(3600000));
    await card.getByRole("button", { name: "Save exit plan" }).click();
    await card.getByText("Check price", { exact: true }).waitFor();
    await card
      .getByText("Enter a premium from my screen", { exact: true })
      .click();
    async function observe(price, label) {
      await card.getByLabel("Last traded premium").fill(price);
      // UI accepts seconds, while the immutable plan time includes milliseconds.
      const startSecond = Math.floor(Date.now() / 1000);
      await page.waitForFunction(
        (s) => Math.floor(Date.now() / 1000) > s,
        startSecond,
      );
      await card.getByLabel("Exchange trade time").fill(istInput());
      await card.getByRole("button", { name: "Check this reading" }).click();
      await card
        .locator(".wsAlert strong")
        .filter({ hasText: label })
        .waitFor();
    }
    await observe("112", "Target reached");
    await observe("93", "Stop reached");
    assert.match(await card.innerText(), /First alert · Target reached/);
    await page.getByRole("button", { name: "Account", exact: true }).click();
    await page
      .getByText("SYNTHETIC UI CALL · Stop reached", { exact: false })
      .waitFor();
    await page.getByRole("button", { name: "STOP", exact: true }).click();
    await page.getByText("Workspace stopped.", { exact: false }).waitFor();
    assert.deepEqual(errors, []);
    console.log(
      "Synthetic broker desktop test passed: plan saved, target at 112, stop at 93, first alert retained, cross-tab alert and STOP.",
    );
  } finally {
    try {
      if (instance) await instance.close();
    } finally {
      fs.rmdirSync(envLink);
    }
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});

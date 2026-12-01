const { cropBounds } = require("./crop-bounds.cjs");
const {
  app,
  BrowserWindow,
  screen,
  shell,
  ipcMain,
  globalShortcut,
  dialog,
  Menu,
} = require("electron");
const { spawn, execFile } = require("node:child_process");
const { createInterface } = require("node:readline");
const path = require("node:path");
const fs = require("node:fs");
const root = path.resolve(__dirname, "..");
const python = path.join(root, ".venv", "Scripts", "python.exe");
let win,
  service,
  origin,
  token,
  closing = false;
let overlays = new Map();
let alertedPositions = new Set();
function restore() {
  for (const w of overlays.keys()) if (!w.isDestroyed()) w.destroy();
  overlays.clear();
  if (win && !win.isDestroyed()) {
    win.show();
    win.focus();
  }
}
function selectRegion() {
  if (!win || overlays.size) return;
  win.hide();
  for (const display of screen.getAllDisplays()) {
    const w = new BrowserWindow({
      ...display.bounds,
      frame: false,
      transparent: true,
      alwaysOnTop: true,
      skipTaskbar: true,
      resizable: false,
      fullscreenable: false,
      hasShadow: false,
      enableLargerThanScreen: true,
      webPreferences: {
        sandbox: true,
        contextIsolation: true,
        preload: path.join(__dirname, "overlay-preload.cjs"),
      },
    });
    w.setBounds(display.bounds);
    w.setAlwaysOnTop(true, "screen-saver");
    overlays.set(w, display);
    w.loadFile(path.join(__dirname, "overlay.html"));
  }
}
ipcMain.on("region-cancel", (event) => {
  if (overlays.has(BrowserWindow.fromWebContents(event.sender))) restore();
});
ipcMain.on("region-done", (event, box) => {
  const w = BrowserWindow.fromWebContents(event.sender);
  if (!overlays.has(w)) return;
  const display = overlays.get(w);
  let physical;
  try {
    physical = cropBounds(display, w.getContentBounds(), box, screen.dipToScreenRect(w, display.bounds));
  } catch (error) {
    restore();
    win.webContents.send("crop", { error: error.message });
    return;
  }
  for (const overlay of overlays.keys()) overlay.hide();
  const { x, y, width, height } = physical;
  setTimeout(
    () =>
      execFile(
        python,
        [path.join(__dirname, "crop.py"), x, y, x + width, y + height].map(
          String,
        ),
        { windowsHide: true, maxBuffer: 5 * 1024 * 1024, timeout: 15000 },
        (error, png) => {
          restore();
          if (!win.isDestroyed())
            win.webContents.send(
              "crop",
              error || !png?.trim()
                ? {
                    error:
                      error?.code === 2
                        ? "Windows screen capture unavailable. Select the chart from an unlocked interactive desktop."
                        : "Capture failed. Select the chart again.",
                  }
                : { url: "data:image/png;base64," + png, width, height },
            );
        },
      ),
    180,
  );
});
function trusted(event) {
  return (
    win &&
    event.sender === win.webContents &&
    event.senderFrame?.url === origin + "/"
  );
}
ipcMain.handle("save-report", async (event, report) => {
  if (!trusted(event)) throw Error("Unavailable operation");
  const result = await dialog.showSaveDialog(win, {
    defaultPath: "tradewise-paper-report.json",
    filters: [{ name: "JSON report", extensions: ["json"] }],
  });
  if (result.canceled) return false;
  await fs.promises.writeFile(result.filePath, JSON.stringify(report, null, 2), "utf8");
  return true;
});
ipcMain.handle("select-chart", (event) => {
  if (trusted(event)) selectRegion();
});
ipcMain.handle("research", async (event, route, data) => {
  if (
    !trusted(event) ||
    ![
      "example",
      "template",
      "import",
      "replay",
      "backtest",
      "status",
      "stop",
      "resume",
      "account",
      "catalog",
      "symbols",
      "history",
      "history-csv",
      "history-fetch",
      "monitor-sync",
      "monitor-plan",
      "monitor-mark",
      "monitor-demo",
      "paid-check",
      "paid-chart",
      "paid-chain",
      "paid-matches",
      "restrictions",
    ].includes(route)
  )
    throw Error("Unavailable operation");
  const body = JSON.stringify(data);
  if (Buffer.byteLength(body) > 8 * 1024 * 1024)
    throw Error("Archive exceeds 8 MB");
  const response = await fetch(origin + "/api/" + route, {
    method: "POST",
    headers: { "content-type": "application/json", "x-tradewise": token },
    signal: AbortSignal.timeout(60000),
    body,
  });
  const result = await response.json();
  if (!response.ok)
    throw Error(
      typeof result.detail === "string"
        ? result.detail
        : "Invalid archive or selection",
    );
  if (
    route === "monitor-sync" ||
    route === "monitor-mark" ||
    route === "monitor-plan"
  ) {
    const current = new Set(
      result.positions
        .filter((p) => p.trigger)
        .map((p) => p.id + "/" + p.advice),
    );
    if (
      !win.isFocused() &&
      [...current].some((id) => !alertedPositions.has(id))
    )
      win.flashFrame(true);
    alertedPositions = current;
  }
  if (route === "stop") {
    alertedPositions.clear();
    win.flashFrame(false);
  }
  return result;
});
async function launch() {
  if (!fs.existsSync(python))
    throw Error("Run start.cmd to prepare the local Python environment.");
  service = spawn(python, ["-u", path.join(root, "service.py")], {
    cwd: root,
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  service.stderr.on("data", (buf) => process.stderr.write(buf));
  const ready = await new Promise((resolve, reject) => {
    const timer = setTimeout(
      () => reject(Error("Local research service startup timed out")),
      30000,
    );
    const lines = createInterface({ input: service.stdout });
    lines.once("line", (line) => {
      clearTimeout(timer);
      try {
        resolve(JSON.parse(line));
      } catch (e) {
        reject(e);
      }
    });
    service.once("error", reject);
    service.once("exit", () => {
      clearTimeout(timer);
      reject(Error("Local service exited during startup"));
    });
  });
  origin = "http://127.0.0.1:" + ready.port;
  token = ready.token;
  win = new BrowserWindow({
    title: "TradeWise · Chart replay",
    width: 1360,
    height: 910,
    minWidth: 820,
    minHeight: 610,
    backgroundColor: "#f4f6f3",
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      backgroundThrottling: false,
      sandbox: true,
      contextIsolation: true,
    },
  });
  Menu.setApplicationMenu(null);
  win.on("focus", () => win.flashFrame(false));
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (
      url === "https://www.tradingview.com/" &&
      win.webContents.getURL() === origin + "/"
    ) {
      void shell.openExternal("https://www.tradingview.com/").catch(() => dialog.showErrorBox("Could not open TradingView", "Open TradingView in your browser and select the chart again."));
    }
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (event, url) => {
    if (url !== origin + "/") event.preventDefault();
  });
  win.webContents.session.setPermissionRequestHandler((_w, _p, cb) =>
    cb(false),
  );
  win.on("closed", () => {
    app.quit();
  });
  win.once("ready-to-show", () => win.show());
  await win.loadURL(origin + "/");
  globalShortcut.register("CommandOrControl+Shift+G", selectRegion);
  for (const evt of ["display-removed", "display-metrics-changed"])
    screen.on(evt, () => {
      if (overlays.size) restore();
    });
  service.once("exit", () => {
    if (!closing && win && !win.isDestroyed())
      win.webContents.send("crop", {
        error: "Research service stopped. Restart TradeWise.",
      });
  });
}
app
  .whenReady()
  .then(launch)
  .catch((err) => {
    dialog.showErrorBox("TradeWise could not start", err.message);
    app.quit();
  });
app.on("before-quit", () => {
  closing = true;
  globalShortcut.unregisterAll();
  if (service) service.kill();
});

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
                : { ...JSON.parse(png), width, height },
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
      "credentials-status",
      "credentials-save",
      "credentials-test",
      "credentials-clear",
      "stop",
      "resume",
      "account",
      "catalog",
      "symbols",
      "identify-stock",
      "stock-replay",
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
    method: route === "credentials-status" ? "GET" : "POST",
    headers: { "content-type": "application/json", "x-tradewise": token },
    signal: AbortSignal.timeout(60000),
    body: route === "credentials-status" ? undefined : body,
  }).catch(() => { throw Error("The local service is not responding. Close TradeWise and reopen start.cmd."); });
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
    env: { ...process.env, TRADEWISE_DESKTOP_CHILD: "1" },
    stdio: ["pipe", "pipe", "pipe"],
  });
  service.stderr.on("data", (buf) => process.stderr.write(buf));
  service.once("exit", async () => {
    if (closing || !win || win.isDestroyed()) return;
    const { response } = await dialog.showMessageBox(win, {
      type: "error",
      message: "TradeWise lost its local service.",
      detail: "Restart TradeWise to reconnect. Your saved credentials and reports are kept.",
      buttons: ["Restart TradeWise", "Close"],
      cancelId: 1,
    });
    if (response === 0) app.relaunch();
    app.quit();
  });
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

}
app
  .whenReady()
  .then(launch)
  .catch((err) => {
    dialog.showErrorBox("TradeWise could not start", "Close TradeWise and reopen start.cmd. If setup fails, check the setup window for instructions.\n\n" + err.message);
    app.quit();
  });
app.on("before-quit", (event) => {
  closing = true;
  globalShortcut.unregisterAll();
  if (!service?.pid || service.exitCode !== null || service.signalCode !== null) return;
  event.preventDefault();
  if (service.stdin.writableEnded) return;
  const timer = setTimeout(() => service.kill(), 5000);
  service.once("exit", () => {
    clearTimeout(timer);
    app.quit();
  });
  service.stdin.end();
});

const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("region", {
  done: (box) => ipcRenderer.send("region-done", box),
  cancel: () => ipcRenderer.send("region-cancel"),
});

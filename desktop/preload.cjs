const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("desk", {
  request: (route, data = {}) => ipcRenderer.invoke("research", route, data),
  saveReport: (report) => ipcRenderer.invoke("save-report", report),
  select: () => ipcRenderer.invoke("select-chart"),
  onCrop: (callback) => {
    const fn = (_e, crop) => callback(crop);
    ipcRenderer.on("crop", fn);
    return () => ipcRenderer.removeListener("crop", fn);
  },
});

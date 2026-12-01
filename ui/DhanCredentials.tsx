import React, { useEffect, useRef, useState } from "react";

export type Connection = {
  configured: boolean;
  client: string;
  status: "offline" | "configured" | "connected" | "expired" | "rejected" | "unreachable";
};

const messages = {
  offline: "Offline mode. You can use Chart replay now or connect a Dhan account below.",
  configured: "Credentials are saved. Select Test connection to check access.",
  connected: "Connected. Select Refresh account to see balances and positions.",
  expired: "Your token has expired. Renew it in Dhan, enter both values below and select Save & Test.",
  rejected: "Dhan could not verify this account. Check the Client ID and enter a fresh token.",
  unreachable: "Connection unavailable. Check your internet connection and select Test connection. Chart replay works offline.",
};

export default function DhanCredentials({ initial, disabled, stopped, changed }: {
  initial: Connection | null; disabled: boolean; stopped: boolean; changed: (next: Connection) => void;
}) {
  const [info, setInfo] = useState(initial);
  const [message, setMessage] = useState("");
  const [visible, setVisible] = useState(false);
  const [working, setWorking] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const client = useRef<HTMLInputElement>(null);
  useEffect(() => {
    let current = true;
    if (!initial) window.desk.request<Connection>("credentials-status").then(value => {
      if (current) setInfo(value);
    }).catch(() => { if (current) setMessage("Local settings are unavailable. Close TradeWise and reopen start.cmd."); });
    return () => { current = false; };
  }, [initial]);
  async function submit(kind: "save" | "test" | "clear") {
    if (working) return;
    setWorking(true);
    setMessage("");
    try {
      const data = kind === "save" ? {client: client.current!.value.trim(), token: input.current!.value} : {};
      input.current!.value = "";
      setVisible(false);
      const next = await window.desk.request<Connection>("credentials-" + kind, data);
      if (kind === "test") setInfo(next);
      else changed(next);
    } catch (error) {
      setMessage(String(error instanceof Error ? error.message : error).replace(/^.*?Error: /, ""));
    } finally {
      setWorking(false);
    }
  }
  return <section className="card wsCard credentialCard" aria-labelledby="dhan-settings">
    <h2 id="dhan-settings">Dhan credentials</h2>
    <p role="status">{working ? "Updating connection settings..." : info ? messages[info.status] : "Reading local settings..."} {info?.client}</p>
    {message && <p role="alert">{message}</p>}
    <form onSubmit={e => { e.preventDefault(); void submit("save"); }}>
      <div className="credentialFields">
      <label>Dhan User / Client ID<input ref={client} required autoComplete="off" spellCheck={false} /></label>
      <div>
      <label>Dhan API Access Token<input aria-describedby="token-lifetime" ref={input} type={visible ? "text" : "password"} required autoComplete="off" spellCheck={false} /></label>
      <button type="button" aria-pressed={visible} onClick={() => setVisible(!visible)}>{visible ? "Hide token" : "Show token"}</button>
      <small id="token-lifetime">Dhan access tokens expire after 24 hours. Paste a fresh token here at the start of each trading day.</small>
      </div>
      </div>
      <p>Use the values from your Dhan API settings. Save &amp; Test saves them in the local .env file and checks your Dhan profile.</p>
      <button className="primary" disabled={disabled || working}>Save &amp; Test</button>{" "}
      <button type="button" disabled={disabled || working || !info?.configured} onClick={() => void submit("test")}>Test connection</button>{" "}
      <button type="button" disabled={working || !info?.configured} onClick={() => void submit("clear")}>Clear</button>
      {stopped && <p>Resume the workspace to test a connection.</p>}
    </form>
  </section>;
}

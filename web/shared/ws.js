// Auto-reconnecting WebSocket with JSON messages.

// Close codes after which we must not reconnect automatically (see server.py).
const FATAL_CLOSE_CODES = { 4401: "unauthorized", 4403: "kicked", 4409: "replaced" };

export function connectSocket(path, { onOpen, onMessage, onStatus, onFatal } = {}) {
  let ws = null;
  let attempt = 0;
  let stopped = false;

  function open() {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${scheme}://${location.host}${path}`);
    ws.onopen = () => {
      attempt = 0;
      onStatus?.(true);
      onOpen?.();
    };
    ws.onmessage = (event) => {
      let message;
      try { message = JSON.parse(event.data); } catch { return; }
      onMessage?.(message);
    };
    ws.onclose = (event) => {
      const fatal = FATAL_CLOSE_CODES[event.code];
      if (fatal) {
        stopped = true;
        onFatal?.(fatal);
        return;
      }
      if (stopped) return;
      onStatus?.(false);
      const delay = Math.min(5000, 500 * 2 ** attempt++);
      setTimeout(open, delay);
    };
  }

  open();

  return {
    /** Returns false if the socket is not open (message dropped). */
    send(message) {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(message));
        return true;
      }
      return false;
    },
    /** Reconnect after a fatal close; does nothing while a normal retry is pending. */
    reconnect() {
      if (!stopped) return;
      stopped = false;
      open();
    },
  };
}

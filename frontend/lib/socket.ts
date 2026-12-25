/** WebSockets cannot carry a token in a header. Instead, their address holds a ticket that works once, for seconds. */
export function openSocket(path: string, ticket: string): WebSocket {
  const address = new URL(path, window.location.origin);
  address.protocol = address.protocol.replace("http", "ws");
  address.searchParams.set("ticket", ticket);
  return new WebSocket(address);
}

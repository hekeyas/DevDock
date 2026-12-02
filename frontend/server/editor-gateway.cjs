// DevDock's editor is reachable through this authenticated loopback listener.
// code-server itself only accepts connections on a private Unix socket.
"use strict";

const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { randomBytes } = require("node:crypto");
const { spawn } = require("node:child_process");
const { setTimeout: delay } = require("node:timers/promises");
const httpProxy = require("http-proxy");

const [binary, state] = process.argv.slice(2);
const runtime = fs.mkdtempSync("/tmp/devdock-ide-");
const socketPath = path.join(runtime, "ide.sock");
const prefix = "/workbench/" + randomBytes(16).toString("hex") + "/";
const token = randomBytes(32).toString("base64url");
const sessionCookie = "devdock_editor=" + token;
let child;
let port;
let stopping = false;

function writeDefault(file, contents) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  try {
    fs.writeFileSync(file, contents, { flag: "wx", mode: 0o600 });
  } catch (error) {
    if (error.code !== "EEXIST") throw error;
  }
}

function startCodeServer() {
  const profile = path.join(state, "profile");
  const config = path.join(state, "config.yaml");
  writeDefault(config, "{}\n");
  writeDefault(
    path.join(profile, "User", "settings.json"),
    JSON.stringify(
      {
        "workbench.colorTheme": "Light Modern",
        "workbench.startupEditor": "none",
        "workbench.secondarySideBar.defaultVisibility": "hidden",
        // Keep the user's regular XDG tool paths in integrated shells.
        ["terminal.integrated.env." +
        (process.platform === "darwin" ? "osx" : "linux")]: {
          XDG_DATA_HOME: process.env.XDG_DATA_HOME ?? null,
        },
        "workbench.colorCustomizations": {
          "[Light Modern]": {
            "sideBar.background": "#f6f8fa",
            "activityBar.background": "#f6f8fa",
            "activityBar.foreground": "#1f2328",
            focusBorder: "#0969da",
          },
        },
      },
      null,
      2,
    ) + "\n",
  );

  const env = {
    ...process.env,
    XDG_DATA_HOME: path.join(state, "data"),
  };
  // Don't pass credentials for the DevDock backend into the integrated terminal.
  for (const name of [
    "DATABASE_URL",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "PASSWORD",
    "HASHED_PASSWORD",
  ])
    delete env[name];
  const args = [
    "--config",
    config,
    "--auth",
    "none",
    "--socket",
    socketPath,
    "--socket-mode",
    "0600",
    "--session-socket",
    path.join(runtime, "session.sock"),
    "--user-data-dir",
    profile,
    "--vscode-option",
    "shared-data-dir=" + path.join(state, "shared"),
    "--extensions-dir",
    path.join(state, "extensions"),
    "--disable-telemetry",
    "--disable-update-check",
    "--disable-proxy",
    "--enable-remote-storage",
    "--ignore-last-opened",
    "--app-name",
    "DevDock",
  ];
  child = spawn(binary, args, {
    cwd: state,
    env,
    stdio: ["ignore", 2, 2],
    detached: true,
  });
  child.on("error", () => stop(1));
  child.on("exit", () => stop(1));
}

const proxy = httpProxy.createProxyServer({
  target: { protocol: "http:", socketPath },
});
function forwardable(req, websocket) {
  const host = req.headers.host;
  if (host !== "localhost:" + port && host !== "127.0.0.1:" + port)
    return false;
  if (
    !req.url.startsWith(prefix) ||
    req.headers["sec-fetch-site"] === "cross-site"
  )
    return false;
  const origin = req.headers.origin;
  if ((websocket || origin !== undefined) && origin !== "http://" + host)
    return false;
  const cookies = (req.headers.cookie || "").split(";");
  if (!cookies.some((cookie) => cookie.trim() === sessionCookie)) return false;

  // Rewrite only to our fixed Unix socket. Normalize proxy metadata ourselves.
  req.url = req.url.slice(prefix.length - 1);
  for (const name of Object.keys(req.headers)) {
    if (
      name.startsWith("x-forwarded-") ||
      [
        "forwarded",
        "x-original-host",
        "authorization",
        "proxy-authorization",
        "cookie",
      ].includes(name)
    ) {
      delete req.headers[name];
    }
  }
  req.headers["x-forwarded-prefix"] = prefix.slice(0, -1);
  req.headers["x-forwarded-host"] = host;
  req.headers["x-forwarded-proto"] = "http";
  return true;
}

proxy.on("proxyRes", (response) => {
  const headers = response.headers;
  // Preserve the workbench's resource policy and restrict its embedding parents.
  const ancestors =
    "frame-ancestors 'self' http://localhost:3100 http://127.0.0.1:3100";
  headers["content-security-policy"] = [
    headers["content-security-policy"],
    ancestors,
  ]
    .filter(Boolean)
    .join(", ");
  headers["referrer-policy"] = "no-referrer";
  if (headers["service-worker-allowed"])
    headers["service-worker-allowed"] = prefix;
});
proxy.on("error", (_error, _req, response) => {
  if (typeof response.writeHead === "function" && !response.headersSent) {
    response.writeHead(502, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("编辑器已断开，请返回 DevDock 重新连接。");
  } else {
    response.destroy();
  }
});

const server = http.createServer((req, res) => {
  if (!forwardable(req, false)) {
    res.writeHead(403, {
      "Cache-Control": "no-store",
      "Content-Type": "text/plain; charset=utf-8",
    });
    res.end("本地编辑器会话不可用，请在 DevDock 中重新连接。");
    return;
  }
  proxy.web(req, res);
});
server.on("upgrade", (req, socket, head) => {
  if (!forwardable(req, true)) {
    socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    return;
  }
  proxy.ws(req, socket, head);
});

function healthy() {
  return new Promise((resolve) => {
    const req = http.get(
      { socketPath, path: "/healthz", timeout: 600 },
      (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      },
    );
    req.on("timeout", () => req.destroy());
    req.on("error", () => resolve(false));
  });
}

function signalChild(signal) {
  if (!child?.pid) return;
  try {
    process.kill(-child.pid, signal);
  } catch (error) {
    if (error.code !== "ESRCH") throw error;
  }
}

async function stop(status) {
  if (stopping) return;
  stopping = true;
  server.close();
  signalChild("SIGTERM");
  if (child?.exitCode === null && child.signalCode === null) {
    await Promise.race([
      new Promise((resolve) => child.once("exit", resolve)),
      delay(1800),
    ]);
  }
  signalChild("SIGKILL");
  fs.rmSync(runtime, { recursive: true, force: true });
  process.exit(status);
}

process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));
// The API owns stdin. Even if it is killed, close the IDE with its parent.
process.stdin.on("end", () => stop(0));
process.stdin.resume();

async function main() {
  startCodeServer();
  const deadline = Date.now() + 18000;
  while (!(await healthy())) {
    if (Date.now() >= deadline) throw new Error("Editor startup timed out");
    await delay(100);
  }
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  port = server.address().port;
  // stdout is a private pipe to the API, never the service log.
  process.stdout.write(JSON.stringify({ port, prefix, token }) + "\n");
}
main().catch((error) => {
  console.error(error.message);
  stop(1);
});

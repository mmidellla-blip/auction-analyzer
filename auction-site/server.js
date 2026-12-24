// 로컬 확인용 정적 서버 (설치할 패키지 없음). Vercel 배포에는 쓰이지 않습니다 (.vercelignore).
//   node server.js          → http://localhost:3000
//   PORT=4000 node server.js
const http = require("http");
const fs = require("fs");
const path = require("path");

const ROOT = __dirname;
const PORT = Number(process.env.PORT) || 3000;
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".ico": "image/x-icon",
};
const HIDDEN = new Set(["server.js", "package.json", "start.bat", ".vercelignore", "vercel.json", "README.md"]);

function handle(req, res) {
  let p;
  try {
    p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  } catch {
    res.writeHead(400).end("bad request");
    return;
  }
  if (p === "/") p = "/index.html";
  const file = path.normalize(path.join(ROOT, p));
  const name = path.relative(ROOT, file);
  if (name.startsWith("..") || path.isAbsolute(name) || HIDDEN.has(name)) {
    res.writeHead(404).end("not found");
    return;
  }
  fs.readFile(file, (err, buf) => {
    const t0 = Date.now();
    if (err) {
      res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" }).end("not found");
    } else {
      res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
      res.end(buf);
    }
    console.log(`${new Date().toLocaleTimeString()} ${res.statusCode} ${req.method} ${p} ${err ? "" : (buf.length / 1024).toFixed(0) + "KB"} ${Date.now() - t0}ms`);
  });
}

// 브라우저가 localhost 를 IPv4(127.0.0.1)나 IPv6(::1) 어느 쪽으로 찾아가도 열리게 둘 다 듣습니다. 다른 기기에는 열리지 않습니다.
let up = 0;
for (const host of ["127.0.0.1", "::1"]) {
  const srv = http.createServer(handle);
  srv.on("error", e => {
    if (host === "::1" && e.code === "EADDRNOTAVAIL") return;      // IPv6 가 꺼진 PC
    if (e.code === "EADDRINUSE") console.error(`포트 ${PORT} 이(가) 이미 쓰이고 있습니다. 다른 포트로: set PORT=4000 && node server.js`);
    else console.error(e);
    process.exit(1);
  });
  srv.listen(PORT, host, () => { if (++up === 1) console.log(`투자 판단 사이트: http://localhost:${PORT}  (끄려면 Ctrl+C)`); });
}

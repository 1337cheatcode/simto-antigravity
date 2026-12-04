const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const initSqlJs = require('sql.js');
const { renderExamHtml } = require('./assets/template.js');

const ROOT_DIR = __dirname;
const DB_PATH = path.join(ROOT_DIR, 'data', 'soal_cpns.sqlite');
const SESSIONS_DIR = path.join(ROOT_DIR, 'data', 'sessions');
const PORT = parseInt(process.env.PORT || '3000', 10);
const SESSION_TTL_MS = parseInt(process.env.SESSION_TTL_MS || String(3 * 24 * 60 * 60 * 1000), 10);
const MAX_SESSION_BODY_BYTES = 256 * 1024;

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.wasm': 'application/wasm',
  '.sqlite': 'application/octet-stream',
  '.db': 'application/octet-stream',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
};

const UUID_RE_STR = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';
const UUID_HTML_RE = new RegExp(`^\\/(${UUID_RE_STR})\\.html$`, 'i');
const UUID_HTML_NAME_RE = new RegExp(`^(${UUID_RE_STR})\\.html$`, 'i');
const UUID_JSON_NAME_RE = new RegExp(`^(${UUID_RE_STR})\\.json$`, 'i');
const API_SESSION_RE = new RegExp(`^\\/api\\/session\\/(${UUID_RE_STR})$`, 'i');

let db = null;

async function loadDb() {
  if (!fs.existsSync(DB_PATH)) {
    throw new Error(`Database tidak ditemukan di ${DB_PATH}. Jalankan 'npm run build-db' terlebih dahulu.`);
  }
  const SQL = await initSqlJs({
    locateFile: (file) => path.join(ROOT_DIR, 'assets', 'vendor', file),
  });
  const buf = fs.readFileSync(DB_PATH);
  db = new SQL.Database(buf);
}

function getSessionHtmlPath(uuid) {
  return path.join(ROOT_DIR, `${uuid}.html`);
}

function getSessionJsonPath(uuid) {
  return path.join(SESSIONS_DIR, `${uuid}.json`);
}

function touchSession(uuid) {
  const htmlPath = getSessionHtmlPath(uuid);
  const now = new Date();
  try {
    fs.utimesSync(htmlPath, now, now);
  } catch (_) {}
}

function isSessionExpired(stat) {
  return Date.now() - stat.mtimeMs > SESSION_TTL_MS;
}

function removeSessionFiles(uuid) {
  const htmlPath = getSessionHtmlPath(uuid);
  const jsonPath = getSessionJsonPath(uuid);
  try {
    if (fs.existsSync(htmlPath)) fs.unlinkSync(htmlPath);
  } catch (_) {}
  try {
    if (fs.existsSync(jsonPath)) fs.unlinkSync(jsonPath);
  } catch (_) {}
}

function cleanupExpiredSessions() {
  const now = Date.now();
  try {
    const entries = fs.readdirSync(ROOT_DIR);
    for (const name of entries) {
      const m = UUID_HTML_NAME_RE.exec(name);
      if (!m) continue;
      const uuid = m[1];
      const htmlPath = path.join(ROOT_DIR, name);
      try {
        const st = fs.statSync(htmlPath);
        if (now - st.mtimeMs > SESSION_TTL_MS) {
          removeSessionFiles(uuid);
        }
      } catch (_) {}
    }
  } catch (_) {}

  try {
    if (fs.existsSync(SESSIONS_DIR)) {
      const sEntries = fs.readdirSync(SESSIONS_DIR);
      for (const name of sEntries) {
        const m = UUID_JSON_NAME_RE.exec(name);
        if (!m) continue;
        const uuid = m[1];
        const htmlPath = getSessionHtmlPath(uuid);
        if (!fs.existsSync(htmlPath)) {
          try {
            fs.unlinkSync(path.join(SESSIONS_DIR, name));
          } catch (_) {}
        }
      }
    }
  } catch (_) {}
}

function queryRandomByJenis(jenis, limit) {
  const stmt = db.prepare(
    `SELECT uuid, jenis_soal, jenis_subtes, soal, jawaban_a, jawaban_b, jawaban_c, jawaban_d, jawaban_e
     FROM soal
     WHERE jenis_soal = ?
     ORDER BY RANDOM()
     LIMIT ?`
  );
  stmt.bind([jenis, limit]);
  const rows = [];
  while (stmt.step()) {
    rows.push(stmt.getAsObject());
  }
  stmt.free();
  return rows;
}

function sendFile(res, filePath) {
  fs.readFile(filePath, (err, data) => {
    if (err) {
      res.writeHead(err.code === 'ENOENT' ? 404 : 500, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end(err.code === 'ENOENT' ? 'Not Found' : 'Internal Server Error');
      return;
    }
    const ext = path.extname(filePath).toLowerCase();
    res.writeHead(200, {
      'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
      'Cache-Control': 'no-cache',
    });
    res.end(data);
  });
}

function sendJson(res, statusCode, payload) {
  res.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(JSON.stringify(payload));
}

function handleStartExamPost(req, res) {
  req.on('data', () => {});
  req.on('end', () => {
    try {
      cleanupExpiredSessions();

      const twk = queryRandomByJenis('twk', 30);
      const tiu = queryRandomByJenis('tiu', 35);
      const tkp = queryRandomByJenis('tkp', 45);

      if (twk.length < 30 || tiu.length < 35 || tkp.length < 45) {
        res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end(`Jumlah soal tidak mencukupi (TWK:${twk.length}, TIU:${tiu.length}, TKP:${tkp.length}).`);
        return;
      }

      const examUuid = crypto.randomUUID();
      const html = renderExamHtml({
        examUuid,
        questions: [...twk, ...tiu, ...tkp],
        durationMinutes: 100,
      });

      const outPath = getSessionHtmlPath(examUuid);
      fs.writeFileSync(outPath, html, 'utf8');

      fs.mkdirSync(SESSIONS_DIR, { recursive: true });
      const initialState = {
        startTime: Date.now(),
        answers: {},
        answerMeta: {},
        lastAnswered: null,
        prevOtherAnswered: null,
        submitted: false,
        result: null,
      };
      fs.writeFileSync(getSessionJsonPath(examUuid), JSON.stringify(initialState), 'utf8');

      res.writeHead(303, {
        Location: `/${examUuid}.html`,
        'Cache-Control': 'no-store',
      });
      res.end();
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Gagal membuat sesi tryout: ' + err.message);
    }
  });
}

function ensureActiveSession(uuid, res) {
  const htmlPath = getSessionHtmlPath(uuid);
  if (!fs.existsSync(htmlPath)) {
    sendJson(res, 404, { error: 'Sesi tidak ditemukan' });
    return false;
  }
  const st = fs.statSync(htmlPath);
  if (isSessionExpired(st)) {
    removeSessionFiles(uuid);
    sendJson(res, 404, { error: 'Sesi sudah kedaluwarsa (> 3 hari tanpa akses)' });
    return false;
  }
  return true;
}

function handleGetSessionApi(uuid, res) {
  if (!ensureActiveSession(uuid, res)) return;
  touchSession(uuid);
  const jsonPath = getSessionJsonPath(uuid);
  if (!fs.existsSync(jsonPath)) {
    sendJson(res, 200, null);
    return;
  }
  try {
    const raw = fs.readFileSync(jsonPath, 'utf8');
    res.writeHead(200, {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
    });
    res.end(raw);
  } catch (err) {
    sendJson(res, 500, { error: err.message });
  }
}

function handlePutSessionApi(uuid, req, res) {
  if (!ensureActiveSession(uuid, res)) return;
  let totalBytes = 0;
  const chunks = [];
  let aborted = false;

  req.on('data', (chunk) => {
    totalBytes += chunk.length;
    if (totalBytes > MAX_SESSION_BODY_BYTES) {
      aborted = true;
      sendJson(res, 413, { error: 'Payload terlalu besar' });
      req.destroy();
      return;
    }
    chunks.push(chunk);
  });

  req.on('end', () => {
    if (aborted) return;
    try {
      const parsed = JSON.parse(Buffer.concat(chunks).toString('utf8'));
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        sendJson(res, 400, { error: 'Format sesi tidak valid' });
        return;
      }
      fs.mkdirSync(SESSIONS_DIR, { recursive: true });
      fs.writeFileSync(getSessionJsonPath(uuid), JSON.stringify(parsed), 'utf8');
      touchSession(uuid);
      sendJson(res, 200, { ok: true });
    } catch (err) {
      sendJson(res, 400, { error: 'JSON tidak valid: ' + err.message });
    }
  });
}

function createServer() {
  return http.createServer((req, res) => {
    const reqUrl = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
    const pathname = decodeURIComponent(reqUrl.pathname);

    if (req.method === 'GET' && pathname === '/__simto_mode') {
      sendJson(res, 200, { mode: 'server' });
      return;
    }

    const apiMatch = API_SESSION_RE.exec(pathname);
    if (apiMatch) {
      const sessionUuid = apiMatch[1];
      if (req.method === 'GET') {
        handleGetSessionApi(sessionUuid, res);
        return;
      }
      if (req.method === 'PUT') {
        handlePutSessionApi(sessionUuid, req, res);
        return;
      }
      res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Method Not Allowed');
      return;
    }

    if ((pathname === '/' || pathname === '/index.html') && req.method === 'POST') {
      handleStartExamPost(req, res);
      return;
    }

    if (req.method !== 'GET' && req.method !== 'HEAD') {
      res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Method Not Allowed');
      return;
    }

    if (pathname === '/' || pathname === '/index.html') {
      sendFile(res, path.join(ROOT_DIR, 'index.html'));
      return;
    }

    if (pathname === '/sw.js') {
      sendFile(res, path.join(ROOT_DIR, 'sw.js'));
      return;
    }

    const htmlMatch = UUID_HTML_RE.exec(pathname);
    if (htmlMatch) {
      const sessionUuid = htmlMatch[1];
      const target = getSessionHtmlPath(sessionUuid);
      if (!fs.existsSync(target)) {
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Sesi tryout tidak ditemukan.');
        return;
      }
      const st = fs.statSync(target);
      if (isSessionExpired(st)) {
        removeSessionFiles(sessionUuid);
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Sesi tryout sudah kedaluwarsa karena tidak diakses lebih dari 3 hari.');
        return;
      }
      touchSession(sessionUuid);
      sendFile(res, target);
      return;
    }

    if (pathname.startsWith('/assets/') || pathname.startsWith('/data/')) {
      const resolved = path.resolve(ROOT_DIR, '.' + pathname);
      const assetsRoot = path.resolve(ROOT_DIR, 'assets');
      const dataRoot = path.resolve(ROOT_DIR, 'data');
      const sessionsRoot = path.resolve(SESSIONS_DIR);
      if (resolved === sessionsRoot || resolved.startsWith(sessionsRoot + path.sep)) {
        res.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Forbidden');
        return;
      }
      if (
        !resolved.startsWith(assetsRoot + path.sep) &&
        !resolved.startsWith(dataRoot + path.sep)
      ) {
        res.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Forbidden');
        return;
      }
      sendFile(res, resolved);
      return;
    }

    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('Not Found');
  });
}

(async () => {
  await loadDb();
  cleanupExpiredSessions();
  setInterval(cleanupExpiredSessions, 60 * 60 * 1000).unref();
  const server = createServer();
  server.listen(PORT, () => {
    console.log(`Simulasi Tryout CPNS berjalan di http://localhost:${PORT}/`);
  });
})();

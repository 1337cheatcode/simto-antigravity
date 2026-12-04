importScripts('assets/vendor/sql-wasm.js', 'assets/template.js');

const EXAM_CACHE = 'simto-exams-v1';
const SESSION_TTL_MS = 3 * 24 * 60 * 60 * 1000;
const UUID_HTML_RE = /\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.html$/i;

let dbPromise = null;

function getDb() {
  if (!dbPromise) {
    dbPromise = (async () => {
      const SQL = await initSqlJs({
        locateFile: (file) => 'assets/vendor/' + file,
      });
      const resp = await fetch('data/soal_cpns.sqlite');
      if (!resp.ok) {
        throw new Error('Gagal memuat database soal: HTTP ' + resp.status);
      }
      const buf = await resp.arrayBuffer();
      return new SQL.Database(new Uint8Array(buf));
    })();
  }
  return dbPromise;
}

function queryRandomByJenis(db, jenis, limit) {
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

async function pruneExpiredCacheEntries(cache) {
  const now = Date.now();
  const keys = await cache.keys();
  for (const req of keys) {
    const resp = await cache.match(req);
    if (!resp) continue;
    const ts = parseInt(resp.headers.get('X-Simto-Last-Accessed') || '0', 10);
    if (ts > 0 && now - ts > SESSION_TTL_MS) {
      await cache.delete(req);
    }
  }
}

self.addEventListener('install', (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

async function handleStartPost(request) {
  const db = await getDb();
  const twk = queryRandomByJenis(db, 'twk', 30);
  const tiu = queryRandomByJenis(db, 'tiu', 35);
  const tkp = queryRandomByJenis(db, 'tkp', 45);

  const examUuid = crypto.randomUUID();
  const html = self.SimtoTemplate.renderExamHtml({
    examUuid: examUuid,
    questions: [...twk, ...tiu, ...tkp],
    durationMinutes: 100,
  });

  const targetUrl = new URL(examUuid + '.html', self.registration.scope).href;
  const cache = await caches.open(EXAM_CACHE);
  await pruneExpiredCacheEntries(cache);
  await cache.put(
    targetUrl,
    new Response(html, {
      status: 200,
      headers: {
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': 'no-store',
        'X-Simto-Last-Accessed': String(Date.now()),
      },
    })
  );

  return Response.redirect(targetUrl, 303);
}

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;

  const scopePath = new URL(self.registration.scope).pathname;
  const isStartPath =
    url.pathname === scopePath ||
    url.pathname === scopePath + 'index.html';

  if (event.request.method === 'POST' && isStartPath) {
    event.respondWith(handleStartPost(event.request));
    return;
  }

  if (event.request.method === 'GET' && UUID_HTML_RE.test(url.pathname)) {
    event.respondWith(
      caches.open(EXAM_CACHE).then(async (cache) => {
        const cached = await cache.match(event.request.url);
        if (cached) {
          const ts = parseInt(cached.headers.get('X-Simto-Last-Accessed') || '0', 10);
          if (ts > 0 && Date.now() - ts > SESSION_TTL_MS) {
            await cache.delete(event.request.url);
            return new Response('Sesi tryout sudah kedaluwarsa (> 3 hari tanpa akses).', {
              status: 404,
              headers: { 'Content-Type': 'text/plain; charset=utf-8' },
            });
          }
          const body = await cached.text();
          const refreshedHeaders = new Headers(cached.headers);
          refreshedHeaders.set('X-Simto-Last-Accessed', String(Date.now()));
          await cache.put(
            event.request.url,
            new Response(body, { status: 200, headers: refreshedHeaders })
          );
          return new Response(body, { status: 200, headers: refreshedHeaders });
        }
        return fetch(event.request);
      })
    );
  }
});

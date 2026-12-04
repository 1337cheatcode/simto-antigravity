(function () {
  var body = document.body;
  var examUuid = body.getAttribute('data-exam-uuid');
  var durationSeconds = parseInt(body.getAttribute('data-duration-seconds') || '6000', 10);
  var storageKey = 'simto_exam_' + examUuid;
  var sessionApiUrl = 'api/session/' + encodeURIComponent(examUuid);

  var timerBox = document.getElementById('floating-timer');
  var timerCaption = document.getElementById('timer-caption');
  var timerDisplay = document.getElementById('timer-display');
  var answeredCounter = document.getElementById('answered-counter');
  var navToggle = document.getElementById('btn-nav-toggle');
  var navDrawer = document.getElementById('nav-drawer');
  var btnFinish = document.getElementById('btn-finish');
  var resultPanel = document.getElementById('result-panel');
  var footerStatus = document.getElementById('footer-status');

  var cards = Array.prototype.slice.call(document.querySelectorAll('.question-card'));
  var totalQuestions = cards.length;
  var timerId = null;

  function makeInitialState() {
    return {
      startTime: Date.now(),
      answers: {},
      answerMeta: {},
      lastAnswered: null,
      prevOtherAnswered: null,
      submitted: false,
      result: null,
    };
  }

  function normalizeState(raw) {
    var base = makeInitialState();
    if (!raw || typeof raw !== 'object') return base;
    return {
      startTime: typeof raw.startTime === 'number' ? raw.startTime : base.startTime,
      answers: raw.answers && typeof raw.answers === 'object' ? raw.answers : {},
      answerMeta: raw.answerMeta && typeof raw.answerMeta === 'object' ? raw.answerMeta : {},
      lastAnswered: raw.lastAnswered && typeof raw.lastAnswered === 'object' ? raw.lastAnswered : null,
      prevOtherAnswered:
        raw.prevOtherAnswered && typeof raw.prevOtherAnswered === 'object' ? raw.prevOtherAnswered : null,
      submitted: Boolean(raw.submitted),
      result: raw.result || null,
    };
  }

  function loadLocalState() {
    try {
      var raw = localStorage.getItem(storageKey);
      if (raw) {
        return { state: normalizeState(JSON.parse(raw)), existed: true };
      }
    } catch (_) {}
    var initial = makeInitialState();
    saveLocalState(initial);
    return { state: initial, existed: false };
  }

  function saveLocalState(st) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(st));
    } catch (_) {}
  }

  function syncSessionToServer(st) {
    try {
      fetch(sessionApiUrl, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(st),
        keepalive: true,
      }).catch(function () {});
    } catch (_) {}
  }

  function saveState(st, skipServerSync) {
    saveLocalState(st);
    if (!skipServerSync) {
      syncSessionToServer(st);
    }
  }

  var loaded = loadLocalState();
  var state = loaded.state;
  var hadLocalState = loaded.existed;

  function formatTime(sec) {
    var s = Math.max(0, Math.floor(sec));
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var r = s % 60;
    return (
      String(h).padStart(2, '0') +
      ':' +
      String(m).padStart(2, '0') +
      ':' +
      String(r).padStart(2, '0')
    );
  }

  function formatOffsetMs(ms) {
    return '+' + formatTime(Math.floor(Math.max(0, ms) / 1000));
  }

  function renderTimingForCard(card) {
    var qUuid = card.getAttribute('data-q-uuid');
    var timingEl = card.querySelector('.q-timing');
    if (!timingEl) return;
    var meta = state.answerMeta && state.answerMeta[qUuid];
    if (!meta || typeof meta.fromStartMs !== 'number') {
      timingEl.setAttribute('hidden', '');
      timingEl.textContent = '';
      return;
    }
    var parts = ['Dijawab: ' + formatOffsetMs(meta.fromStartMs) + ' dari mulai'];
    if (typeof meta.fromPrevOtherMs === 'number' && meta.prevOtherNo) {
      parts.push(
        formatOffsetMs(meta.fromPrevOtherMs) + ' dari soal lain sebelumnya (Soal #' + meta.prevOtherNo + ')'
      );
    } else {
      parts.push('Soal pertama dijawab');
    }
    timingEl.textContent = parts.join(' \u2022 ');
    timingEl.removeAttribute('hidden');
  }

  function hydrateCardsFromState() {
    var answered = 0;
    cards.forEach(function (card) {
      var qUuid = card.getAttribute('data-q-uuid');
      var no = card.getAttribute('data-q-no');
      var val = state.answers[qUuid];
      var pill = document.querySelector('.nav-pill[data-nav-no="' + no + '"]');

      var radios = card.querySelectorAll('input[type="radio"]');
      radios.forEach(function (r) {
        r.checked = Boolean(val && r.value === val);
      });

      if (val) {
        answered += 1;
        card.classList.add('is-answered');
        if (pill) pill.classList.add('is-answered');
      } else {
        card.classList.remove('is-answered');
        if (pill) pill.classList.remove('is-answered');
      }
      renderTimingForCard(card);
    });
    answeredCounter.textContent = 'Terjawab: ' + answered + '/' + totalQuestions;
  }

  hydrateCardsFromState();

  // Sinkronisasi sesi lintas perangkat dari server (jika tersedia)
  (async function hydrateFromServer() {
    try {
      var resp = await fetch(sessionApiUrl, { cache: 'no-store' });
      if (!resp.ok) return;
      var remoteRaw = await resp.json();
      if (!remoteRaw || typeof remoteRaw !== 'object') return;
      var remote = normalizeState(remoteRaw);

      var localCount = Object.keys(state.answers).length;
      var remoteCount = Object.keys(remote.answers).length;
      var remoteTime = remote.lastAnswered ? remote.lastAnswered.at : 0;
      var localTime = state.lastAnswered ? state.lastAnswered.at : 0;

      // Gunakan data server jika perangkat ini baru membuka URL (!hadLocalState),
      // atau jika server sudah selesai / lebih baru
      if (
        !hadLocalState ||
        (remote.submitted && !state.submitted) ||
        remoteCount > localCount ||
        remoteTime > localTime
      ) {
        state = remote;
        saveLocalState(state);
        hydrateCardsFromState();
        updateTimer();
        if (state.submitted && state.result) {
          applyResultUI(state.result);
        }
      } else if (hadLocalState && (localCount > remoteCount || state.submitted)) {
        syncSessionToServer(state);
      }
    } catch (_) {}
  })();

  // Salin URL sesi (di header dan di bawah floating timer)
  async function copySessionUrl(btn) {
    var url = window.location.href;
    var ok = false;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(url);
        ok = true;
      } catch (_) {}
    }
    if (!ok) {
      var ta = document.createElement('textarea');
      ta.value = url;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        ok = document.execCommand('copy');
      } catch (_) {}
      document.body.removeChild(ta);
    }
    if (ok) {
      var allCopyBtns = document.querySelectorAll('[data-copy-url]');
      allCopyBtns.forEach(function (b) {
        if (!b.getAttribute('data-default-label')) {
          b.setAttribute('data-default-label', b.textContent);
        }
        b.classList.add('is-copied');
        b.textContent = 'URL Tersalin!';
      });
      setTimeout(function () {
        allCopyBtns.forEach(function (b) {
          b.classList.remove('is-copied');
          b.textContent = b.getAttribute('data-default-label') || 'Salin URL Sesi';
        });
      }, 2000);
    }
  }

  document.querySelectorAll('[data-copy-url]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      copySessionUrl(btn);
    });
  });

  // Catat jawaban & waktu relatif terhadap awal tes serta penjawaban soal lain sebelumnya
  document.getElementById('exam-form').addEventListener('change', function (ev) {
    if (state.submitted) return;
    var target = ev.target;
    if (!target || target.type !== 'radio') return;
    var card = target.closest('.question-card');
    if (!card) return;

    var qUuid = card.getAttribute('data-q-uuid');
    var qNo = parseInt(card.getAttribute('data-q-no'), 10);
    var now = Date.now();

    var prevOther = null;
    if (state.lastAnswered && state.lastAnswered.qUuid !== qUuid) {
      prevOther = state.lastAnswered;
      state.prevOtherAnswered = state.lastAnswered;
      state.lastAnswered = { qUuid: qUuid, qNo: qNo, at: now };
    } else if (state.lastAnswered && state.lastAnswered.qUuid === qUuid) {
      prevOther = state.prevOtherAnswered;
      state.lastAnswered = { qUuid: qUuid, qNo: qNo, at: now };
    } else {
      state.lastAnswered = { qUuid: qUuid, qNo: qNo, at: now };
    }

    state.answers[qUuid] = target.value;
    state.answerMeta[qUuid] = {
      value: target.value,
      answeredAt: now,
      fromStartMs: Math.max(0, now - state.startTime),
      fromPrevOtherMs: prevOther ? Math.max(0, now - prevOther.at) : null,
      prevOtherNo: prevOther ? prevOther.qNo : null,
    };

    saveState(state);
    hydrateCardsFromState();
  });

  // Toggle drawer navigasi nomor soal
  navToggle.addEventListener('click', function () {
    var isHidden = navDrawer.hasAttribute('hidden');
    if (isHidden) {
      navDrawer.removeAttribute('hidden');
      navToggle.setAttribute('aria-expanded', 'true');
    } else {
      navDrawer.setAttribute('hidden', '');
      navToggle.setAttribute('aria-expanded', 'false');
    }
  });

  function updateTimer() {
    if (state.submitted) {
      timerBox.classList.remove('is-warning', 'is-danger');
      timerBox.classList.add('is-done');
      if (timerCaption) timerCaption.textContent = 'Status';
      timerDisplay.textContent = 'SELESAI';
      if (timerId) {
        clearInterval(timerId);
        timerId = null;
      }
      return;
    }

    var elapsed = Math.floor((Date.now() - state.startTime) / 1000);
    var remaining = durationSeconds - elapsed;
    timerBox.classList.remove('is-warning', 'is-danger', 'is-done');

    if (remaining < 0) {
      // Tetap berjalan minus karena timer hanya patokan; tes berhenti saat tombol Selesai ditekan
      if (timerCaption) timerCaption.textContent = 'Melewati Waktu';
      timerDisplay.textContent = '-' + formatTime(Math.abs(remaining));
      timerBox.classList.add('is-danger');
      return;
    }

    if (timerCaption) timerCaption.textContent = 'Sisa Waktu';
    timerDisplay.textContent = formatTime(remaining);
    if (remaining <= 300) {
      timerBox.classList.add('is-danger');
    } else if (remaining <= 600) {
      timerBox.classList.add('is-warning');
    }
  }

  async function loadDatabase() {
    var SQL = await initSqlJs({
      locateFile: function (file) {
        return 'assets/vendor/' + file;
      },
    });
    var resp = await fetch('data/soal_cpns.sqlite');
    if (!resp.ok) {
      throw new Error('Gagal memuat database soal (HTTP ' + resp.status + ')');
    }
    var buf = await resp.arrayBuffer();
    return new SQL.Database(new Uint8Array(buf));
  }

  async function gradeQuestions() {
    var db = await loadDatabase();
    try {
      var uuids = cards.map(function (c) {
        return c.getAttribute('data-q-uuid');
      });
      var placeholders = uuids
        .map(function () {
          return '?';
        })
        .join(',');

      var keyMap = {};
      var stmt = db.prepare(
        'SELECT uuid, jenis_soal, kunci_jawaban FROM soal WHERE uuid IN (' + placeholders + ')'
      );
      stmt.bind(uuids);
      while (stmt.step()) {
        var row = stmt.getAsObject();
        keyMap[row.uuid] = {
          jenis: row.jenis_soal,
          kunci: row.kunci_jawaban,
        };
      }
      stmt.free();

      var tkpMap = {};
      var tkpStmt = db.prepare(
        'SELECT soal_uuid, skor_5, skor_4, skor_3, skor_2, skor_1 FROM tkp_skor WHERE soal_uuid IN (' +
          placeholders +
          ')'
      );
      tkpStmt.bind(uuids);
      while (tkpStmt.step()) {
        var r = tkpStmt.getAsObject();
        var scores = {};
        scores[r.skor_5] = 5;
        scores[r.skor_4] = 4;
        scores[r.skor_3] = 3;
        scores[r.skor_2] = 2;
        scores[r.skor_1] = 1;
        tkpMap[r.soal_uuid] = scores;
      }
      tkpStmt.free();

      var twkScore = 0;
      var twkCorrect = 0;
      var tiuScore = 0;
      var tiuCorrect = 0;
      var tkpScore = 0;
      var detail = {};

      cards.forEach(function (card) {
        var qUuid = card.getAttribute('data-q-uuid');
        var jenis = card.getAttribute('data-jenis');
        var ans = state.answers[qUuid] || null;
        var info = keyMap[qUuid];
        var kunci = info ? info.kunci : null;

        if (jenis === 'tkp') {
          var hasWeights = Boolean(tkpMap[qUuid]);
          var pts = 0;
          if (hasWeights) {
            pts = ans ? tkpMap[qUuid][ans] || 0 : 0;
          } else {
            pts = ans && kunci && ans === kunci ? 5 : 0;
          }
          tkpScore += pts;
          detail[qUuid] = {
            jenis: 'tkp',
            ans: ans,
            kunci: kunci,
            pts: pts,
            weights: tkpMap[qUuid] || null,
          };
        } else if (jenis === 'twk') {
          var okTwk = Boolean(ans && kunci && ans === kunci);
          if (okTwk) {
            twkScore += 5;
            twkCorrect += 1;
          }
          detail[qUuid] = { jenis: 'twk', ans: ans, kunci: kunci, pts: okTwk ? 5 : 0 };
        } else if (jenis === 'tiu') {
          var okTiu = Boolean(ans && kunci && ans === kunci);
          if (okTiu) {
            tiuScore += 5;
            tiuCorrect += 1;
          }
          detail[qUuid] = { jenis: 'tiu', ans: ans, kunci: kunci, pts: okTiu ? 5 : 0 };
        }
      });

      return {
        twkScore: twkScore,
        twkCorrect: twkCorrect,
        tiuScore: tiuScore,
        tiuCorrect: tiuCorrect,
        tkpScore: tkpScore,
        totalScore: twkScore + tiuScore + tkpScore,
        detail: detail,
      };
    } finally {
      db.close();
    }
  }

  function applyResultUI(result) {
    var twkPass = result.twkScore >= 65;
    var tiuPass = result.tiuScore >= 80;
    var tkpPass = result.tkpScore >= 166;
    var allPass = twkPass && tiuPass && tkpPass;

    resultPanel.innerHTML =
      '<div class="result-top">' +
      '<h2>Hasil Simulasi SKD CPNS</h2>' +
      '<span class="status-pill ' +
      (allPass ? 'pass' : 'fail') +
      '">' +
      (allPass ? 'LULUS AMBANG BATAS' : 'BELUM MEMENUHI AMBANG BATAS') +
      '</span>' +
      '</div>' +
      '<div class="score-grid">' +
      '<div class="score-box ' +
      (twkPass ? 'is-pass' : 'is-fail') +
      '"><span class="label">TWK (' +
      result.twkCorrect +
      '/30 benar)</span><span class="val">' +
      result.twkScore +
      '</span><span class="pg">Ambang batas: 65</span></div>' +
      '<div class="score-box ' +
      (tiuPass ? 'is-pass' : 'is-fail') +
      '"><span class="label">TIU (' +
      result.tiuCorrect +
      '/35 benar)</span><span class="val">' +
      result.tiuScore +
      '</span><span class="pg">Ambang batas: 80</span></div>' +
      '<div class="score-box ' +
      (tkpPass ? 'is-pass' : 'is-fail') +
      '"><span class="label">TKP (45 soal)</span><span class="val">' +
      result.tkpScore +
      '</span><span class="pg">Ambang batas: 166</span></div>' +
      '<div class="score-box"><span class="label">Total Skor SKD</span><span class="val">' +
      result.totalScore +
      '</span><span class="pg">Maksimal: 550</span></div>' +
      '</div>' +
      '<div class="result-actions">' +
      '<a class="btn-secondary" href="index.html">Kembali ke Halaman Awal</a>' +
      '</div>';

    resultPanel.removeAttribute('hidden');

    cards.forEach(function (card) {
      var qUuid = card.getAttribute('data-q-uuid');
      var no = card.getAttribute('data-q-no');
      var d = result.detail[qUuid];
      var pill = document.querySelector('.nav-pill[data-nav-no="' + no + '"]');

      var radios = card.querySelectorAll('input[type="radio"]');
      radios.forEach(function (r) {
        r.disabled = true;
      });

      if (!d) return;

      var optItems = card.querySelectorAll('.option-item');
      optItems.forEach(function (item) {
        var optVal = item.getAttribute('data-opt');
        if (optVal === d.kunci) {
          item.classList.add('is-correct-opt');
        } else if (d.ans && optVal === d.ans && d.ans !== d.kunci) {
          if (d.jenis !== 'tkp' || !d.weights) {
            item.classList.add('is-wrong-opt');
          }
        }
      });

      var fb = card.querySelector('.q-feedback');
      if (fb) {
        fb.removeAttribute('hidden');
        if (d.jenis === 'tkp') {
          if (d.weights) {
            var w = d.weights;
            var summary = ['a', 'b', 'c', 'd', 'e']
              .map(function (l) {
                return l.toUpperCase() + ':' + (w[l] || '-');
              })
              .join(' | ');
            fb.textContent =
              'Skor Anda: +' +
              d.pts +
              ' (Opsi terbaik: ' +
              String(d.kunci || '').toUpperCase() +
              ') — Bobot [' +
              summary +
              ']';
          } else {
            fb.textContent =
              'Skor Anda: +' +
              d.pts +
              ' (Kunci jawaban terbaik: ' +
              String(d.kunci || '').toUpperCase() +
              ')';
          }
        } else if (d.ans === d.kunci) {
          fb.textContent = 'Jawaban benar (+5). Kunci: ' + String(d.kunci || '').toUpperCase();
        } else {
          fb.textContent =
            (d.ans ? 'Jawaban Anda: ' + d.ans.toUpperCase() + ' (Salah). ' : 'Tidak dijawab. ') +
            'Kunci jawaban: ' +
            String(d.kunci || '').toUpperCase();
        }
      }

      if (pill) {
        pill.classList.remove('is-answered');
        if (d.jenis === 'tkp') {
          if (d.pts >= 4) pill.classList.add('is-correct');
          else if (d.pts === 0) pill.classList.add('is-wrong');
        } else {
          if (d.pts > 0) pill.classList.add('is-correct');
          else pill.classList.add('is-wrong');
        }
      }
    });

    btnFinish.disabled = true;
    btnFinish.textContent = 'Tes Selesai';
    footerStatus.textContent = 'Tes telah dinilai. Lihat rincian skor di bagian atas halaman.';
  }

  async function finishExam() {
    if (state.submitted && state.result) {
      applyResultUI(state.result);
      updateTimer();
      return;
    }

    var answeredCount = Object.keys(state.answers).length;
    if (answeredCount < totalQuestions) {
      var ok = window.confirm(
        'Baru ' +
          answeredCount +
          ' dari ' +
          totalQuestions +
          ' soal yang terjawab. Akhiri tes sekarang?'
      );
      if (!ok) return;
    }

    btnFinish.disabled = true;
    btnFinish.textContent = 'Menilai...';

    try {
      var result = await gradeQuestions();
      state.submitted = true;
      state.result = result;
      saveState(state);
      updateTimer();
      applyResultUI(result);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      btnFinish.disabled = false;
      btnFinish.textContent = 'Selesai & Lihat Nilai';
      alert('Terjadi kesalahan saat menilai jawaban: ' + (err && err.message ? err.message : err));
    }
  }

  btnFinish.addEventListener('click', function () {
    finishExam();
  });

  if (state.submitted && state.result) {
    applyResultUI(state.result);
    updateTimer();
  } else {
    updateTimer();
    timerId = setInterval(updateTimer, 1000);
  }
})();

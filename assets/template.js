(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.SimtoTemplate = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatDuration(seconds) {
    var hrs = Math.floor(seconds / 3600);
    var mins = Math.floor((seconds % 3600) / 60);
    var secs = seconds % 60;
    return (
      String(hrs).padStart(2, '0') +
      ':' +
      String(mins).padStart(2, '0') +
      ':' +
      String(secs).padStart(2, '0')
    );
  }

  var SECTION_INFO = {
    twk: {
      title: 'Bagian I — Tes Wawasan Kebangsaan (TWK)',
      desc: '30 Soal • Benar +5, Salah/Kosong 0 • Ambang Batas: 65',
    },
    tiu: {
      title: 'Bagian II — Tes Intelegensi Umum (TIU)',
      desc: '35 Soal • Benar +5, Salah/Kosong 0 • Ambang Batas: 80',
    },
    tkp: {
      title: 'Bagian III — Tes Karakteristik Pribadi (TKP)',
      desc: '45 Soal • Skor 1–5 per opsi, Kosong 0 • Ambang Batas: 166',
    },
  };

  function renderExamHtml(options) {
    var examUuid = options.examUuid;
    var questions = options.questions || [];
    var durationMinutes = options.durationMinutes || 100;
    var durationSeconds = durationMinutes * 60;

    var counts = { twk: 0, tiu: 0, tkp: 0 };
    questions.forEach(function (q) {
      if (counts[q.jenis_soal] !== undefined) counts[q.jenis_soal] += 1;
    });

    var navPills = [];
    var bodyParts = [];
    var currentJenis = null;

    questions.forEach(function (q, idx) {
      var no = idx + 1;
      if (q.jenis_soal !== currentJenis) {
        currentJenis = q.jenis_soal;
        var info = SECTION_INFO[currentJenis] || { title: currentJenis.toUpperCase(), desc: '' };
        bodyParts.push(
          '<div class="section-banner" id="section-' +
            escapeHtml(currentJenis) +
            '">' +
            '<h2>' +
            escapeHtml(info.title) +
            '</h2>' +
            '<span>' +
            escapeHtml(info.desc) +
            '</span>' +
            '</div>'
        );
      }

      navPills.push(
        '<a class="nav-pill" href="#soal-' +
          no +
          '" data-nav-no="' +
          no +
          '" data-q-uuid="' +
          escapeHtml(q.uuid) +
          '">' +
          no +
          '</a>'
      );

      var opts = [
        ['a', 'A', q.jawaban_a],
        ['b', 'B', q.jawaban_b],
        ['c', 'C', q.jawaban_c],
        ['d', 'D', q.jawaban_d],
        ['e', 'E', q.jawaban_e],
      ];

      var optsHtml = opts
        .map(function (item) {
          var val = item[0];
          var label = item[1];
          var text = item[2];
          var inputId = 'q_' + q.uuid + '_' + val;
          return (
            '<label class="option-item" for="' +
            escapeHtml(inputId) +
            '" data-opt="' +
            val +
            '">' +
            '<input type="radio" id="' +
            escapeHtml(inputId) +
            '" name="q_' +
            escapeHtml(q.uuid) +
            '" value="' +
            val +
            '">' +
            '<span class="option-letter">' +
            label +
            '.</span>' +
            '<span class="option-text">' +
            escapeHtml(text) +
            '</span>' +
            '</label>'
          );
        })
        .join('');

      bodyParts.push(
        '<article class="question-card" id="soal-' +
          no +
          '" data-q-no="' +
          no +
          '" data-q-uuid="' +
          escapeHtml(q.uuid) +
          '" data-jenis="' +
          escapeHtml(q.jenis_soal) +
          '">' +
          '<div class="question-meta">' +
          '<span class="q-num">Soal #' +
          no +
          '</span>' +
          '<span class="q-badge">' +
          escapeHtml(q.jenis_soal.toUpperCase()) +
          '</span>' +
          '<span class="q-badge">' +
          escapeHtml(q.jenis_subtes) +
          '</span>' +
          '</div>' +
          '<div class="q-stem">' +
          escapeHtml(q.soal) +
          '</div>' +
          '<div class="options-list">' +
          optsHtml +
          '</div>' +
          '<div class="q-timing" hidden></div>' +
          '<div class="q-feedback" hidden></div>' +
          '</article>'
      );
    });

    return (
      '<!DOCTYPE html>\n' +
      '<html lang="id">\n' +
      '<head>\n' +
      '  <meta charset="UTF-8">\n' +
      '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n' +
      '  <title>Tryout SKD CPNS — ' +
      escapeHtml(examUuid) +
      '</title>\n' +
      '  <link rel="stylesheet" href="assets/style.css">\n' +
      '</head>\n' +
      '<body data-exam-uuid="' +
      escapeHtml(examUuid) +
      '" data-duration-seconds="' +
      durationSeconds +
      '">\n' +
      '  <aside class="floating-timer" id="floating-timer" aria-live="polite">\n' +
      '    <div class="timer-row">\n' +
      '      <div>\n' +
      '        <div class="timer-caption" id="timer-caption">Sisa Waktu</div>\n' +
      '        <div class="timer-clock" id="timer-display">' +
      formatDuration(durationSeconds) +
      '</div>\n' +
      '      </div>\n' +
      '    </div>\n' +
      '    <div class="timer-meta">\n' +
      '      <span id="answered-counter">Terjawab: 0/' +
      questions.length +
      '</span>\n' +
      '      <button type="button" class="btn-nav-toggle" id="btn-nav-toggle" aria-expanded="false">Nomor</button>\n' +
      '    </div>\n' +
      '    <div class="timer-copy-row">\n' +
      '      <button type="button" class="btn-copy-url btn-copy-url-compact" data-copy-url>Salin URL Sesi</button>\n' +
      '    </div>\n' +
      '    <div class="nav-drawer" id="nav-drawer" hidden>\n' +
      '      <div class="nav-grid">' +
      navPills.join('') +
      '</div>\n' +
      '    </div>\n' +
      '  </aside>\n' +
      '  <main class="exam-container">\n' +
      '    <header class="exam-header">\n' +
      '      <h1>Simulasi Tryout SKD CPNS</h1>\n' +
      '      <div class="exam-id-line">ID Sesi: <code>' +
      escapeHtml(examUuid) +
      '</code> &bull; Total ' +
      questions.length +
      ' soal (TWK ' +
      counts.twk +
      ', TIU ' +
      counts.tiu +
      ', TKP ' +
      counts.tkp +
      ')</div>\n' +
      '      <nav class="category-jumps" aria-label="Lompat ke bagian">\n' +
      '        <a class="jump-link" href="#section-twk">TWK (' +
      counts.twk +
      ')</a>\n' +
      '        <a class="jump-link" href="#section-tiu">TIU (' +
      counts.tiu +
      ')</a>\n' +
      '        <a class="jump-link" href="#section-tkp">TKP (' +
      counts.tkp +
      ')</a>\n' +
      '        <button type="button" class="btn-copy-url" data-copy-url>Salin URL Sesi</button>\n' +
      '      </nav>\n' +
      '    </header>\n' +
      '    <section class="result-panel" id="result-panel" hidden></section>\n' +
      '    <form id="exam-form">\n' +
      bodyParts.join('\n') +
      '\n      <footer class="exam-footer">\n' +
      '        <div>\n' +
      '          <strong>Selesai mengerjakan?</strong>\n' +
      '          <div class="timer-caption" id="footer-status">Periksa kembali jawaban Anda sebelum mengakhiri tes.</div>\n' +
      '        </div>\n' +
      '        <button type="button" class="btn-primary" id="btn-finish">Selesai &amp; Lihat Nilai</button>\n' +
      '      </footer>\n' +
      '    </form>\n' +
      '  </main>\n' +
      '  <script src="assets/vendor/sql-wasm.js"></script>\n' +
      '  <script src="assets/exam.js"></script>\n' +
      '</body>\n' +
      '</html>\n'
    );
  }

  return {
    renderExamHtml: renderExamHtml,
    escapeHtml: escapeHtml,
  };
});

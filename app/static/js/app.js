/* Arai PartTrack — progressive enhancement (tanpa inline script, CSP script-src 'self'). */
(function () {
  "use strict";

  var docEl = document.documentElement;
  docEl.classList.remove("no-js");
  docEl.classList.add("js");

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ------------------------------------------------------------------ util */
  function $(selector, root) {
    return (root || document).querySelector(selector);
  }

  function $all(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  var announcer = null;
  var toast = null;
  var toastTimer = null;

  function ensureLiveRegions() {
    if (!announcer) {
      announcer = document.createElement("div");
      announcer.className = "sr-only";
      announcer.setAttribute("aria-live", "polite");
      announcer.setAttribute("aria-atomic", "true");
      announcer.id = "sr-announcer";
      document.body.appendChild(announcer);
    }
    if (!toast) {
      toast = document.createElement("div");
      toast.className = "copy-toast";
      toast.setAttribute("role", "status");
      toast.setAttribute("aria-live", "polite");
      document.body.appendChild(toast);
    }
  }

  function announce(message) {
    ensureLiveRegions();
    announcer.textContent = "";
    window.setTimeout(function () {
      announcer.textContent = message;
    }, 30);
  }

  function showToast(message) {
    ensureLiveRegions();
    toast.textContent = message;
    toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () {
      toast.classList.remove("is-visible");
    }, 2200);
  }

  /* ------------------------------------------------------------- fallback copy */
  function legacyCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-1000px";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (err) {
      ok = false;
    }
    document.body.removeChild(area);
    return ok;
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(
        function () { return true; },
        function () { return legacyCopy(text); }
      );
    }
    return Promise.resolve(legacyCopy(text));
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("[data-copy]") : null;
    if (!button) return;
    var text = button.getAttribute("data-copy") || "";
    copyText(text).then(function (ok) {
      if (ok) {
        showToast("Kode lacak disalin: " + text);
        announce("Kode lacak " + text + " disalin ke papan klip.");
      } else {
        showToast("Gagal menyalin. Salin manual: " + text);
        announce("Gagal menyalin kode. Salin manual: " + text);
      }
    });
  });

  /* ------------------------------------------------------------ flash dismiss */
  document.addEventListener("click", function (event) {
    var close = event.target.closest ? event.target.closest("[data-dismiss-flash]") : null;
    if (!close) return;
    var flash = close.closest("[data-flash]");
    if (flash && flash.parentNode) {
      flash.parentNode.removeChild(flash);
    }
  });

  /* ------------------------------------------------------------------ dialogs */
  function syncScrollLock() {
    var hasModal = $all("dialog[open]").length > 0;
    document.body.classList.toggle("has-dialog", hasModal);
  }

  function openDialog(dialog, opener) {
    if (!dialog || typeof dialog.showModal !== "function") return;
    if (dialog.open) return;
    dialog.dataset.openerId = opener && opener.id ? opener.id : "";
    dialog.showModal();
    syncScrollLock();
    if (opener && opener.hasAttribute("aria-expanded")) {
      opener.setAttribute("aria-expanded", "true");
    }
  }

  function closeDialog(dialog) {
    if (!dialog || !dialog.open) return;
    dialog.close();
  }

  document.addEventListener("click", function (event) {
    var opener = event.target.closest ? event.target.closest("[data-dialog-open]") : null;
    if (opener) {
      var id = opener.getAttribute("data-dialog-open");
      var dialog = id ? document.getElementById(id) : null;
      if (dialog) {
        event.preventDefault();
        openDialog(dialog, opener);
      }
      return;
    }

    var closer = event.target.closest ? event.target.closest("[data-dialog-close]") : null;
    if (closer) {
      var host = closer.closest("dialog");
      if (host) {
        event.preventDefault();
        closeDialog(host);
      }
      return;
    }

    /* Klik pada backdrop dialog (target = elemen dialog itu sendiri) menutup dialog. */
    if (event.target && event.target.tagName === "DIALOG" && event.target.open && event.target.id !== "nav-drawer") {
      closeDialog(event.target);
    }
  });

  document.addEventListener("close", function (event) {
    var dialog = event.target;
    if (!dialog || dialog.tagName !== "DIALOG") return;
    syncScrollLock();
    if (dialog.id === "nav-drawer") {
      var opener = $('[data-dialog-open="nav-drawer"]');
      if (opener) opener.setAttribute("aria-expanded", "false");
    }
  }, true);

  /* --------------------------------------------------------- demo autofill */
  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("[data-demo-email]") : null;
    if (!button) return;
    var email = $("#email");
    var password = $("#password");
    if (!email || !password) return;
    email.value = button.getAttribute("data-demo-email") || "";
    password.value = button.getAttribute("data-demo-password") || "";
    email.dispatchEvent(new Event("input", { bubbles: true }));
    password.dispatchEvent(new Event("input", { bubbles: true }));
    var form = button.closest(".login-card") || document;
    var submit = $('button[type="submit"]', form);
    announce("Akun demo " + email.value + " telah diisi. Tekan tombol Masuk ke Dashboard untuk melanjutkan.");
    if (submit) submit.focus();
  });

  /* --------------------------------------------- confirm dialog (destruktif) */
  var confirmDialog = $("#confirm-dialog");
  var pendingForm = null;

  if (confirmDialog && typeof confirmDialog.showModal === "function") {
    document.addEventListener("submit", function (event) {
      var form = event.target;
      if (!form || !form.matches || !form.matches("form[data-confirm]")) return;
      if (confirmDialog.open) return;
      event.preventDefault();
      pendingForm = form;

      var title = form.getAttribute("data-confirm-title") || "Konfirmasi tindakan";
      var text = form.getAttribute("data-confirm-text") || "";
      var cta = form.getAttribute("data-confirm-cta") || "Ya, lanjutkan";
      var needsNote = form.getAttribute("data-confirm-note") === "1";
      var noteField = $("[data-confirm-note-field]", confirmDialog);
      var noteLabel = $("[data-confirm-note-label]", confirmDialog);
      var note = $("#confirm-note", confirmDialog);

      $("[data-confirm-title]", confirmDialog).textContent = title;
      $("[data-confirm-desc]", confirmDialog).textContent = text;
      $("[data-confirm-submit]", confirmDialog).textContent = cta;

      if (noteField && noteLabel && note) {
        if (needsNote) {
          noteField.hidden = false;
          note.disabled = false;
          note.value = "";
          noteLabel.textContent = form.getAttribute("data-confirm-note-label") || "Catatan (opsional)";
        } else {
          noteField.hidden = true;
          note.disabled = true;
          note.value = "";
        }
      }

      var opener = document.activeElement;
      confirmDialog.dataset.openerSelector = "";
      if (opener && opener.closest) {
        var owner = opener.closest("form[data-confirm]");
        if (owner) {
          var cancelBtn = $("button[type='submit']", owner);
          if (cancelBtn) {
            cancelBtn.setAttribute("data-confirm-trigger", "1");
          }
        }
      }

      confirmDialog.showModal();
      syncScrollLock();

      var safe = $("[data-dialog-close]", confirmDialog);
      if (safe) safe.focus();

      /* Fokus awal dijamin ke opsi aman (Batal) meski browser memfokuskan lain. */
      window.setTimeout(function () {
        if (confirmDialog.open && safe && !confirmDialog.contains(document.activeElement)) {
          safe.focus();
        }
      }, 0);
    });

    /* Kembalikan fokus ke pemicu semula saat dialog ditutup tanpa eksekusi. */
    confirmDialog.addEventListener("close", function () {
      var safeFocus = document.activeElement;
      if (pendingForm) {
        var trigger = $("[data-confirm-trigger='1']", pendingForm);
        if (trigger) {
          trigger.removeAttribute("data-confirm-trigger");
          if (!safeFocus || safeFocus === document.body) trigger.focus();
        }
      }
      pendingForm = null;
    });
  }

  /* ------------------------------------------------------- submit busy state */
  function applyBusy(button) {
    if (!button || button.dataset.busyApplied === "1") return;
    var label = button.getAttribute("data-submit-label");
    if (!label) return;
    button.dataset.busyApplied = "1";
    button.dataset.originalHtml = button.innerHTML;
    button.classList.add("is-busy");
    button.setAttribute("aria-busy", "true");
    button.disabled = true;
    var icon = button.querySelector("svg");
    button.textContent = label;
    if (icon) {
      /* Ikon diganti spinner CSS lewat kelas is-busy; teks tetap jelas. */
    }
  }

  document.addEventListener("submit", function (event) {
    if (event.defaultPrevented) return;
    var form = event.target;
    if (!form || form.tagName !== "FORM") return;
    var submitter = event.submitter || $('button[type="submit"], input[type="submit"]', form);
    if (submitter) applyBusy(submitter);
  });

  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    $all("[data-busy-applied='1']").forEach(function (button) {
      button.classList.remove("is-busy");
      button.removeAttribute("aria-busy");
      button.disabled = false;
      button.removeAttribute("data-busy-applied");
      if (button.dataset.originalHtml) {
        button.innerHTML = button.dataset.originalHtml;
        delete button.dataset.originalHtml;
      }
    });
    $all("dialog[open]").forEach(function (dialog) {
      try { dialog.close(); } catch (err) { /* noop */ }
    });
    syncScrollLock();
  });

  /* ============================================================ live ETA F04 */
  var orderForm = $("[data-order-form]");
  if (orderForm && window.fetch && window.AbortController) {
    var etaUrl = orderForm.getAttribute("data-estimate-url") || "/api/estimasi";
    var csrfToken = orderForm.getAttribute("data-csrf") || "";
    var partSelect = $("[data-part-select]", orderForm);
    var qtyInput = $("[data-qty-input]", orderForm);
    var region = $("[data-eta-region]");
    var statusEl = $("[data-estimate-status]");
    var errorBox = $("[data-estimate-error]");
    var errorText = $("[data-estimate-error-text]");
    var retryBtn = $("[data-estimate-retry]");
    var queueEl = $("[data-estimate-queue]");
    var stockEl = $("[data-estimate-stock]");
    var labelEl = $("[data-estimate-label]");

    var sequence = 0;
    var controller = null;
    var debounceTimer = null;
    var lastPayload = null;

    function fmtNum(value, digits) {
      var n = Number(value);
      if (!isFinite(n)) return "—";
      return n.toLocaleString("id-ID", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    }

    function setText(selector, text) {
      if (!region) return;
      var el = $(selector, region);
      if (el) el.textContent = text;
    }

    function setStatus(text) {
      if (statusEl) statusEl.textContent = text || "";
    }

    function hideError() {
      if (errorBox) errorBox.hidden = true;
    }

    function showError(message) {
      if (!errorBox) return;
      if (errorText) errorText.textContent = message;
      errorBox.hidden = false;
    }

    function resetBoard() {
      if (!region) return;
      var board = $("[data-eta-board]", region);
      if (board) {
        board.classList.add("eta-board--empty");
        board.classList.remove("eta-board--fallback");
        board.setAttribute("aria-label", "Papan ETA: belum ada estimasi");
      }
      setText("[data-eta-days]", "—");
      setText("[data-eta-range]", "Pilih part dan jumlah untuk melihat estimasi.");
      setText("[data-eta-date]", "—");
      setText("[data-eta-source]", "—");
      setText("[data-eta-scale]", "skala hari");
      setText("[data-eta-method]", "—");
      setText("[data-estimate-label]", "—");
      if (queueEl) queueEl.textContent = "—";
      var chip = $("[data-eta-chip]", region);
      if (chip) {
        chip.textContent = "Menunggu pilihan";
        chip.className = "chip chip--ai";
      }
      var track = $("[data-eta-track]", region);
      if (track) {
        track.setAttribute("aria-label", "Belum ada penanda ETA");
        track.style.removeProperty("--track");
      }
      var trackRange = $("[data-eta-track-range]", region);
      if (trackRange) {
        trackRange.style.setProperty("--range-start", "0%");
        trackRange.style.setProperty("--range-end", "0%");
      }
      var marker = $("[data-eta-track-marker]", region);
      if (marker) marker.style.setProperty("--marker-pos", "0%");
      var backorder = $("[data-eta-backorder]", region);
      if (backorder) backorder.hidden = true;
      setStatus("");
    }

    function renderBoard(data) {
      if (!region) return;
      var board = $("[data-eta-board]", region);
      var eta = Number(data.eta_hari);
      var isFallback = Boolean(data.is_fallback);
      var hasRange = !isFallback && data.eta_min !== null && data.eta_min !== undefined && data.eta_max !== null && data.eta_max !== undefined;
      var etaMin = hasRange ? Number(data.eta_min) : null;
      var etaMax = hasRange ? Number(data.eta_max) : null;
      var spanMax = hasRange ? etaMax : eta * 1.6;
      if (!(spanMax > 0)) spanMax = 1;
      var scale = spanMax * 1.18;
      var pos = Math.max(0, Math.min(100, (eta / scale) * 100));

      if (board) {
        board.classList.remove("eta-board--empty");
        board.classList.toggle("eta-board--fallback", isFallback);
        board.setAttribute("aria-label", "Papan ETA: perkiraan " + eta + " hari");
      }
      setText("[data-eta-days]", String(eta));

      var rangeEl = $("[data-eta-range]", region);
      if (rangeEl) {
        rangeEl.textContent = "";
        if (hasRange) {
          rangeEl.appendChild(document.createTextNode("Rentang prediksi "));
          var strong = document.createElement("strong");
          strong.textContent = etaMin + "–" + etaMax + " hari";
          rangeEl.appendChild(strong);
        } else {
          rangeEl.textContent = "Rentang tidak tersedia (mode cadangan)";
        }
      }

      var track = $("[data-eta-track]", region);
      if (track) {
        track.setAttribute(
          "aria-label",
          "Penanda ETA " + eta + " hari" + (hasRange ? " pada rentang " + etaMin + " sampai " + etaMax + " hari" : "")
        );
      }
      var trackRange = $("[data-eta-track-range]", region);
      if (trackRange) {
        trackRange.style.setProperty("--range-start", (hasRange ? (etaMin / scale) * 100 : 0).toFixed(2) + "%");
        trackRange.style.setProperty("--range-end", (hasRange ? (etaMax / scale) * 100 : 0).toFixed(2) + "%");
      }
      var marker = $("[data-eta-track-marker]", region);
      if (marker) marker.style.setProperty("--marker-pos", pos.toFixed(2) + "%");
      setText("[data-eta-scale]", "skala " + Math.max(1, Math.ceil(scale)) + " hari");
      setText("[data-eta-date]", data.eta_tanggal_panjang || "—");
      setText("[data-eta-source]", data.sumber_pasokan || "—");
      setText("[data-eta-method]", data.metode || data.eta_metode || "—");

      var backorder = $("[data-eta-backorder]", region);
      if (backorder) {
        backorder.hidden = false;
        if (data.is_backorder) {
          backorder.textContent = "Back-order";
          backorder.className = "tag tag--accent";
        } else {
          backorder.textContent = "Stok tersedia";
          backorder.className = "tag tag--outline";
        }
      }

      var chip = $("[data-eta-chip]", region);
      if (chip) {
        chip.textContent = data.label || (isFallback ? "bukan prediksi AI" : "Prediksi AI");
        chip.className = "chip " + (isFallback ? "chip--accent" : "chip--ai");
      }

      if (queueEl) queueEl.textContent = data.antrean !== undefined && data.antrean !== null ? String(data.antrean) : "—";
      if (stockEl) stockEl.textContent = data.stok !== undefined && data.stok !== null ? String(data.stok) : "—";
      if (labelEl) labelEl.textContent = data.label || "—";
    }

    function setLoading(isLoading) {
      if (!region) return;
      var board = $("[data-eta-board]", region);
      if (board) {
        if (isLoading) board.setAttribute("aria-busy", "true");
        else board.removeAttribute("aria-busy");
      }
    }

    function readPayload() {
      var partId = partSelect ? parseInt(partSelect.value, 10) : NaN;
      var qtyRaw = qtyInput ? qtyInput.value.trim() : "";
      var qty = /^\d+$/.test(qtyRaw) ? parseInt(qtyRaw, 10) : NaN;
      if (!partId || partId < 1) return { error: "empty", message: "" };
      if (isNaN(qty) || qty < 1 || qty > 10) {
        return { error: "qty", message: "Jumlah pesanan harus bilangan bulat antara 1 dan 10." };
      }
      return { part_id: partId, qty: qty };
    }

    function requestEstimate(payload) {
      lastPayload = payload;
      var seq = ++sequence;
      if (controller) {
        try { controller.abort(); } catch (err) { /* noop */ }
      }
      controller = new AbortController();
      hideError();
      setLoading(true);
      if (statusEl) {
        statusEl.classList.add("is-loading");
        setStatus("Menghitung estimasi ETA…");
      }
      var partId = payload.part_id;
      var qty = payload.qty;

      fetch(etaUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json",
          "X-CSRF-Token": csrfToken
        },
        body: JSON.stringify({ part_id: partId, qty: qty }),
        signal: controller.signal
      })
        .then(function (response) {
          return response.json().catch(function () { return {}; }).then(function (body) {
            return { ok: response.ok, status: response.status, body: body };
          });
        })
        .then(function (result) {
          if (seq !== sequence) return;
          setLoading(false);
          if (!result.ok) {
            var body = result.body || {};
            var message = body.error || "Estimasi tidak dapat dimuat. Periksa pilihan lalu coba lagi.";
            if (body.field_errors) {
              var extra = Object.keys(body.field_errors).map(function (key) { return body.field_errors[key]; });
              if (extra.length) message = extra.join(" ");
            }
            if (statusEl) statusEl.classList.remove("is-loading");
            setStatus("Estimasi gagal dimuat.");
            showError(message);
            return;
          }
          renderBoard(result.body);
          if (statusEl) statusEl.classList.remove("is-loading");
          var ms = result.body && result.body.elapsed_ms !== undefined ? fmtNum(result.body.elapsed_ms, 1) + " md" : "";
          setStatus("Estimasi diperbarui" + (ms ? " · " + ms : "") + ".");
        })
        .catch(function (error) {
          if (error && error.name === "AbortError") return;
          if (seq !== sequence) return;
          setLoading(false);
          if (statusEl) statusEl.classList.remove("is-loading");
          setStatus("Estimasi gagal dimuat.");
          showError("Estimasi tidak dapat dimuat. Periksa koneksi Anda lalu coba lagi.");
        });
    }

    function handleChange(immediate) {
      var payload = readPayload();
      if (payload.error === "empty") {
        sequence++;
        if (controller) {
          try { controller.abort(); } catch (err) { /* noop */ }
        }
        setLoading(false);
        hideError();
        resetBoard();
        return;
      }
      if (payload.error === "qty") {
        setStatus(payload.message);
        return;
      }
      window.clearTimeout(debounceTimer);
      if (immediate) {
        requestEstimate(payload);
      } else {
        setStatus("Memperbarui estimasi…");
        debounceTimer = window.setTimeout(function () {
          requestEstimate(payload);
        }, 320);
      }
    }

    if (partSelect) {
      partSelect.addEventListener("change", function () { handleChange(true); });
    }
    if (qtyInput) {
      qtyInput.addEventListener("input", function () {
        var raw = qtyInput.value.trim();
        if (raw === "" || /^\d+$/.test(raw)) {
          handleChange(false);
        } else {
          setStatus("Jumlah pesanan harus bilangan bulat antara 1 dan 10.");
        }
      });
      qtyInput.addEventListener("change", function () { handleChange(true); });
    }
    if (retryBtn) {
      retryBtn.addEventListener("click", function () {
        var payload = lastPayload || readPayload();
        if (!payload || payload.error) {
          handleChange(true);
          return;
        }
        requestEstimate(payload);
      });
    }

    /* Sinkronkan status awal jika server sudah merender pilihan (mis. validasi gagal). */
    if (partSelect && partSelect.value) {
      var initial = readPayload();
      if (initial.part_id && initial.qty) {
        if (statusEl) statusEl.classList.remove("is-loading");
        setStatus("");
      }
    }
  }

  /* Pastikan dialog yang terbuka saat bfcache dipulihkan tidak mengunci scroll. */
  window.addEventListener("pageshow", syncScrollLock);
})();

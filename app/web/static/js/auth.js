(function () {
  if (window.__qaAuthReady) return;
  window.__qaAuthReady = true;

  function ready(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }

  function initToggles() {
    document.querySelectorAll("[data-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = btn.parentElement.querySelector("input");
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
        var icon = btn.querySelector("i");
        if (icon) icon.className = show ? "bi bi-eye-slash" : "bi bi-eye";
        input.focus();
      });
    });
  }

  function initCaps() {
    document.querySelectorAll("input[type=password]").forEach(function (input) {
      var note = input.closest(".au-field") && input.closest(".au-field").querySelector("[data-caps]");
      if (!note) return;
      function check(e) {
        if (typeof e.getModifierState !== "function") return;
        note.hidden = !e.getModifierState("CapsLock");
      }
      input.addEventListener("keydown", check);
      input.addEventListener("keyup", check);
      input.addEventListener("blur", function () { note.hidden = true; });
    });
  }

  function initLogin() {
    var form = document.getElementById("loginForm");
    if (!form) return;
    var button = form.querySelector(".au-submit");
    var card = form.closest(".au-card");

    function reset() {
      button.classList.remove("is-loading");
      button.disabled = false;
    }

    form.addEventListener("submit", function (e) {
      var fields = form.querySelectorAll("input[required]");
      var missing = null;
      fields.forEach(function (input) {
        var empty = !input.value.trim();
        input.closest(".au-field").classList.toggle("has-error", empty);
        if (empty && !missing) missing = input;
      });
      if (missing) {
        e.preventDefault();
        missing.focus();
        if (card) {
          card.classList.remove("is-shake");
          void card.offsetWidth;
          card.classList.add("is-shake");
        }
        return;
      }
      button.classList.add("is-loading");
      window.setTimeout(function () { button.disabled = true; }, 0);
    });

    form.querySelectorAll("input").forEach(function (input) {
      input.addEventListener("input", function () {
        var field = input.closest(".au-field");
        if (field) field.classList.remove("has-error");
      });
    });

    window.addEventListener("pageshow", reset);
  }

  function initMenu() {
    document.querySelectorAll("[data-am]").forEach(function (root) {
      if (root.dataset.amBound) return;
      root.dataset.amBound = "1";
      var toggle = root.querySelector("[data-am-toggle]");
      var menu = root.querySelector("[data-am-menu]");
      if (!toggle || !menu) return;

      function set(open) {
        menu.hidden = !open;
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
      }

      toggle.addEventListener("click", function (e) {
        e.stopPropagation();
        set(menu.hidden);
      });
      document.addEventListener("click", function (e) {
        if (!root.contains(e.target)) set(false);
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !menu.hidden) {
          set(false);
          toggle.focus();
        }
      });
    });
  }

  function initConfirm() {
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (e) {
        if (!window.confirm(form.getAttribute("data-confirm"))) e.preventDefault();
      });
    });
  }

  function score(value) {
    if (!value) return 0;
    var points = 0;
    if (value.length >= 8) points++;
    if (value.length >= 12) points++;
    if (/[a-z]/.test(value) && /[A-Z]/.test(value)) points++;
    if (/\d/.test(value) && /[^A-Za-z0-9]/.test(value)) points++;
    return Math.max(1, points);
  }

  function initStrength() {
    var labels = ["", "Weak", "Fair", "Good", "Strong"];
    document.querySelectorAll("input[data-strength]").forEach(function (input) {
      var meter = input.closest(".au-field").querySelector("[data-meter]");
      if (!meter) return;
      var text = meter.querySelector("span");
      input.addEventListener("input", function () {
        var level = score(input.value);
        meter.className = "fm-meter" + (level ? " is-" + level : "");
        text.textContent = labels[level];
      });
    });
  }

  function initDismiss() {
    document.querySelectorAll("[data-dismiss]").forEach(function (el) {
      window.setTimeout(function () {
        el.style.transition = "opacity .4s ease, transform .4s ease";
        el.style.opacity = "0";
        el.style.transform = "translateY(-6px)";
        window.setTimeout(function () { el.remove(); }, 420);
      }, 4500);
    });
  }

  ready(function () {
    initToggles();
    initCaps();
    initLogin();
    initMenu();
    initConfirm();
    initStrength();
    initDismiss();
  });
})();
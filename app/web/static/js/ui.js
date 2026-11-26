(() => {
  const ICONS = {
    success: "bi-check-lg",
    error: "bi-x-lg",
    warning: "bi-exclamation-lg",
    info: "bi-info-lg",
  };
  const TITLES = {
    success: "Success",
    error: "Something went wrong",
    warning: "Heads up",
    info: "Notice",
  };
  const TONES = {
    danger: { icon: "bi-trash3", confirm: "Delete" },
    warning: { icon: "bi-exclamation-triangle", confirm: "Continue" },
    primary: { icon: "bi-question-lg", confirm: "Confirm" },
  };
  const DURATION = 5000;
  const MAX_VISIBLE = 4;

  function container() {
    let element = document.getElementById("ui-toasts");
    if (!element) {
      element = document.createElement("div");
      element.id = "ui-toasts";
      element.className = "ui-toasts";
      element.setAttribute("aria-live", "polite");
      document.body.appendChild(element);
    }
    return element;
  }

  function dismiss(element) {
    if (element.dataset.closing) return;
    element.dataset.closing = "1";
    element.classList.add("is-leaving");
    setTimeout(() => element.remove(), 220);
  }

  function build(tag, className, text) {
    const element = document.createElement(tag);
    element.className = className;
    if (text) element.textContent = text;
    return element;
  }

  function toast({ type = "info", title, message = "", duration = DURATION }) {
    const tone = ICONS[type] ? type : "info";
    const root = build("div", `ui-toast ui-toast-${tone}`);
    root.setAttribute("role", tone === "error" ? "alert" : "status");

    const icon = build("span", "ui-toast-icon");
    icon.innerHTML = `<i class="bi ${ICONS[tone]}"></i>`;

    const body = build("div", "ui-toast-body");
    body.appendChild(build("p", "ui-toast-title", title || TITLES[tone]));
    if (message) body.appendChild(build("p", "ui-toast-message", message));

    const close = build("button", "ui-toast-close");
    close.type = "button";
    close.setAttribute("aria-label", "Close");
    close.innerHTML = '<i class="bi bi-x-lg"></i>';
    close.addEventListener("click", () => dismiss(root));

    const bar = build("div", "ui-toast-bar");
    bar.style.animationDuration = `${duration}ms`;
    bar.addEventListener("animationend", () => dismiss(root));

    root.append(icon, body, close, bar);
    const host = container();
    host.appendChild(root);
    const live = [...host.querySelectorAll(".ui-toast:not(.is-leaving)")];
    live.slice(0, Math.max(0, live.length - MAX_VISIBLE)).forEach(dismiss);
    return root;
  }

  function confirmBox({ title, message, confirmText, cancelText, tone }) {
    const key = TONES[tone] ? tone : "danger";
    const preset = TONES[key];
    if (typeof Swal === "undefined") {
      return Promise.resolve(window.confirm(message || title || "Are you sure?"));
    }
    return Swal.fire({
      icon: "warning",
      iconHtml: `<i class="bi ${preset.icon}"></i>`,
      title: title || "Are you sure?",
      text: message || "",
      showCancelButton: true,
      confirmButtonText: confirmText || preset.confirm,
      cancelButtonText: cancelText || "Cancel",
      reverseButtons: true,
      focusCancel: key === "danger",
      buttonsStyling: false,
      heightAuto: false,
      showClass: { popup: "ui-pop-in", backdrop: "swal2-backdrop-show", icon: "" },
      hideClass: { popup: "ui-pop-out", backdrop: "swal2-backdrop-hide", icon: "" },
      customClass: {
        popup: "ui-swal-popup",
        icon: `ui-swal-icon ui-swal-icon-${key}`,
        title: "ui-swal-title",
        htmlContainer: "ui-swal-text",
        actions: "ui-swal-actions",
        confirmButton: `ui-swal-btn ui-swal-confirm ui-swal-confirm-${key}`,
        cancelButton: "ui-swal-btn ui-swal-cancel",
      },
    }).then((result) => result.isConfirmed);
  }

  document.addEventListener(
    "submit",
    (event) => {
      const form = event.target;
      if (!(form instanceof HTMLFormElement) || !form.dataset.confirm) return;
      if (form.dataset.confirmed) {
        delete form.dataset.confirmed;
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
      const submitter = event.submitter || undefined;
      confirmBox({
        title: form.dataset.confirmTitle,
        message: form.dataset.confirm,
        confirmText: form.dataset.confirmButton,
        cancelText: form.dataset.cancelButton,
        tone: form.dataset.confirmTone,
      }).then((accepted) => {
        if (!accepted) return;
        form.dataset.confirmed = "1";
        form.requestSubmit(submitter);
      });
    },
    true
  );

  window.ui = {
    toast,
    confirm: confirmBox,
    success: (message, title) => toast({ type: "success", message, title }),
    error: (message, title) => toast({ type: "error", message, title }),
    warning: (message, title) => toast({ type: "warning", message, title }),
    info: (message, title) => toast({ type: "info", message, title }),
  };

  document.querySelectorAll("[data-toast]").forEach((element) => {
    toast({ type: element.dataset.toast, message: element.dataset.toastMessage });
    element.remove();
  });

  const url = new URL(window.location.href);
  let changed = false;

  if (url.searchParams.has("toast")) {
    toast({
      type: url.searchParams.get("toast_type") || "info",
      message: url.searchParams.get("toast"),
    });
    url.searchParams.delete("toast");
    url.searchParams.delete("toast_type");
    changed = true;
  }

  if (url.searchParams.has("error")) {
    url.searchParams.delete("error");
    changed = true;
  }

  if (changed) {
    window.history.replaceState(null, "", url);
  }
})();
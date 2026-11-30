/* app.js — small, dependency-free behaviours (Bootstrap's JS is loaded separately). */
(function () {
  "use strict";

  /* ---------- Responsive sidebar ---------- */
  var sidebar = document.querySelector("[data-sidebar]");
  var backdrop = document.querySelector("[data-sidebar-backdrop]");
  var toggles = document.querySelectorAll("[data-sidebar-toggle]");

  function setSidebar(open) {
    if (!sidebar) { return; }
    sidebar.classList.toggle("is-open", open);
    if (backdrop) { backdrop.classList.toggle("is-visible", open); }
    toggles.forEach(function (btn) { btn.setAttribute("aria-expanded", String(open)); });
  }

  toggles.forEach(function (btn) {
    btn.addEventListener("click", function () {
      setSidebar(!sidebar.classList.contains("is-open"));
    });
  });

  if (backdrop) {
    backdrop.addEventListener("click", function () { setSidebar(false); });
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") { setSidebar(false); }
  });

  window.matchMedia("(min-width: 992px)").addEventListener("change", function (event) {
    if (event.matches) { setSidebar(false); }
  });

  /* ---------- Password show/hide ---------- */
  document.querySelectorAll("[data-toggle-password]").forEach(function (button) {
    button.addEventListener("click", function () {
      var input = document.getElementById(button.getAttribute("data-toggle-password"));
      if (!input) { return; }
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      var icon = button.querySelector(".bi");
      if (icon) {
        icon.classList.toggle("bi-eye", !show);
        icon.classList.toggle("bi-eye-slash", show);
      }
    });
  });

  /* ---------- Confirmation modal ----------
     Add data-confirm="Message" (and optionally data-confirm-title) to a <form>
     or a link/button. The shared #confirmModal is shown before proceeding. */
  var modalElement = document.getElementById("confirmModal");
  if (modalElement && window.bootstrap) {
    var modal = new bootstrap.Modal(modalElement);
    var messageEl = modalElement.querySelector("[data-confirm-message]");
    var titleEl = modalElement.querySelector("[data-confirm-title]");
    var acceptBtn = modalElement.querySelector("[data-confirm-accept]");
    var pending = null;

    document.addEventListener("submit", function (event) {
      var form = event.target;
      if (!form.hasAttribute || !form.hasAttribute("data-confirm") || form.dataset.confirmed) { return; }
      event.preventDefault();
      pending = function () { form.dataset.confirmed = "1"; form.submit(); };
      messageEl.textContent = form.getAttribute("data-confirm");
      titleEl.textContent = form.getAttribute("data-confirm-title") || "Please confirm";
      modal.show();
    });

    document.addEventListener("click", function (event) {
      var link = event.target.closest("a[data-confirm]");
      if (!link) { return; }
      event.preventDefault();
      pending = function () { window.location.href = link.href; };
      messageEl.textContent = link.getAttribute("data-confirm");
      titleEl.textContent = link.getAttribute("data-confirm-title") || "Please confirm";
      modal.show();
    });

    acceptBtn.addEventListener("click", function () {
      modal.hide();
      if (pending) { pending(); pending = null; }
    });

    modalElement.addEventListener("hidden.bs.modal", function () { pending = null; });
  }
})();

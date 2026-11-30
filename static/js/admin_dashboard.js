
/*
 * admin_dashboard.js
 *
 * Admin dashboard directory popup functionality.
 * Supports:
 * - Student directory
 * - Teacher directory
 * - Subject directory
 * - AJAX search and filters
 * - AJAX pagination
 */

(function () {
    "use strict";

    document.addEventListener("DOMContentLoaded", function () {

        const modalElement = document.getElementById(
            "adminDirectoryModal"
        );

        const modalBody = document.getElementById(
            "adminDirectoryModalBody"
        );

        const modalTitle = document.getElementById(
            "adminDirectoryModalTitle"
        );

        if (!modalElement || !modalBody || !modalTitle) {
            console.error(
                "Admin directory modal elements were not found."
            );
            return;
        }

        if (!window.bootstrap) {
            console.error(
                "Bootstrap JavaScript is not loaded."
            );
            return;
        }

        const directoryModal = new bootstrap.Modal(
            modalElement
        );

        let activeRequest = null;


        // ------------------------------------------------
        // LOADING INDICATOR
        // ------------------------------------------------

        function showLoading() {

            modalBody.innerHTML = `
                <div class="text-center py-5">

                    <div
                        class="spinner-border text-primary"
                        role="status"
                    >
                        <span class="visually-hidden">
                            Loading...
                        </span>
                    </div>

                    <p class="text-muted mt-3 mb-0">
                        Loading directory...
                    </p>

                </div>
            `;
        }


        // ------------------------------------------------
        // ERROR MESSAGE
        // ------------------------------------------------

        function showError(message) {

            modalBody.innerHTML = `
                <div class="alert alert-danger m-3">

                    <strong>
                        Unable to load directory.
                    </strong>

                    <p class="mb-0 mt-2">
                        ${escapeHTML(message)}
                    </p>

                    <button
                        type="button"
                        class="btn btn-sm btn-outline-danger mt-3"
                        data-directory-retry
                    >
                        Try Again
                    </button>

                </div>
            `;
        }


        // ------------------------------------------------
        // HTML ESCAPING
        // ------------------------------------------------

        function escapeHTML(value) {

            return String(value).replace(
                /[&<>"']/g,
                function (character) {

                    const entities = {
                        "&": "&amp;",
                        "<": "&lt;",
                        ">": "&gt;",
                        '"': "&quot;",
                        "'": "&#039;"
                    };

                    return entities[character];
                }
            );
        }


        // ------------------------------------------------
        // LOAD DIRECTORY
        // ------------------------------------------------

        async function loadDirectory(url) {

            if (!url) {
                showError("Directory URL is missing.");
                return;
            }

            if (activeRequest) {
                activeRequest.abort();
            }

            activeRequest = new AbortController();

            showLoading();

            try {

                const response = await fetch(url, {
                    method: "GET",

                    credentials: "same-origin",

                    headers: {
                        "X-Requested-With": "XMLHttpRequest"
                    },

                    signal: activeRequest.signal
                });

                if (!response.ok) {

                    throw new Error(
                        "Server returned status " +
                        response.status
                    );
                }

                const html = await response.text();

                modalBody.innerHTML = html;

                modalBody.scrollTop = 0;

            } catch (error) {

                if (error.name === "AbortError") {
                    return;
                }

                console.error(
                    "Directory loading error:",
                    error
                );

                showError(error.message);

            } finally {

                activeRequest = null;

            }
        }


        // ------------------------------------------------
        // OPEN DIRECTORY POPUP
        // ------------------------------------------------

        document.addEventListener(
            "click",
            function (event) {

                const trigger = event.target.closest(
                    "[data-directory-url]"
                );

                if (!trigger) {
                    return;
                }

                event.preventDefault();

                const url = trigger.dataset.directoryUrl;

                const title = trigger.dataset.directoryTitle
                    || "Directory";

                modalTitle.textContent = title;

                directoryModal.show();

                loadDirectory(url);

            }
        );


        // ------------------------------------------------
        // AJAX SEARCH AND FILTER SUBMISSION
        // ------------------------------------------------

        modalBody.addEventListener(
            "submit",
            function (event) {

                const form = event.target.closest(
                    "form"
                );

                if (!form) {
                    return;
                }

                event.preventDefault();

                const formData = new FormData(form);

                const url = new URL(
                    form.action || window.location.href,
                    window.location.origin
                );

                url.search = new URLSearchParams(
                    formData
                ).toString();

                loadDirectory(url.toString());

            }
        );


        // ------------------------------------------------
        // AJAX PAGINATION
        // ------------------------------------------------

        modalBody.addEventListener(
            "click",
            function (event) {

                const link = event.target.closest(
                    ".directory-pagination a, " +
                    ".teacher-pagination a, " +
                    ".subject-pagination a"
                );

                if (!link) {
                    return;
                }

                event.preventDefault();

                loadDirectory(link.href);

            }
        );


        // ------------------------------------------------
        // RETRY BUTTON
        // ------------------------------------------------

        modalBody.addEventListener(
            "click",
            function (event) {

                const retryButton = event.target.closest(
                    "[data-directory-retry]"
                );

                if (!retryButton) {
                    return;
                }

                const url = modalElement.dataset.lastUrl;

                if (url) {
                    loadDirectory(url);
                }

            }
        );


        // ------------------------------------------------
        // CLEANUP WHEN MODAL CLOSES
        // ------------------------------------------------

        modalElement.addEventListener(
            "hidden.bs.modal",
            function () {

                if (activeRequest) {
                    activeRequest.abort();
                    activeRequest = null;
                }

                modalBody.innerHTML = "";

                modalElement.dataset.lastUrl = "";

            }
        );


        // Store the most recent URL for retry.
        const originalLoadDirectory = loadDirectory;

        loadDirectory = async function (url) {

            modalElement.dataset.lastUrl = url;

            return originalLoadDirectory(url);

        };

    });

})();

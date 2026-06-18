// Foundation frontend. Confirms the backend is alive; feature tasks replace
// this with the real lobby / canvas / chat UI.
(function () {
  const base = window.__BASE_PATH__ || "";
  const statusEl = document.getElementById("status");

  fetch(`${base}/healthz`)
    .then((r) => r.json())
    .then((data) => {
      statusEl.textContent =
        data.status === "ok"
          ? "Studio is open — let's make something. ✨"
          : "Studio is waking up…";
      statusEl.classList.add("ok");
    })
    .catch(() => {
      statusEl.textContent = "Couldn't reach the studio. Is the server running?";
      statusEl.classList.add("err");
    });
})();

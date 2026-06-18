// Accounts frontend: sign up / log in / log out, and show who's logged in.
// All URLs are built from window.__BASE_PATH__ so it works under /kanban-demo.
(function () {
  "use strict";

  const base = window.__BASE_PATH__ || "";
  const api = (path) => `${base}${path}`;

  const el = {
    topbar: document.getElementById("topbar"),
    who: document.getElementById("who"),
    logout: document.getElementById("logout"),
    auth: document.getElementById("auth"),
    welcome: document.getElementById("welcome"),
    welcomeName: document.getElementById("welcome-name"),
    form: document.getElementById("auth-form"),
    username: document.getElementById("username"),
    password: document.getElementById("password"),
    submit: document.getElementById("submit"),
    msg: document.getElementById("msg"),
    tabLogin: document.getElementById("tab-login"),
    tabSignup: document.getElementById("tab-signup"),
  };

  let mode = "login"; // or "signup"

  function show(section) {
    el.auth.hidden = section !== "auth";
    el.welcome.hidden = section !== "welcome";
    el.topbar.hidden = section !== "welcome";
  }

  function setMode(next) {
    mode = next;
    const isLogin = mode === "login";
    el.tabLogin.classList.toggle("active", isLogin);
    el.tabSignup.classList.toggle("active", !isLogin);
    el.submit.textContent = isLogin ? "Log in" : "Sign up";
    el.password.autocomplete = isLogin ? "current-password" : "new-password";
    clearMsg();
  }

  function clearMsg() {
    el.msg.textContent = "";
    el.msg.className = "msg";
  }

  function showError(text) {
    el.msg.textContent = text;
    el.msg.className = "msg err";
  }

  function enterApp(user) {
    el.who.textContent = user.username;
    el.welcomeName.textContent = user.username;
    show("welcome");
  }

  async function post(path, body) {
    const resp = await fetch(api(path), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: body ? JSON.stringify(body) : undefined,
    });
    let data = null;
    try {
      data = await resp.json();
    } catch (_) {
      /* no body */
    }
    return { ok: resp.ok, status: resp.status, data };
  }

  async function refresh() {
    try {
      const resp = await fetch(api("/auth/me"), { credentials: "same-origin" });
      if (resp.ok) {
        const { user } = await resp.json();
        enterApp(user);
        return;
      }
    } catch (_) {
      /* fall through to auth screen */
    }
    show("auth");
  }

  el.tabLogin.addEventListener("click", () => setMode("login"));
  el.tabSignup.addEventListener("click", () => setMode("signup"));

  el.form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearMsg();
    const creds = {
      username: el.username.value.trim(),
      password: el.password.value,
    };
    el.submit.disabled = true;
    const path = mode === "login" ? "/auth/login" : "/auth/signup";
    const { ok, data } = await post(path, creds);
    el.submit.disabled = false;
    if (ok && data && data.user) {
      el.password.value = "";
      enterApp(data.user);
    } else {
      showError(detailOf(data) || "Something went wrong. Please try again.");
    }
  });

  el.logout.addEventListener("click", async () => {
    await post("/auth/logout");
    el.form.reset();
    setMode("login");
    show("auth");
  });

  function detailOf(data) {
    if (!data) return null;
    if (typeof data.detail === "string") return data.detail;
    // FastAPI validation errors come back as a list of {msg, loc}.
    if (Array.isArray(data.detail) && data.detail.length) {
      return data.detail[0].msg;
    }
    return null;
  }

  setMode("login");
  refresh();
})();

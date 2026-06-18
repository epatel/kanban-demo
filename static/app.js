// Doodle Together frontend: accounts, room lobby, and the live shared canvas.
// All HTTP + WebSocket URLs are built from window.__BASE_PATH__ so the app
// works under /kanban-demo (or any prefix, or none).
(function () {
  "use strict";

  const base = window.__BASE_PATH__ || "";
  const api = (path) => `${base}${path}`;

  // Build a ws://host/<base>/... URL from an app-relative path, swapping the
  // page's http(s) scheme to ws(s) and keeping the base prefix.
  function wsUrl(path) {
    const loc = window.location;
    const scheme = loc.protocol === "https:" ? "wss:" : "ws:";
    return `${scheme}//${loc.host}${base}${path}`;
  }

  const el = {
    topbar: document.getElementById("topbar"),
    toLobby: document.getElementById("to-lobby"),
    who: document.getElementById("who"),
    logout: document.getElementById("logout"),
    // auth
    auth: document.getElementById("auth"),
    form: document.getElementById("auth-form"),
    username: document.getElementById("username"),
    password: document.getElementById("password"),
    submit: document.getElementById("submit"),
    msg: document.getElementById("msg"),
    tabLogin: document.getElementById("tab-login"),
    tabSignup: document.getElementById("tab-signup"),
    // lobby
    lobby: document.getElementById("lobby"),
    roomForm: document.getElementById("room-form"),
    roomName: document.getElementById("room-name"),
    lobbyMsg: document.getElementById("lobby-msg"),
    roomsUl: document.getElementById("rooms-ul"),
    roomsEmpty: document.getElementById("rooms-empty"),
    // room
    room: document.getElementById("room"),
    roomTitle: document.getElementById("room-title-name"),
    members: document.getElementById("members"),
    color: document.getElementById("color"),
    swatches: document.getElementById("swatches"),
    size: document.getElementById("size"),
    brushPreview: document.getElementById("brush-preview"),
    clear: document.getElementById("clear"),
    connStatus: document.getElementById("conn-status"),
    canvas: document.getElementById("canvas"),
    // chat
    chatLog: document.getElementById("chat-log"),
    chatEmpty: document.getElementById("chat-empty"),
    chatForm: document.getElementById("chat-form"),
    chatInput: document.getElementById("chat-input"),
  };

  let mode = "login"; // or "signup"
  let currentUser = null;
  let socket = null;
  let currentSlug = null;

  // ---- View switching ------------------------------------------------------
  function show(view) {
    el.auth.hidden = view !== "auth";
    el.lobby.hidden = view !== "lobby";
    el.room.hidden = view !== "room";
    el.topbar.hidden = view === "auth";
    el.toLobby.hidden = view !== "room";
  }

  // ---- Auth UI -------------------------------------------------------------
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

  function detailOf(data) {
    if (!data) return null;
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail) && data.detail.length) return data.detail[0].msg;
    return null;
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
      onAuthed(data.user);
    } else {
      showError(detailOf(data) || "Something went wrong. Please try again.");
    }
  });

  el.logout.addEventListener("click", async () => {
    closeSocket();
    await post("/auth/logout");
    currentUser = null;
    setHash("");
    el.form.reset();
    setMode("login");
    show("auth");
  });

  el.toLobby.addEventListener("click", () => {
    setHash("");
    goLobby();
  });

  // ---- Lobby ---------------------------------------------------------------
  async function goLobby() {
    closeSocket();
    show("lobby");
    el.lobbyMsg.textContent = "";
    await loadRooms();
  }

  async function loadRooms() {
    try {
      const resp = await fetch(api("/rooms"), { credentials: "same-origin" });
      if (!resp.ok) return;
      const { rooms } = await resp.json();
      el.roomsUl.innerHTML = "";
      el.roomsEmpty.hidden = rooms.length > 0;
      rooms.forEach((room) => {
        const li = document.createElement("li");
        const btn = document.createElement("button");
        btn.className = "room-link";
        btn.textContent = room.name;
        btn.addEventListener("click", () => enterRoom(room.slug));
        li.appendChild(btn);
        el.roomsUl.appendChild(li);
      });
    } catch (_) {
      /* ignore */
    }
  }

  el.roomForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = el.roomName.value.trim();
    if (!name) return;
    const { ok, data } = await post("/rooms", { name });
    if (ok && data && data.room) {
      el.roomName.value = "";
      enterRoom(data.room.slug);
    } else {
      el.lobbyMsg.textContent = detailOf(data) || "Could not open that room.";
      el.lobbyMsg.className = "msg err";
    }
  });

  // ---- Room / canvas -------------------------------------------------------
  const ctx = el.canvas.getContext("2d");
  let drawing = false;
  let last = null; // {x, y} in normalized 0..1 coords
  // The authoritative record of what's on the canvas, in normalized coords.
  // We redraw from this on every resize so the picture stays crisp at any size
  // (instead of rescaling pixels, which blurs and loses fidelity).
  let strokeBuffer = [];

  // Size the canvas backing store to its container (accounting for DPR). Bails
  // out if the container has no layout yet (e.g. still hidden) so we never
  // shrink it to a stub. Returns true if the canvas now has a real size.
  function fitCanvas() {
    const wrap = el.canvas.parentElement;
    const dpr = window.devicePixelRatio || 1;
    const w = wrap.clientWidth;
    const h = wrap.clientHeight;
    if (w === 0 || h === 0) return false;
    const bw = Math.floor(w * dpr);
    const bh = Math.floor(h * dpr);
    if (el.canvas.width !== bw || el.canvas.height !== bh) {
      el.canvas.width = bw;
      el.canvas.height = bh;
    }
    el.canvas.style.width = w + "px";
    el.canvas.style.height = h + "px";
    return true;
  }

  // Re-fit then repaint the whole buffer. Safe to call repeatedly.
  function redrawAll() {
    fitCanvas();
    clearCanvas();
    strokeBuffer.forEach(drawSegment);
  }

  function drawSegment(s) {
    // s coords are normalized 0..1; scale to the backing-store pixel size.
    const w = el.canvas.width;
    const h = el.canvas.height;
    ctx.strokeStyle = s.color || "#000";
    ctx.lineWidth = Math.max(1, (s.size || 4) * (window.devicePixelRatio || 1));
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(s.x0 * w, s.y0 * h);
    ctx.lineTo(s.x1 * w, s.y1 * h);
    ctx.stroke();
  }

  function clearCanvas() {
    ctx.clearRect(0, 0, el.canvas.width, el.canvas.height);
  }

  function pointerPos(event) {
    const rect = el.canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) / rect.width,
      y: (event.clientY - rect.top) / rect.height,
    };
  }

  function sendStroke(stroke) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "stroke", stroke }));
    }
  }

  function startDraw(event) {
    event.preventDefault();
    drawing = true;
    last = pointerPos(event);
    if (el.canvas.setPointerCapture && event.pointerId != null) {
      try {
        el.canvas.setPointerCapture(event.pointerId);
      } catch (_) {}
    }
  }

  function moveDraw(event) {
    if (!drawing) return;
    event.preventDefault();
    const pos = pointerPos(event);
    const stroke = {
      x0: last.x,
      y0: last.y,
      x1: pos.x,
      y1: pos.y,
      color: el.color.value,
      size: Number(el.size.value),
    };
    strokeBuffer.push(stroke);
    drawSegment(stroke);
    sendStroke(stroke);
    last = pos;
  }

  function endDraw() {
    drawing = false;
    last = null;
  }

  el.canvas.addEventListener("pointerdown", startDraw);
  el.canvas.addEventListener("pointermove", moveDraw);
  window.addEventListener("pointerup", endDraw);

  // Color swatches for quick picking.
  const PALETTE = ["#3b3a39", "#ff6f91", "#ff8a5b", "#f6c945", "#5fb86b", "#5b8def", "#9b5de5", "#ffffff"];
  PALETTE.forEach((c) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "swatch";
    b.style.background = c;
    b.title = c;
    b.addEventListener("click", () => {
      el.color.value = c;
      updateBrushPreview();
    });
    el.swatches.appendChild(b);
  });

  function updateBrushPreview() {
    const d = Math.max(4, Number(el.size.value));
    el.brushPreview.style.width = d + "px";
    el.brushPreview.style.height = d + "px";
    el.brushPreview.style.background = el.color.value;
  }
  el.size.addEventListener("input", updateBrushPreview);
  el.color.addEventListener("input", updateBrushPreview);

  el.clear.addEventListener("click", () => {
    strokeBuffer = [];
    clearCanvas();
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "clear" }));
    }
  });

  function renderMembers(members) {
    if (!members || !members.length) {
      el.members.textContent = "just you";
      return;
    }
    el.members.textContent =
      members.length === 1 ? members[0] : members.join(", ");
  }

  // ---- Chat beside the canvas ---------------------------------------------
  function resetChat() {
    el.chatLog.innerHTML = "";
    el.chatEmpty.hidden = false;
  }

  function appendMessage(message) {
    if (!message || typeof message.body !== "string") return;
    el.chatEmpty.hidden = true;
    const li = document.createElement("li");
    li.className = "chat-msg";
    if (currentUser && message.user === currentUser.username) {
      li.classList.add("me");
    }
    const user = document.createElement("span");
    user.className = "chat-user";
    user.textContent = message.user || "someone";
    const body = document.createElement("span");
    body.className = "chat-body";
    body.textContent = message.body; // textContent escapes — no HTML injection
    li.appendChild(user);
    li.appendChild(body);
    // Autoscroll only if the user is already near the bottom, so reading older
    // messages isn't interrupted by new arrivals.
    const nearBottom =
      el.chatLog.scrollHeight - el.chatLog.scrollTop - el.chatLog.clientHeight <
      60;
    el.chatLog.appendChild(li);
    if (nearBottom) el.chatLog.scrollTop = el.chatLog.scrollHeight;
  }

  function renderHistory(messages) {
    resetChat();
    (messages || []).forEach(appendMessage);
    el.chatLog.scrollTop = el.chatLog.scrollHeight;
  }

  el.chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const body = el.chatInput.value.trim();
    if (!body) return;
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "chat", body }));
      el.chatInput.value = "";
    }
  });

  function closeSocket() {
    if (socket) {
      try {
        socket.onclose = null;
        socket.close();
      } catch (_) {}
      socket = null;
    }
    currentSlug = null;
  }

  async function enterRoom(slug) {
    closeSocket();
    currentSlug = slug;
    setHash("room=" + slug);
    show("room");
    el.roomTitle.textContent = slug;
    el.members.textContent = "connecting…";
    el.connStatus.textContent = "connecting…";
    el.connStatus.className = "conn";

    // Start from a blank buffer; the init frame will replace it with the room's
    // stored strokes. Size + paint on the next frame (the section is now laid
    // out), and again shortly after in case layout settles late.
    strokeBuffer = [];
    requestAnimationFrame(redrawAll);
    setTimeout(redrawAll, 60);
    updateBrushPreview();
    resetChat();

    // Fetch room metadata so we can show a friendly name.
    try {
      const resp = await fetch(api(`/rooms/${encodeURIComponent(slug)}/info`), {
        credentials: "same-origin",
      });
      if (resp.ok) {
        const { room } = await resp.json();
        el.roomTitle.textContent = room.name;
      }
    } catch (_) {}

    connectSocket(slug);
  }

  function connectSocket(slug) {
    const ws = new WebSocket(wsUrl(`/rooms/${encodeURIComponent(slug)}/ws`));
    socket = ws;

    ws.onopen = () => {
      el.connStatus.textContent = "● live";
      el.connStatus.className = "conn ok";
    };

    ws.onmessage = (event) => {
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (_) {
        return;
      }
      if (msg.type === "init") {
        strokeBuffer = (msg.strokes || []).slice();
        redrawAll();
        renderMembers(msg.members);
        renderHistory(msg.messages);
      } else if (msg.type === "chat") {
        appendMessage(msg.message);
      } else if (msg.type === "stroke") {
        strokeBuffer.push(msg.stroke);
        drawSegment(msg.stroke);
      } else if (msg.type === "presence") {
        renderMembers(msg.members);
      } else if (msg.type === "clear") {
        strokeBuffer = [];
        clearCanvas();
      }
    };

    ws.onclose = () => {
      if (socket !== ws) return; // superseded by a newer socket
      el.connStatus.textContent = "○ offline";
      el.connStatus.className = "conn off";
      // Auto-reconnect to the same room if we're still viewing it.
      if (currentSlug === slug) {
        setTimeout(() => {
          if (currentSlug === slug) connectSocket(slug);
        }, 1500);
      }
    };

    ws.onerror = () => {
      try {
        ws.close();
      } catch (_) {}
    };
  }

  window.addEventListener("resize", () => {
    if (!el.room.hidden) redrawAll();
  });

  // ---- Routing -------------------------------------------------------------
  function setHash(value) {
    // Avoid triggering our own hashchange handler for programmatic changes.
    suppressHash = true;
    window.location.hash = value;
  }
  let suppressHash = false;

  function roomFromHash() {
    const m = window.location.hash.match(/room=([^&]+)/);
    return m ? decodeURIComponent(m[1]) : null;
  }

  window.addEventListener("hashchange", () => {
    if (suppressHash) {
      suppressHash = false;
      return;
    }
    if (!currentUser) return;
    const slug = roomFromHash();
    if (slug) enterRoom(slug);
    else goLobby();
  });

  // ---- Boot ----------------------------------------------------------------
  function onAuthed(user) {
    currentUser = user;
    el.who.textContent = user.username;
    const slug = roomFromHash();
    if (slug) enterRoom(slug);
    else goLobby();
  }

  async function boot() {
    try {
      const resp = await fetch(api("/auth/me"), { credentials: "same-origin" });
      if (resp.ok) {
        const { user } = await resp.json();
        onAuthed(user);
        return;
      }
    } catch (_) {
      /* fall through */
    }
    show("auth");
  }

  setMode("login");
  boot();
})();

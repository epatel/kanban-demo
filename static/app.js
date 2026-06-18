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
    soundToggle: document.getElementById("sound-toggle"),
    toasts: document.getElementById("toasts"),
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
    avatars: document.getElementById("avatars"),
    color: document.getElementById("color"),
    swatches: document.getElementById("swatches"),
    penTool: document.getElementById("pen-tool"),
    eraserTool: document.getElementById("eraser-tool"),
    size: document.getElementById("size"),
    brushPreview: document.getElementById("brush-preview"),
    clear: document.getElementById("clear"),
    connStatus: document.getElementById("conn-status"),
    connText: document.getElementById("conn-text"),
    canvas: document.getElementById("canvas"),
    cursors: document.getElementById("cursors"),
    canvasHint: document.getElementById("canvas-hint"),
    // chat
    chatLog: document.getElementById("chat-log"),
    chatEmpty: document.getElementById("chat-empty"),
    chatForm: document.getElementById("chat-form"),
    chatInput: document.getElementById("chat-input"),
    // pictionary
    gameStart: document.getElementById("pictionary-start"),
    gameStatus: document.getElementById("game-status"),
    gameRole: document.getElementById("game-role"),
    gameWord: document.getElementById("game-word"),
    gameTimer: document.getElementById("game-timer"),
    gameResult: document.getElementById("game-result"),
    scoreboard: document.getElementById("scoreboard"),
    scoreList: document.getElementById("score-list"),
    drawLock: document.getElementById("draw-lock"),
  };

  let mode = "login"; // or "signup"
  let currentUser = null;
  let socket = null;
  let currentSlug = null;
  // Pictionary: latest game state, whether the local user may draw, and the
  // count-up timer handle.
  let game = null;
  let canDraw = true;
  let timerHandle = null;
  // Cozy extras: current tool, sound preference, presence tracking, and live
  // remote-cursor elements keyed by username.
  let erasing = false;
  let soundOn = localStorage.getItem("doodle_sound") === "on";
  let knownMembers = []; // last roster we rendered (for join/leave toasts)
  let firstRoster = true; // suppress toasts for the initial roster
  const remoteCursors = new Map(); // username -> {el, dot, timeout}

  // ---- Cozy helpers: avatar colors, toasts, sounds -------------------------
  // Deterministic friendly color from a name, so each person keeps one hue.
  function colorFor(name) {
    let h = 0;
    for (let i = 0; i < (name || "").length; i++) {
      h = (h * 31 + name.charCodeAt(i)) % 360;
    }
    return `hsl(${h}, 68%, 58%)`;
  }
  function initials(name) {
    return (name || "?").trim().slice(0, 2).toUpperCase();
  }

  function toast(emoji, text) {
    const t = document.createElement("div");
    t.className = "toast";
    const e = document.createElement("span");
    e.className = "toast-emoji";
    e.textContent = emoji;
    const s = document.createElement("span");
    s.textContent = text; // textContent — no HTML injection from usernames
    t.appendChild(e);
    t.appendChild(s);
    el.toasts.appendChild(t);
    setTimeout(() => {
      t.classList.add("leaving");
      setTimeout(() => t.remove(), 320);
    }, 3200);
  }

  // Tiny WebAudio blip — no audio files needed. Off by default.
  let audioCtx = null;
  function blip(freq, dur, type) {
    if (!soundOn) return;
    try {
      audioCtx =
        audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      const o = audioCtx.createOscillator();
      const g = audioCtx.createGain();
      o.type = type || "sine";
      o.frequency.value = freq;
      g.gain.setValueAtTime(0.0001, audioCtx.currentTime);
      g.gain.exponentialRampToValueAtTime(0.12, audioCtx.currentTime + 0.01);
      g.gain.exponentialRampToValueAtTime(
        0.0001,
        audioCtx.currentTime + (dur || 0.15)
      );
      o.connect(g).connect(audioCtx.destination);
      o.start();
      o.stop(audioCtx.currentTime + (dur || 0.15));
    } catch (_) {}
  }
  const sounds = {
    join: () => blip(660, 0.12, "sine"),
    leave: () => blip(330, 0.12, "sine"),
    win: () => {
      blip(523, 0.12);
      setTimeout(() => blip(659, 0.12), 110);
      setTimeout(() => blip(784, 0.2), 220);
    },
  };

  function setSound(on) {
    soundOn = on;
    localStorage.setItem("doodle_sound", on ? "on" : "off");
    el.soundToggle.textContent = on ? "🔊" : "🔇";
    el.soundToggle.setAttribute("aria-pressed", on ? "true" : "false");
    if (on) blip(880, 0.1); // confirmation chirp
  }
  el.soundToggle.addEventListener("click", () => setSound(!soundOn));
  setSound(soundOn);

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
    // Show a couple of shimmering skeleton rows while we fetch.
    el.roomsEmpty.hidden = true;
    el.roomsUl.innerHTML =
      '<li class="skeleton"></li><li class="skeleton"></li>';
    try {
      const resp = await fetch(api("/rooms"), { credentials: "same-origin" });
      if (!resp.ok) {
        el.roomsUl.innerHTML = "";
        return;
      }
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
      el.roomsUl.innerHTML = "";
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
    showHintIfEmpty();
  }

  function drawSegment(s) {
    // s coords are normalized 0..1; scale to the backing-store pixel size.
    const w = el.canvas.width;
    const h = el.canvas.height;
    // Eraser segments truly remove pixels (so the cozy grid paper shows through)
    // rather than painting an opaque blob; the buffer replays them in order.
    ctx.globalCompositeOperation = s.erase ? "destination-out" : "source-over";
    ctx.strokeStyle = s.erase ? "rgba(0,0,0,1)" : s.color || "#000";
    ctx.lineWidth = Math.max(1, (s.size || 4) * (window.devicePixelRatio || 1));
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(s.x0 * w, s.y0 * h);
    ctx.lineTo(s.x1 * w, s.y1 * h);
    ctx.stroke();
    ctx.globalCompositeOperation = "source-over";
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
    if (!canDraw) return; // only the drawer may draw during a round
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
    if (!drawing || !canDraw) return;
    event.preventDefault();
    const pos = pointerPos(event);
    const stroke = {
      x0: last.x,
      y0: last.y,
      x1: pos.x,
      y1: pos.y,
      color: el.color.value,
      size: erasing ? Number(el.size.value) * 2.2 : Number(el.size.value),
      erase: erasing,
    };
    strokeBuffer.push(stroke);
    drawSegment(stroke);
    sendStroke(stroke);
    hideHint();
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
  const PALETTE = ["#463f3a", "#ff6f91", "#ff8a5b", "#f6c945", "#5fb86b", "#5b8def", "#9b5de5", "#ffffff"];
  const swatchEls = [];
  PALETTE.forEach((c) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "swatch";
    b.style.background = c;
    b.title = c;
    b.addEventListener("click", () => {
      el.color.value = c;
      setTool("pen"); // picking a color implies you want to draw, not erase
      markActiveSwatch(c);
      updateBrushPreview();
    });
    swatchEls.push(b);
    el.swatches.appendChild(b);
  });

  function markActiveSwatch(c) {
    const lc = (c || "").toLowerCase();
    swatchEls.forEach((b, i) =>
      b.classList.toggle("active", PALETTE[i].toLowerCase() === lc)
    );
  }

  // Pen / eraser toggle.
  function setTool(tool) {
    erasing = tool === "eraser";
    el.penTool.classList.toggle("active", !erasing);
    el.eraserTool.classList.toggle("active", erasing);
    el.canvas.style.cursor = erasing ? "cell" : "crosshair";
  }
  el.penTool.addEventListener("click", () => setTool("pen"));
  el.eraserTool.addEventListener("click", () => setTool("eraser"));

  function updateBrushPreview() {
    const d = Math.max(4, Number(el.size.value));
    el.brushPreview.style.width = d + "px";
    el.brushPreview.style.height = d + "px";
    el.brushPreview.style.background = el.color.value;
  }
  el.size.addEventListener("input", updateBrushPreview);
  el.color.addEventListener("input", () => {
    setTool("pen");
    markActiveSwatch(el.color.value);
    updateBrushPreview();
  });

  // ---- Canvas hint + live cursors -----------------------------------------
  function hideHint() {
    if (el.canvasHint && !el.canvasHint.hidden) el.canvasHint.hidden = true;
  }
  function showHintIfEmpty() {
    if (el.canvasHint) el.canvasHint.hidden = strokeBuffer.length > 0;
  }

  // Broadcast our cursor position to peers (throttled) so they can see it.
  let lastCursorSent = 0;
  function maybeSendCursor(pos) {
    const now = Date.now();
    if (now - lastCursorSent < 45) return; // ~22fps is plenty and easy on the wire
    lastCursorSent = now;
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "cursor", x: pos.x, y: pos.y }));
    }
  }

  function renderRemoteCursor(name, x, y) {
    if (!name || (currentUser && name === currentUser.username)) return;
    let entry = remoteCursors.get(name);
    if (!entry) {
      const wrap = document.createElement("div");
      wrap.className = "remote-cursor";
      const dot = document.createElement("div");
      dot.className = "cur-dot";
      dot.style.background = colorFor(name);
      const label = document.createElement("div");
      label.className = "cur-name";
      label.style.background = colorFor(name);
      label.textContent = name;
      wrap.appendChild(dot);
      wrap.appendChild(label);
      el.cursors.appendChild(wrap);
      entry = { el: wrap, timeout: null };
      remoteCursors.set(name, entry);
    }
    entry.el.style.left = x * 100 + "%";
    entry.el.style.top = y * 100 + "%";
    // Fade away if the peer goes quiet.
    clearTimeout(entry.timeout);
    entry.timeout = setTimeout(() => {
      entry.el.remove();
      remoteCursors.delete(name);
    }, 2500);
  }

  function clearRemoteCursors() {
    remoteCursors.forEach((e) => {
      clearTimeout(e.timeout);
      e.el.remove();
    });
    remoteCursors.clear();
  }

  el.canvas.addEventListener("pointermove", (event) => {
    if (el.room.hidden) return;
    maybeSendCursor(pointerPos(event));
  });

  el.clear.addEventListener("click", () => {
    strokeBuffer = [];
    clearCanvas();
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "clear" }));
    }
  });

  function renderMembers(members) {
    members = members || [];
    // Stacked avatar chips (max 5 shown, then a "+N").
    el.avatars.innerHTML = "";
    members.slice(0, 5).forEach((name) => {
      const a = document.createElement("span");
      a.className = "avatar";
      a.style.background = colorFor(name);
      a.title = name;
      a.textContent = initials(name);
      el.avatars.appendChild(a);
    });
    if (members.length > 5) {
      const more = document.createElement("span");
      more.className = "avatar";
      more.style.background = "var(--muted)";
      more.textContent = "+" + (members.length - 5);
      el.avatars.appendChild(more);
    }

    // Friendly text summary.
    if (!members.length) {
      el.members.textContent = "just you";
    } else if (members.length === 1) {
      el.members.textContent = members[0] + " is here";
    } else {
      el.members.textContent = members.length + " doodlers here";
    }

    // Join/leave toasts — diff against the previous roster (skip the very first
    // render so we don't toast the people already present when we arrive).
    if (!firstRoster) {
      members.forEach((m) => {
        if (!knownMembers.includes(m) && !(currentUser && m === currentUser.username)) {
          toast("👋", `${m} joined`);
          sounds.join();
        }
      });
      knownMembers.forEach((m) => {
        if (!members.includes(m) && !(currentUser && m === currentUser.username)) {
          toast("🚪", `${m} left`);
          sounds.leave();
          // Drop their cursor immediately.
          const e = remoteCursors.get(m);
          if (e) {
            clearTimeout(e.timeout);
            e.el.remove();
            remoteCursors.delete(m);
          }
        }
      });
    }
    knownMembers = members.slice();
    firstRoster = false;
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

  // ---- Pictionary game -----------------------------------------------------
  function resetGame() {
    game = null;
    canDraw = true;
    stopTimer();
    el.drawLock.hidden = true;
    el.gameStatus.hidden = true;
    el.gameResult.hidden = true;
    el.scoreboard.hidden = true;
    el.gameRole.textContent = "";
    el.gameWord.textContent = "";
    el.gameTimer.textContent = "";
    el.scoreList.innerHTML = "";
    el.gameStart.disabled = false;
    el.chatInput.placeholder = "Type a message…";
  }

  el.gameStart.addEventListener("click", () => {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "pictionary_start" }));
    }
  });

  function renderPictionary(state) {
    game = state || null;
    updateScoreboard(state && state.scores);

    if (!state || state.phase !== "active") {
      // Idle: free-draw for everyone, no active round.
      canDraw = true;
      stopTimer();
      el.drawLock.hidden = true;
      el.gameStatus.hidden = true;
      el.gameStart.disabled = false;
      el.gameStart.textContent = "🎯 Start Pictionary";
      el.chatInput.placeholder = "Type a message…";
      return;
    }

    // Active round.
    el.gameStatus.hidden = false;
    el.gameStart.disabled = false;
    el.gameStart.textContent = "🔄 New round";
    const isDrawer = !!state.drawer_is_you;
    canDraw = isDrawer;
    el.drawLock.hidden = isDrawer;

    if (isDrawer) {
      el.gameRole.textContent = "✏️ You're drawing:";
      el.gameWord.textContent = state.word || "";
      el.gameWord.className = "game-word reveal";
      el.chatInput.placeholder = "You're the drawer — no peeking 🤫";
    } else {
      el.gameRole.textContent = `👀 ${state.drawer} is drawing — guess it!`;
      el.gameWord.textContent =
        (state.masked || "") + `  (${state.word_length || 0})`;
      el.gameWord.className = "game-word hint";
      el.chatInput.placeholder = "Type your guess…";
    }
    startTimer(state.round_started_at);
  }

  function showResult(result) {
    if (!result) return;
    const who = result.winner;
    el.gameResult.hidden = false;
    if (who) {
      sounds.win();
      const youWon = currentUser && who === currentUser.username;
      el.gameResult.textContent = youWon
        ? `🎉 You guessed it! The word was “${result.word}”.`
        : `🎉 ${who} guessed it! The word was “${result.word}”.`;
    } else {
      el.gameResult.textContent = `⏱ Round over — the word was “${result.word}”.`;
    }
    updateScoreboard(result.scores);
    // Clear the banner after a short while; the next state frame also refreshes.
    clearTimeout(showResult._t);
    showResult._t = setTimeout(() => {
      el.gameResult.hidden = true;
    }, 6000);
  }

  function updateScoreboard(scores) {
    if (!scores || !scores.length) {
      el.scoreboard.hidden = true;
      el.scoreList.innerHTML = "";
      return;
    }
    el.scoreboard.hidden = false;
    el.scoreList.innerHTML = "";
    scores.forEach((s) => {
      const li = document.createElement("li");
      const name = document.createElement("span");
      name.className = "score-name";
      name.textContent = s.username;
      if (currentUser && s.username === currentUser.username) {
        li.classList.add("me");
      }
      const pts = document.createElement("span");
      pts.className = "score-pts";
      pts.textContent = s.points;
      li.appendChild(name);
      li.appendChild(pts);
      el.scoreList.appendChild(li);
    });
  }

  function startTimer(startedAt) {
    stopTimer();
    // round_started_at is a UTC "YYYY-MM-DD HH:MM:SS" string from SQLite.
    const start = startedAt ? Date.parse(startedAt.replace(" ", "T") + "Z") : NaN;
    const tick = () => {
      const base = isNaN(start) ? Date.now() : start;
      const secs = Math.max(0, Math.floor((Date.now() - base) / 1000));
      const m = Math.floor(secs / 60);
      const s = String(secs % 60).padStart(2, "0");
      el.gameTimer.textContent = `⏱ ${m}:${s}`;
    };
    tick();
    timerHandle = setInterval(tick, 1000);
  }

  function stopTimer() {
    if (timerHandle) {
      clearInterval(timerHandle);
      timerHandle = null;
    }
  }

  function closeSocket() {
    if (socket) {
      try {
        socket.onclose = null;
        socket.close();
      } catch (_) {}
      socket = null;
    }
    currentSlug = null;
    stopTimer();
    clearRemoteCursors();
  }

  async function enterRoom(slug) {
    closeSocket();
    currentSlug = slug;
    setHash("room=" + slug);
    show("room");
    el.roomTitle.textContent = slug;
    el.members.textContent = "connecting…";
    el.connText.textContent = "connecting…";
    el.connStatus.className = "conn";

    // Start from a blank buffer; the init frame will replace it with the room's
    // stored strokes. Size + paint on the next frame (the section is now laid
    // out), and again shortly after in case layout settles late.
    strokeBuffer = [];
    knownMembers = [];
    firstRoster = true;
    clearRemoteCursors();
    setTool("pen");
    markActiveSwatch(el.color.value);
    requestAnimationFrame(redrawAll);
    setTimeout(redrawAll, 60);
    updateBrushPreview();
    resetChat();
    resetGame();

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
      el.connText.textContent = "live";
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
        renderPictionary(msg.pictionary);
      } else if (msg.type === "pictionary") {
        if (msg.result) showResult(msg.result);
        if (msg.state) renderPictionary(msg.state);
      } else if (msg.type === "chat") {
        appendMessage(msg.message);
      } else if (msg.type === "stroke") {
        strokeBuffer.push(msg.stroke);
        drawSegment(msg.stroke);
        hideHint();
      } else if (msg.type === "cursor") {
        renderRemoteCursor(msg.user, msg.x, msg.y);
      } else if (msg.type === "presence") {
        renderMembers(msg.members);
      } else if (msg.type === "clear") {
        strokeBuffer = [];
        clearCanvas();
      }
    };

    ws.onclose = () => {
      if (socket !== ws) return; // superseded by a newer socket
      el.connText.textContent = "offline — reconnecting…";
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

const ChatBot = (() => {
  // ── Config ──────────────────────
  // Change these to match your backend deployment.
  // NOTE: the FastAPI router is mounted with prefix "/api/v1", so chat
  // endpoints live at /api/v1/chat and /api/v1/chat/stream.
  const API_BASE = "http://localhost:8000/api/v1";    // REST base for /chat, /chat/stream
  const WS_URL    = "ws://localhost:8000/ws/stt";     // STT (voice) socket only

  // ── Session id (stable across reloads so Redis memory persists) ──
  let sessionId = null;
  const SESSION_KEY = "ngoab_session_id";

  const loadSessionId = () => {
    try {
      sessionId = localStorage.getItem(SESSION_KEY);
    } catch (_) {
      sessionId = null;
    }
    if (!sessionId) {
      sessionId =
        (window.crypto && crypto.randomUUID && crypto.randomUUID()) ||
        ("sess-" + Date.now() + "-" + Math.random().toString(16).slice(2));
      try {
        localStorage.setItem(SESSION_KEY, sessionId);
      } catch (_) { /* storage may be unavailable; keep in-memory id */ }
    }
  };

  const resetSession = () => {
    sessionId =
      (window.crypto && crypto.randomUUID && crypto.randomUUID()) ||
      ("sess-" + Date.now() + "-" + Math.random().toString(16).slice(2));
    try {
      localStorage.setItem(SESSION_KEY, sessionId);
    } catch (_) { /* ignore */ }
  };

  // ── State ──────────────────────
  const state = {
    messages: [],
    isRecording: false,
    recordingTime: 0,
    playingId: null,
    isBotTyping: false,
    pos: { x: 0, y: 0 },
    dragging: false,
    dragOffset: { x: 0, y: 0 },
    showInitialQuestions: true,
  };

  const media = {
    recorder: null,
    chunks: [],
    stream: null,
    timer: null,
    timeRef: 0,
    audioEls: {},
  };

  // ── Initial Questions Data ──────────────────────
  const initialQuestions = [
    {
      id: 1,
      question: "About NGOAB",
      answer: "NGOAB (NGO Affairs Bureau) is the government body responsible for registering and regulating NGOs operating with foreign donations in Bangladesh. Ask me about registration, forms, or procedures.",
    },
    {
      id: 2,
      question: "Foreign Donation Forms",
      answer: "NGOAB uses a series of FD (Foreign Donation) forms — such as FD-1, FD-6, FD-7, FD-8, FD-9, and FD-9.1 — for applications like project approval and fund release. Ask me about a specific form to learn what it's for.",
    },
    {
      id: 3,
      question: "User Manuals",
      answer: "Step-by-step user manuals are available for each form and for the Super Admin panel. Ask me about any of them in English or বাংলা.",
    },
  ];

  // ── WebSocket (voice / STT only) ─────────────────────
  let socket = null;

  const initWebSocket = () => {
    try {
      // Pass the session id so voice messages share the same Redis memory
      // as the REST chat endpoint.
      const url = WS_URL + (WS_URL.includes("?") ? "&" : "?") +
        "session_id=" + encodeURIComponent(sessionId || "");
      socket = new WebSocket(url);
    } catch (e) {
      setStatus("● Offline", "text-xs text-red-400");
      return;
    }

    socket.onopen = () => {
      setStatus("● Online", "text-xs text-green-400");
      pushSystemMsg("Connected to server");
    };

    // The STT socket runs the full chat pipeline server-side and returns the
    // bot's answer directly (type "stt+chat" or "text"), optionally with the
    // transcript of what the user said. We just display both.
    socket.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);

        if (data.type === "error") {
          console.error("socket error event:", data.text);
          state.isBotTyping = false;
          state.messages.push({ id: Date.now(), type: "bot", text: "Sorry, something went wrong. Please try again." });
          renderMessages();
          return;
        }

        // Show the transcript of the spoken message, if the backend sent one.
        if (data.transcript) {
          state.messages.push({ id: Date.now(), type: "user", text: data.transcript });
          state.showInitialQuestions = false;
        }

        const botReply = data.text || data.answer || data.reply || "No response";
        state.isBotTyping = false;
        state.messages.push({ id: Date.now(), type: "bot", text: botReply });
        renderMessages();
      } catch (e) {
        console.error(e);
        state.isBotTyping = false;
        renderMessages();
      }
    };

    socket.onclose = () => {
      setStatus("● Offline", "text-xs text-red-400");
    };

    socket.onerror = () => {
      setStatus("● Error", "text-xs text-red-400");
    };
  };

  const setStatus = (html, className) => {
    const el = document.getElementById("status");
    if (!el) return;
    el.innerHTML = html;
    el.className = className;
  };

  const pushSystemMsg = (text) => {
    state.messages.push({ id: Date.now(), type: "system", text });
    renderMessages();
  };

  // ── Chat over REST (this is the path that uses Redis memory) ──────
  // Streams the answer from /chat/stream, falling back to /chat on error.
  const sendToChat = async (text) => {
    state.isBotTyping = true;
    renderMessages();

    try {
      const res = await fetch(`${API_BASE}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: text, session_id: sessionId }),
      });

      if (!res.ok || !res.body) {
        throw new Error(`HTTP ${res.status}`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      // Create the bot bubble once, then append streamed chunks into it.
      let botMsg = null;
      const ensureBotMsg = () => {
        if (!botMsg) {
          state.isBotTyping = false;
          botMsg = { id: Date.now(), type: "bot", text: "" };
          state.messages.push(botMsg);
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop(); // keep the last (possibly partial) line

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;

          let evt;
          try {
            evt = JSON.parse(trimmed);
          } catch (_) {
            continue; // ignore malformed partial lines
          }

          if (evt.type === "chunk" && evt.text) {
            ensureBotMsg();
            botMsg.text += evt.text;
            renderMessages();
          } else if (evt.type === "error") {
            // Never surface raw server error text to the user.
            console.error("chat stream error event:", evt.text);
            ensureBotMsg();
            if (!botMsg.text) {
              botMsg.text = "Sorry, something went wrong. Please try again.";
            } else {
              // Content had already started streaming when the failure hit.
              // Don't leave a silently truncated, mid-word answer on screen --
              // always tell the user the response was cut short.
              botMsg.text += "\n\n_The response was interrupted. Please try again._";
            }
            renderMessages();
          }
          // evt.type === "done" → nothing extra needed; session_id already sent.
        }
      }

      // If the stream produced nothing, show a graceful message.
      if (!botMsg) {
        state.isBotTyping = false;
        state.messages.push({ id: Date.now(), type: "bot", text: "No response." });
        renderMessages();
      }
    } catch (err) {
      console.error("chat stream failed, trying /chat:", err);
      await sendToChatNonStreaming(text);
    }
  };

  // Non-streaming fallback.
  const sendToChatNonStreaming = async (text) => {
    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: text, session_id: sessionId }),
      });

      const data = await res.json();

      // Keep the server-issued session id in sync (in case the server changed it).
      if (data && data.session_id) {
        sessionId = data.session_id;
        try { localStorage.setItem(SESSION_KEY, sessionId); } catch (_) {}
      }

      state.isBotTyping = false;
      state.messages.push({
        id: Date.now(),
        type: "bot",
        text: (data && data.answer) || "No response.",
      });
      renderMessages();
    } catch (err) {
      console.error(err);
      state.isBotTyping = false;
      state.messages.push({
        id: Date.now(),
        type: "bot",
        text: "Sorry, I couldn't reach the server. Please try again.",
      });
      renderMessages();
    }
  };

  // ── DOM refs ──────────────────────
  const $ = (id) => document.getElementById(id);
  const modal      = () => $("chatModal");
  const toggleBtn  = () => $("toggleBtn");
  const messagesEl = () => $("chatMessages");
  const textInput  = () => $("textInput");
  const recBar     = () => $("recBar");
  const recTime    = () => $("recTime");
  const recWaves   = () => $("recWaves");
  const stopWrap   = () => $("stopWrap");
  const micBtn     = () => $("micBtn");

  // ── Helpers ─────────────────────────
  const isMobile = () => window.innerWidth <= 480;

  const formatTime = (sec) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  };

  const scrollToBottom = () => {
    const el = messagesEl();
    if (el) setTimeout(() => { el.scrollTop = el.scrollHeight; }, 30);
  };

  // ── Wave bars HTML ──────────────────────────
  const waveBarsHTML = (active) => {
    const delays = [0, 0.1, 0.2, 0.15, 0.05, 0.08];
    return delays.map((d) =>
      `<div class="wave-bar${active ? " active" : ""}"
        style="${active ? `animation-delay:${d}s;height:4px;` : ""}"></div>`
    ).join("");
  };

  // ── Handle Initial Question Click ──────────────────────
  const handleQuestionClick = (qId) => {
    const question = initialQuestions.find(q => q.id === qId);
    if (!question) return;

    // Add user message
    state.messages.push({ id: Date.now(), type: "user", text: question.question });
    state.showInitialQuestions = false;
    renderMessages();

    // Route the question through the chat pipeline so it's grounded + remembered.
    sendToChat(question.question);
  };

  // ── Render Initial Questions ──────────────────────
  const renderInitialQuestions = () => {
    const container = messagesEl();
    if (!container) return;

    // Welcome message
    const welcomeDiv = document.createElement("div");
    welcomeDiv.style.cssText = "display:flex;justify-content:center;width:100%;margin-bottom:16px;padding:12px;";
    welcomeDiv.innerHTML = `
      <div style="text-align:center;color:#cbd5e1;font-size:13px;">
        <div style="font-size:32px;margin-bottom:8px;">👋</div>
        <div style="font-weight:700;margin-bottom:6px;font-size:14px;color:#e2e8f0;">Welcome!</div>
        <div style="font-size:12px;color:#94a3b8;">Hello! I'm the NGOAB Knowledge Assistant. Ask me in Bangla, English or Banglish — আপনাকে কীভাবে সাহায্য করতে পারি?</div>
      </div>
    `;
    container.appendChild(welcomeDiv);

    // Question buttons
    const questionsDiv = document.createElement("div");
    questionsDiv.style.cssText = "display:flex;flex-direction:column;gap:8px;padding:0 12px 12px 12px;";

    initialQuestions.forEach((q) => {
      const btn = document.createElement("button");
      btn.style.cssText = `
        padding:10px 12px;
        border:1px solid rgba(255,102,0,0.4);
        border-radius:10px;
        background:rgba(255,102,0,0.1);
        color:#e2e8f0;
        font-size:12px;
        cursor:pointer;
        text-align:left;
        line-height:1.4;
        transition:all 0.2s ease;
        font-weight:500;
      `;

      btn.addEventListener("mouseenter", () => {
        btn.style.background = "rgba(255,102,0,0.2)";
        btn.style.borderColor = "rgba(255,102,0,0.6)";
        btn.style.transform = "translateX(4px)";
      });

      btn.addEventListener("mouseleave", () => {
        btn.style.background = "rgba(255,102,0,0.1)";
        btn.style.borderColor = "rgba(255,102,0,0.4)";
        btn.style.transform = "translateX(0)";
      });

      btn.textContent = q.question;
      btn.onclick = () => handleQuestionClick(q.id);
      questionsDiv.appendChild(btn);
    });

    container.appendChild(questionsDiv);
  };

  // ── Render messages ──────────────────────
  const renderMessages = () => {
    const container = messagesEl();
    if (!container) return;
    container.innerHTML = "";

    // Show initial questions if no messages yet
    if (state.messages.length === 0 && state.showInitialQuestions) {
      renderInitialQuestions();
      return;
    }

    state.messages.forEach((msg) => {
      const isUser   = msg.type === "user";
      const isSystem = msg.type === "system";

      // System message (e.g. "Connected to server")
      if (isSystem) {
        const row = document.createElement("div");
        row.style.cssText = "display:flex;justify-content:center;width:100%;";
        row.innerHTML = `<div style="font-size:12px;color:#94a3b8;text-align:center;">${msg.text}</div>`;
        container.appendChild(row);
        return;
      }

      const row = document.createElement("div");
      row.style.cssText = `
        display: flex;
        flex-direction: ${isUser ? "row-reverse" : "row"};
        align-items: flex-end;
        gap: 6px;
        align-self: ${isUser ? "flex-end" : "flex-start"};
        max-width: ${isMobile() ? "95%" : "88%"};
        margin: ${isMobile() ? "0 auto" : "0"};
        padding: ${isMobile() ? "0 4px" : "0"};
      `;

      // Avatar icon
      const icon = document.createElement("div");
      icon.style.cssText = `
        width:26px; height:26px; border-radius:50%; flex-shrink:0;
        display:flex; align-items:center; justify-content:center;
        font-size:13px; margin-bottom:2px;
        background:${isUser ? "linear-gradient(135deg,#ff6600,#cc4400)" : "#334155"};
      `;
      icon.textContent = isUser ? "👤" : "🤖";

      // Message bubble
      const bubble = document.createElement("div");
      const isMobileView = isMobile();
      bubble.style.cssText = `
        padding: ${isMobileView ? "8px 10px" : "9px 12px"};
        border-radius: 18px;
        border-bottom-right-radius: ${isUser ? "5px" : "18px"};
        border-bottom-left-radius: ${!isUser ? "5px" : "18px"};
        font-size: ${isMobileView ? "12px" : "13px"};
        color: white;
        line-height: 1.5;
        word-break: break-word;
        white-space: pre-wrap;
        background: ${isUser
          ? "linear-gradient(135deg,#ff6600,#cc4400)"
          : "#334155"};
        max-width: ${isMobileView ? "280px" : "100%"};
      `;

      // Voice message bubble (shows play button + waveform)
      if (msg.isVoice) {
        const audio = document.createElement("audio");
        audio.src = msg.audioUrl;
        audio.id = `audio-${msg.id}`;
        audio.onended = () => audioEnded(msg.id);
        document.body.appendChild(audio);
        media.audioEls[msg.id] = audio;

        bubble.innerHTML = `
          <div style="display:flex;align-items:center;gap:${isMobile() ? "5px" : "7px"};height:36px;flex-wrap:wrap;">
            <button id="playbtn-${msg.id}" onclick="ChatBot.togglePlay(${msg.id})"
              style="width:26px;height:26px;border-radius:50%;border:none;
                background:rgba(255,255,255,0.25);color:white;cursor:pointer;
                font-size:11px;display:flex;align-items:center;justify-content:center;flex-shrink:0;">
              <i class="fa-solid fa-play"></i>
            </button>
            <div id="wavebox-${msg.id}"
              style="display:flex;align-items:center;gap:2px;width:${isMobile() ? "45px" : "52px"};height:20px;overflow:hidden;flex-shrink:0;">
              ${waveBarsHTML(false)}
            </div>
            <span style="font-size:${isMobile() ? "10px" : "11px"};opacity:0.75;flex-shrink:0;white-space:nowrap;">
              ${formatTime(msg.duration || 0)}
            </span>
          </div>
        `;
      } else {
        bubble.textContent = msg.text;
      }

      row.appendChild(icon);
      row.appendChild(bubble);
      container.appendChild(row);
    });

    // Typing indicator shown while waiting for bot response
    if (state.isBotTyping) {
      const typingRow = document.createElement("div");
      typingRow.style.cssText = `display:flex;align-items:flex-end;gap:6px;margin-left:${isMobile() ? "8px" : "32px"};`;
      typingRow.innerHTML = `
        <div style="display:flex;align-items:flex-end;gap:4px;padding:10px 12px;
          border-radius:18px;border-bottom-left-radius:5px;background:#334155;">
          <div class="typing-dot" style="animation-delay:0s;"></div>
          <div class="typing-dot" style="animation-delay:0.15s;"></div>
          <div class="typing-dot" style="animation-delay:0.3s;"></div>
        </div>
      `;
      container.appendChild(typingRow);
    }

    scrollToBottom();
  };

  // ── Open / Close ─────────────────
  const open = () => {
    const m = modal();
    if (!isMobile()) {
      state.pos = { x: window.innerWidth - 360, y: window.innerHeight - 560 };
      m.style.left   = state.pos.x + "px";
      m.style.top    = state.pos.y + "px";
      m.style.width  = "340px";
      m.style.height = "520px";
    } else {
      m.style.width        = "100%";
      m.style.height       = "100%";
      m.style.left         = "0px";
      m.style.top          = "0px";
      m.style.borderRadius = "0px";
    }
    m.style.display = "flex";
    toggleBtn().style.display = "none";
    renderMessages();
  };

  const close = () => {
    modal().style.display     = "none";
    toggleBtn().style.display = "flex";
  };

  // ── Send text (routes through REST /chat for memory) ──────────────────────
  const send = () => {
    if (state.isRecording) { stopRecording(); return; }
    const text = textInput().value.trim();
    if (!text) return;

    state.messages.push({ id: Date.now(), type: "user", text });
    textInput().value  = "";
    state.showInitialQuestions = false;
    renderMessages();

    // Always go through the chat pipeline so Redis memory is updated.
    sendToChat(text);
  };

  const handleKey = (e) => { if (e.key === "Enter") send(); };

  // ── Recording UI toggle ────────────
  const updateRecordingUI = () => {
    const isRec = state.isRecording;
    textInput().style.display = isRec ? "none"  : "block";
    recBar().style.display    = isRec ? "flex"   : "none";
    stopWrap().style.display  = isRec ? "flex"   : "none";
    micBtn().style.display    = isRec ? "none"   : "flex";

    if (isRec) {
      recTime().textContent = formatTime(0);
      recWaves().innerHTML  = [0, 0.1, 0.2, 0.15, 0.05, 0.08]
        .map((d) => `<div class="rec-wave-bar" style="animation-delay:${d}s;height:4px;"></div>`)
        .join("");
    }
  };

  // ── Stop recording — sends full blob over WebSocket (STT) ───────────
  const stopRecording = () => {
    clearInterval(media.timer);
    const capturedDuration = media.timeRef;

    if (media.recorder && media.recorder.state !== "inactive") {
      media.recorder.onstop = () => {
        if (media.chunks.length === 0) return;
        const blob = new Blob(media.chunks, { type: "audio/webm" });

        // Show a local playable voice bubble for the user
        const url = URL.createObjectURL(blob);
        state.messages.push({
          id: Date.now(), type: "user",
          isVoice: true, audioUrl: url, duration: capturedDuration,
        });
        state.showInitialQuestions = false;
        renderMessages();

        // Send raw binary audio blob to the backend STT endpoint.
        // The STT socket replies with a transcript, which onmessage then
        // routes through sendToChat() so memory is recorded.
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send(blob);
          state.isBotTyping = true;
          renderMessages();
        } else {
          state.messages.push({ id: Date.now(), type: "bot", text: "⚠️ Not connected to server." });
          renderMessages();
        }
      };
      media.recorder.stop();
    }

    if (media.stream) {
      media.stream.getTracks().forEach((t) => t.stop());
      media.stream = null;
    }

    state.isRecording   = false;
    state.recordingTime = 0;
    media.timeRef        = 0;
    updateRecordingUI();
  };

  // ── Start recording ──────────────────────────────────────────
  const startRecording = async () => {
    try {
      const stream   = await navigator.mediaDevices.getUserMedia({ audio: true });
      media.stream   = stream;
      media.chunks   = [];

      const recorder = new MediaRecorder(stream, { mimeType: "audio/webm" });
      media.recorder = recorder;

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) media.chunks.push(e.data);
      };

      recorder.start();
      state.isRecording   = true;
      state.recordingTime = 0;
      media.timeRef        = 0;
      updateRecordingUI();

      // Tick the recording timer every second
      media.timer = setInterval(() => {
        media.timeRef++;
        state.recordingTime++;
        const el = recTime();
        if (el) el.textContent = formatTime(state.recordingTime);
      }, 1000);

    } catch (err) {
      console.error(err);
      pushSystemMsg("Microphone error — " + err.name);
    }
  };

  const toggleRecording = () => {
    if (state.isRecording) stopRecording();
    else startRecording();
  };

  // ── Play / Pause voice bubbles ───────────────────────────────
  const togglePlay = (msgId) => {
    const audio   = media.audioEls[msgId] || document.getElementById(`audio-${msgId}`);
    const btn     = document.getElementById(`playbtn-${msgId}`);
    const waveBox = document.getElementById(`wavebox-${msgId}`);
    if (!audio) return;

    if (state.playingId === msgId) {
      // Pause currently playing message
      audio.pause();
      state.playingId = null;
      if (btn)     btn.innerHTML     = '<i class="fa-solid fa-play"></i>';
      if (waveBox) waveBox.innerHTML = waveBarsHTML(false);
    } else {
      // Stop any other playing message first
      if (state.playingId) {
        const p  = media.audioEls[state.playingId] || document.getElementById(`audio-${state.playingId}`);
        const pb = document.getElementById(`playbtn-${state.playingId}`);
        const pw = document.getElementById(`wavebox-${state.playingId}`);
        if (p)  { p.pause(); p.currentTime = 0; }
        if (pb) pb.innerHTML = '<i class="fa-solid fa-play"></i>';
        if (pw) pw.innerHTML = waveBarsHTML(false);
      }
      audio.play();
      state.playingId = msgId;
      if (btn)     btn.innerHTML     = '<i class="fa-solid fa-pause"></i>';
      if (waveBox) waveBox.innerHTML = waveBarsHTML(true);
    }
  };

  const audioEnded = (msgId) => {
    state.playingId = null;
    const btn     = document.getElementById(`playbtn-${msgId}`);
    const waveBox = document.getElementById(`wavebox-${msgId}`);
    if (btn)     btn.innerHTML     = '<i class="fa-solid fa-play"></i>';
    if (waveBox) waveBox.innerHTML = waveBarsHTML(false);
  };

  // ── Init + Drag to reposition (desktop only) ───────────────────────
  document.addEventListener("DOMContentLoaded", () => {
    // Load / create a stable session id BEFORE any messages are sent.
    loadSessionId();

    // Initialise WebSocket (voice) on page load
    initWebSocket();

    const input = $("textInput");
    if (input) input.focus();

    const header = $("chatHeader");
    if (!header) return;

    // Mouse drag
    header.addEventListener("mousedown", (e) => {
      if (isMobile()) return;
      if (e.target.closest("button")) return;
      state.dragging    = true;
      state.dragOffset  = { x: e.clientX - state.pos.x, y: e.clientY - state.pos.y };
      header.style.cursor = "grabbing";
      e.preventDefault();
    });

    window.addEventListener("mousemove", (e) => {
      if (!state.dragging) return;
      state.pos = { x: e.clientX - state.dragOffset.x, y: e.clientY - state.dragOffset.y };
      const m   = modal();
      m.style.left = state.pos.x + "px";
      m.style.top  = state.pos.y + "px";
    });

    window.addEventListener("mouseup", () => {
      if (!state.dragging) return;
      state.dragging      = false;
      header.style.cursor = "grab";
    });

    // Touch drag (tablet/desktop touch screens)
    header.addEventListener("touchstart", (e) => {
      if (isMobile()) return;
      if (e.target.closest("button")) return;
      const t = e.touches[0];
      state.dragging   = true;
      state.dragOffset = { x: t.clientX - state.pos.x, y: t.clientY - state.pos.y };
    }, { passive: true });

    window.addEventListener("touchmove", (e) => {
      if (!state.dragging) return;
      const t   = e.touches[0];
      state.pos = { x: t.clientX - state.dragOffset.x, y: t.clientY - state.dragOffset.y };
      const m   = modal();
      m.style.left = state.pos.x + "px";
      m.style.top  = state.pos.y + "px";
    }, { passive: true });

    window.addEventListener("touchend", () => { state.dragging = false; });

    // Keep modal in bounds on resize
    window.addEventListener("resize", () => {
      const m = modal();
      if (m.style.display === "none") return;

      if (isMobile()) {
        m.style.width        = "100%";
        m.style.height       = "100%";
        m.style.left         = "0px";
        m.style.top          = "0px";
        m.style.borderRadius = "0px";
      } else {
        state.pos.x  = Math.max(0, Math.min(state.pos.x, window.innerWidth  - 340));
        state.pos.y  = Math.max(0, Math.min(state.pos.y, window.innerHeight - 520));
        m.style.left = state.pos.x + "px";
        m.style.top  = state.pos.y + "px";
        m.style.width  = "340px";
        m.style.height = "520px";
      }
    });
  });

  // ── Public API ──────────────
  return { open, close, send, handleKey, toggleRecording, togglePlay, resetSession };
})();
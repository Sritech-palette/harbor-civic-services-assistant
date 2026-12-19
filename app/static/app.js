const messagesEl = document.getElementById("messages");
const formEl = document.getElementById("chat-form");
const inputEl = document.getElementById("message-input");
const resetBtn = document.getElementById("reset-btn");
const statusEl = document.getElementById("status");
const serviceListEl = document.getElementById("service-list");

let sessionId = localStorage.getItem("harbor-session-id");

function addBubble(text, kind) {
  const bubble = document.createElement("div");
  bubble.className = `bubble ${kind}`;
  bubble.textContent = text;
  messagesEl.appendChild(bubble);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return bubble;
}

async function loadStatus() {
  const response = await fetch("/api/health");
  const data = await response.json();
  if (data.llm_configured) {
    statusEl.textContent = `Ready. ${data.llm_provider}: ${data.llm_model}. ${data.service_count} services loaded.`;
    statusEl.classList.remove("warn");
  } else {
    statusEl.textContent = "Model key missing. Set CURSOR_API_KEY or LLM_API_KEY in .env, then restart.";
    statusEl.classList.add("warn");
  }
}

async function loadServices() {
  const response = await fetch("/api/services");
  const data = await response.json();
  serviceListEl.innerHTML = "";
  for (const service of data.services) {
    const item = document.createElement("li");
    item.innerHTML = `<strong>${service.name}</strong>${service.price_aed} ${data.currency} · ${service.duration_minutes} min`;
    serviceListEl.appendChild(item);
  }
}

formEl.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = inputEl.value.trim();
  if (!message) {
    return;
  }

  addBubble(message, "user");
  inputEl.value = "";
  const thinking = addBubble("Thinking...", "thinking");
  inputEl.disabled = true;
  formEl.querySelector("button").disabled = true;

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, session_id: sessionId }),
    });
    const data = await response.json();
    thinking.remove();
    if (!response.ok) {
      addBubble(data.detail || "The assistant could not answer.", "error");
      return;
    }
    sessionId = data.session_id;
    localStorage.setItem("harbor-session-id", sessionId);
    addBubble(data.reply, "assistant");
  } catch (error) {
    thinking.remove();
    addBubble("The assistant is unavailable. Check that the server is running.", "error");
  } finally {
    inputEl.disabled = false;
    formEl.querySelector("button").disabled = false;
    inputEl.focus();
  }
});

resetBtn.addEventListener("click", async () => {
  if (sessionId) {
    await fetch("/api/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    });
  }
  sessionId = null;
  localStorage.removeItem("harbor-session-id");
  messagesEl.innerHTML = "";
  addBubble("Hello. Ask me about Harbor Civic Services, prices, requirements, or eligibility.", "assistant");
});

addBubble("Hello. Ask me about Harbor Civic Services, prices, requirements, or eligibility.", "assistant");
loadStatus().catch(() => {
  statusEl.textContent = "Could not load assistant status.";
  statusEl.classList.add("warn");
});
loadServices().catch(() => {
  serviceListEl.innerHTML = "<li>Could not load services.</li>";
});

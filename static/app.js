const recordButton = document.querySelector("#record");
const recordStatus = document.querySelector("#record-status");

if (recordButton && recordStatus) {
  if (!window.MediaRecorder || !navigator.mediaDevices) {
    recordStatus.textContent = "Этот браузер не умеет записывать звук.";
    recordButton.disabled = true;
  } else {
    let recorder = null;
    let chunks = [];
    let stream = null;
    recordButton.addEventListener("click", async () => {
      if (!recorder || recorder.state === "inactive") {
        try {
          stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch (_error) {
          recordStatus.textContent = "Нет доступа к микрофону.";
          return;
        }
        const preferred = "audio/webm;codecs=opus";
        const mime = MediaRecorder.isTypeSupported(preferred) ? preferred : "";
        recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
        chunks = [];
        recorder.addEventListener("dataavailable", (event) => {
          if (event.data.size > 0) {
            chunks.push(event.data);
          }
        });
        recorder.addEventListener("stop", async () => {
          stream.getTracks().forEach((track) => track.stop());
          const type = recorder.mimeType || "audio/webm";
          const blob = new Blob(chunks, { type });
          const extension = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
          const body = new FormData();
          body.append("audio", blob, `note.${extension}`);
          recordStatus.textContent = "Отправляю…";
          const response = await fetch("/api/notes", { method: "POST", body });
          const payload = await response.json().catch(() => ({}));
          if (!response.ok) {
            recordStatus.textContent = payload.detail || "Не удалось сохранить запись.";
            recordButton.disabled = false;
            recordButton.textContent = "Запись";
            return;
          }
          window.location.href = `/notes/${payload.id}`;
        });
        recorder.start();
        recordButton.textContent = "Остановить";
        recordStatus.textContent = "Идёт запись…";
        return;
      }
      recordButton.disabled = true;
      recorder.stop();
    });
  }
}

const noteRoot = document.querySelector("#note");
if (noteRoot) {
  const noteId = noteRoot.dataset.noteId;
  const status = noteRoot.dataset.noteStatus;
  if (status === "queued" || status === "processing") {
    const tick = async () => {
      const response = await fetch(`/api/notes/${noteId}`);
      if (!response.ok) {
        window.setTimeout(tick, 1500);
        return;
      }
      const payload = await response.json();
      if (payload.status === "ready" || payload.status === "failed") {
        window.location.reload();
        return;
      }
      window.setTimeout(tick, 1000);
    };
    window.setTimeout(tick, 1000);
  }
  const save = document.querySelector("#save");
  if (save) {
    save.addEventListener("click", async () => {
      const field = document.querySelector("#body");
      const saveStatus = document.querySelector("#save-status");
      const response = await fetch(`/api/notes/${noteId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ body: field.value }),
      });
      const payload = await response.json().catch(() => ({}));
      saveStatus.textContent = response.ok
        ? "Сохранено. Чат будет отвечать по этому тексту."
        : payload.detail || "Не сохранилось.";
    });
  }
  const retry = document.querySelector("#retry");
  if (retry) {
    retry.addEventListener("click", async () => {
      retry.disabled = true;
      const response = await fetch(`/api/notes/${noteId}/retry`, { method: "POST" });
      if (response.ok) {
        window.location.reload();
        return;
      }
      retry.disabled = false;
    });
  }
}

const askForm = document.querySelector("#ask");
if (askForm) {
  askForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const field = askForm.querySelector("textarea");
    const content = field.value.trim();
    if (!content) {
      return;
    }
    const button = askForm.querySelector("button");
    button.disabled = true;
    appendMessage("user", content, []);
    field.value = "";
    const response = await fetch(askForm.dataset.action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    });
    button.disabled = false;
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      appendMessage("assistant", payload.detail || "Не получилось спросить.", []);
      return;
    }
    appendMessage("assistant", payload.assistant.content, payload.assistant.citations);
  });
}

function appendMessage(role, content, citations) {
  const log = document.querySelector("#log");
  const article = document.createElement("article");
  article.className = role;
  const paragraph = document.createElement("p");
  paragraph.textContent = content;
  article.append(paragraph);
  citations.forEach((citation) => {
    const link = document.createElement("a");
    link.href = `/notes/${citation.note_id}`;
    link.textContent = citation.title;
    const quote = document.createElement("blockquote");
    quote.textContent = citation.excerpt;
    article.append(link, quote);
  });
  log.append(article);
}

// Asistent interactiv SnapGrade (pattern Chatbot JS — Lab 4)

document.addEventListener("DOMContentLoaded", () => {
  const chatContainer = document.getElementById("chat-container");
  const chatForm = document.getElementById("chat-form");
  const userInput = document.getElementById("user-input");
  if (!chatContainer || !chatForm || !userInput) return;

  const faq = [
    {
      keywords: ["pdf", "scan", "incarc", "upload"],
      answer:
        "În Dashboard → «Încărcare PDF scanat», alegi testul și tragi fișierul PDF cu lucrările scanate. Interfața trimite fișierul către backend-ul colegului tău (POST /api/upload-pdf) pentru procesarea OMR.",
    },
    {
      keywords: ["incredere", "coada", "verificare", "bula", "dubla"],
      answer:
        "Bulele cu scor sub 85% sau bulele duble apar automat în «Coadă verificare», cu vizualizarea gradului de umplere și butoane de confirmare cu 1 click.",
    },
    {
      keywords: ["csv", "export", "catalog", "note"],
      answer:
        "În «Note & Export CSV» poți filtra studenții după nume, grupă sau cod QR și poți descărca direct fișierul CSV (generat client-side cu Blob în prototip, gata de legat la backend).",
    },
    {
      keywords: ["contestat", "student", "nota"],
      answer:
        "În «Portal Student» vezi foaia scanată, tabelul comparativ cu baremul și poți trimite o contestație pentru întrebarea dorită.",
    },
  ];

  function addMessage(sender, text) {
    const div = document.createElement("div");
    div.className = `chat-msg ${sender}`;
    div.innerHTML = `<strong>${sender === "bot" ? "SnapGrade Bot" : "Tu"}:</strong> ${text}`;
    chatContainer.appendChild(div);
    chatContainer.scrollTop = chatContainer.scrollHeight;
  }

  addMessage(
    "bot",
    "Salut! Întreabă-mă despre <strong>upload PDF</strong>, <strong>coada de verificare</strong>, <strong>export CSV</strong> sau <strong>contestații</strong>."
  );

  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = userInput.value.trim();
    if (!q) return;
    addMessage("user", q);
    userInput.value = "";

    const lower = q.toLowerCase();
    const match = faq.find((item) => item.keywords.some((k) => lower.includes(k)));
    const reply = match
      ? match.answer
      : "Poți încerca cuvinte cheie precum: «upload PDF», «coada de verificare», «export CSV» sau «contestație».";

    setTimeout(() => addMessage("bot", reply), 350);
  });
});
